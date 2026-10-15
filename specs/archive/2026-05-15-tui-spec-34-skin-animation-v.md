# TUI Spec 34 — Skin/animation V: third consumer-registry entry-point + ReducedMotionChanged propagation + LiveEngineMeta completion

**Date:** 2026-05-15
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-15-tui-deep-audit-v5.md` (skin/animation slice SKN5-1..16; cross-slice themes 1, 7)
**Slice findings:** `/home/xush/.hermes/audit-v5-2026-05-15/skin_animation.md`
**Severity:** HIGH (SKN5-1..3); MED (SKN5-4..10); LOW (SKN5-11..16)
**Test file:** `tests/tui/test_skin_animation_v.py`
**Estimated tests:** ~24 + 2 new invariant classes (ILSKIN-APPLY-1, ILMOTION-SUB-1)

---

## Summary

Three classes of issue survived Specs 22/28/SKN2/ANM2:

1. **Consumer-registry coverage** has a remaining dark corner — `theme_manager.load_with_fallback`'s emergency path calls `_apply_overrides` but never `refresh_skin_consumers` (SKN5-2). Two of three entry points were closed by SKN4-1/2; the third is still bare.
2. **Mid-session reactivity gaps** — DrawbrailleOverlay and PulseMixin don't subscribe to `ReducedMotionChanged`. `/anim motion on` after startup leaves drawbraille burning frames (SKN5-1).
3. **`_LiveEngineMeta` is an incomplete dict subclass** — `__len__` / `__bool__` not overridden; `len(ENGINE_META) == 0` (SKN5-3). Latent footgun for any plugin-registry caller.

This spec adds **ILSKIN-APPLY-1** (every `_apply_*` path walks consumers) and **ILMOTION-SUB-1** (every motion-aware widget subscribes to `ReducedMotionChanged`).

---

## SKN5-1 [HIGH] DrawbrailleOverlay / PulseMixin no `ReducedMotionChanged` subscription

### Problem

Both check `motion._reduced_motion` at construction; never re-evaluate. `/anim motion on` mid-session disables MotionService but the overlay keeps animating.

### Fix

Add `on_reduced_motion_changed(self, event: ReducedMotionChanged) -> None` handler directly to `DrawbrailleOverlay` and `PulseMixin`. Textual dispatches this via its message-routing protocol — no dynamic `app.on()` binding needed. The handler calls `_stop_animation()` / `_start_animation()` based on `event.enabled` (attribute name confirmed in `messages.py:34`; existing usages at `nameplate.py:245` and `renderers.py:560` use `message.enabled`).

### Invariant gate — ILMOTION-SUB-1

AST walk: for every class that (a) has `_pulse_step` as a method, OR (b) calls `set_interval(` or `clock.subscribe(` with a callback referencing `_animate` / `_pulse` / `_step`, assert the class also defines `on_reduced_motion_changed` as a method. Inheritance is acceptable only if a direct parent class name is in an explicit allowlist (e.g., confirmed to already handle the event). The gate does NOT use MRO at test time — it checks source text only.

### Tests (5)

- `test_skn5_1_drawbraille_toggle_mid_session` — turn motion off after overlay mounted; assert animation stops.
- `test_skn5_1_pulse_mixin_toggle_mid_session` — same for pulse.
- `test_skn5_1_subscription_unbind_on_unmount` — assert no leak.
- ILMOTION-SUB-1 gate test.
- ILMOTION-SUB-1 negative test — add a stub motion-loop class without subscription; gate fails.

---

## SKN5-2 [HIGH] `_apply_overrides` emergency-fallback bypasses `refresh_skin_consumers`

### Problem

`theme_manager.load_with_fallback` emergency path: `apply()` runs but `refresh_skin_consumers()` is not called. Drawbraille keeps stale resolved-hex; sine cache and `_warned_sine_periods` go stale.

### Fix

Two independent call paths need fixing:

1. **`apply()` method** (line ~703): add `self._app_ref and self.refresh_skin_consumers()` at end. All callers of `apply()` (hot-reload, normal load) inherit the walk.
2. **`load_with_fallback` emergency path** (line ~625): calls `_apply_overrides()` directly WITHOUT going through `apply()`. Add an explicit `refresh_skin_consumers()` call in this emergency block after `_apply_overrides()`.

`_apply_overrides` is a lower-level write helper that does NOT route through `apply()`, so the two fixes are independent and both required.

### Invariant gate — ILSKIN-APPLY-1

AST walk: for every method whose name starts with `_apply_` or `apply_` in `theme_manager.py` / `services/theme.py`, assert the body either (a) calls `refresh_skin_consumers(` directly, (b) calls a helper that is itself verified to call it, or (c) returns early unconditionally without mutating `_css_vars`/`_component_vars`. Methods that assign or `.update()` these dicts without satisfying (a)/(b)/(c) → fail. The post-fix design makes `apply()` itself call `refresh_skin_consumers()`, so (b) covers all callers transitively — the gate must follow one level of calls to detect this.

### Tests (4)

- `test_skn5_2_emergency_path_walks_consumers` — trigger emergency fallback; assert consumers notified.
- `test_skn5_2_apply_calls_refresh_consumers` — mock `refresh_skin_consumers`; call `apply()`; assert called.
- `test_skn5_2_ilskin_apply_1_gate` — ILSKIN-APPLY-1 gate passes.
- `test_skn5_2_ilskin_apply_1_negative` — stub `_apply_*` method without consumer walk; gate fails.

---

## SKN5-3 [HIGH] `_LiveEngineMeta.__len__` not overridden

### Problem

```python
>>> from anim_engines import ENGINE_META
>>> len(ENGINE_META)
0
>>> bool(ENGINE_META)
False
>>> list(ENGINE_META)  # works — __iter__ overridden
['engine_a', 'engine_b', ...]
```

`dict.__len__` returns 0 because `_RAW_ENGINE_META` is the storage, not `dict.__init__`. Any caller doing `if ENGINE_META:` or `if len(ENGINE_META) > 1:` silently mis-branches.

### Fix

```python
class _LiveEngineMeta(dict):
    # __contains__ already overridden at line 79 — do NOT re-add it
    # Data lives in _RAW_ENGINE_META, not in the dict store, so
    # __getitem__ must also delegate or dict[key] raises KeyError.
    def __len__(self): return len(_RAW_ENGINE_META)
    def __bool__(self): return bool(_RAW_ENGINE_META)
    def __iter__(self): return iter(_RAW_ENGINE_META)
    def __getitem__(self, k):
        v = _RAW_ENGINE_META[k]  # raises KeyError naturally
        return dict(v)           # return copy
    def keys(self): return _RAW_ENGINE_META.keys()
    def values(self): return _RAW_ENGINE_META.values()
    def items(self): return _RAW_ENGINE_META.items()
    def get(self, k, default=None):
        v = _RAW_ENGINE_META.get(k)
        if v is None: return default
        return dict(v)  # copy — prevents callers mutating internal state
```

### Tests (3)

---

## SKN5-4..10 [MED]

### SKN5-4 — `services/theme.py:_apply_override_dict` swallows errors silently

Wrap `apply()` in `try/except Exception as e: self._log.warning("override_dict apply failed", exc_info=True)` and propagate via a `ConfigOverrideResult` dataclass returned from `_apply_override_dict`.

### SKN5-5 — TTE disk cache key omits skin name

`tte_cache_key` mixes banner_title + accent + dim hexes. Two skins with same hex → same cache file. Include `skin.name` in the key.

### SKN5-6 — `theme_manager._component_vars` full-dict replacements bypass `_component_vars_lock`

SKN2-11 introduced the lock for `.update()` writes in `_apply_overrides` but the other five write sites assign a whole new dict (`self._component_vars = new_dict`) without holding the lock. A reader holding `_component_vars_lock` can still race with these assignments. Fix: wrap every `self._component_vars = ...` assignment (lines 608, 618, 661, 695, 839, 911) in `with self._component_vars_lock:`. Confirm the existing `.update()` at line 888 already holds the lock.

### SKN5-7 — `/anim motion` reads `app.has_class("reduced-motion")` not `motion._reduced_motion`

Two sources of truth. Fix: route through `motion.is_reduced()` accessor.

### SKN5-8 — `pulse_phase_offset` not in skin-consumer registry

Add to registry. Test: trigger palette change; assert `_warned_sine_periods` doesn't stay empty for offset entries.

### SKN5-9 — `_apply_override_dict` has no validation at all

The outer `load()` path calls `validate_skin_payload()` before `_apply_overrides()`. But `_apply_override_dict` in `services/theme.py:303` performs no validation — direct callers that bypass `load()` can inject unvalidated overrides. Fix: add a lightweight schema check inside `_apply_override_dict` itself (type check on each key, not a full `validate_skin_payload` call to avoid double-validation). Atomic: check → mutate → consumer-walk.

### SKN5-10 — `SDFMorphEngine.__init__` allocates SDFBaker even when carousel-skipped

Lazy-init SDFBaker on first frame request, not in `__init__`.

---

## SKN5-11..16 [LOW]

### SKN5-11 — `_LiveEngineMeta.get(...)` returns live inner dict

The copy semantics (`dict(v)`) are included in the SKN5-3 `get()` implementation above. SKN5-11 has no additional production changes.

### SKN5-12 — TTE cache key mixes consumer-only `_post_fade_frames`

Split: keep frames keyed by params; post-fade is a consumer-side wrapper.

### SKN5-13 — `theme_manager.load()` partial state on validator failure mid-overrides

Defer applying overrides until all validators pass; abort with rollback on first failure.

### SKN5-14 — `_refresh_branding` spinner-style swap doesn't reset `app._spinner_idx`

`self.app._spinner_idx = 0` at end of swap.

### SKN5-15 — `validate_skin_payload` doesn't hex-validate `vars:` block

Walk `payload.get("vars", {})`; for each value matching `^#?[0-9a-fA-F]{6}$` pattern shape, validate as hex; for non-hex `$var` refs, follow resolution.

### SKN5-16 — Duplicate "hot-reload triggered" log

Pick one mechanism per ThemeManager. Document the other is incompatible.

---

## Files Changed

**Modified**
- `hermes_cli/tui/theme_manager.py` — SKN5-2 `apply()` calls `refresh_skin_consumers`, SKN5-5 TTE cache key adds skin name, SKN5-6 lock wraps all `_component_vars` assignments, SKN5-9 `_apply_override_dict` validation, SKN5-13 defer overrides until validators pass, SKN5-16 dedup hot-reload log
- `hermes_cli/tui/services/theme.py` — SKN5-2 entry-point guard, SKN5-4 `_apply_override_dict` wrap + `ConfigOverrideResult`, SKN5-7 route through `motion.is_reduced()`
- `hermes_cli/tui/drawbraille_overlay.py` — SKN5-1 `on_reduced_motion_changed` handler
- `hermes_cli/tui/animation.py` — SKN5-1 `on_reduced_motion_changed` in `PulseMixin`, SKN5-8 `pulse_phase_offset` consumer registration, SKN5-14 `_spinner_idx = 0`
- `hermes_cli/tui/anim_engines/registry.py` — SKN5-3 add `__len__`, `__bool__`, `__iter__`, `keys`, `values`, `items`, `get()` to `_LiveEngineMeta`
- `hermes_cli/tui/sdf_morph.py` — SKN5-10 lazy SDFBaker init
- `hermes_cli/tui/_tte_cache.py` — SKN5-5 add skin name to cache key, SKN5-12 split post-fade-frames from cache key
- `hermes_cli/tui/validate.py` (or theme_manager.py) — SKN5-15 hex-validate `vars:` block

**New**
- `tests/tui/test_skin_animation_v.py`

---

## Implementation order

1. ILSKIN-APPLY-1 + SKN5-2 — gate then patch the third entry-point.
2. ILMOTION-SUB-1 + SKN5-1 — gate then add subscriptions.
3. SKN5-3 — independent, important for plugin enumeration callers.
4. SKN5-4/5/6/7/8/9/10 in parallel.
5. SKN5-11..16 polish.

## Convergence criterion

ILSKIN-APPLY-1 and ILMOTION-SUB-1 green. SKN5-3 fixed without breaking ANM2 carousel.
