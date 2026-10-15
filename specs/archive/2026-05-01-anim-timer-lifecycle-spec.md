# /anim — Timer Lifecycle & Animation State (ANIM-TIMER)

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** H-2, H-3, M-2, M-3 from 2026-05-01 /anim audit
**Test file:** `tests/tui/test_anim_timer_lifecycle.py`
**Estimated tests:** 13

---

## Summary

Four distinct timer/state bugs affect the /anim subsystem. Two are resource
leaks: `_GalleryPreview` never cancels its `set_interval` on unmount, and
`watch_fps` unconditionally restarts the animation clock even when the overlay
is hidden — both leave timers firing on detached or invisible widgets. One is
a silent animation freeze: `_preview_tick` recreates `AnimParams(t=0)` every
call, so `params.t` never advances and all `t`-driven engines (Plasma, Aurora,
WaveInterference, Lissajous) render their first frame forever. The last is dead
intent: two `set_timer(N, lambda: None)` calls do nothing where they should
clear a hint or revert the overlay. All four fixes are contained within
`anim_config_panel.py` and `drawbraille_overlay.py`.

---

## ANIM-TIMER-1 — Cancel `_GalleryPreview._preview_timer` on unmount

### Problem

`widgets/anim_config_panel.py:660–662`:

```python
def on_mount(self) -> None:
    self._engine = None
    self._preview_timer = self.set_interval(0.5, self._preview_tick)
```

There is no `on_unmount` on `_GalleryPreview`. When `AnimGalleryOverlay` is
removed from the DOM (app teardown or overlay dismiss), the 0.5 s interval
keeps ticking and calls `self.update(frame)` on a detached widget, producing
`NoMatches` errors in Textual's internal update queue.

The same pattern exists on `AnimConfigPanel` itself: `_preview_timer` can be
set by `_do_preview` (line 544) via `set_timer(3.0, self._end_preview)` which
stores the handle, but there is no `on_unmount` cancellation on
`AnimConfigPanel` either. (`AnimConfigPanel.on_mount` already exists as a
no-op `pass` at line 281 — do not add a second declaration; only add
`on_unmount`.)

### Fix

Add `on_unmount` to both `_GalleryPreview` and `AnimConfigPanel`. Mirror the
existing pattern in `DrawbrailleOverlay.on_unmount` (line 595–599) which
already calls `_stop_anim()`. Mirror the guard-and-nil pattern used for
`_auto_hide_handle` in `DrawbrailleOverlay.on_unmount` (lines 597–599):

```python
# _GalleryPreview.on_unmount
def on_unmount(self) -> None:
    if self._preview_timer is not None:
        self._preview_timer.stop()
        self._preview_timer = None

# AnimConfigPanel.on_unmount
def on_unmount(self) -> None:
    if self._preview_timer is not None:
        self._preview_timer.stop()
        self._preview_timer = None
```

### Tests (3)

- `test_gallery_preview_timer_stopped_on_unmount` — mounts a `_GalleryPreview`
  stub; verifies `_preview_timer` is non-None after `on_mount`; calls
  `on_unmount`; asserts `_preview_timer` is `None` and `.stop()` was invoked.
- `test_anim_config_panel_timer_stopped_on_unmount` — same pattern for
  `AnimConfigPanel`; sets `_preview_timer` to a mock `Timer`; calls
  `on_unmount`; asserts `stop()` called and field is `None`.
- `test_gallery_preview_on_unmount_noop_when_no_timer` — `_preview_timer` is
  `None`; `on_unmount` must not raise.

---

## ANIM-TIMER-2 — Persist `AnimParams` across `_preview_tick` calls

### Problem

`widgets/anim_config_panel.py:648–658`:

```python
def _preview_tick(self) -> None:
    if self._engine is None:
        return
    try:
        params = AnimParams(width=40, height=24, heat=0.5)   # ← new object every call
        frame = self._engine.next_frame(params)
        params.t += params.dt                                 # ← written to local, discarded
        self.update(frame)
    except Exception:
        # index out of range for current preset list; selection no-op
        pass
```

`AnimParams` is created fresh each tick with `t=0.0`. The increment `params.t +=
params.dt` is written to the just-created stack-local and immediately discarded.
Every engine whose `next_frame` depends on `params.t` — `PlasmaEngine`,
`AuroraEngine`, `WaveInterferenceEngine`, `LissajousWeaveEngine`, any engine
using sine/cosine of `t` — renders its frame 0 forever in the gallery preview.

The existing `except Exception: pass` comment is also wrong ("index out of
range for preset list" — this is a render tick, not a list index). Fix both.

### Fix

Move `_params` to instance state (initialised in `on_mount`) and advance it
each tick. Also fix the exception comment and add a debug log:

```python
# _GalleryPreview

def on_mount(self) -> None:
    self._engine: object | None = None
    self._params: AnimParams = AnimParams(width=40, height=24, heat=0.5)
    self._preview_timer = self.set_interval(0.5, self._preview_tick)

def _preview_tick(self) -> None:
    if self._engine is None:
        return
    try:
        frame = self._engine.next_frame(self._params)
        self._params.t += self._params.dt
        self.update(frame)
    except Exception:
        _log.debug("_GalleryPreview._preview_tick raised", exc_info=True)
```

`_GalleryPreview` is in `anim_config_panel.py` which already has
`_log = logging.getLogger(__name__)`.

The `_params` instance must be reset when the engine changes (i.e. inside
`set_engine`) so that switching engines restarts the animation from `t=0`
rather than mid-stream. `_GalleryPreview` has no reactive attribute and no
`watch_selected_engine` watcher; all engine changes flow through `set_engine`
(line 630):

```python
def set_engine(self, key: str) -> None:
    """Switch to a new engine. Creates a fresh instance."""
    self._engine_key = key
    if key == "sdf_morph":
        self._engine = _ENGINES["neural_pulse"]()
    elif key in _ENGINES:
        self._engine = _ENGINES[key]()
        if hasattr(self._engine, "on_mount"):   # preserve existing hook call
            try:
                self._engine.on_mount(self)  # type: ignore[arg-type]
            except Exception:
                # color preview widget absent; color update skipped
                pass
    else:
        self._engine = None
    self._params = AnimParams(width=40, height=24, heat=0.5)   # reset on engine change
    self.refresh()
```

### Behavior table

| Scenario | Before | After |
|---|---|---|
| PlasmaEngine in gallery | frozen at frame 0 | advances each tick |
| AuroraEngine in gallery | frozen at frame 0 | advances each tick |
| Engine switch | t continues from previous engine | t resets to 0 |
| Engine raises in next_frame | silent (wrong comment) | debug log with traceback |

### Tests (4)

- `test_preview_tick_advances_t` — sets `_GalleryPreview._engine` to a
  `PlasmaEngine()` stub; calls `_preview_tick` three times; asserts
  `self._params.t > 0` after first tick and increases monotonically.
- `test_preview_tick_t_resets_on_engine_change` — sets engine, calls tick once
  (`t > 0`), changes engine via `set_engine(new_key)`, calls tick once;
  asserts `_params.t == AnimParams(width=40, height=24, heat=0.5).dt` (i.e.
  reset to 0.0 and a single `dt` increment). `AnimParams` requires `width` and
  `height` positional args; `AnimParams()` alone raises `TypeError`.
- `test_preview_tick_engine_exception_debug_logged` — engine's `next_frame`
  raises `RuntimeError`; asserts `_log.debug` called with `exc_info=True`.
- `test_preview_tick_noop_when_no_engine` — `_engine` is `None`; `_preview_tick`
  must not call `update` or raise.

---

## ANIM-TIMER-3 — Guard `watch_fps` to skip restart when overlay is hidden

### Problem

`drawbraille_overlay.py:677–679`:

```python
def watch_fps(self, _value: int) -> None:
    self._stop_anim()
    self._start_anim()
```

`/anim speed 30` calls `ov.fps = fps` regardless of visibility. When the
overlay is hidden (`_anim_handle is None`), `_stop_anim` is a no-op but
`_start_anim` proceeds past its own guard (lines 899–900) and starts a new
timer subscription — via `clock.subscribe()` if `app._anim_clock` is
available (line 909), or via `set_interval(1/fps, ...)` as a fallback (line
912). The `_tick` method does return early when the overlay is hidden
and not mid-fade-out (lines 1021–1024: two nested `if`s — outer checks
`not self.has_class("-visible")`, inner checks
`_renderer._fade_state != "out"`), so there is no visible artefact outside of
fade-outs — but the interval is now firing every `1/fps` seconds doing nothing
until the overlay is next shown, burning CPU and timer slots.

### Fix

```python
def watch_fps(self, _value: int) -> None:
    if self._anim_handle is not None:
        self._stop_anim()
        self._start_anim()
```

The guard uses the same conditional as `_start_anim` lines 899–900
(`if self._anim_handle is not None: return`), but with opposite intent: in
`_start_anim` the check means "already running — skip"; in `watch_fps` the
check means "only restart if currently running — skip when hidden." Both
correctly treat `_anim_handle is None` as the hidden/inactive sentinel.

### Tests (3)

- `test_watch_fps_while_hidden_does_not_start_timer` — `_anim_handle` is `None`;
  calls `ov.watch_fps(30)`; asserts `_anim_handle` is still `None` after the
  call (no new interval started).
- `test_watch_fps_while_visible_restarts_timer` — `_anim_handle` is a mock
  `Timer`; patch `ov.set_interval` to return a new mock `Timer` sentinel so
  `_start_anim` succeeds; patch `getattr(ov.app, "_anim_clock", None)` to
  return `None`; calls `watch_fps(30)`; asserts old handle `.stop()` was called
  and `_anim_handle` is the new sentinel.
- `test_watch_fps_restart_uses_new_fps` — visible overlay at 20 fps (mock
  `_anim_handle` is set); `getattr(self.app, "_anim_clock", None)` is patched
  to return `None` so `_start_anim` takes the `set_interval` fallback path;
  `watch_fps(40)` called; asserts `set_interval` was called with `1/40` as the
  first positional argument.

---

## ANIM-TIMER-4 — Replace `set_timer(N, lambda: None)` no-ops with correct callbacks

### Problem

Two timer calls schedule a no-op lambda and produce no side effect:

**Site 1** — `anim_config_panel.py:573`  
`AnimConfigPanel._do_save` attempts to auto-clear the "✓ Saved to config" hint
after 2 s:

```python
self.app.query_one(HintBar).hint = "✓ Saved to config"
self.app.set_timer(2.0, lambda: None)   # intended: clear hint after 2 s
```

The hint sits on screen until overwritten by unrelated events. There is no
reactive watcher on `HintBar.hint` that clears it.

**Site 2** — `widgets/anim_config_panel.py:797`  
`AnimGalleryOverlay.action_preview` force-shows the overlay and intends to
auto-revert after 5 s:

```python
ov.show(cfg)
self.app.set_timer(5.0, lambda: None)   # intended: revert overlay after 5 s
```

The overlay remains visible until the user manually dismisses it.

### Fix

**Site 1** — clear hint text after 2 s:

```python
hint_bar = self.app.query_one(HintBar)
hint_bar.hint = "✓ Saved to config"

def _clear_hint() -> None:
    try:
        self.app.query_one(HintBar).hint = ""
    except NoMatches:
        pass  # hint bar removed before timer fired; skip

self.app.set_timer(2.0, _clear_hint)
```

The call site is inside an outer `except Exception: pass` block (lines
570–576). That outer swallow must gain an explicit comment per project
exception rules:

```python
    except Exception:
        pass  # HintBar absent (e.g. minimal test harness); hint update skipped
```

**Site 2** — revert overlay to its pre-preview config. Replace the entire
`try:` block body of `action_preview` (lines 789–797) with the following
(retaining the outer `except` clause unchanged):

```python
import hermes_cli.tui.drawbraille_overlay as _dbo
key = self._engine_list[self._focus_idx]
ov = self.app.query_one(DrawbrailleOverlay)
pre_cfg = _dbo._overlay_config()   # snapshot BEFORE mutation (for revert)
cfg = _dbo._overlay_config()       # separate object used for preview
cfg.enabled = True
cfg.animation = key
ov.animation = key
ov.show(cfg)                       # show preview engine

def _revert() -> None:
    try:
        ov2 = self.app.query_one(DrawbrailleOverlay)
        if pre_cfg.enabled:
            ov2.show(pre_cfg)
        else:
            ov2.hide(pre_cfg)
    except NoMatches:
        pass  # overlay already gone; skip silently

self.app.set_timer(5.0, _revert)
```

`_overlay_config()` returns a new object each call, so `pre_cfg` and `cfg` are
independent. The `_revert` closure captures `pre_cfg`; if the overlay unmounts
before the timer fires, `NoMatches` is swallowed (correct: nothing to revert).

Note: the entire `action_preview` body is inside `except (NoMatches, Exception):
pass` (line 798). That outer swallow must gain an explicit comment per project
exception rules:

```python
    except (NoMatches, Exception):
        pass  # overlay absent or app not ready; preview is best-effort
```

### Behavior table

| Site | Before | After |
|---|---|---|
| Save hint | stays forever | clears after 2 s |
| Gallery preview | overlay stays after preview | reverts to pre-preview config after 5 s |

### Tests (3)

- `test_do_save_hint_cleared_after_timer` — mocks `app.query_one(HintBar)`;
  calls `_do_save`; captures the callback passed to `set_timer`; calls the
  callback; asserts `HintBar.hint` was set to `""`.
- `test_action_preview_reverts_after_timer` — mocks overlay and `_overlay_config`;
  calls `action_preview`; captures the revert callback; calls it; asserts
  `ov.show` or `ov.hide` was called with `pre_cfg`.
- `test_action_preview_revert_noop_when_overlay_unmounted` — revert callback
  fires after `query_one` raises `NoMatches`; asserts no exception propagates.

---

## Implementation order

1. ANIM-TIMER-2 first — `on_mount` changes in `_GalleryPreview` must precede ANIM-TIMER-1 so the `_params` field is present when the unmount test reads it.
2. ANIM-TIMER-1 — add `on_unmount` to both widgets.
3. ANIM-TIMER-3 — independent; touches `drawbraille_overlay.py` only.
4. ANIM-TIMER-4 — independent; two isolated timer call sites.

---

## Test file layout

```python
# tests/tui/test_anim_timer_lifecycle.py

class TestAnimTimer1TimerLeak:       # 3 tests
class TestAnimTimer2ParamsPersist:   # 4 tests
class TestAnimTimer3WatchFps:        # 3 tests
class TestAnimTimer4NoOpTimers:      # 3 tests
# Total: 13 tests
```

No full Textual pilot required. `_GalleryPreview` and `AnimConfigPanel` are
tested with minimal widget stubs. `DrawbrailleOverlay` timer restart tested by
mocking `_start_anim` / `_stop_anim` and inspecting `_anim_handle`.
