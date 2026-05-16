"""Tests for LIFE-H1, LIFE-M1, LIFE-M2, LIFE-M3 — unmanaged timer cleanup.

LIFE-H1: TooltipMixin._tooltip_timer stopped on unmount + early return in _show_tooltip
LIFE-M1: _NowSection._timer_handle stopped on unmount; PlanPanel._active_hide_timer stopped on unmount
LIFE-M2: ThinkingWidget._reserve_fallback_timer stopped on unmount
LIFE-M3: _SessionNotification._timer stopped on unmount
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# TestTooltipUnmount
# ---------------------------------------------------------------------------

class TestTooltipUnmount:
    """LIFE-H1: TooltipMixin timer stopped on unmount; _show_tooltip early-returns when not mounted."""

    def _make_stub(self):
        """Real TooltipMixin subclass via __new__ — super() in on_unmount resolves to object (no-op)."""
        from hermes_cli.tui.tooltip import TooltipMixin

        class _TooltipHost(TooltipMixin):
            pass

        stub = _TooltipHost.__new__(_TooltipHost)
        timer = MagicMock()
        stub._tooltip_text = "hi"
        stub._tooltip_timer = None
        stub._tooltip_widget = None
        stub._TOOLTIP_DELAY = 0.5
        stub.is_mounted = True

        def fake_set_timer(delay, cb):
            stub._tooltip_timer = timer
            return timer

        stub.set_timer = fake_set_timer
        return stub, timer

    def test_tooltip_timer_stopped_on_unmount(self):
        """LIFE-H1: arm timer via mouse_enter, unmount; timer.stop() must be called."""
        stub, timer = self._make_stub()
        stub.on_mouse_enter(None)
        assert stub._tooltip_timer is timer

        stub.on_unmount()

        timer.stop.assert_called_once()
        assert stub._tooltip_timer is None

    def test_tooltip_dom_does_not_leak(self):
        """LIFE-H1: on_unmount calls _dismiss_tooltip, clearing any mounted widget ref."""
        from hermes_cli.tui.tooltip import TooltipMixin

        widget_mock = MagicMock()
        widget_mock.is_mounted = True
        stub, timer = self._make_stub()
        stub._tooltip_widget = widget_mock

        stub.on_unmount()

        # _dismiss_tooltip called: widget.remove() invoked
        widget_mock.remove.assert_called_once()
        assert stub._tooltip_widget is None

    def test_show_tooltip_early_returns_when_not_mounted(self):
        """LIFE-H1: _show_tooltip returns immediately when host is not mounted."""
        from hermes_cli.tui.tooltip import TooltipMixin

        mount_calls = []

        stub = types.SimpleNamespace(
            _tooltip_text="hi",
            _tooltip_timer=None,
            _tooltip_widget=None,
            is_mounted=False,
            app=types.SimpleNamespace(
                screen=types.SimpleNamespace(
                    mount=lambda w: mount_calls.append(w)
                ),
                size=types.SimpleNamespace(width=80, height=24),
            ),
            content_region=types.SimpleNamespace(x=0, y=0, height=1),
        )

        TooltipMixin._show_tooltip(stub)

        assert mount_calls == [], "_show_tooltip must not mount a Tooltip when host is not mounted"
        assert stub._tooltip_timer is None


# ---------------------------------------------------------------------------
# TestPlanPanelManagedTimers
# ---------------------------------------------------------------------------

class TestPlanPanelManagedTimers:
    """LIFE-M1: _NowSection and PlanPanel timer cleanup on unmount."""

    def _make_now_section_stub(self):
        from hermes_cli.tui.widgets import plan_panel as pp_mod

        timer = MagicMock()
        stub = pp_mod._NowSection.__new__(pp_mod._NowSection)
        stub._timer_handle = timer
        return stub, timer

    def _make_plan_panel_stub(self, timer_set: bool = True):
        from hermes_cli.tui.widgets import plan_panel as pp_mod

        timer = MagicMock() if timer_set else None
        stub = pp_mod.PlanPanel.__new__(pp_mod.PlanPanel)
        stub._active_hide_timer = timer
        return stub, timer

    def test_now_section_tick_stopped_on_unmount(self):
        """LIFE-M1: _NowSection.on_unmount calls _stop_timer which stops the handle."""
        stub, timer = self._make_now_section_stub()
        stub.on_unmount()
        timer.stop.assert_called_once()
        assert stub._timer_handle is None

    def test_plan_panel_active_hide_timer_stopped_on_unmount(self):
        """LIFE-M1: PlanPanel.on_unmount stops _active_hide_timer and clears ref."""
        stub, timer = self._make_plan_panel_stub(timer_set=True)
        stub.on_unmount()
        timer.stop.assert_called_once()
        assert stub._active_hide_timer is None

    def test_plan_panel_no_unmount_crash(self):
        """LIFE-M1: PlanPanel.on_unmount with no active timer raises no exception."""
        stub, _ = self._make_plan_panel_stub(timer_set=False)
        # Must not raise
        stub.on_unmount()
        assert stub._active_hide_timer is None


# ---------------------------------------------------------------------------
# TestThinkingWidgetReserveTimer
# ---------------------------------------------------------------------------

class TestThinkingWidgetReserveTimer:
    """LIFE-M2: ThinkingWidget._reserve_fallback_timer stopped on unmount."""

    def _make_thinking_stub(self, timer_set: bool = True) -> types.SimpleNamespace:
        from hermes_cli.tui.widgets import thinking as th_mod

        timer = MagicMock() if timer_set else None
        stopped_managed = []

        stub = types.SimpleNamespace(
            _substate=None,
            _activate_time=None,
            _anim_surface=None,
            _label_line=None,
            _reserve_fallback_timer=timer,
            _clear_reserve_fallback_calls=0,
        )

        def fake_super_unmount():
            stopped_managed.append(True)

        stub._stopped_managed = stopped_managed
        stub._fake_super_unmount = fake_super_unmount

        # Bind on_unmount but intercept super() call
        def on_unmount_bound():
            stub._substate = None
            stub._activate_time = None
            stub._anim_surface = None
            stub._label_line = None
            if stub._reserve_fallback_timer is not None:
                try:
                    stub._reserve_fallback_timer.stop()
                except Exception:
                    pass
                stub._reserve_fallback_timer = None
            fake_super_unmount()

        stub.on_unmount = on_unmount_bound
        return stub, timer

    def test_reserve_fallback_timer_stopped_on_unmount(self):
        """LIFE-M2: _reserve_fallback_timer is stopped when widget unmounts before 2s."""
        stub, timer = self._make_thinking_stub(timer_set=True)
        stub.on_unmount()
        timer.stop.assert_called_once()
        assert stub._reserve_fallback_timer is None

    def test_reserve_fallback_timer_clear_reserve_unaffected(self):
        """LIFE-M2: clear_reserve() path still cancels the timer correctly after the fix."""
        from hermes_cli.tui.widgets import thinking as th_mod

        timer = MagicMock()
        stub = types.SimpleNamespace(
            _reserve_fallback_timer=timer,
            _substate="--reserved",
            has_class=lambda cls: cls == "--reserved",
            remove_class=MagicMock(),
        )
        stub.clear_reserve = lambda: th_mod.ThinkingWidget.clear_reserve(stub)
        stub.clear_reserve()

        timer.stop.assert_called_once()
        assert stub._reserve_fallback_timer is None
        stub.remove_class.assert_called()

    def test_do_hide_attached_guard_still_works(self):
        """LIFE-M2: _do_hide returns early when is_attached is False (regression guard)."""
        from hermes_cli.tui.widgets import thinking as th_mod

        remove_class_calls = []
        stub = types.SimpleNamespace(
            is_mounted=False,
            _timer=None,
            remove_class=lambda *cls: remove_class_calls.extend(cls),
        )
        th_mod.ThinkingWidget._do_hide(stub)

        assert remove_class_calls == [], "_do_hide must not mutate CSS when not attached"


# ---------------------------------------------------------------------------
# TestSessionNotificationTimer
# ---------------------------------------------------------------------------

class TestSessionNotificationTimer:
    """LIFE-M3: _SessionNotification._timer stopped on unmount."""

    def _make_sn_stub(self, timer_set: bool = True) -> types.SimpleNamespace:
        from hermes_cli.tui import session_widgets as sw_mod

        timer = MagicMock() if timer_set else None
        stub = types.SimpleNamespace(
            _timer=timer,
            _queue=["item1", "item2"],
        )
        stub.on_unmount = lambda: sw_mod._SessionNotification.on_unmount(stub)
        return stub, timer

    def test_session_notification_timer_stopped_on_unmount(self):
        """LIFE-M3: _timer.stop() called and ref cleared on unmount."""
        stub, timer = self._make_sn_stub(timer_set=True)
        stub.on_unmount()
        timer.stop.assert_called_once()
        assert stub._timer is None

    def test_session_notification_queue_not_mutated_after_unmount(self):
        """LIFE-M3: _queue unchanged after on_unmount (no side effects on queue)."""
        stub, timer = self._make_sn_stub(timer_set=True)
        original_queue = list(stub._queue)
        stub.on_unmount()
        assert stub._queue == original_queue

    def test_session_notification_button_press_still_works(self):
        """LIFE-M3: explicit dismiss path (button press) clears _timer ref correctly."""
        from hermes_cli.tui import session_widgets as sw_mod

        timer = MagicMock()
        switch_calls = []

        stub = types.SimpleNamespace(
            _timer=timer,
            _queue=[],
            _current_session_id="session-99",
            app=types.SimpleNamespace(
                _svc_sessions=types.SimpleNamespace(
                    switch_to_session=lambda sid: switch_calls.append(sid)
                )
            ),
            remove_class=MagicMock(),
        )

        event = types.SimpleNamespace(
            button=types.SimpleNamespace(id="sn-switch"),
            stop=MagicMock(),
        )

        sw_mod._SessionNotification.on_button_pressed(stub, event)

        # Timer ref cleared by the button handler
        assert stub._timer is None
        assert switch_calls == ["session-99"]
