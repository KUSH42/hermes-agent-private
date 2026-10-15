# TUI Spec 22 — Skin / animation correctness III

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-14-tui-deep-audit-v3.md` (SKN3-1..13)
**Severity:** HIGH (SKN3-1..3); MED (SKN3-4..10); LOW (SKN3-11..13)
**Priority:** P1
**Depends on:** Spec 18 (skin/animation correctness II — SKN2-*)
**Test file:** `tests/tui/test_skin_animation_iii.py`
**Estimated tests:** 18

---

## Summary

Spec 18 added `_rgb_cached.cache_clear()` and `_get_sine_table_cached.cache_clear()` on interactive skin swap, but coverage was incomplete — `DrawbrailleRenderer._resolved_color*` (SKN3-1), `_resolved_multi_color_rgbs` (SKN3-8), and `_warned_sine_periods` (SKN3-9) are stale across an `apply_skin` / `apply_named_skin`. Each of these is a *consumer-owned* cache keyed against the previous skin's resolved hex.

Rather than enumerating one more clear-call per finding (the path Spec 18 took), this spec proposes a **skin-consumer registry** in `services/theme.py`:

```python
_skin_consumers: list[Callable[[], None]] = []

def register_skin_consumer(cb: Callable[[], None]) -> None:
    """Register a callable invoked on every interactive skin swap."""
```

Producers that own a skin-derived cache call `register_skin_consumer(self._invalidate)` at module-import or on first use. `_do_refresh_runtime_skin_consumers` then walks the registry and invokes each callable in one place. This replaces both the existing ad-hoc enumerate-and-clear (`_rgb_cached.cache_clear()`, `_get_sine_table_cached.cache_clear()`) and the new SKN3-1 / SKN3-8 / SKN3-9 fixes — three of this spec's findings collapse into one structural change.

The remaining findings are: a splash-baker deadline asymmetry (SKN3-2), a watcher mtime reset (SKN3-3), and a cluster of dead-but-bait fields / undocumented behaviours (SKN3-4..7, SKN3-10..13). Most consequential: SKN3-2 — when `SDFBaker.bake` hits its internal 5 s `timeout_s`, it sets `failed` and returns; the outer `bake_done.wait(10s)` sees the event fire, `bake_exc == []` (the exception was swallowed inside `bake`), and the splash proceeds with a baker that never sets `ready` — five seconds of black screen with no log.

---

## Goals

1. `DrawbrailleRenderer._resolved_color*` caches are invalidated on every interactive skin swap, verified by test.
2. `sdf_splash` exits cleanly and logs a warning when `SDFBaker.failed` is set, even when `bake_exc` is empty.
3. `_load_path` writes `_source_mtime_ns` so the next watcher tick does not trigger a spurious reload.
4. `SDFBaker` and `SDFMorphEngine` in `sdf_splash` read `cfg.sdf_font_size` instead of hard-coding 96.
5. `_resolve_color` rejects length-4 `#RGB` shorthand, consistent with the strict validator.
6. `set_ambient_engine` calls `on_mount` when the engine has one, matching `get_engine` behaviour.
7. `ENGINE_META` exposed from `anim_engines/registry.py` contains only keys present in `ENGINES`.
8. `_multi_color_row_buf` is cleared when `multi_color` shrinks to empty.
9. `_warned_sine_periods` is cleared on skin swap alongside the sine-table cache.
10. `theme_manager._source_mtime` float field is deleted; no dead assignments remain.
11. `_warn_if_not_hex` warning message no longer claims `#RGB` shorthand is supported.
12. `SDFBaker._cache` is bounded (≤ 96 entries) via FIFO eviction.
13. `_apply_overrides` failure debug log includes the override dict keys for diagnostics.

## Non-Goals

- No change to the `ThemeService.apply_skin` / `apply_named_skin` public API.
- No change to `_do_refresh_runtime_skin_consumers` DOM-walk logic beyond adding the registry walk at the top.
- No hot-reload path changes (SKN3-3 is startup-only; the hot-reload path already writes `_source_mtime_ns` on line 730).
- `_expand_short_hex` is not deleted even though its call site in `_resolve_color` is removed; other callers may exist.
- SKN3-13 does NOT introduce a new `read_skin_overrides_with_source()` API (fallback variant chosen).

## Files Changed

- `hermes_cli/tui/services/theme.py` — SKN3-1: module-level `_skin_consumers` list, `register_skin_consumer`, `unregister_skin_consumer`; head of `_do_refresh_runtime_skin_consumers` updated.
- `hermes_cli/tui/animation.py` — SKN3-1/SKN3-9: `_register_animation_skin_consumers()` added; `ThemeService.__init__` hook call.
- `hermes_cli/tui/drawbraille_overlay.py` — SKN3-1: `_refresh_resolved_colors_for_skin_swap` helper; `on_mount`/`on_unmount` registration calls.
- `hermes_cli/tui/drawbraille_renderer.py` — SKN3-8: `_multi_color_row_buf` clear in `resolve_colors`.
- `hermes_cli/tui/sdf_splash.py` — SKN3-2: `baker.failed` / `baker.ready` probes after `bake_done.wait`; SKN3-4: `cfg.sdf_font_size` read.
- `hermes_cli/tui/sdf_morph.py` — SKN3-12: `_CACHE_MAX = 96`; FIFO eviction in `SDFBaker.bake`.
- `hermes_cli/tui/theme_manager.py` — SKN3-3: `_source_mtime_ns` write in `_load_path`; SKN3-10: delete `_source_mtime` field and 4 assignments; SKN3-13: add override keys to debug log.
- `hermes_cli/tui/skin_loader.py` — SKN3-11: `_warn_if_not_hex` message text.
- `hermes_cli/tui/anim_orchestrator.py` — SKN3-6: `on_mount` call in `set_ambient_engine`.
- `hermes_cli/tui/anim_engines/registry.py` — SKN3-7: rename current dict to `_RAW_ENGINE_META`; add `_filter_engine_meta()`; expose filtered `ENGINE_META`.
- `hermes_cli/tui/_color_utils.py` — SKN3-5: drop length-4 `#RGB` branch from `_resolve_color`.
- `tests/tui/test_skin_animation_iii.py` — all 18 new tests.

---

## SKN3-1 [HIGH] Interactive skin swap doesn't refresh `DrawbrailleRenderer` cached resolved colours

### Problem
`hermes_cli/tui/drawbraille_renderer.py:43-64` (`DrawbrailleRenderer.resolve_colors`) caches the resolved hex strings (`_resolved_color`, `_resolved_color_b`, `_resolved_multi_colors`, `_resolved_multi_color_rgbs`) at mount time and whenever a reactive `color` / `color_b` / `multi_color` *value* changes (`drawbraille_overlay.py:585-604`).

On an interactive `apply_skin` / `apply_named_skin`, the reactive *values* stay the same — they hold strings like `"$drawbraille-fg"`, `"$accent"` that are CSS-var references. Only the underlying CSS variable's hex moves. `_do_refresh_runtime_skin_consumers` (`services/theme.py:69-139`) clears `_animation._rgb_cached` and calls `overlay._orchestrator.reset_sdf_failure()` but does **not** re-invoke `overlay._renderer.resolve_colors(...)`. The renderer keeps painting with the old skin's hex until the user manually changes a reactive (e.g. opens AnimConfigPanel).

Companion to SKN2-2. SKN2-2 cleared the *parsing* cache; this leaves the *resolution* cache stale. Drawbraille overlay is the most-visible skinned widget; observable as "agent activity glyph still glows in old palette after `/skin <name>`".

### Fix
**Structural fix — skin-consumer registry.** Add to `hermes_cli/tui/services/theme.py` at module level (above `class ThemeService`):

```python
from typing import Callable

# SKN3-STRUCT: registry of cache-invalidation callables.  Consumers that own a
# cache keyed against the *resolved* skin colour (vs. the raw $-ref reactive)
# register here so every interactive skin swap walks one list, not N call sites.
_skin_consumers: list[Callable[[], None]] = []


def register_skin_consumer(cb: Callable[[], None]) -> None:
    """Register *cb* to be called on every `apply_skin` / `apply_named_skin`.

    Callable must be idempotent; it may be invoked even if the new skin is
    identical to the old.  Errors raised by *cb* are logged at WARNING and
    do not abort the refresh walk.
    """
    if cb not in _skin_consumers:
        _skin_consumers.append(cb)
```

Replace the head of `_do_refresh_runtime_skin_consumers` so the cache clears go through the registry:

```python
def _do_refresh_runtime_skin_consumers(self) -> None:
    """One DOM walk; refresh all skin consumers after current frame (SVC-13)."""
    # SKN3-STRUCT: walk registered cache invalidators first so the DOM refresh
    # below sees fresh-resolved colours.
    for cb in list(_skin_consumers):
        try:
            cb()
        except Exception:
            logger.warning("skin consumer callback failed", exc_info=True)
    # ... rest of function unchanged ...
```

Delete the inline `_animation._rgb_cached.cache_clear()` / `_animation._get_sine_table_cached.cache_clear()` lines at the top of the function — those caches are now registered (see below).

**Producer-side registrations.** In `hermes_cli/tui/animation.py`, at module bottom (after `_get_sine_table_cached` definition):

```python
# SKN3-STRUCT: register caches with the skin consumer registry so an interactive
# skin swap clears them in one place.  Lazy import to avoid services/theme.py
# being imported at TUI module-load time (it depends on the App).
def _register_animation_skin_consumers() -> None:
    from hermes_cli.tui.services.theme import register_skin_consumer
    register_skin_consumer(_rgb_cached.cache_clear)
    register_skin_consumer(_get_sine_table_cached.cache_clear)
    register_skin_consumer(_warned_sine_periods.clear)   # SKN3-9


# Registration deferred to first ThemeService construction; see services/theme.py:__init__.
```

Then in `services/theme.py` `ThemeService.__init__`:

```python
def __init__(self, app: "HermesApp") -> None:
    super().__init__(app)
    self._flash_timer = None
    self._error_clear_timer = None
    # SKN3-STRUCT: first-construction hook to register module-level caches.
    # Producers can't register at import time (services/theme.py imports them).
    from hermes_cli.tui import animation as _animation
    _animation._register_animation_skin_consumers()
```

The `register_skin_consumer` dedup-on-identity guard makes re-construction safe (tests build a fresh `ThemeService` per test).

**For SKN3-1 specifically.** Register the `DrawbrailleRenderer` refresh from `DrawbrailleOverlay.on_mount` (so the callable carries the *overlay* reference, not the singleton renderer):

```python
# In drawbraille_overlay.py, inside on_mount() after self._ensure_renderer():
from hermes_cli.tui.services.theme import register_skin_consumer
register_skin_consumer(self._refresh_resolved_colors_for_skin_swap)
```

Add a small helper method on `DrawbrailleOverlay`:

```python
def _refresh_resolved_colors_for_skin_swap(self) -> None:
    """Re-resolve cached hex against the new skin's CSS vars (SKN3-1)."""
    if self._renderer is None:
        return
    try:
        self._renderer.resolve_colors(
            self.color, self.color_b, self.multi_color, self.app
        )
    except Exception:
        _log.debug("resolve_colors after skin swap failed", exc_info=True)
```

**Unregister on unmount.** Add to `DrawbrailleOverlay.on_unmount` (or the existing teardown path):

```python
from hermes_cli.tui.services.theme import _skin_consumers
try:
    _skin_consumers.remove(self._refresh_resolved_colors_for_skin_swap)
except ValueError:  # il-ex-1-exempt: already removed
    pass
```

Expose an unregister helper rather than touching `_skin_consumers` directly:

```python
# In services/theme.py:
def unregister_skin_consumer(cb: Callable[[], None]) -> None:
    """Remove *cb* if present; no-op otherwise."""
    try:
        _skin_consumers.remove(cb)
    except ValueError:  # il-ex-1-exempt: not registered or already removed
        pass
```

### Tests (3)
- `test_register_skin_consumer_invoked_on_apply_skin` — define a `MagicMock()` callback; `register_skin_consumer(cb)`; build a minimal `ThemeService` stub with `app.call_after_refresh = lambda f: f()`; call `_do_refresh_runtime_skin_consumers()`; assert `cb.call_count == 1`.
- `test_register_skin_consumer_dedup_on_identity` — register the same callable twice; assert `_skin_consumers.count(cb) == 1`.
- `test_drawbraille_renderer_resolved_color_refreshes_after_skin_swap` — construct a `DrawbrailleOverlay` whose `color = "$accent"`; patch `app.get_css_variables` to return `{"accent": "#ff0000"}`; call `_refresh_resolved_colors_for_skin_swap`; assert `_renderer._resolved_color == "#ff0000"`. Switch the stub to `{"accent": "#00ff00"}`; call `_do_refresh_runtime_skin_consumers()`; assert `_renderer._resolved_color == "#00ff00"`.

---

## SKN3-2 [HIGH] `sdf_splash` ignores `baker.failed` after wait — silently shows blank splash

### Problem
`hermes_cli/tui/sdf_splash.py:38-60`. `SDFBaker(font_size=96)` is constructed with the default `timeout_s=5.0` (`sdf_morph.py:80-81`). The outer wait at `sdf_splash.py:54` uses `_bake_timeout` (default 10.0 — SKN2-9 made it configurable) which is strictly looser than the baker's internal 5 s deadline.

When glyph baking exceeds 5 s:
1. `SDFBaker.bake` raises internally on the `deadline` check, lands in the `except Exception:` block at `sdf_morph.py:99-101`, logs a warning, sets `self.failed`, and returns without setting `self.ready`.
2. The `_bake` wrapper in `sdf_splash.py:42-48` has `bake_exc.append(e)` only on `BaseException` propagation — but `SDFBaker.bake` already swallowed the exception. So `bake_exc` is empty.
3. The `finally` block runs `bake_done.set()`.
4. The main thread sees `bake_done.wait()` succeed, the `if bake_exc:` check at line 58 is False, and proceeds to construct `SDFMorphEngine` and inject the baker.
5. `engine.tick()` checks `baker.ready.is_set()` — False — and returns `None` for every frame. The splash loop renders nothing for the full `total_duration_s` (default 5 s) before clear-screen.

Worst case: 5 s of black screen on slow-FS / cold-cache startup with no log explaining why.

### Fix
After `bake_done.wait` succeeds and the `bake_exc` check, probe `baker.failed`:

```python
if not bake_done.wait(timeout=_bake_timeout):
    _log.warning("sdf_splash: baker.bake timed out; skipping splash")
    return
if bake_exc:
    _log.warning("sdf_splash: baker.bake failed: %s", bake_exc[0])
    return
# SKN3-2: SDFBaker.bake swallows its own TimeoutError and sets self.failed
# without raising.  bake_done.set() still fires from the finally block, so the
# wait above succeeds and bake_exc stays empty.  Probe failed before proceeding.
if baker.failed.is_set():
    _log.warning("sdf_splash: baker reported failed (likely internal timeout); skipping splash")
    return
if not baker.ready.is_set():
    # Defensive: neither failed nor ready — baker is in an unexpected state.
    _log.warning("sdf_splash: baker neither ready nor failed; skipping splash")
    return
```

The `not baker.ready.is_set()` defensive check is belt-and-braces: if `bake` returns normally without setting either flag (impossible given current code, but cheap insurance against future refactor).

### Tests (2)
- `test_sdf_splash_handles_baker_failed` — patch `hermes_cli.tui.sdf_splash.SDFBaker` with a mock whose `bake` method sets `self.failed.set()` synchronously and returns without setting `self.ready`. Capture `sys.stdout` via `io.StringIO`. Call `run_sdf_splash(cfg)` with a minimal cfg stub (do not assert wall-clock timing — timing assertions are flaky in CI). Assert: function returns (does not hang), no `\x1b[H` frame writes occur after the cursor-hide preamble, and a warning log containing "baker reported failed" was emitted (use `caplog` or a patched `_log.warning`).
- `test_sdf_splash_passes_when_baker_ready` — patch `SDFBaker.bake` to set `self.ready.set()` immediately; assert `run_sdf_splash` enters the render loop (mock `time.monotonic` to break out fast).

---

## SKN3-3 [HIGH] `_load_path` resets `_source_mtime_ns` to 0 → next watcher tick triggers spurious reload

### Problem
`hermes_cli/tui/theme_manager.py:836-852` (`_load_path`) ends with:
```python
self._swap_source(path)         # zeros _source_mtime_ns
self._source_mtime = path.stat().st_mtime  # only writes the dead float field
```

`_swap_source` (line 478-487) zeros `_source_mtime_ns`. The `_source_mtime` float is written but read nowhere (see SKN3-10). The watcher polls `_is_changed` (line 692-710) which compares `stat.st_mtime_ns > self._source_mtime_ns` — and `_source_mtime_ns == 0` is always exceeded by a real file mtime, so the next watcher tick triggers a redundant sha256 + reload cycle.

The redundant reload re-fires `_apply_hot_reload_payload`, re-clears `_rgb_cached`, and re-invokes `apply()` → `refresh_css()` — a visible second-frame flicker on cold startup.

SKN2-16 fixed the *failure* path of `check_for_changes`. SKN3-3 is the same class on the *success* side: instead of suppressing reloads forever, it causes one extra reload per startup.

### Fix
At the end of `_load_path`, write `_source_mtime_ns` from the just-stat'd path:

```python
def _load_path(self, path: Path) -> None:
    if path.is_dir():
        path = path / "DESIGN.md"
    css_vars, component_vars = load_skin_full(path)
    validate_skin_payload(
        {"component_vars": component_vars, "vars": css_vars},
        source=str(path),
    )
    updated_component = _defaults_as_strs()
    updated_component.update(component_vars)
    self._css_vars = css_vars
    self._component_vars = updated_component
    self._swap_source(path)
    # SKN3-3: _swap_source zeroes _source_mtime_ns; write it back from the
    # post-load stat so the watcher's next tick sees an unchanged mtime and
    # skips a redundant reload + refresh_css.
    try:
        self._source_mtime_ns = path.stat().st_mtime_ns
    except OSError:  # il-ex-1-exempt: stat race — leave at 0, watcher will retry
        self._source_mtime_ns = 0
```

The `_source_mtime` float assignment can stay for now; SKN3-10 deletes it.

### Tests (2)
- `test_load_path_stores_mtime_ns` — write a temp skin file; construct a `ThemeManager`; call `tm._load_path(path)`; assert `tm._source_mtime_ns == path.stat().st_mtime_ns`.
- `test_load_path_no_spurious_reload` — same setup; call `_load_path(path)` then immediately `tm._is_changed(path)`; assert returns `False` (no spurious reload).

---

## SKN3-4 [MED] `sdf_splash` hard-codes `SDFBaker(font_size=96)` ignoring `cfg.sdf_font_size`

### Problem
`hermes_cli/tui/sdf_splash.py:38` constructs `SDFBaker(font_size=96)`; line 67 constructs `SDFMorphEngine(..., font_size=96, ...)`. Both ignore `cfg.sdf_font_size`. The inline `SDFMorphEngine` path in `anim_orchestrator.py:198` honours `params.sdf_font_size`. Users who set `sdf_font_size: 64` in config see configured size during agent runtime but always 96 during startup splash — glyphs jump-cut size at hand-off.

### Fix
```python
# In run_sdf_splash, before constructing baker (line ~37):
_font = int(getattr(cfg, "sdf_font_size", 96))

baker = SDFBaker(font_size=_font)
# ...
engine = SDFMorphEngine(
    ...,
    font_size=_font,
    ...,
)
```

Both call sites must use the same resolved value so the post-bake `engine._baker = baker` injection is consistent.

### Tests (1)
- `test_run_sdf_splash_reads_font_size_from_cfg` — record `font_size` arg passed to `SDFBaker.__init__` via mock; construct cfg stub with `sdf_font_size=64`; call `run_sdf_splash(cfg)` (with a mock baker whose `bake` sets `ready` and `failed=False`); assert recorded kwarg is 64. Also assert `SDFMorphEngine` received `font_size=64`.

---

## SKN3-5 [MED] `_color_utils._resolve_color` 4-char `#RGB` path is dead, masks the real failure

### Problem
`hermes_cli/tui/_color_utils.py:77-85`. After SKN2-17 made `_HEX_RE` strict (7 or 9 chars only), the skin validator rejects `#abc` shorthand before any value reaches `_resolve_color`. The `len(raw) in (4, 7, 9)` guard still admits length-4 when validation is bypassed (e.g. `apply_skin` with a raw dict, `_apply_override_dict`). Length-3 / length-5 fall to `_rich_to_hex(raw)` and return the cyan fallback silently. The asymmetry — length-4 succeeds via shorthand, length-3/5 silently fail — is brittle and the dead branch hides intent.

### Fix
Drop the length-4 branch and `_expand_short_hex` call site in `_resolve_color`. Let unrecognised lengths fail the guard and route through `_rich_to_hex`:

```python
if value.startswith("$"):
    var_name = value[1:]
    try:
        css_vars: dict[str, str] = app.get_css_variables()
        raw = css_vars.get(var_name, "")
        # SKN3-5: accept only validated lengths (7/9).  Shorthand #RGB is
        # rejected by validation before reaching here; admitting it via a
        # dead branch masks the real failure mode.
        if raw and raw.startswith("#") and len(raw) in (7, 9):
            if len(raw) == 9:
                resolved_hex = raw[:7]
            else:
                resolved_hex = raw
        elif raw:
            _log.debug(
                "_resolve_color: raw value %r does not match strict hex; falling back",
                raw,
            )
            resolved_hex = _rich_to_hex(raw)
        else:
            resolved_hex = _DRAWBRAILLE_FALLBACK
    except Exception:
        resolved_hex = _DRAWBRAILLE_FALLBACK
```

`_expand_short_hex` (line 49-52) is now unused inside `_color_utils.py` but is still called by `_hex_to_rgb` indirectly (`h = h[0] * 2 + h[1] * 2 + h[2] * 2`) — leave the helper function in place. Audit other callers: `grep -rn _expand_short_hex hermes_cli/tui/` should show zero hits after this change.

### Tests (2)
- `test_resolve_color_3char_logs_and_falls_back` — patch `app.get_css_variables` to return `{"x": "#ab"}` (length-3); call `_resolve_color("$x", app)`; assert returns `_DRAWBRAILLE_FALLBACK`; assert `_log.debug` was called with a message containing "does not match strict hex".
- `test_resolve_color_4char_no_longer_accepted` — patch to `{"x": "#abc"}` (length-4); assert returns `_DRAWBRAILLE_FALLBACK` (not the expanded `#aabbcc`).

---

## SKN3-6 [MED] `set_ambient_engine` instantiates without `on_mount` — bypasses engine setup

### Problem
`hermes_cli/tui/anim_orchestrator.py:428-437`. `set_ambient_engine(key)` does:
```python
self._current_engine_instance = _ENGINES[key]()
self._current_engine_key = key
self._carousel_key = key
```
The non-ambient path in `get_engine` (line 118-119) calls `on_mount(self._overlay)` if the engine has one. `set_ambient_engine` does not. Today only `SDFMorphEngine` overrides `on_mount`, and it is filtered out of ambient (Premium category), so the bug is latent. But the API drift means any future engine that needs `on_mount` (pre-allocate buffers, start workers) will silently fail when used as the ambient engine. Mirror image of SKN2-14: that fix centralised the ambient guard *through* `set_ambient_engine`; this leaves `set_ambient_engine` itself incomplete.

### Fix
```python
def set_ambient_engine(self, key: str) -> None:
    """Instantiate ambient engine and call on_mount if present.

    Sets _current_engine_instance, _current_engine_key, _carousel_key.
    Matches get_engine's on_mount call (line 118) so engines that need
    overlay setup (buffer pre-allocation, workers) initialise correctly.
    """
    self._current_engine_instance = _ENGINES[key]()
    self._current_engine_key = key
    self._carousel_key = key
    # SKN3-6: mirror get_engine's on_mount call so ambient-path engines
    # complete the same initialisation as the carousel path.
    if hasattr(self._current_engine_instance, "on_mount"):
        try:
            self._current_engine_instance.on_mount(self._overlay)  # type: ignore[arg-type]
        except Exception:
            _LOG.warning("set_ambient_engine: on_mount failed for %s", key, exc_info=True)
```

### Tests (1)
- `test_set_ambient_engine_calls_on_mount` — define a stub engine class with `on_mount = MagicMock()`; temporarily insert into `_ENGINES["__test_stub"]` (cleanup in `finally`); construct `AnimOrchestrator(overlay=MagicMock())`; call `orchestrator.set_ambient_engine("__test_stub")`; assert `on_mount` was called once with the overlay.

---

## SKN3-7 [MED] `ENGINE_META` has `sdf_morph` entry; `ENGINES` does not — `pick_carousel_candidate` filter is asymmetric

### Problem
`hermes_cli/tui/anim_engines/registry.py:43` declares `"sdf_morph": {"category": "Premium", ...}` in `ENGINE_META`. `anim_engines/__init__.py:101` (`ENGINES`) does **not** contain `"sdf_morph"` — it is handled via a special branch in `anim_orchestrator.get_engine`.

`pick_carousel_candidate` (`anim_orchestrator.py:215-236`) filters by `_ENGINE_META.get(k, {}).get("category") in allowed` **AND** `k != "sdf_morph"`. The defensive `k != "sdf_morph"` guard is load-bearing today: if a future refactor adds a Premium-allowed phase, the guard becomes the only thing keeping `sdf_morph` from being returned and `_ENGINES[next_key]()` would `KeyError`.

### Fix
Option A (chosen) — filter `ENGINE_META` to keys in `ENGINES` at module load. This mirrors SKN2-13's `_RAW_ANIMATION_LABELS` pattern and lets the defensive `k != "sdf_morph"` guards be removed.

In `hermes_cli/tui/anim_engines/registry.py`, after the existing `ENGINE_META` definition:

```python
# SKN3-7: _RAW_ENGINE_META keeps all entries (incl. sdf_morph) for documentation
# / metadata callers that need the full set.  ENGINE_META is the filtered view —
# only keys present in ENGINES — so anim_orchestrator.pick_carousel_candidate
# doesn't need the `k != "sdf_morph"` defensive guard.
_RAW_ENGINE_META: dict[str, dict[str, str]] = {
    # ... existing dict body ...
}


def _filter_engine_meta() -> dict[str, dict[str, str]]:
    from hermes_cli.tui.anim_engines import ENGINES
    return {k: v for k, v in _RAW_ENGINE_META.items() if k in ENGINES}


ENGINE_META: dict[str, dict[str, str]] = _filter_engine_meta()
```

Note import order: `registry.py` is currently imported by `anim_engines/__init__.py` at line 133, *after* `ENGINES` is defined at line 101 — so the lazy import inside `_filter_engine_meta` resolves correctly.

In `anim_orchestrator.py`, the two defensive `k != "sdf_morph"` guards (lines 227 and 232) can be removed *after* SKN3-7 lands. Keep them in this spec's fix as belt-and-braces; flag as removable in a follow-up cleanup. To minimise scope: leave the guards in place but add a `# SKN3-7: redundant after ENGINE_META filter; safe to remove` comment.

**Out of scope but worth noting:** any external documentation generator that walks `ENGINE_META` will lose the `sdf_morph` entry. If documentation needs the full set, import `_RAW_ENGINE_META` explicitly.

### Tests (1)
- `test_engine_meta_subset_of_engines` — `from hermes_cli.tui.anim_engines.registry import ENGINE_META`; `from hermes_cli.tui.anim_engines import ENGINES`; assert `set(ENGINE_META.keys()).issubset(set(ENGINES.keys()))`; assert `"sdf_morph"` not in `ENGINE_META`; assert `"sdf_morph"` in `_RAW_ENGINE_META`.

---

## SKN3-8 [MED] `_resolved_multi_color_rgbs` / `_multi_color_row_buf` not cleared when `multi_color` shrinks to empty

### Problem
`hermes_cli/tui/drawbraille_renderer.py:43-64`. `resolve_colors` always rebuilds `_resolved_multi_colors` and `_resolved_multi_color_rgbs` from the new `multi_color` argument — if it shrinks to `[]`, both become empty. `_render_multi_color` is gated on `if self._resolved_multi_colors:` (line 141) so empty list short-circuits correctly.

But `_multi_color_row_buf` (line 36 — a per-row scratch list reused across frames) is **never cleared** on `multi_color` toggle. After a long N-stop session followed by toggle-off, the buffer retains its last allocation until a future multi-color session reuses it (reallocating only on length mismatch — line 191). Memory pinning is small (≤ row_len strings) but the contract is foggy.

### Fix
In `resolve_colors`, clear `_multi_color_row_buf` whenever `multi_color` becomes empty:

```python
def resolve_colors(
    self,
    color: str,
    color_b: str,
    multi_color: list[str],
    app: object,
) -> None:
    """Refresh _resolved_color* from reactive values + CSS vars."""
    try:
        self._resolved_color = _resolve_color(color, app)
        self._resolved_color_b = _resolve_color(color_b, app)
        self._resolved_multi_colors = [
            _resolve_color(c, app) for c in multi_color
        ]
        self._resolved_multi_color_rgbs = [
            _rgb_cached(c) for c in self._resolved_multi_colors
        ]
        # SKN3-8: when multi_color shrinks to empty, drop the row-scratch
        # buffer to keep state consistent with the resolved-colours lists.
        if not self._resolved_multi_colors:
            self._multi_color_row_buf = []
    except Exception:  # il-ex-1-exempt: _LOG.debug below
        _LOG.debug("DrawbrailleRenderer.resolve_colors failed", exc_info=True)
```

### Tests (1)
- `test_multi_color_row_buf_cleared_on_empty` — construct a `DrawbrailleRenderer`; call `resolve_colors("$accent", "$accent", ["$a", "$b", "$c"], app_stub)`; manually set `r._multi_color_row_buf = ["#fff"] * 80` to simulate post-render state; call `resolve_colors("$accent", "$accent", [], app_stub)`; assert `r._multi_color_row_buf == []`.

---

## SKN3-9 [MED] `_get_sine_table_cached.cache_clear()` doesn't reset `_warned_sine_periods`

### Problem
`hermes_cli/tui/animation.py:111, 133-135`. `_warned_sine_periods: set[int]` is a module-level dedup set for the "unusually large period" warning. After a skin swap clears `_get_sine_table_cached`, the same period values feeding fresh `_get_sine_table_cached` calls won't re-warn because `_warned_sine_periods` retains them. Minor — the warning is debug signal — but the semantics drift.

### Fix
Subsumed by the SKN3-1 structural fix: `_warned_sine_periods.clear` is registered with `register_skin_consumer` alongside `_rgb_cached.cache_clear` and `_get_sine_table_cached.cache_clear`. No additional code beyond the registration line shown in SKN3-1's `_register_animation_skin_consumers()`.

### Tests (1)
- `test_warned_sine_periods_cleared_on_skin_swap` — pre-populate `animation._warned_sine_periods.add(99999)`; build a minimal `ThemeService` stub with `app.call_after_refresh = lambda f: f()`; call `_do_refresh_runtime_skin_consumers()`; assert `animation._warned_sine_periods == set()`.

---

## SKN3-10 [MED] `theme_manager._source_mtime` float field is write-only / dead

### Problem
`hermes_cli/tui/theme_manager.py:471, 645, 648, 787, 852`. `_source_mtime` (float, distinct from `_source_mtime_ns`) is written at 4 sites and read at zero. `_is_changed` / `check_for_changes` consult only `_source_mtime_ns`. The float is leftover from the pre-ns API and is bug-bait: a future maintainer might "fix" `_is_changed` to read the float, regressing to second-precision and missing same-second writes.

### Fix
Delete the field and the four assignments. Specifically:

1. **`theme_manager.py:471`** — delete the line `self._source_mtime: float = 0.0` from `__init__`.
2. **`theme_manager.py:645`** — delete `self._source_mtime = skin_path.stat().st_mtime` in `load_skin` (the `if skin_path is not None:` branch).
3. **`theme_manager.py:648`** — delete `self._source_mtime = 0.0` in `load_skin` (the `else:` branch).
4. **`theme_manager.py:787`** — delete `self._source_mtime = path.stat().st_mtime` in `_apply_hot_reload_payload`.
5. **`theme_manager.py:852`** — delete `self._source_mtime = path.stat().st_mtime` at the end of `_load_path`.

Verify no remaining reads:

```bash
grep -nE '\b_source_mtime\b(?!_ns)' hermes_cli/tui/theme_manager.py
# Expected: zero matches.
```

The negative-lookahead pattern `_source_mtime\b(?!_ns)` excludes the live `_source_mtime_ns` identifier.

### Tests (1)
- `test_source_mtime_float_field_deleted` — source-grep gate: read `theme_manager.py` as text; assert `re.search(r"\b_source_mtime\b(?!_ns)", source)` returns `None`. This is the same pattern that catches re-introduction.

---

## SKN3-11 [LOW] `_warn_if_not_hex` no longer accepts 3-char shorthand — but warning message still says "#RGB"

### Problem
`hermes_cli/tui/skin_loader.py:36-41`. SKN2-17 unified `_HEX_RE` to `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` (7 or 9 chars). The warning message at line 39 still says `"expected #RGB / #RRGGBB / #RRGGBBAA"`. Users with `#abc` shorthand in legacy YAML now get warned, but the message claims `#RGB` is supported.

### Fix
Update the warning message in `_warn_if_not_hex`:

```python
def _warn_if_not_hex(key: str, value: str) -> None:
    """Emit a warning log when *value* looks like an intended hex colour but is malformed.

    Only checks values that start with '#'; other syntaxes (CSS vars, keywords) pass through.
    3-char shorthand (#RGB) is not supported by the pipeline — SKN2-17.
    """
    if value.startswith("#") and not _HEX_RE.match(value):
        _log.warning(
            "skin_loader: key %r has malformed hex colour %r — "
            "expected #RRGGBB or #RRGGBBAA; value will propagate as-is",
            key, value,
        )
```

Removes `#RGB` from the message; keeps `#RRGGBB` and `#RRGGBBAA`.

### Tests (1)
- `test_warn_if_not_hex_message_no_rgb_shorthand` — capture logs via `caplog.at_level(logging.WARNING, logger="hermes_cli.tui.skin_loader")`; call `_warn_if_not_hex("k", "#abc")`; assert a warning was emitted; assert `"#RGB"` not in the formatted message; assert `"#RRGGBB"` in the formatted message.

---

## SKN3-12 [LOW] `SDFBaker._cache` not bounded — long-running session with `sdf_text` cycling can grow unbounded

### Problem
`hermes_cli/tui/sdf_morph.py:85, 95-98`. `self._cache: dict[str, np.ndarray] = {}` is populated by `bake(chars)` for each unique character. `sdf_text` is rebound via `signal()` / `show()` to phase labels — small alphabet in practice. But every distinct character ever baked is retained for the engine's lifetime (reused across show/hide cycles via `orchestrator._sdf_engine` until `reset()`). On a session that cycles many `_TOOL_SDF_LABELS` plus user-set `sdf_text`, the cache grows. Each SDF is `res*res*4 bytes` = 128² × 4 ≈ 64 KiB; 50 distinct chars ≈ 3 MiB. Not catastrophic, but no eviction.

### Fix
Bound the cache via a simple FIFO eviction at insertion time. Add a `_CACHE_MAX = 96` module constant; in `_bake_char`'s caller (the loop at lines 95-97), evict the oldest entry when the cap is reached:

```python
# In sdf_morph.py, near top of class SDFBaker:
_CACHE_MAX: int = 96  # SKN3-12: cap distinct glyph cache; ~6 MiB worst-case

# In SDFBaker.bake, replace the loop body:
def bake(self, chars: str) -> None:
    self._start_time = time.monotonic()
    deadline = self._start_time + self._timeout_s
    try:
        for ch in set(chars):
            if ch not in self._cache:
                # SKN3-12: FIFO evict before insert to keep cache bounded.
                if len(self._cache) >= self._CACHE_MAX:
                    # dict preserves insertion order — pop the oldest
                    oldest_key = next(iter(self._cache))
                    self._cache.pop(oldest_key, None)
                self._cache[ch] = self._bake_char(ch, deadline=deadline)
        self.ready.set()
    except Exception:
        logger.warning("_SDFBaker.bake: glyph baking failed; splash will fall back", exc_info=True)
        self.failed.set()
```

FIFO is chosen over LRU because (a) the access pattern is dominated by re-baking the same phase labels repeatedly — already-cached lookups don't go through `bake()`, only `get()` — so LRU would need a separate hit tracker and (b) the cap is high enough that eviction is rare; insertion-order is good enough.

### Tests (1)
- `test_sdf_baker_cache_bounded` — patch `SDFBaker._bake_char` to return a tiny `np.zeros((4, 4), dtype=np.uint8)` so the test is fast; construct `SDFBaker(timeout_s=10.0)`; call `bake("".join(chr(0x4E00 + i) for i in range(150)))` (150 distinct CJK chars); assert `len(baker._cache) <= 96`.

---

## SKN3-13 [LOW] `_apply_overrides` `_log.debug` swallow has no source attribution

### Problem
`hermes_cli/tui/theme_manager.py:526-530`. SKN2-18 changed the swallow from silent `pass` to `_log.debug(... exc_info=True)`. The path that produces the failure (`_apply_overrides(overrides)` where `overrides` came from `read_skin_overrides()`) doesn't surface which file the overrides came from. When the debug log fires, the user needs to enable debug AND guess the config layer.

### Fix
`read_skin_overrides` is imported lazily inside `load()` (line 510). It currently returns a dict; modifying its signature is out of scope. Instead, expose a `read_skin_overrides_with_source()` variant in `hermes_cli/config.py` that returns `(overrides_dict, source_path | None)`, and call that from `theme_manager.load()`:

**`hermes_cli/config.py`** — add (assuming `read_skin_overrides` exists; mirror its body):

```python
def read_skin_overrides_with_source() -> tuple[dict, "Path | None"]:
    """Like read_skin_overrides() but also returns the file path that supplied the overrides.

    Returns (overrides_dict, source_path).  source_path is None when overrides
    come from an in-memory layer (e.g. CLI flags) with no file backing.
    """
    # Mirror read_skin_overrides logic, capturing the source path.
    ...
```

**`theme_manager.py:510-530`** — update the `except Exception` block in the primary load path to include the override dict keys. The emergency fallback at line 579-580 also calls `read_skin_overrides()` but swallows all exceptions without debug context; apply the same key-logging improvement there. Pick the simpler fallback (log keys) — the full source-path plumbing is bigger than the bug warrants:

```python
# Primary path (line ~510-530):
except Exception:
    _log.debug(
        "[THEME] skin_overrides apply failed — overrides discarded "
        "(override keys=%s)",
        sorted(overrides.keys()) if isinstance(overrides, dict) else "<not-dict>",
        exc_info=True,
    )

# Emergency fallback path (line ~579-580): change from bare swallow to:
except Exception:
    _log.debug(
        "[THEME] skin_overrides apply failed in emergency fallback — overrides discarded "
        "(override keys=%s)",
        sorted(overrides.keys()) if isinstance(overrides, dict) else "<not-dict>",
        exc_info=True,
    )
```

Note: the emergency path currently uses a bare `except Exception: pass` with an `il-ex-1-exempt` comment. The debug log replaces `pass`; the exemption comment should be updated to reference the new log call (not a silent swallow).

### Tests (1)
- `test_apply_overrides_failure_log_includes_keys` — patch `ThemeManager._apply_overrides` to raise `ValueError("test")`; patch `hermes_cli.config.read_skin_overrides` to return `{"vars": {"accent": "#ff0000"}, "component_vars": {"agent-name": "x"}}`; capture logs at DEBUG on the `hermes_cli.tui.theme_manager` logger; call `load([valid_skin_path])`; assert the debug message contains `"vars"` and `"component_vars"` (the top-level keys of the overrides dict). Test covers the primary path only; the emergency fallback path is exercised by integration only.

---

## Implementation order

Phase 1 (HIGH — structural foundation):
1. **SKN3-1** (registry + producer registrations + DrawbrailleOverlay hookup). This is the structural change that subsumes SKN3-9 and unblocks SKN3-8's pattern.
2. **SKN3-2** (sdf_splash baker.failed probe) — independent of SKN3-1; can land in parallel.
3. **SKN3-3** (`_load_path` writes `_source_mtime_ns`) — independent.

Phase 2 (MED correctness — depend on SKN3-1 registry only for SKN3-9):
4. **SKN3-9** (register `_warned_sine_periods.clear`) — single-line addition to the registration list from SKN3-1; verify the test runs.
5. **SKN3-8** (multi_color_row_buf clear) — independent of registry.
6. **SKN3-4** (sdf_splash font_size from cfg) — independent.
7. **SKN3-6** (set_ambient_engine on_mount) — independent.
8. **SKN3-7** (`ENGINE_META` filter) — independent; touches `registry.py` only.

Phase 3 (MED hygiene):
9. **SKN3-5** (drop length-4 hex branch) — independent.
10. **SKN3-10** (delete `_source_mtime` float field) — apply AFTER SKN3-3 lands so `_source_mtime_ns` is reliable.

Phase 4 (LOW):
11. **SKN3-11** (warning message text) — independent, single-string change.
12. **SKN3-12** (SDFBaker cache cap) — independent.
13. **SKN3-13** (overrides failure log — keys variant) — independent.

**Test discipline:** each fix's tests run in isolation via `pytest tests/tui/test_skin_animation_iii.py::TestSKN3_N::test_name`. The full file is run twice — once for discovery, once for verification — per the project convention.
