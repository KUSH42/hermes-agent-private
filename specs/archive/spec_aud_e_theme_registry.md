# Theme — WeakMethod Registry Fix Spec

**Status:** IMPLEMENTED  
**Date:** 2026-05-18  
**Branch base:** `feat/textual-migration`  
**Addresses:** H-STA-1, H-STA-2, M-STA-2, M-STA-6  
**Test file:** `tests/tui/test_aud_e_theme_registry.py`  
**Estimated tests:** 11  

---

## Summary

`services/theme.py`'s skin-consumer registry uses `resolved is cb` (identity) to dedup and unregister `WeakMethod` entries. Python bound methods do not compare identical across attribute accesses — `widget.method is widget.method` is `False`. Consequence: `register_skin_consumer` never detects duplicates (entries accumulate on each remount), and `unregister_skin_consumer` never matches any entry (leak per unmount). Dead `WeakMethod` entries are skipped in `refresh_skin_consumers` but never pruned. `PulseMixin`'s fallback timer path is not covered by `ManagedTimerMixin`.

---

## H-STA-1 — `unregister_skin_consumer` silently fails — `is` vs `==` on bound methods

### Problem

`services/theme.py:72-79`:

```python
for entry in list(_skin_consumers):
    resolved = entry() if isinstance(entry, weakref.WeakMethod) else entry
    if resolved is cb:          # ← always False for bound methods
        _skin_consumers.remove(entry)
        return
```

`resolved is cb` tests object identity. For bound methods, each attribute access creates a new bound method object — `widget.method is widget.method` evaluates to `False`. `unregister_skin_consumer` therefore never removes any entry; the registry leaks one dead slot per widget unmount.

### Fix

Compare using equality for bound methods:

```python
def unregister_skin_consumer(cb: Callable[[], None]) -> None:
    with _skin_consumers_lock:
        before = len(_skin_consumers)
        _skin_consumers[:] = [
            entry for entry in _skin_consumers
            if not _consumer_matches(entry, cb)
        ]
        if len(_skin_consumers) == before:
            _log.debug("unregister_skin_consumer: no entry matched for %r", cb)
```

Two module-level helpers keep concerns separate:

```python
def _is_dead(entry: weakref.WeakMethod | Callable) -> bool:
    """True only if entry is a WeakMethod whose referent has been GC'd."""
    return isinstance(entry, weakref.WeakMethod) and entry() is None

def _consumer_matches(entry: weakref.WeakMethod | Callable, cb: Callable) -> bool:
    """True only when entry is alive AND its resolved callable equals cb."""
    if isinstance(entry, weakref.WeakMethod):
        resolved = entry()
        if resolved is None:
            return False  # dead — do NOT treat as a match for cb
        return resolved == cb
    return entry == cb
```

`unregister_skin_consumer` builds a new list atomically, excluding both dead entries and entries matching `cb`:

```python
def unregister_skin_consumer(cb: Callable[[], None]) -> None:
    with _skin_consumers_lock:
        before = len(_skin_consumers)
        _skin_consumers[:] = [
            entry for entry in _skin_consumers
            if not _is_dead(entry) and not _consumer_matches(entry, cb)
        ]
        if len(_skin_consumers) == before:
            _log.debug("unregister_skin_consumer: no entry matched for %r", cb)
```

Dead entries are always pruned (via `_is_dead`). `_consumer_matches` is used only for the `cb` comparison and never returns `True` for a dead entry, so a dead entry cannot mask a failed unregister.

The equality check works because Python bound methods implement `__eq__` based on `(self.__func__, self.__self__)` pairs — two attribute accesses on the same instance for the same method compare equal.

### Tests (3)

- `test_unregister_removes_bound_method_entry` — register `widget.method`; call `unregister_skin_consumer(widget.method)` (second access, different identity); assert entry removed
- `test_unregister_prunes_dead_weakmethod_as_side_effect` — dead WeakMethod in registry; unregister another cb; assert dead entry pruned AND the known-good cb entry remains
- `test_unregister_logs_debug_when_no_match` — mock `_log.debug`; call unregister for unknown cb; assert debug logged

---

## H-STA-2 — `register_skin_consumer` dedup broken — duplicates accumulate on remount

### Problem

`services/theme.py:64-69`:

```python
for entry in _skin_consumers:
    resolved = entry() if isinstance(entry, weakref.WeakMethod) else entry
    if resolved is cb:          # ← always False for bound methods
        return  # dedup: already registered
```

Same `is` vs `==` bug. Each remount of an overlay (e.g. `DrawbrailleOverlay`, `BrowseMinimap`) adds a second `WeakMethod` for `self._refresh_resolved_colors_for_skin_swap`. `refresh_skin_consumers` then calls it N times where N = unmount cycles.

Also: module-level builtin methods (e.g. `_warned_sine_periods.clear`) create a new bound builtin method object on each `animation.py` `_register_animation_skin_consumers` call — dedup fails for these too.

### Fix

Replace the list-scan dedup with an equality-based check using `_consumer_matches`:

```python
def register_skin_consumer(cb: Callable[[], None]) -> None:
    import inspect
    ref: weakref.WeakMethod | Callable[[], None] = (
        weakref.WeakMethod(cb) if inspect.ismethod(cb) else cb
    )
    with _skin_consumers_lock:
        # Dedup: check equality (not identity) — bound methods are equal if (func, instance) match
        for entry in _skin_consumers:
            if _consumer_matches(entry, cb):
                return
        _skin_consumers.append(ref)
```

### Tests (4)

- `test_register_dedup_bound_method` — register `widget.method` twice (two separate attribute accesses); assert registry has exactly 1 entry
- `test_register_dedup_builtin_method` — register `a_set.clear` twice; assert 1 entry (not 2)
- `test_register_uses_weakmethod_for_instance_methods` — assert `WeakMethod` stored for bound methods
- `test_register_uses_plain_ref_for_module_functions` — assert plain callable stored for module-level functions

---

## M-STA-2 — Dead `WeakMethod` entries never pruned from `_skin_consumers`

This is resolved as a side effect of H-STA-1: `_consumer_matches` returns `False` for dead `WeakMethod` (entry `()` returns `None`), and the list comprehension in `unregister_skin_consumer` prunes them. Additionally, add explicit pruning in `refresh_skin_consumers`:

```python
def refresh_skin_consumers() -> None:
    with _skin_consumers_lock:
        # Prune dead entries while snapshotting
        live = [e for e in _skin_consumers if not (
            isinstance(e, weakref.WeakMethod) and e() is None
        )]
        _skin_consumers[:] = live
        snapshot = list(live)
    for entry in snapshot:
        cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
        if cb is None:
            continue
        try:
            cb()
        except Exception:
            _log.warning("skin consumer %r failed", cb, exc_info=True)
```

### Tests (2)

- `test_refresh_prunes_dead_weakmethods` — add WeakMethod for object that is then GC'd; call `refresh_skin_consumers`; assert dead entry removed from `_skin_consumers`
- `test_refresh_still_calls_live_consumers` — mix of live and dead entries; assert (a) only live consumers were called AND (b) dead entries were pruned from `_skin_consumers` registry list

---

## M-STA-6 — `PulseMixin` fallback timer not covered by `ManagedTimerMixin`

### Problem

`animation.py:506-511`: the fallback branch (no `_anim_clock`) stores `self._pulse_timer = self.set_interval(1/15, self._pulse_step)`. `PulseMixin` does NOT inherit `ManagedTimerMixin`, so if a host widget overrides `on_unmount` without `super().on_unmount()`, the timer leaks.

### Fix

**Primary fix — invariant gate in `test_invariants.py`:**

Add a gate that AST-walks all `PulseMixin` subclasses and asserts any `on_unmount` override calls `super().on_unmount()`. This is deterministic, CI-enforced, and requires no runtime GC timing assumptions.

```python
# tests/tui/test_invariants.py — new gate
def test_pulse_mixin_subclasses_call_super_on_unmount():
    """All PulseMixin subclasses that override on_unmount must call super()."""
    import ast, inspect, textwrap
    from hermes_cli.tui.animation import PulseMixin
    violations = []
    for cls in PulseMixin.__subclasses__():
        if "on_unmount" not in cls.__dict__:
            continue
        src = textwrap.dedent(inspect.getsource(cls.on_unmount))
        tree = ast.parse(src)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        has_super = any(
            isinstance(c.func, ast.Attribute)
            and c.func.attr == "on_unmount"
            and isinstance(c.func.value, ast.Call)
            and isinstance(c.func.value.func, ast.Name)
            and c.func.value.func.id == "super"
            for c in calls
        )
        if not has_super:
            violations.append(cls.__qualname__)
    assert not violations, f"PulseMixin subclasses missing super().on_unmount(): {violations}"
```

The invariant gate is the sole fix. A `weakref.finalize` backstop was considered but deferred — timer object lifetime vs GC hook timing in Textual is unproven. A follow-up spec may add the finalizer if the gate proves insufficient in practice.

### Tests (2)

- `test_pulse_mixin_subclasses_call_super_on_unmount` — (see gate above; lives in `test_invariants.py`)
- `test_pulse_timer_stopped_normally_by_pulse_stop` — normal `_pulse_stop()` call; assert timer stopped

---

## Implementation order

1. Define `_consumer_matches` helper first (shared by H-STA-1 and H-STA-2)
2. **H-STA-2** (register dedup) — before H-STA-1 so tests can verify clean registration
3. **H-STA-1** (unregister + prune) — depends on `_consumer_matches`
4. **M-STA-2** (refresh prune) — extend `refresh_skin_consumers`; depends on `_consumer_matches`
5. **M-STA-6** (PulseMixin finalizer) — independent

---

## Test file layout

```python
# tests/tui/test_aud_e_theme_registry.py

class TestUnregisterBoundMethod:   # 3 tests  (H-STA-1)
class TestRegisterDedup:           # 4 tests  (H-STA-2)
class TestRefreshPrunesDead:       # 2 tests  (M-STA-2)
class TestPulseMixinGate:          # 2 tests  (M-STA-6)
# Total: 11 tests
```

Tests use `types.SimpleNamespace` for app/widget stubs; no full DOM mount. `weakref.finalize` tested by dropping references in a scope and calling `gc.collect()`.
