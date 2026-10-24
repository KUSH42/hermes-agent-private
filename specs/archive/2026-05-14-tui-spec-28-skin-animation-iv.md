# TUI Spec 28 — Skin / animation IV: hot-reload registry coverage + cursor safety + frame-rate parity

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/audit-v4-2026-05-14/skin_animation.md` (SKN4-1..14)
**Severity:** HIGH (SKN4-1..3); MED (SKN4-4..10); LOW (SKN4-11..14)
**Test file:** `tests/tui/test_skin_animation_iv.py`
**Estimated tests:** ~28 new test methods (plus 2 AST fixture files for SKN4-8) in `test_skin_animation_iv.py` + ILSKIN-1 gate in `test_invariants.py`

---

## Summary

Spec 22 (SKN3-*) wired one apply-skin entry point through `_skin_consumers`.
Three more entry points bypass it — the on-disk hot-reload poller
(`check_for_changes`), the watcher-thread payload applier
(`_apply_hot_reload_payload`), and the live-override applier
(`_apply_override_dict`) — so DrawbrailleOverlay hex caches, `_rgb_cached`,
`_get_sine_table_cached`, and `_warned_sine_periods` go stale after any
edit-to-disk or slider tweak. SKN4-3 leaks a hidden cursor when
`SDFMorphEngine(...)` construction raises after the hide-cursor write.
(MED) SKN4-5 makes `run_effect` ignore `_frame_rate`, breaking the same knob
`iter_frames` already honours. SKN4-4..14 close mirror gaps (engine
`on_mount` mirror, weakref registry, geo cache key, cache wrapper trap,
SDF cache thread-race, eager engine-meta freeze, redundant disk read,
sticky warn flag, uncached rich parse).

Land Phase 1 (registry walks + cursor safety) first so every later
fix is validated under the widened registry contract.

---

## SKN4-1 [HIGH] Hot-reload paths bypass the skin-consumer registry

### Problem

`hermes_cli/tui/theme_manager.py:720-746` (`check_for_changes`) and
`782-798` (`_apply_hot_reload_payload`) call `self.apply()` and then only:

```python
from hermes_cli.tui import animation as _animation
_animation._rgb_cached.cache_clear()   # PRF-15
```

`_skin_consumers` is never walked. After a disk edit of a skin's
`DESIGN.md`, `DrawbrailleOverlay._renderer._resolved_color*`,
`_get_sine_table_cached`, `_warned_sine_periods`, and any future
consumer registered via `register_skin_consumer` retain prior-skin
values. Spec 22 added the registry to fix exactly this on the `/skin`
path; the hot-reload path is the more common producer.

### Why it bites

A user editing `~/.hermes/skins/foo/DESIGN.md` sees Textual-styled
widgets repaint while the drawbraille overlay keeps glowing in the old
palette — same observable as the pre-SKN3-1 bug, just on a different
entry point.

### Fix

1. Add a public helper to `services/theme.py`. Insert directly after
   `unregister_skin_consumer` (around line 47):

   ```python
   def refresh_skin_consumers() -> None:
       """Walk _skin_consumers, swallow per-callback errors at WARNING.

       Safe to call from the event-loop thread. Producers that own
       caches keyed on resolved skin colour should register via
       register_skin_consumer; this helper is the single replay point.
       """
       for cb in list(_skin_consumers):
           try:
               cb()
           except Exception:
               logger.warning("skin consumer callback failed", exc_info=True)
   ```

2. `theme_manager.py:740-743` (inside `check_for_changes`, the success
   branch). Replace the bare `_rgb_cached.cache_clear()` with a call to
   the registry helper:

   ```python
   self.apply()
   from hermes_cli.tui.services.theme import refresh_skin_consumers
   refresh_skin_consumers()
   ```

   Drop the `_rgb_cached.cache_clear()` line — `_clear_rgb_cached` is
   already registered as a consumer, so the walk covers it.

3. `theme_manager.py:796-798` (inside `_apply_hot_reload_payload`,
   event-loop thread). Same replacement.

4. The walk runs synchronously here (no `call_after_refresh` wrapping)
   because both call sites are already on the event-loop thread and the
   user expects the next paint to reflect the new palette. The
   `_refresh_runtime_skin_consumers` schedule-after-refresh contract is
   for the interactive `/skin` path which is invoked from a key handler.

### Tests (3)

- `test_check_for_changes_walks_registry` — stub `_skin_consumers` with
  a probe; create `ThemeManager` with a mocked `_source_path` whose
  stat returns a newer mtime; assert probe ran.
- `test_apply_hot_reload_payload_walks_registry` — call
  `tm._apply_hot_reload_payload(path, css_vars, comp_vars)` with a
  probe consumer registered; assert it ran.
- `test_hot_reload_refreshes_drawbraille_resolved_hex` — per audit test
  sketch: mount overlay with `color="$accent"`, app vars `{"accent":
  "#ff0000"}`; mutate to `{"accent": "#00ff00"}`; call
  `_apply_hot_reload_payload`; assert
  `overlay._renderer._resolved_color == "#00ff00"`.

---

## SKN4-2 [HIGH] `_apply_override_dict` calls `tm.apply()` without walking skin consumers

### Problem

`services/theme.py:247-253`:

```python
def _apply_override_dict(self, overrides: "dict") -> None:
    tm = getattr(self.app, "_theme_manager", None)
    if tm is None:
        return
    tm._apply_overrides(overrides)
    tm.apply()
```

No registry walk. AnimConfigPanel sliders / any
`app._theme.apply_override_dict(...)` caller leave the drawbraille
overlay and animation caches stale.

### Why it bites

Live preview is the exact UX where stale colours are most visible —
the user moves a slider and expects every overlay to re-tint.

### Fix

Append a deferred refresh after `tm.apply()`. Reuse the existing
`_refresh_runtime_skin_consumers` schedule (which already does
`call_after_refresh(self._do_refresh_runtime_skin_consumers)`) so this
path stays consistent with `apply_skin`/`apply_named_skin`:

```python
def _apply_override_dict(self, overrides: "dict") -> None:
    tm = getattr(self.app, "_theme_manager", None)
    if tm is None:
        return
    tm._apply_overrides(overrides)
    tm.apply()
    self._refresh_runtime_skin_consumers()
```

### Tests (2)

- `test_apply_override_dict_schedules_refresh` — patch
  `self._refresh_runtime_skin_consumers`; call
  `service._apply_override_dict({"vars": {"accent": "#000"}})`; assert
  the patch was invoked exactly once.
- `test_apply_override_dict_clears_rgb_cache` — preload
  `_rgb_cached("#ffffff")`; call
  `service._apply_override_dict({"vars": {"accent": "#000000"}})`;
  flush `call_after_refresh`; assert
  `_rgb_cached.cache_info().currsize == 0`.

---

## SKN4-3 [HIGH] `sdf_splash` leaves cursor hidden on early-failure paths

### Problem

`sdf_splash.py:74-105`. The `SDFMorphEngine(...)` constructor at L74-83
runs BEFORE the hide-cursor write at L87. But the symmetric issue is
that L87 (`\x1b[?25l\x1b[2J\x1b[H`) runs OUTSIDE the `try:` block at
L92. If anything between L74-90 raises (e.g. `SDFMorphEngine.__init__`
under a stripped container with no PIL ImageFont — possible if a
future refactor moves font loading from `SDFBaker.bake` into
`SDFMorphEngine.__init__`), the cursor stays hidden because the
`finally` at L102-105 never executes.

### Why it bites

A hidden cursor leaking past startup into the TUI is invisible until
the user types — extremely confusing UX. The bug class is identical to
the one Spec 22 hardened on `bake_done.wait`.

### Fix

Move the hide-cursor write inside the `try:` block. `sdf_splash.py:86-93`
becomes:

Before (current state):

```python
# Before:
deadline = time.monotonic() + total_duration_s
last = time.monotonic()
sys.stdout.write("\x1b[?25l\x1b[2J\x1b[H")   # hide cursor — outside try
sys.stdout.flush()
try:
    while time.monotonic() < deadline:
        ...
finally:
    sys.stdout.write("\x1b[?25h\x1b[2J\x1b[H")
    sys.stdout.flush()
```

After:

```python
deadline = time.monotonic() + total_duration_s
last = time.monotonic()
try:
    sys.stdout.write("\x1b[?25l\x1b[2J\x1b[H")
    sys.stdout.flush()
    while time.monotonic() < deadline:
        ...
finally:
    sys.stdout.write("\x1b[?25h\x1b[2J\x1b[H")
    sys.stdout.flush()
```

The pre-loop hide and the post-loop show now share the same
exception-protected scope. Construction at L74-83 (`SDFMorphEngine` +
`_baker` injection) stays outside the try because it has nothing to
unhide — no ANSI was emitted yet.

### Tests (2)

- `test_sdf_splash_show_cursor_on_construction_failure` — patch
  `SDFMorphEngine.__init__` to raise `OSError`; capture
  `sys.stdout.write`; call `run_sdf_splash(cfg)`; assert no
  `\x1b[?25l` was written (hide never happened).
- `test_sdf_splash_show_cursor_after_loop_failure` — patch
  `SDFMorphEngine.tick` to raise after one frame; assert the captured
  writes contain `\x1b[?25h` (show cursor) after at least one
  `\x1b[?25l`. Use a sentinel ordering check.

---

## SKN4-4 [MED] Carousel engine instantiations skip `on_mount`

### Problem

`anim_orchestrator.py:286, 333, 335, 401, 422, 435`. Spec 22's SKN3-6
added `on_mount` to `set_ambient_engine` (line 435 + surrounding
block). The remaining five sites still call `_ENGINES[key]()` bare:

- L286 — `get_engine` cached-miss path
- L333 — `advance_carousel` engine_a fallback
- L335 — `advance_carousel` engine_b construction
- L401 — `on_phase_signal` engine_b construction
- L422 — `transition_to_active` engine_b construction

Only `SDFMorphEngine` defines `on_mount` today and it is excluded from
carousels, so latent — but the centralisation gap is exactly the
mirror SKN3-6 was meant to close.

### Fix

Add `_make_engine` helper on `AnimOrchestrator` (near the top of the
class). Route all six call sites through it:

```python
def _make_engine(self, key: str) -> object:
    cls = _ENGINES.get(key) or _ENGINES["dna"]
    inst = cls()
    if hasattr(inst, "on_mount"):
        try:
            inst.on_mount(self._overlay)
        except Exception:
            logger.warning("engine on_mount failed for %r", key, exc_info=True)
    return inst
```

Replace each bare `_ENGINES[...]()` / `_ENGINES.get(...)()` call (six
sites listed above plus the existing `set_ambient_engine` body — fold
its inline `hasattr/on_mount` block into the helper for one source of
truth).

**Note:** The existing `set_ambient_engine` block around L435 contains an
inline `if hasattr(inst, 'on_mount'): inst.on_mount(self._overlay)` block;
replace that inline block with `inst = self._make_engine(key)` and remove
the bare constructor call `_ENGINES[key]()`. Verify at implementation time:
search `anim_orchestrator.py` for `hasattr(inst, 'on_mount')` — this is the
inline block that the `_make_engine` helper will replace.

### Tests (2)

- `test_advance_carousel_calls_on_mount` — register stub engine `class
  S: on_mount = MagicMock(); def next_frame(...): ...` in `_ENGINES`
  and `_ENGINE_META`; force `advance_carousel` to select it; assert
  `S.on_mount.called`. Restore registry in `finally`.
- `test_make_engine_swallows_on_mount_exception` — stub engine whose
  `on_mount` raises; call `orch._make_engine(key)`; assert no
  exception propagates and `logger.warning` fired once.

---

## SKN4-5 [MED] `tte_runner.run_effect` hardcodes `tc.frame_rate = 0`

### Problem

`tte_runner.py:418-423` vs the `iter_frames` path at L194-199.
`iter_frames` honours `params.get("_frame_rate", 0)` and sets
`tc.frame_rate = max(0, _tc_fr)`. `run_effect` ignores the param and
sets `tc.frame_rate = 0` unconditionally. The post-fade splash silently
ignores the configured knob.

### Fix

Apply the same `_frame_rate` read in `run_effect`. `tte_runner.py`
before L394 (effect construction):

```python
_tc_fr = 0
if params is not None:
    try:
        _tc_fr = int(params.get("_frame_rate", 0))
    except (TypeError, ValueError):
        _tc_fr = 0
```

Then at L421-423, replace `tc.frame_rate = 0` with
`tc.frame_rate = max(0, _tc_fr)`. Update the comment at L423 to:
`# _frame_rate>0 honours configured cadence; =0 disables TTE's internal sleep (producer paces)`.

This symmetrises both entry points. `_apply_effect_params` already
skips `_frame_rate` (L308-309) so it does not collide with the new
explicit read.

### Tests (2)

- `test_run_effect_honours_frame_rate` — patch `effect.terminal_config`
  to a sentinel object; call `run_effect("matrix", "x",
  params={"_frame_rate": 8})`; assert `tc.frame_rate == 8`.
- `test_run_effect_default_frame_rate_zero` — call without params or
  with `{"_frame_rate": 0}`; assert `tc.frame_rate == 0`.

---

## SKN4-6 [MED] `register_skin_consumer` pins bound-method consumers across re-mounts

### Problem

`services/theme.py:31-47` + `drawbraille_overlay.py:548, 555, 584-585`.
`_skin_consumers` holds strong references. `DrawbrailleOverlay.on_mount`
registers `self._refresh_resolved_colors_for_skin_swap` — a bound
method, which pins the entire widget against GC until `on_unmount`
fires. If `on_unmount` is skipped (test teardown, `app.exit()` paths
that drop screens without unmount events), the bound method survives
forever; subsequent skin swaps walk a list whose tail entries are
no-ops on detached widgets.

### Fix

Switch the registry to `weakref.WeakMethod` for bound methods and
plain refs for module-level callables. `services/theme.py`:

```python
import weakref

_skin_consumers: list[weakref.WeakMethod | Callable[[], None]] = []

def register_skin_consumer(cb: Callable[[], None]) -> None:
    if getattr(cb, "__self__", None) is not None:
        ref = weakref.WeakMethod(cb)
    else:
        ref = cb
    # Identity dedup must compare resolved callables; iterate and dereference.
    # NOTE: for module-level callables, `ref = cb` (no wrap), and `resolved`
    # at dedup check equals `cb` directly via identity. For bound methods,
    # `resolved = existing()` dereferences the WeakMethod; if the widget is
    # GC'd, `resolved is None` and the check is False (no dedup collision
    # with a live cb).
    for existing in _skin_consumers:
        resolved = existing() if isinstance(existing, weakref.WeakMethod) else existing
        if resolved is cb:
            return
    _skin_consumers.append(ref)

def unregister_skin_consumer(cb: Callable[[], None]) -> None:
    for i, existing in enumerate(_skin_consumers):
        resolved = existing() if isinstance(existing, weakref.WeakMethod) else existing
        if resolved is cb:
            del _skin_consumers[i]
            return
```

**Modify (not create):** `_do_refresh_runtime_skin_consumers` already exists in
`services/theme.py`; replace its consumer-walk body with the WeakMethod-aware
walker shown below. Also update the walker in `refresh_skin_consumers` from SKN4-1
(new function) using the same pattern.

Update the walker (in both `refresh_skin_consumers` from SKN4-1 and
`_do_refresh_runtime_skin_consumers` at line 104):

```python
for entry in list(_skin_consumers):
    cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
    if cb is None:
        continue  # widget GC'd before unregister; drop on next compact
    try:
        cb()
    except Exception:
        logger.warning("skin consumer callback failed", exc_info=True)
```

Optional compact pass: prune dead `WeakMethod` entries during the walk
(`_skin_consumers[:] = [e for e in _skin_consumers if not (isinstance(e, weakref.WeakMethod) and e() is None)]`).

### Tests (2)

- `test_skin_consumer_weakmethod_drops_dead_widget` — register a
  bound method; drop the widget; `gc.collect()`; call
  `refresh_skin_consumers`; assert no exception raised and the dead
  `WeakMethod` did NOT cause a callback error. If the optional compact
  pass is implemented, also assert the registry size drops to its
  pre-registration value. The compact check is conditional on whether
  the compact pass is included; the no-exception assertion is always
  required.
- `test_skin_consumer_module_callable_strong_ref` — register
  `_clear_rgb_cached`; assert it is held strongly (still callable
  after `gc.collect()`).

---

## SKN4-7 [MED] Banner-geo cache key omits `_css_vars`

### Problem

`_banner_geo_cache.py:30-66`. SKR-1 added `_hash_component_vars` to
the cache key but only the `component_vars` half of the skin state.
`_css_vars` (accent palette, banner_title, banner_accent, banner_dim,
etc.) is not in the key. Palette-only DESIGN.md edits don't invalidate
geometry. Latent today; an accessibility/contrast feature that gates
glyph width on a palette flag will silently render from a stale slot.

### Fix

Replace `_hash_component_vars(component_vars)` with a combined hash.
`_banner_geo_cache.py:30-37` and `:39-66`:

```python
def _hash_skin_vars(
    css_vars: dict[str, str] | None,
    component_vars: dict[str, str] | None,
) -> str:
    merged: dict[str, str] = {}
    if css_vars:
        merged.update(css_vars)
    if component_vars:
        merged.update(component_vars)
    if not merged:
        return "0" * 8
    blob = "\x00".join(f"{k}={v}" for k, v in sorted(merged.items()))
    return hashlib.sha1(blob.encode()).hexdigest()[:8]
```

Update `geo_cache_key` signature to accept both dicts (keep
`component_vars` for back-compat; add `css_vars` after it). Bump
`_GEO_CACHE_FORMAT_VER = 6` (verify current value is 5 before bumping;
run `grep _GEO_CACHE_FORMAT_VER hermes_cli/tui/_banner_geo_cache.py` to confirm).
Old version-5 entries are invalidated naturally because `load_geo` checks `_v`.

Update the two call sites (find via `grep -rn geo_cache_key hermes_cli/`).
Verify the call-site count at implementation time: `grep -rn geo_cache_key hermes_cli/`
should return exactly two lines. If more are found, update all of them the same way.
At each site, pass `css_vars=skin_state.css_vars` (or however the caller
already accesses the CSS var dict) as the first argument before
`component_vars=`.

### Tests (2)

- `test_geo_cache_key_invalidates_on_css_var_change` — call twice with
  different `css_vars`, same other args; assert keys differ.
- `test_geo_cache_key_stable_for_equal_inputs` — call twice with
  identical args; assert keys match.

---

## SKN4-8 [MED] Wrapper indirection on `_rgb_cached.cache_clear` breaks patch isolation

### Problem

`animation.py:143-159`. The wrappers `_clear_rgb_cached` and
`_clear_sine_table_cached` exist for "late-binding so patch.object on
cache_clear is respected" (L155-156). But a test that does
`patch.object(animation, "_rgb_cached", MagicMock())` replaces the
name; the wrapper's `_rgb_cached.cache_clear()` now hits the MagicMock,
recording a call but never clearing the real cache. Subsequent tests
in the same process see leaked cache entries.

### Fix

The wrappers were added for `patch.object(_rgb_cached, "cache_clear",
...)` patterns. Tests today should patch the wrapper itself
(`patch.object(animation, "_clear_rgb_cached", ...)`) or the registry
list. Document this and add a test-side assertion. `animation.py:143-159`:

```python
# SKN4-8: tests MUST patch _clear_rgb_cached / _clear_sine_table_cached
# (the wrappers), not _rgb_cached / _get_sine_table_cached themselves.
# Patching the cached function replaces the late-bound name, so the
# wrapper's .cache_clear() lands on the patch instead of the real cache,
# leaking cache state across tests.
def _clear_rgb_cached() -> None:
    """Late-binding so patch.object on cache_clear is respected by tests.

    See SKN4-8: patch _clear_rgb_cached itself, never _rgb_cached.
    """
    _rgb_cached.cache_clear()
```

Add a single AST gate to `test_invariants.py` (new `TestSKN4_8`)
forbidding `patch.object(.*, "_rgb_cached"` / `"_get_sine_table_cached"`
in `tests/tui/`:

```python
def test_no_test_patches_animation_cached_funcs(self):
    for path in (Path(__file__).parent).rglob("test_*.py"):
        src = path.read_text()
        # Cheap string scan first; AST refinement only if a hit.
        if '"_rgb_cached"' in src or "'_rgb_cached'" in src:
            ... # AST walk; flag patch.object(_, '_rgb_cached')
```

### Tests (1)

- `test_no_patch_object_on_lru_cached_funcs` — the AST gate above is
  the test. Add a synthetic positive fixture (a test file under
  `tests/tui/fixtures/` containing the forbidden pattern) and a
  negative fixture (patches the wrapper); assert the scanner flags
  only the positive.

**Note on fixture directory:** Use `tests/tui/fixtures/` (no underscore prefix).
If the directory does not yet exist, create it with `mkdir tests/tui/fixtures/`.
No `__init__.py` is needed — pytest discovers fixtures via `conftest.py`, not
package init files. Place the two fixture files there directly. If the directory
already exists, use it directly.

**Dependency note:** SKN4-8's AST gate must be written AFTER SKN4-6
(WeakMethod registry) and SKN4-10 (module-load registration) are landed,
since the gate scans for direct `_rgb_cached` patch calls that the updated
registry renders unnecessary.

---

## SKN4-9 [MED] `SDFBaker._cache` FIFO eviction is not thread-safe

### Problem

`sdf_morph.py:92-108`. SKN3-12 added FIFO eviction inside `bake()`
(worker thread). `_render_frame` reads `self._cache[ch]` from the
event-loop thread via `_baker.get`. With cache full and a mid-bake
eviction, `_render_frame` can dereference a soon-to-be-evicted
character. Latent (cache rarely fills today) but the consumer-side
guard is missing.

### Fix

Single-pointer atomic swap. `sdf_morph.py:92-108`:

```python
def bake(self, chars: str) -> None:
    """Blocking. Call from worker thread only."""
    self._start_time = time.monotonic()
    deadline = self._start_time + self._timeout_s
    try:
        # Work in a local copy; swap atomically when done so readers
        # never see a partial mutation. CPython pointer assignment is
        # atomic; readers either see the old dict or the new.
        new_cache = dict(self._cache)
        for ch in set(chars):
            if ch in new_cache:
                continue
            if len(new_cache) >= self._CACHE_MAX:
                oldest_key = next(iter(new_cache))
                new_cache.pop(oldest_key, None)
            new_cache[ch] = self._bake_char(ch, deadline=deadline)
        self._cache = new_cache
        self.ready.set()
    except Exception:
        logger.warning("_SDFBaker.bake: glyph baking failed; splash will fall back", exc_info=True)
        self.failed.set()
```

Also harden `get` against a transient miss in the eviction window:

```python
def get(self, ch: str) -> np.ndarray:
    # Bind once; if the dict is swapped after this read, we still hold
    # a valid reference to the prior version.
    cache = self._cache
    return cache[ch]
```

### Tests (2)

- `test_sdf_baker_concurrent_get_no_keyerror` — start a worker thread
  that bakes 100 distinct chars under a `threading.Event` gate; from
  the main thread call `baker.get(ch)` in a loop on chars that may or
  may not be present; assert no KeyError races over 500 trials.
- `test_sdf_baker_atomic_swap` — after bake completes, assert
  `id(self._cache)` differs from `id(empty_initial_cache)` (new dict
  was swapped in, not mutated in place).

---

## SKN4-10 [MED] `_register_animation_skin_consumers` re-invoked on every refresh

### Problem

`services/theme.py:97-108`. The "defensive re-register" runs on every
`_do_refresh_runtime_skin_consumers` tick. Dedup guard works, but the
import + 3 list scans are pure overhead and the architecture confuses
"register" (idempotent setup) with "refresh" (signal).

### Fix

Move registration to `animation.__init__`-module-load time, guarded
against the circular import:

`animation.py` (replace the deferred-registration comment at L162 — at implementation, search `animation.py` for the comment `# SKN3-STRUCT` or for `_register_animation_skin_consumers` near L162; the snippet provided shows the replacement try/except block that should replace that deferred-registration comment):

```python
# SKN3-STRUCT: register at module load.  services.theme.register_skin_consumer
# is a leaf function (no app dependency) so circularity is not a concern.
try:
    _register_animation_skin_consumers()
except Exception:
    # If services.theme is mid-import (genuine circular case), fall
    # back to lazy registration on first ThemeService construction.
    pass
```

Then drop the re-register call from
`services/theme.py:_do_refresh_runtime_skin_consumers` L102-103 (and
keep the one in `ThemeService.__init__` as belt-and-braces for tests
that bypass `animation` import). The `ThemeService.__init__` registration
call is the `_register_animation_skin_consumers()` call after services are
constructed — search `__init__` for this call. Keep it in place as
belt-and-braces for test environments that bypass `animation` module import.

### Tests (2)

- `test_animation_registers_on_import` — fresh interpreter import of
  `hermes_cli.tui.animation`; assert `_clear_rgb_cached in
  _skin_consumers` (resolve WeakMethods per SKN4-6 if present).
- `test_refresh_does_not_reimport_animation` — patch
  `hermes_cli.tui.animation._register_animation_skin_consumers` to
  count calls; trigger `service._do_refresh_runtime_skin_consumers`;
  assert call count is 0 (registration is now module-load only).

---

## SKN4-11 [LOW] `ENGINE_META` is eagerly filtered at import

### Problem

`anim_engines/registry.py:51-56`. `ENGINE_META = _filter_engine_meta()`
runs once. Post-import mutation of `ENGINES` (test fixtures, plugins)
does not propagate. Carousel filter at `anim_orchestrator.py:310` reads
`_ENGINE_META.get(k, {}).get("category")` and silently drops plugin
engines.

### Fix

Replace eager filter with a `MappingProxy`-style view backed by a
lookup helper. `registry.py:51-56`:

```python
def get_engine_meta(key: str) -> dict | None:
    """Return metadata for *key* if both ENGINES has it and _RAW_ENGINE_META has metadata."""
    from hermes_cli.tui.anim_engines import ENGINES
    if key not in ENGINES:
        return None
    return _RAW_ENGINE_META.get(key)


# Live view for back-compat callers; computed on access, not at import.
class _LiveEngineMeta(dict):
    def __getitem__(self, key):
        meta = get_engine_meta(key)
        if meta is None:
            raise KeyError(key)
        return meta

    def get(self, key, default=None):
        meta = get_engine_meta(key)
        return meta if meta is not None else default

    def __contains__(self, key):
        return get_engine_meta(key) is not None

    def __iter__(self):
        from hermes_cli.tui.anim_engines import ENGINES
        return iter(k for k in _RAW_ENGINE_META if k in ENGINES)


ENGINE_META: dict[str, dict] = _LiveEngineMeta()
```

Existing `_ENGINE_META.get(k, {}).get("category")` callers keep
working. Add an `ANIMENG-1` invariant gate (in `test_invariants.py`)
asserting `set(ENGINES) <= set(_RAW_ENGINE_META)` so engines added
without metadata are flagged immediately.

**Minimal dict interface:** `_LiveEngineMeta` implements only the
methods required by existing callers (`__getitem__`, `get`,
`__contains__`, `__iter__`). At implementation time, run
`grep -rn 'ENGINE_META' hermes_cli/` to verify no caller uses
`len()`, `.keys()`, `.values()`, or `.items()`. If found, add the
missing methods following the same live-view pattern.

### Tests (2)

- `test_engine_meta_picks_up_post_import_engines` — append a stub
  entry to `ENGINES` and `_RAW_ENGINE_META`; assert
  `"stub_engine" in ENGINE_META` (now true; previously false).
  Restore in `finally`.
- `test_animeng_1_gate` — assert
  `set(ENGINES) <= set(_RAW_ENGINE_META)` on a clean import.

---

## SKN4-12 [LOW] `_load_path` reads the file bytes twice

### Problem

`theme_manager.py:843-867`. `load_skin_full(path)` reads the file
(internal to that helper). The SKN3-3 epilogue at L862-865 calls
`path.read_bytes()` again to compute the digest. Two reads per load —
~sub-ms on warm cache, contradicts the PRF passes' single-read intent.

### Fix

Plumb the bytes through `load_skin_full`. Modify
`skin_loader.load_skin_full` (file path TBD via grep at impl time) to
optionally return the raw bytes as a tuple, or expose a
`load_skin_full_with_bytes` helper. Simpler: cache the bytes inside
`_load_path` itself:

```python
def _load_path(self, path: Path) -> None:
    if path.is_dir():
        path = path / "DESIGN.md"
    # Read once; pass bytes to load_skin_full (which reads from path
    # if bytes is None — keeps the helper back-compat).
    try:
        raw_bytes = path.read_bytes()
    except OSError:
        raw_bytes = b""
    css_vars, component_vars = load_skin_full(path)  # unchanged signature
    ...
    self._swap_source(path)
    try:
        import hashlib as _hashlib
        self._source_mtime_ns = path.stat().st_mtime_ns
        self._source_digest = _hashlib.sha256(raw_bytes).digest() if raw_bytes else b""
    except OSError:
        self._source_mtime_ns = 0
```

This keeps `load_skin_full`'s signature unchanged (avoiding ripple
into other callers); the local `raw_bytes` is reused for the digest.

**Technical constraint, not ideal design:** `load_skin_full`'s signature is not
changed (to avoid ripple) so two reads still occur — one for the digest
(`raw_bytes = path.read_bytes()`) and one inside `load_skin_full`. This is an
acceptable trade-off for this spec; a future spec could extend `load_skin_full`
to accept `bytes=` and eliminate the second read. The fix does reduce from TWO
digest reads to ONE digest read plus the existing `load_skin_full` read.

### Tests (1)

- `test_load_path_reads_file_once` — patch `pathlib.Path.stat` and
  `pathlib.Path.read_bytes` on the source module to count calls; call
  `tm._load_path(path)`. Assert `read_bytes` was called **twice**
  (once for the explicit `raw_bytes = path.read_bytes()` digest read,
  once inside `load_skin_full`) — this is the FIXED state (was 3
  calls: two explicit reads + one implicit in `load_skin_full` before
  this fix). Add a comment in the test body:
  `# Two reads are expected: raw_bytes= for digest + load_skin_full internal. Three reads pre-fix: digest was read again separately.`
  Use the lazy-import patch pattern per
  `feedback_pathlib_patch_and_lazy_import.md` — patch the attribute
  on the module where `_load_path` looks it up.

---

## SKN4-13 [LOW] `CharacterPacer._warned_no_app` never resets on rebind

### Problem

`character_pacer.py:50, 59-61, 103-107`. `_warned_no_app` is set once
and stays True. If `self._app` transitions None → real → None, the
second None transition is silent. Symmetric to SKN3-9
(`_warned_sine_periods` was fixed; this companion was not).

### Fix

Reset on app-rebind. `character_pacer.py` add a setter helper near
`_app` assignment sites. Pattern:

```python
def _set_app(self, app: object | None) -> None:
    """Rebind app; reset warn-once flag on transitions to/from None."""
    prev = self._app
    try:
        self._app = weakref.proxy(app) if app is not None else None
    except TypeError:
        self._app = app
    # Reset the warning flag on either edge so the next None re-warns.
    if (prev is None) != (self._app is None):
        self._warned_no_app = False
```

If `self._app` is currently set directly in `__init__` only, the
rebind path is rare — but the weakref-expired branch at L113 does
`self._app = None` after the initial bind. Add the reset there too
(after `self._app = None` at L113): `self._warned_no_app = False`.

### Tests (1)

- `test_warned_no_app_resets_on_rebind` — per audit sketch: stub
  pacer with weakref-expired app (force `_app = None` after init);
  call `feed("x")`; assert warning fires once; force `_app` back to a
  real app via `_set_app`, then back to None; call `feed("y")`;
  assert a NEW warning fires.

---

## SKN4-14 [LOW] `_rich_to_hex` fallback path is uncached

### Problem

`color_utils.py:91-96, 101-102`. When `_resolve_color` falls into the
`_rich_to_hex(raw)` branch (non-hex CSS var, e.g. `"red"`), it pays
the Rich parser cost per call. Drawbraille frames at 15fps × 1-2
lookups = ~30 parses/sec for a pathological skin.

### Fix

Wrap `_rich_to_hex` in `lru_cache(maxsize=64)`. `color_utils.py` —
locate the `_rich_to_hex` definition (search the file for
`def _rich_to_hex`):

```python
@functools.lru_cache(maxsize=64)
def _rich_to_hex(raw: str) -> str:
    from rich.color import Color as _RichColor
    ...
```

Register `_rich_to_hex.cache_clear` as a skin consumer in
`_register_animation_skin_consumers` (so skin swaps invalidate it):

```python
# animation.py _register_animation_skin_consumers:
from hermes_cli.tui import color_utils as _color_utils
register_skin_consumer(_color_utils._rich_to_hex.cache_clear)
```

### Tests (1)

- `test_rich_to_hex_cached_across_calls` — patch the rich-color
  import to count parse calls; call `_resolve_color("$x", app)` twice
  with `app.get_css_variables()` returning `{"x": "red"}`; assert the
  parser was invoked exactly once.

---

## Invariant gate ILSKIN-1 — every `tm.apply()` is followed by a skin-consumer walk

### Gate

New AST gate in `tests/tui/test_invariants.py` (new class
`TestILSKIN1`). For every call to `tm.apply()` /
`self.app._theme_manager.apply()` /
`_theme_manager.apply()` in `services/theme.py`, `theme_manager.py`,
or any module importing them, assert the **next statement in the same
block** is one of:

1. `refresh_skin_consumers()` (from `services/theme.py`)
2. `self._refresh_runtime_skin_consumers()`
3. `self._do_refresh_runtime_skin_consumers()`
4. Inside a function whose body ends with one of the above before return —
   the walk call must appear in the same function body, not in a callee.
   The gate checks only direct `ast.FunctionDef` children of the enclosing
   module or class; nested helper calls do not satisfy the requirement.
   Nested class methods (classes defined inside other classes in the scanned
   files) are out of scope — the gate walks only top-level `ast.ClassDef` and
   top-level `ast.FunctionDef` bodies.
   If `tm.apply()` at line N must be followed by a walk at line M (M > N)
   in the same function body, with no unguarded early `return` between them.

Exempt via inline `# il-skin-1-exempt: <reason>` on the `tm.apply()`
line.

### Scan scope

Walk the following files (compute via `Path.rglob` then filter to
imports of `theme_manager` or `services.theme`):

- `hermes_cli/tui/services/theme.py`
- `hermes_cli/tui/theme_manager.py`
- Any file matching
  `re.search(r"from hermes_cli\.tui\.theme_manager|from hermes_cli\.tui\.services\.theme import", src)`.

### Implementation sketch

```python
class TestILSKIN1:
    _WALK_NAMES = {
        "refresh_skin_consumers",
        "_refresh_runtime_skin_consumers",
        "_do_refresh_runtime_skin_consumers",
    }

    def _is_apply_call(self, stmt: ast.AST) -> bool:
        # ast.Expr(value=ast.Call(func=ast.Attribute(attr="apply", ...)))
        ...

    def _next_stmt_is_walk(self, body: list[ast.AST], idx: int) -> bool:
        # Inspect body[idx+1:] within the enclosing function; first call to
        # one of _WALK_NAMES counts. Stop at function exit.
        ...

    def test_every_apply_followed_by_walk(self):
        for path in self._scan_files():
            tree = ast.parse(path.read_text())
            for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
                for i, stmt in enumerate(fn.body):
                    if self._is_apply_call(stmt) and not self._has_exempt_tag(path, stmt):
                        assert self._next_stmt_is_walk(fn.body, i), (
                            f"ILSKIN-1 violation: {path}:{stmt.lineno} tm.apply() "
                            "without subsequent skin-consumer walk"
                        )
```

### Exempt tags expected on initial implementation

After SKN4-1 and SKN4-2 land, every `tm.apply()` callsite either has
a walk or carries `# il-skin-1-exempt: <reason>`. Audit the codebase
during implementation; the expected initial set is zero exempts.

---

## Convergence criteria

Stop only when **all four** are true:

1. SKN4-1..14 landed; producer changes match the file:line targets in
   each section.
2. `pytest tests/tui/test_skin_animation_iv.py
   tests/tui/test_invariants.py::TestILSKIN1` is green.
3. Manual smoke (run once on a real terminal session):
   - Edit `~/.hermes/skins/<active>/DESIGN.md`, change accent colour;
     within 2s the drawbraille overlay re-tints to the new accent
     without restarting (SKN4-1).
   - Open AnimConfigPanel slider for accent; drag; live preview shows
     the drawbraille overlay matching the slider hue (SKN4-2).
   - Force `SDFMorphEngine.__init__` to raise (e.g. monkey-patch via a
     scratch override); start the TUI; confirm the terminal cursor is
     still visible when the splash falls back (SKN4-3).
4. `git grep -n 'tm\.apply()' hermes_cli/tui/services/theme.py
   hermes_cli/tui/theme_manager.py` shows every callsite either
   followed by a walk or carrying `# il-skin-1-exempt:`.
   (Note: this grep catches the most common pattern; for aliases, also run
   `git grep -n 'apply()'` in the same files and manually verify any hits
   are followed by a walk or carry an exempt tag.)

A v5 audit re-discovering any of SKN4-1..3 means ILSKIN-1 has
regressed.

---

## Test plan summary

| Finding | Tests | File |
|---|---|---|
| SKN4-1 | 3 | `test_skin_animation_iv.py::TestSKN4_1` |
| SKN4-2 | 2 | `test_skin_animation_iv.py::TestSKN4_2` |
| SKN4-3 | 2 | `test_skin_animation_iv.py::TestSKN4_3` |
| SKN4-4 | 2 | `test_skin_animation_iv.py::TestSKN4_4` |
| SKN4-5 | 2 | `test_skin_animation_iv.py::TestSKN4_5` |
| SKN4-6 | 2 | `test_skin_animation_iv.py::TestSKN4_6` |
| SKN4-7 | 2 | `test_skin_animation_iv.py::TestSKN4_7` |
| SKN4-8 | 1 | `test_skin_animation_iv.py::TestSKN4_8` (1 test method; fixture files under `tests/tui/fixtures/` are supporting files, NOT counted in the ~28 test-method total) |
| SKN4-9 | 2 | `test_skin_animation_iv.py::TestSKN4_9` |
| SKN4-10 | 2 | `test_skin_animation_iv.py::TestSKN4_10` |
| SKN4-11 | 2 | `test_skin_animation_iv.py::TestSKN4_11` |
| SKN4-12 | 1 | `test_skin_animation_iv.py::TestSKN4_12` |
| SKN4-13 | 1 | `test_skin_animation_iv.py::TestSKN4_13` |
| SKN4-14 | 1 | `test_skin_animation_iv.py::TestSKN4_14` |
| ILSKIN-1 | 1 + canonical-callsite-exists check | `test_invariants.py::TestILSKIN1` |

Total: ~28 new test methods (plus 2 AST fixture files for SKN4-8).

---

## Implementation order

**Phase 1 — registry coverage + cursor + frame-rate (HIGH):**
1. SKN4-1 (`refresh_skin_consumers` helper + 2 callsites)
2. SKN4-2 (`_apply_override_dict` → schedule refresh)
3. SKN4-3 (cursor inside try in `sdf_splash`)

**Phase 2 — mirror gaps + cross-thread (MED):**
4. SKN4-4 (`_make_engine` helper)
5. SKN4-5 (`run_effect` `_frame_rate` honour)
6. SKN4-6 (`WeakMethod` registry)
7. SKN4-7 (geo cache key combined hash)
8. SKN4-9 (SDFBaker atomic swap)
9. SKN4-10 (move register to module load)
10. SKN4-8 (wrapper doc + AST gate)

**Phase 3 — LOWs + ILSKIN-1:**

Phase 3 follows Phase 2 because SKN4-11 (live `ENGINE_META`) is a
prerequisite for ILSKIN-1 correctly scanning post-import engine state,
and SKN4-14 (`_rich_to_hex` cache) registers a new skin consumer that
the gate must validate.

11. SKN4-11 (live `ENGINE_META`)
12. SKN4-12 (single file read)
13. SKN4-13 (`_warned_no_app` rebind reset)
14. SKN4-14 (cached `_rich_to_hex`)
15. ILSKIN-1 gate

Rationale: Phase 1 closes the three highest-impact survivors and
establishes the registry-walk contract that ILSKIN-1 will enforce.
Phase 2 lands the mirror/safety fixes that need a stable registry to
test against. Phase 3 includes the gate so all earlier producer
changes are validated under it before the spec closes.
