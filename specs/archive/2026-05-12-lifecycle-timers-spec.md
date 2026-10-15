# Widget lifecycle — unmanaged timers spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** LIFE-H1, LIFE-M1, LIFE-M2, LIFE-M3
**Test file:** `tests/tui/test_lifecycle_timers_round2.py`
**Estimated tests:** 12

---

## Summary

TAUD-2 introduced `ManagedTimerMixin` to prevent timer-on-detached-widget races. Five sites still bypass it: `TooltipMixin._tooltip_timer`, `PlanPanel._active_hide_timer`, `_NowSection._tick` interval, `ThinkingWidget._reserve_fallback_timer`, `_SessionNotification._timer`. All five fire callbacks on widgets that may have been unmounted, producing debug-swallowed errors or DOM-leak symptoms (tooltips orphaned on screen layer; queue mutation on detached _SessionNotification).

---

## LIFE-H1 — TooltipMixin timer not stopped on unmount

### Problem

`hermes_cli/tui/tooltip.py:102-104`:
```python
def on_unmount(self) -> None:
    self._dismiss_tooltip()
```

`_tooltip_timer` is created via `self.set_timer(0.5, ...)` on `on_mouse_enter` and never stopped on unmount. Symptom: hover → host removed → 0.5s later `_show_tooltip` fires on detached widget, `self.app.screen.mount(t)` succeeds but the tooltip is never removed (host's `on_mouse_leave` never fires). DOM leak.

### Fix

```python
def on_unmount(self) -> None:
    if self._tooltip_timer is not None:
        try:
            self._tooltip_timer.stop()
        except Exception:
            _log.debug("tooltip timer stop on unmount", exc_info=True)
        self._tooltip_timer = None
    self._dismiss_tooltip()
```

Plus: in `_show_tooltip`, add an early-return if the host widget is not mounted:
```python
def _show_tooltip(self) -> None:
    self._tooltip_timer = None
    if not self.is_mounted:  # type: ignore[attr-defined]
        return
    if self._tooltip_widget is not None and self._tooltip_widget.is_mounted:
        return
    ...
```
Note: `_show_tooltip` already guards against re-mounting a live `_tooltip_widget` (line 78). The new guard is for the host widget itself.

### Caller audit

Six classes use `TooltipMixin`: `_ArtifactButton`, `ToolHeader`, `OmissionBar`, `_CopyBtn`, `SeekBar`, `InlineThumbnail`. Of these:

- `SeekBar` (`widgets/media.py:266`) has its own `on_unmount` that does **not** call `super().on_unmount()` — the mixin's `on_unmount` is already silently skipped. This is a pre-existing gap not introduced by this spec; it is out of scope here. A follow-up should add `super().on_unmount()` to `SeekBar.on_unmount` and `InlineThumbnail.on_unmount`.
- All other consumers have no `on_unmount` or call `super()`; the mixin's `on_unmount` reaches them correctly via MRO.

### Tests (3)

- `test_tooltip_timer_stopped_on_unmount` — arm timer via mouse_enter, unmount host, advance time; assert `_show_tooltip` not called.
- `test_tooltip_dom_does_not_leak` — same scenario; assert `app.screen.query(Tooltip)` is empty.
- `test_show_tooltip_early_returns_when_not_mounted` — call `_show_tooltip` directly with `is_mounted=False`; assert no mount call.

---

## LIFE-M1 — PlanPanel + _NowSection unmanaged

### Problem

`hermes_cli/tui/widgets/plan_panel.py:199` — `_NowSection._ensure_timer` calls `self.set_interval(2.0, self._tick)` and stores the handle in `_timer_handle`. `_NowSection` has a `_stop_timer()` helper that stops it, but there is no `on_unmount` that calls `_stop_timer()`. If the widget is removed while a call is active, `_tick` fires on a detached widget.

`hermes_cli/tui/widgets/plan_panel.py:632` — `PlanPanel._on_planned_calls_changed` schedules `self._active_hide_timer = self.set_timer(3.0, self._do_hide_active)` when the plan becomes empty. `PlanPanel` has no `on_unmount`. With v2 layout's collapsible `pane-left`, `PlanPanel` can be removed mid-streaming → `_do_hide_active` fires on a detached widget.

### Fix

**_NowSection**: add `on_unmount` calling `self._stop_timer()`:
```python
def on_unmount(self) -> None:
    self._stop_timer()
```

**PlanPanel**: add `on_unmount` stopping `_active_hide_timer`:
```python
def on_unmount(self) -> None:
    if self._active_hide_timer is not None:
        try:
            self._active_hide_timer.stop()
        except Exception:
            _log.debug("PlanPanel: active_hide_timer stop on unmount", exc_info=True)
        self._active_hide_timer = None
```

Note: `ManagedTimerMixin` is not required since both classes already have (or will have) explicit `on_unmount` stop logic; the mixin would add value if future timers are added, but is not the minimal fix.

### Tests (3)

- `test_now_section_tick_stopped_on_unmount` — mount, unmount; assert no callback after unmount.
- `test_plan_panel_active_hide_timer_stopped_on_unmount` — trigger `_on_planned_calls_changed` with empty calls, unmount within 3s; assert `_do_hide_active` not called on detached widget.
- `test_plan_panel_no_unmount_crash` — unmount with no active timer; assert no exception raised.

---

## LIFE-M2 — ThinkingWidget._reserve_fallback_timer

### Problem

`ThinkingWidget` already extends `ManagedTimerMixin` (line 387). However, two timers bypass the mixin's tracked set:

1. `hermes_cli/tui/widgets/thinking.py:861` — `_do_hide` fires 150ms after `deactivate()`, and schedules:
   ```python
   self._reserve_fallback_timer = self.set_timer(2.0, self._clear_reserve_fallback)
   ```
   This is NOT passed through `_register_timer`. If the widget is unmounted within the 2s window, `_clear_reserve_fallback` fires on a detached widget and calls `remove_class`, producing a warning. `ThinkingWidget.on_unmount` calls `super().on_unmount()` → `_stop_all_managed()`, but since this timer is not in the managed set it is not stopped.

2. `hermes_cli/tui/widgets/thinking.py:827` — `deactivate()` calls `_stop_all_managed()` (line 821) then:
   ```python
   self.set_timer(0.15, self._do_hide)
   ```
   `_do_hide` already has an `is_attached` guard (line 830), so this timer is low-risk. Wrapping it in `_register_timer` after `_stop_all_managed()` would not help (the managed list is cleared by `_stop_all_managed`). No change required for this timer.

### Fix

Stop `_reserve_fallback_timer` explicitly in `ThinkingWidget.on_unmount`, before calling `super()`:

```python
def on_unmount(self) -> None:
    self._substate = None
    self._activate_time = None
    self._anim_surface = None
    self._label_line = None
    if self._reserve_fallback_timer is not None:
        try:
            self._reserve_fallback_timer.stop()
        except Exception:
            _log.debug("ThinkingWidget: reserve_fallback_timer stop on unmount", exc_info=True)
        self._reserve_fallback_timer = None
    super().on_unmount()  # ManagedTimerMixin.on_unmount → _stop_all_managed
```

No change needed for the 0.15s `set_timer` in `deactivate()` (guarded by `is_attached` in `_do_hide`).

### Tests (3)

- `test_reserve_fallback_timer_stopped_on_unmount` — call `_do_hide` to schedule reserve, then unmount within 2s; assert `_clear_reserve_fallback` not called.
- `test_reserve_fallback_timer_clear_reserve_unaffected` — verify `clear_reserve()` still cancels the timer correctly after the fix.
- `test_do_hide_attached_guard_still_works` — verify `_do_hide` with `is_attached=False` skips the body (existing guard regression).

---

## LIFE-M3 — _SessionNotification 5s _timer

### Problem

`hermes_cli/tui/session_widgets.py:322`:
```python
self._timer = self.set_timer(5.0, self._auto_dismiss)
```

No `on_unmount`. Widget removal mid-window → `_auto_dismiss` mutates queue on detached widget.

### Fix

Add `on_unmount` to `_SessionNotification` (explicit stop; `ManagedTimerMixin` not required since only one timer exists):

```python
def on_unmount(self) -> None:
    if self._timer is not None:
        try:
            self._timer.stop()
        except Exception:
            _log.debug("_SessionNotification: timer stop on unmount", exc_info=True)
        self._timer = None
```

`_log` is already defined at module level in `session_widgets.py` (line 13).

### Tests (3)

- `test_session_notification_timer_stopped_on_unmount` — assert callback not fired after unmount.
- `test_session_notification_queue_not_mutated_after_unmount` — assert `_queue` length unchanged.
- `test_session_notification_button_press_still_works` — regression: explicit dismiss path unaffected.

---

## Implementation order

1. LIFE-H1 — highest user impact (DOM leak).
2. LIFE-M1, M2, M3 — independent; can be parallelised.

Optional: add an invariant gate (ILTIMER-1) that AST-walks widget classes and flags `set_timer`/`set_interval` calls outside `_register_timer` / `ManagedTimerMixin`.

---

## Test file layout

```python
# tests/tui/test_lifecycle_timers_round2.py

class TestTooltipUnmount: ...                    # 3 tests
class TestPlanPanelManagedTimers: ...            # 3 tests
class TestThinkingWidgetReserveTimer: ...        # 3 tests
class TestSessionNotificationTimer: ...          # 3 tests
# Total: 12 tests
```

All tests use `types.SimpleNamespace` / targeted mocks. No full app runs unless the widget requires a mounted DOM.
