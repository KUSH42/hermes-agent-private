# TAUD-2 — Widget / Banner Lifecycle Teardown Races Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** CORE-2, WID-1, WID-2, WID-13
**Test file:** `tests/tui/test_widget_lifecycle_teardown.py`
**Estimated tests:** 11

---

## Summary

Four distinct lifecycle teardown races where a widget/timer is mutated without guarding against the "already detached" branch. Each is reproducible with a `Pilot.run_test` mounted-then-removed sequence. The fix pattern is uniform: wrap `remove()`/`stop()`/`call_from_thread` in narrow try/except with `_log.debug(exc_info=True)`, or eliminate the timer leak at the call site.

Note: WID-3 (`HistorySearchOverlay` / `KeymapOverlay` stale focus restore) was dropped from scope after audit. The `ModalOverlayMixin._restore_focus_to()` method in `hermes_cli/tui/overlays/_modal_mixin.py` already handles stale `_focus_caller` references via an `is_mounted` check and falls back to `query_one(HermesInput)`. No production change is needed there.

---

## CORE-2 — `_dismiss_turn_warning_banner` raw `.remove()` unguarded

### Problem

`app.py:1668-1673`. `_dismiss_turn_warning_banner` calls `self._turn_warning_banner.remove()` with no exception guard. The method is called from:

- `watch_turn_tokens_out` (watcher — a raise here bubbles out of the watcher and is swallowed at line 1656 by its own `except Exception` wrapper, but the `_turn_warning_banner` ref is left non-None, causing a double-remove risk on the next call)
- `_lc_dismiss_turn_warning_banner` (lifecycle callback registered at line 1561 — a raise here propagates into the event loop)

The sister guard in `_lc_dismiss_turn_warning_banner` (lines 1708-1713) wraps guardrail banner `remove()` calls in try/except but the primary banner path at lines 1671-1672 does not.

### Fix

Replace `_dismiss_turn_warning_banner` (`app.py:1668-1673`) with:

```python
def _dismiss_turn_warning_banner(self, *, byte_arrival: bool = False) -> None:
    if byte_arrival:
        self._banner_dismissed_this_turn = True  # permanent debounce for this turn
    banner = self._turn_warning_banner
    if banner is None:
        return
    try:
        banner.remove()
    except Exception:
        _log.debug("turn warning banner already detached", exc_info=True)
    finally:
        self._turn_warning_banner = None
```

The `byte_arrival` parameter and `_banner_dismissed_this_turn` branch are preserved unchanged. The only structural change is wrapping `banner.remove()` in try/except/finally so the ref is cleared even when `remove()` raises.

No imports added or removed.

### Behavior table

| State | `byte_arrival` | `_turn_warning_banner` | Expected |
|-------|---------------|------------------------|----------|
| Normal dismiss | False | widget (mounted) | `remove()` called; ref cleared |
| Race: already detached | False | widget (detached) | exception swallowed; ref cleared |
| Called twice | False | None (cleared by first call) | early-return; no-op |
| Mid-turn byte | True | widget (mounted) | `_banner_dismissed_this_turn=True`; `remove()` called; ref cleared |

### Tests (2)

- `test_dismiss_already_detached_banner_no_raise` — patch `banner.remove()` to raise `Exception`; call `_dismiss_turn_warning_banner(byte_arrival=False)`; assert no exception escapes and `self._turn_warning_banner is None` after.
- `test_dismiss_byte_arrival_sets_flag_even_on_exception` — patch `banner.remove()` to raise `Exception`; call `_dismiss_turn_warning_banner(byte_arrival=True)`; assert `_banner_dismissed_this_turn is True` (flag set before `remove()` is attempted) and `_turn_warning_banner is None` (ref cleared by `finally` despite exception).

---

## WID-1 — `status_bar.set_timer` leak

### Problem

`widgets/status_bar.py:775` and `781`. `_on_model_change` and `_on_cwd_change` each call `self.set_timer(2.1, self.refresh)` and discard the handle. Rapid changes spawn N parallel timers; unmounting within 2.1s leaves timers that fire on a detached widget.

Both methods (`_on_model_change` at line 771, `_on_cwd_change` at line 777) share the same shape. `_model_changed_at` and `_cwd_changed_at` are already stored as instance floats (set at `__init__` lines 692, 695); `render()` already reads them via `_model_age`/`_cwd_age` (lines 892, 899).

### Fix

**Preferred** — eliminate both `set_timer` calls; compute dim state in `render()` instead.

In `_on_model_change` (`status_bar.py:771-775`) delete the `self.set_timer(2.1, self.refresh)` call (line 775). In `_on_cwd_change` (`status_bar.py:777-781`) delete the `self.set_timer(2.1, self.refresh)` call (line 781). The `_model_changed_at` / `_cwd_changed_at` timestamps are already used by `render()` to compute dim age — no render logic changes needed.

Result after fix:

```python
def _on_model_change(self, _model: str = "") -> None:
    """S1-C: record the time of the most recent model change."""
    self._model_changed_at = _time.monotonic()
    self.refresh()

def _on_cwd_change(self, _cwd: str = "") -> None:
    """CWD-4: record the time of the most recent CWD change."""
    self._cwd_changed_at = _time.monotonic()
    self.refresh()
```

**Note on dim behavior:** After this change the status bar no longer auto-refreshes at 2.1 s to show the dimmed state — it shows the fresh (undimmed) state until some other event triggers `refresh()`. This is acceptable because: (a) the dim is purely cosmetic, (b) the widget refreshes on every model/cwd change, and (c) a 2.1 s stale label is a minor UX cost versus a guaranteed timer leak. If the 2.1 s dim transition is required in future, a single cancellable handle approach (see Fallback below) is the correct fix rather than fire-and-forget timers.

**Fallback** (if the 2.1 s visual transition is required): add a cancellable handle. Add `self._dim_timer: Any = None` to `StatusBar.__init__`. In both `_on_model_change` and `_on_cwd_change`:

```python
if self._dim_timer is not None:
    self._dim_timer.stop()
self._dim_timer = self.set_timer(2.1, self._on_dim_timer)

def _on_dim_timer(self) -> None:
    self._dim_timer = None
    self.refresh()
```

Import: `from typing import Any` already present. `_dim_timer` type annotation: `Any` (compatible with Textual's `Timer` return type).

### Tests (3)

- `test_status_bar_no_orphan_timer_on_unmount` — call `_on_model_change`, verify `set_timer` is not called (preferred path) or that any handle is cancelled before unmount (fallback path); mount/unmount sequence produces no post-unmount callbacks.
- `test_status_bar_rapid_model_changes_single_timer` — call `_on_model_change` five times; assert `set_timer` called at most once (fallback) or zero times (preferred).
- `test_status_bar_dims_after_2_1s` — call `_on_model_change`; if preferred path: render immediately shows fresh state; if fallback path: advance mock time 2.5 s; assert `refresh()` called after dim timer fires.

---

## WID-2 — TooltipMixin teardown race

### Problem

`hermes_cli/tui/tooltip.py`.

- **Line 57-58** (`on_mouse_enter`): `self._tooltip_timer.stop()` called with no exception guard. If the timer was already cancelled by Textual internals, `stop()` may raise.
- **Line 65** (`on_mouse_leave`): same — `self._tooltip_timer.stop()` unguarded.
- **Lines 88-89** (`_dismiss_tooltip`): TOCTOU — checks `is_mounted` then calls `remove()`, but widget can detach between check and call.
- **No `on_unmount` hook**: if the host widget is removed from the DOM while a tooltip is showing, the tooltip widget (mounted on the screen) is orphaned.

### Fix

Replace `on_mouse_enter`, `on_mouse_leave`, and `_dismiss_tooltip` in `TooltipMixin` (`tooltip.py:54-90`), and add the new `on_unmount` method after `_dismiss_tooltip`:

```python
def on_mouse_enter(self, _event: Any) -> None:
    if not self._tooltip_text:
        return
    if self._tooltip_timer is not None:
        try:
            self._tooltip_timer.stop()
        except Exception:
            _log.debug("tooltip timer already stopped (enter)", exc_info=True)
        self._tooltip_timer = None
    self._tooltip_timer = self.set_timer(  # type: ignore[attr-defined]
        self._TOOLTIP_DELAY, self._show_tooltip
    )

def on_mouse_leave(self, _event: Any) -> None:
    if self._tooltip_timer is not None:
        try:
            self._tooltip_timer.stop()
        except Exception:
            _log.debug("tooltip timer already stopped (leave)", exc_info=True)
        self._tooltip_timer = None
    self._dismiss_tooltip()

def _dismiss_tooltip(self) -> None:
    if self._tooltip_widget is not None:
        try:
            self._tooltip_widget.remove()
        except Exception:
            _log.debug("tooltip widget already detached", exc_info=True)
        self._tooltip_widget = None

def on_unmount(self) -> None:
    """Clean up tooltip when host widget is removed from DOM."""
    self._dismiss_tooltip()
```

**MRO note:** `TooltipMixin.on_unmount` does NOT call `super().on_unmount()`. Textual's event dispatch walks the full MRO and calls each `on_unmount` independently — calling `super()` from the mixin would double-dispatch to the same host. The mixin's `on_unmount` only needs to clean up tooltip state. If the host widget also defines `on_unmount`, both will fire independently via Textual's dispatch.

No imports added or removed (`_log` already defined at line 10).

### Tests (4)

- `test_tooltip_timer_stop_on_enter_swallows_exception` — patch timer `stop()` to raise; call `on_mouse_enter`; assert no exception escapes and `_tooltip_timer` is replaced (new timer set).
- `test_tooltip_timer_stop_on_leave_swallows_exception` — patch timer `stop()` to raise; call `on_mouse_leave`; assert no exception escapes and `_tooltip_timer` is None.
- `test_tooltip_widget_remove_swallows_exception` — patch `_tooltip_widget.remove()` to raise; call `_dismiss_tooltip`; assert no exception escapes and `_tooltip_widget is None`.
- `test_tooltip_cleanup_on_host_unmount` — create host widget with `_tooltip_widget` set to a mock; call `on_unmount`; assert `_tooltip_widget.remove()` called and `_tooltip_widget is None`.

---

## WID-13 — `tte_widget.call_from_thread` in finally

### Problem

`widgets/tte_widget.py:90-92`. The `finally` block in `_run_animation` (a `@work(thread=True)` worker) contains:

```python
finally:
    if self.is_mounted:
        self.app.call_from_thread(self.remove_class, "active")
```

The `is_mounted` check and the `call_from_thread` call are not atomic. If the app event loop is shutting down between these two lines, `call_from_thread` raises `RuntimeError`. Because this is a worker thread `finally`, the exception is invisible to the event loop and produces a confusing traceback in logs.

### Fix

Replace the `finally` block at `tte_widget.py:90-92`:

```python
finally:
    if self.is_mounted:
        try:
            self.app.call_from_thread(self.remove_class, "active")
        except Exception:
            _log.debug("tte active-class cleanup failed", exc_info=True)
    if done_event is not None:
        done_event.set()
```

Lines 93-94 (`if done_event is not None: done_event.set()`) are preserved unchanged inside the `finally` block.

No imports added or removed (`_log` already defined at line 15).

### Tests (2)

- `test_tte_finally_swallows_call_from_thread_failure` — patch `self.app.call_from_thread` to raise `RuntimeError`; set `is_mounted=True`; run `_run_animation` to completion; assert no traceback propagates out of the worker and `done_event.set()` is still called.
- `test_tte_finally_skips_when_unmounted` — set `is_mounted=False`; assert `call_from_thread` is not invoked.

---

## Implementation order

1. **CORE-2** first — single-file change to `app.py`; no dependencies.
2. **WID-13** second — single-file change to `tte_widget.py`; no dependencies.
3. **WID-1** third — two-line deletion in `status_bar.py`; confirm render-time dim behavior acceptable before merging.
4. **WID-2** last — touches 4 methods in `tooltip.py`; review MRO note before merging.

---

## Test file layout

```python
# tests/tui/test_widget_lifecycle_teardown.py

class TestCore2DismissBanner:       # 2 tests  (test_dismiss_already_detached_banner_no_raise, test_dismiss_byte_arrival_sets_flag_even_on_exception)
    ...

class TestWid1StatusBarTimer:       # 3 tests
    ...

class TestWid2TooltipMixin:         # 4 tests
    ...

class TestWid13TteFinally:          # 2 tests
    ...

# Total: 11 tests
```

All tests use `types.SimpleNamespace` / targeted mocks. Tests for `TooltipMixin` instantiate the mixin directly with a minimal host stub — no full app run required. `TestWid13TteFinally` patches `call_from_thread` on a stub app object; no `run_test` needed.

**Note:** Estimated tests revised from 14 to 11 after WID-3 dropped from scope and WID-2 test count corrected.
