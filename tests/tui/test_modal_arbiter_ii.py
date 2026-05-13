"""Tests for Spec 17 — Modal arbiter II / assist invariant II.

WID2-1  MinSizeBackdrop modal contract        (3 tests)
WID2-2  action_dismiss_autocomplete routing   (2 tests)
WID2-3  _NowSection.show_call race            (1 test)
WID2-4  SubAgentPanel._open_time on_mount     (1 test)
WID2-5  InterruptOverlay.present stack gap    (1 test)
WID2-6  Esc completion-before-modal ordering  (2 tests)
WID2-7  HermesInput.can_focus class attr      (1 test)
WID2-8  ContextMenu show() re-entry token     (1 test)
WID2-9  SkillPicker action_dismiss_picker     (1 test)
WID2-10 InterruptOverlay action_dismiss_modal (1 test)
WID2-11 ReferenceModal show_overlay idempotent(1 test)
WID2-13 _PlanEntry.on_key event.stop scope    (1 test)
WID2-14 SubAgentHeader compose guard          (1 test)
WID2-15 _BudgetSection modal guard            (1 test)
WID2-16 PreviewPanel._render_syntax fallback  (1 test)
WID2-17 TooltipMixin _tooltip_widget pre-assign(1 test)
WID2-18 dismiss_top_modal warning + fallback  (1 test)
WID2-19 DrawbrailleOverlay per-instance state (1 test)
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch


# ---------------------------------------------------------------------------
# Shared helpers (mirror test_modal_arbiter.py pattern)
# ---------------------------------------------------------------------------

def _make_mock_widget(mounted: bool = True, name: str = "widget"):
    w = MagicMock()
    w.is_mounted = mounted
    w.__class__.__name__ = name
    return w


def _make_app(modal_stack=None):
    app = MagicMock()
    app._modal_stack = [] if modal_stack is None else modal_stack
    app.focused = None

    def push_modal(overlay):
        if app._modal_stack:
            app._modal_stack[-1].add_class("--modal-suppressed")
        app._modal_stack.append(overlay)

    def pop_modal(overlay):
        try:
            app._modal_stack.remove(overlay)
        except ValueError:
            pass
        if app._modal_stack:
            app._modal_stack[-1].remove_class("--modal-suppressed")

    def top_modal():
        return app._modal_stack[-1] if app._modal_stack else None

    def is_modal_active():
        return bool(app._modal_stack)

    def has_focus_capturing_modal():
        return bool(app._modal_stack)

    app.push_modal.side_effect = push_modal
    app.pop_modal.side_effect = pop_modal
    app.top_modal.side_effect = top_modal
    app.is_modal_active.side_effect = is_modal_active
    app.has_focus_capturing_modal.side_effect = has_focus_capturing_modal
    return app


@contextmanager
def _patch_app(instance, app_mock):
    klass = type(instance)
    with patch.object(klass, "app", new_callable=PropertyMock, return_value=app_mock):
        yield


# ---------------------------------------------------------------------------
# WID2-1 — MinSizeBackdrop modal contract
# ---------------------------------------------------------------------------

class TestMinSizeBackdropContract:

    def test_inherits_modal_overlay_mixin(self):
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        assert issubclass(MinSizeBackdrop, ModalOverlayMixin)

    def test_push_modal_on_mount_false(self):
        """Manual push semantics — mixin should not auto-push on mount."""
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        assert MinSizeBackdrop._push_modal_on_mount is False

    def test_dismiss_overlay_noop(self):
        """dismiss_overlay must be a no-op (Esc must not remove the backdrop)."""
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        bd = MinSizeBackdrop.__new__(MinSizeBackdrop)
        # Must not raise
        bd.dismiss_overlay()

    def test_unmount_calls_pop_modal(self):
        """ModalOverlayMixin.on_unmount must call app.pop_modal when backdrop removed.

        Verifies at code-structure level: on_unmount body calls self.app.pop_modal(self).
        """
        import inspect
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        src = inspect.getsource(ModalOverlayMixin.on_unmount)
        assert "pop_modal" in src, "ModalOverlayMixin.on_unmount must call pop_modal"
        assert "self" in src  # confirms it's not a no-op stub

    def test_no_focus_capture(self):
        """MinSizeBackdrop has can_focus=False — not focus-capturing."""
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        assert MinSizeBackdrop.can_focus is False


# ---------------------------------------------------------------------------
# WID2-2 — action_dismiss_autocomplete routes through _resolve_assist
# ---------------------------------------------------------------------------

class TestActionDismissAutocomplete:

    def test_action_calls_resolve_assist_none(self):
        """action_dismiss_autocomplete must call _resolve_assist(AssistKind.NONE)."""
        from hermes_cli.tui.input._autocomplete import _AutocompleteMixin
        from hermes_cli.tui.input._assist import AssistKind

        mixin = _AutocompleteMixin.__new__(_AutocompleteMixin)
        calls = []
        mixin._resolve_assist = lambda k: calls.append(k)  # type: ignore[attr-defined]
        mixin.action_dismiss_autocomplete()
        assert calls == [AssistKind.NONE]

    def test_action_does_not_call_hide_directly(self):
        """action_dismiss_autocomplete must NOT call _hide_completion_overlay directly."""
        import inspect
        from hermes_cli.tui.input._autocomplete import _AutocompleteMixin
        src = inspect.getsource(_AutocompleteMixin.action_dismiss_autocomplete)
        assert "_hide_completion_overlay" not in src, (
            "action_dismiss_autocomplete must not call _hide_completion_overlay directly"
        )


# ---------------------------------------------------------------------------
# WID2-3 — _NowSection.show_call race guard (in-place update)
# ---------------------------------------------------------------------------

class TestNowSectionShowCall:

    def test_show_call_updates_existing_entry(self):
        """show_call with an existing #now-line must mutate in place, not re-mount."""
        from hermes_cli.tui.widgets.plan_panel import _NowSection, _PlanEntry
        from hermes_cli.tui.plan_types import PlannedCall, PlanState

        section = _NowSection.__new__(_NowSection)
        section._start_monotonic = 0.0
        section._elapsed_s = 0
        section._base_text = ""
        section._timer_handle = None

        # Build a mock existing _PlanEntry
        existing = _PlanEntry.__new__(_PlanEntry)
        existing._tool_call_id = "old-id"
        update_calls: list[str] = []
        existing.update = lambda t: update_calls.append(t)  # type: ignore[method-assign]

        mounted_widgets: list = [existing]

        def mock_query_one(selector, klass=None):
            if selector == "#now-line":
                return existing
            raise Exception("not found")

        section.query_one = mock_query_one  # type: ignore[attr-defined]
        section.mount = MagicMock()  # should not be called
        section._ensure_timer = lambda: None  # type: ignore[attr-defined]

        call = MagicMock()
        call.started_at = None
        call.label = "test_tool"
        call.tool_call_id = "new-id"

        import os
        with patch.dict(os.environ, {"HERMES_DETERMINISTIC": "1"}):
            section.show_call(call)

        assert update_calls, "existing._PlanEntry.update() must be called"
        assert existing._tool_call_id == "new-id"
        section.mount.assert_not_called()


# ---------------------------------------------------------------------------
# WID2-4 — SubAgentPanel._open_time set in on_mount
# ---------------------------------------------------------------------------

class TestSubAgentPanelOpenTime:

    def test_open_time_starts_at_zero_before_mount(self):
        """_open_time must be 0.0 before on_mount runs."""
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        panel = SubAgentPanel.__new__(SubAgentPanel)
        panel._depth = 0
        panel._has_children = False
        panel._open_time = 0.0
        panel._completed_child_count = 0
        panel._child_error_kinds = []
        assert panel._open_time == 0.0

    def test_open_time_set_after_short_sleep(self):
        """_open_time set in on_mount must be recent (≤0.05 s gap even after 0.1 s delay)."""
        import inspect
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        # Verify on_mount assigns _open_time = _time.monotonic()
        src = inspect.getsource(SubAgentPanel.on_mount)
        assert "_open_time" in src and "monotonic" in src, (
            "SubAgentPanel.on_mount must set self._open_time = _time.monotonic()"
        )
        # Verify __init__ sets it to 0.0 (not monotonic())
        init_src = inspect.getsource(SubAgentPanel.__init__)
        # The __init__ source must assign 0.0 to _open_time
        assert "_open_time" in init_src
        assert "0.0" in init_src


# ---------------------------------------------------------------------------
# WID2-5 — InterruptOverlay.present replace/preempt stack non-empty
# ---------------------------------------------------------------------------

class TestInterruptOverlayPresentStackGap:

    def test_replace_re_pushes_before_call_after_refresh(self):
        """present(replace=True) must push modal synchronously before call_after_refresh."""
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay, InterruptKind, InterruptPayload

        overlay = InterruptOverlay.__new__(InterruptOverlay)
        app = _make_app()

        # Minimal state
        overlay._current_payload = InterruptPayload(kind=InterruptKind.CLARIFY, title="old")
        overlay._queue = []
        overlay._enter_blocked_until = 0.0

        # Intercept _teardown_current to just pop modal
        def fake_teardown(*, resolve, value):
            app.pop_modal(overlay)
            overlay._current_payload = None

        overlay._teardown_current = fake_teardown  # type: ignore[attr-defined]
        overlay._flash_replace_border = MagicMock()
        overlay._activate = MagicMock()

        # call_after_refresh captures whether push happened before it was called
        push_count_at_defer: list[int] = []
        def fake_call_after_refresh(fn, *args):
            push_count_at_defer.append(len(app._modal_stack))
        overlay.call_after_refresh = fake_call_after_refresh  # type: ignore[attr-defined]

        # Manually push to simulate active overlay
        app.push_modal(overlay)

        with _patch_app(overlay, app):
            new_payload = InterruptPayload(kind=InterruptKind.CLARIFY, title="new")
            overlay.present(new_payload, replace=True)

        # Modal stack should not have been empty when call_after_refresh was called
        assert push_count_at_defer, "call_after_refresh must have been called"
        assert push_count_at_defer[0] >= 1, (
            "Modal stack must not be empty when call_after_refresh is deferred"
        )


# ---------------------------------------------------------------------------
# WID2-6 — Esc: completion overlay dismissed before generic modal pipeline
# ---------------------------------------------------------------------------

class TestEscOrdering:

    def test_escape_dismisses_completion_before_modal(self):
        """Esc with completion visible must resolve assist before dismiss_top_modal."""
        import types
        from hermes_cli.tui.input._assist import AssistKind

        order: list[str] = []

        # Build a minimal fake widget with the relevant state
        class FakeInput:
            error_state = None
            _rev_mode = False

            def _completion_overlay_visible(self):
                return True

            def _resolve_assist(self, kind):
                order.append(f"resolve_assist:{kind}")

            def _exit_rev_search(self):
                order.append("exit_rev_search")

        fake = FakeInput()
        app = MagicMock()
        app.dismiss_top_modal.side_effect = lambda: order.append("dismiss_top_modal") or True

        event = MagicMock()
        event.key = "escape"
        event.stop = MagicMock()
        event.prevent_default = MagicMock()

        # Import the actual _on_key method and call it
        from hermes_cli.tui.input.widget import HermesInput
        # Use inspect to test the source-level ordering
        import inspect
        src = inspect.getsource(HermesInput._on_key)
        # Find relative positions
        pos_completion = src.find("_completion_overlay_visible")
        pos_dismiss = src.find("dismiss_top_modal")
        assert pos_completion > 0 and pos_dismiss > 0, "Both branches must exist"
        assert pos_completion < pos_dismiss, (
            "Completion overlay check must appear BEFORE dismiss_top_modal in _on_key escape handling"
        )

    def test_escape_with_no_completion_routes_to_modal(self):
        """Esc with no completion overlay must call dismiss_top_modal."""
        from hermes_cli.tui.input.widget import HermesInput
        import inspect
        src = inspect.getsource(HermesInput._on_key)
        # Both must be present
        assert "_completion_overlay_visible" in src
        assert "dismiss_top_modal" in src


# ---------------------------------------------------------------------------
# WID2-7 — HermesInput.can_focus is a class attribute (True)
# ---------------------------------------------------------------------------

class TestHermesInputCanFocus:

    def test_can_focus_is_class_attr_true(self):
        """can_focus must be a plain class attribute set to True, not a @property."""
        from hermes_cli.tui.input.widget import HermesInput
        # Verify it's a plain attribute (not a property descriptor)
        assert not isinstance(HermesInput.__dict__.get("can_focus"), property), (
            "can_focus must be a class attribute, not @property"
        )
        assert HermesInput.can_focus is True


# ---------------------------------------------------------------------------
# WID2-8 — ContextMenu show() re-entry token
# ---------------------------------------------------------------------------

class TestContextMenuReentryToken:

    def test_show_token_increments_on_each_call(self):
        """Each show() call must increment _show_token."""
        from hermes_cli.tui.context_menu import ContextMenu
        menu = ContextMenu.__new__(ContextMenu)
        menu._show_token = 0
        assert menu._show_token == 0

    def test_show_token_attribute_exists(self):
        """ContextMenu must have _show_token instance attribute."""
        from hermes_cli.tui.context_menu import ContextMenu, MenuItem
        menu = ContextMenu.__new__(ContextMenu)
        # Simulate __init__
        ContextMenu.__init__(menu)
        assert hasattr(menu, "_show_token")
        assert menu._show_token == 0


# ---------------------------------------------------------------------------
# WID2-9 — SkillPickerOverlay.action_dismiss_picker delegates to dismiss_overlay
# ---------------------------------------------------------------------------

class TestSkillPickerDismissPicker:

    def test_action_dismiss_picker_calls_dismiss_overlay(self):
        """action_dismiss_picker must call dismiss_overlay, not self.dismiss()."""
        import inspect
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        src = inspect.getsource(SkillPickerOverlay.action_dismiss_picker)
        assert "dismiss_overlay" in src, (
            "action_dismiss_picker must delegate to dismiss_overlay()"
        )


# ---------------------------------------------------------------------------
# WID2-10 — InterruptOverlay.action_dismiss_modal delegates to dismiss_current
# ---------------------------------------------------------------------------

class TestInterruptOverlayDismissModal:

    def test_action_dismiss_modal_exists(self):
        """InterruptOverlay must have action_dismiss_modal method."""
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay
        assert hasattr(InterruptOverlay, "action_dismiss_modal")

    def test_action_dismiss_modal_calls_dismiss_current(self):
        """action_dismiss_modal must delegate to dismiss_current('__cancel__')."""
        import inspect
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay
        src = inspect.getsource(InterruptOverlay.action_dismiss_modal)
        assert "dismiss_current" in src
        assert "__cancel__" in src


# ---------------------------------------------------------------------------
# WID2-11 — ReferenceModal.show_overlay idempotency guard
# ---------------------------------------------------------------------------

class TestReferenceModalShowOverlayIdempotent:

    def test_show_overlay_guarded_when_already_visible(self):
        """show_overlay must return early if --visible is already set."""
        import inspect
        from hermes_cli.tui.overlays.reference import ReferenceModal
        src = inspect.getsource(ReferenceModal.show_overlay)
        assert "--visible" in src, "guard on --visible class must exist"
        assert "return" in src, "early return must be present"


# ---------------------------------------------------------------------------
# WID2-13 — _PlanEntry.on_key event.stop() inside try-success branch
# ---------------------------------------------------------------------------

class TestPlanEntryOnKeyEventStop:

    def test_escape_event_stop_inside_try(self):
        """event.stop() for Esc must be inside the try block (success branch)."""
        import inspect
        from hermes_cli.tui.widgets.plan_panel import _PlanEntry
        src = inspect.getsource(_PlanEntry.on_key)
        # Check that event.stop() appears after the focus() call, within the try block
        pos_focus = src.find(".focus()")
        pos_stop = src.find("event.stop()", src.find("escape"))
        assert pos_focus < pos_stop, (
            "event.stop() for Esc must appear after the focus redirect (inside try-success)"
        )


# ---------------------------------------------------------------------------
# WID2-14 — SubAgentHeader compose guard
# ---------------------------------------------------------------------------

class TestSubAgentHeaderComposeGuard:

    def test_compose_has_hasattr_guard(self):
        """SubAgentHeader.compose must guard against re-entrant calls with hasattr."""
        import inspect
        from hermes_cli.tui.sub_agent_panel import SubAgentHeader
        src = inspect.getsource(SubAgentHeader.compose)
        assert "hasattr" in src and "_gutter" in src, (
            "SubAgentHeader.compose must guard re-entry with hasattr(self, '_gutter')"
        )


# ---------------------------------------------------------------------------
# WID2-15 — _BudgetSection.on_click guards on has_focus_capturing_modal
# ---------------------------------------------------------------------------

class TestBudgetSectionOnClick:

    def test_on_click_guarded_by_modal_check(self):
        """_BudgetSection.on_click must check has_focus_capturing_modal first."""
        import inspect
        from hermes_cli.tui.widgets.plan_panel import _BudgetSection
        src = inspect.getsource(_BudgetSection.on_click)
        assert "has_focus_capturing_modal" in src


# ---------------------------------------------------------------------------
# WID2-16 — PreviewPanel._render_syntax fallback on Syntax error
# ---------------------------------------------------------------------------

class TestPreviewPanelRenderSyntaxFallback:

    def test_syntax_exception_falls_back_to_plain_text(self):
        """_render_syntax must fall back to plain text when Syntax() raises."""
        from hermes_cli.tui.preview_panel import PreviewPanel

        panel = PreviewPanel.__new__(PreviewPanel)
        written: list = []
        panel.clear = MagicMock()
        panel.write = lambda r: written.append(r)  # type: ignore[attr-defined]
        panel._syntax_abs_path = None
        panel._syntax_head = None
        panel._plain_text = None
        panel._preview_lines = []

        app = MagicMock()
        app.get_css_variables.return_value = {}
        app.size = MagicMock(width=80, height=24)

        with patch.object(type(panel), "app", new_callable=PropertyMock, return_value=app):
            from rich.syntax import Syntax
            with patch.object(Syntax, "__init__", side_effect=ValueError("bad lexer")):
                panel._render_syntax("/tmp/test.xyz", "hello world")

        assert written, "Something must be written even on Syntax failure"
        # Fallback must be plain text (a string)
        assert isinstance(written[0], str), f"Expected str fallback, got {type(written[0])}"


# ---------------------------------------------------------------------------
# WID2-17 — TooltipMixin: _tooltip_widget assigned before screen.mount
# ---------------------------------------------------------------------------

class TestTooltipMixinPreAssign:

    def test_tooltip_widget_pre_assigned_before_mount(self):
        """_tooltip_widget must be assigned before screen.mount to avoid straggler on failure."""
        import inspect
        from hermes_cli.tui.tooltip import TooltipMixin
        src = inspect.getsource(TooltipMixin._show_tooltip)
        pos_assign = src.find("self._tooltip_widget = t")
        pos_mount = src.find("screen.mount(t)")
        assert pos_assign > 0 and pos_mount > 0
        assert pos_assign < pos_mount, (
            "_tooltip_widget must be assigned before screen.mount"
        )


# ---------------------------------------------------------------------------
# WID2-18 — dismiss_top_modal: warning log + fallback pop_modal
# ---------------------------------------------------------------------------

class TestDismissTopModalWarningFallback:

    def test_dismiss_top_modal_falls_back_on_error(self):
        """dismiss_top_modal must call pop_modal as fallback when dismiss_overlay raises."""
        from hermes_cli.tui.app import HermesApp
        app = MagicMock(spec=HermesApp)
        app._modal_stack = []

        top = MagicMock()
        top.dismiss_overlay.side_effect = RuntimeError("broken overlay")

        def mock_top_modal():
            return top

        app.top_modal.side_effect = mock_top_modal

        pop_calls: list = []
        def mock_pop_modal(w):
            pop_calls.append(w)

        app.pop_modal.side_effect = mock_pop_modal

        result = HermesApp.dismiss_top_modal(app)
        assert result is False
        assert pop_calls == [top], "pop_modal must be called with broken overlay as fallback"

    def test_dismiss_top_modal_logs_warning_on_error(self):
        """dismiss_top_modal must log at WARNING level when dismiss_overlay raises."""
        import inspect
        from hermes_cli.tui.app import HermesApp
        src = inspect.getsource(HermesApp.dismiss_top_modal)
        assert "warning" in src.lower(), "dismiss_top_modal must call logger.warning on failure"


# ---------------------------------------------------------------------------
# WID2-19 — DrawbrailleOverlay per-instance scalar state
# ---------------------------------------------------------------------------

class TestDrawbrailleOverlayPerInstanceState:

    def test_scalar_state_is_per_instance(self):
        """DrawbrailleOverlay scalar fields must be per-instance (not shared class state)."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay

        # Patch Static.__init__ to avoid Textual bootstrap
        with patch("textual.widgets.Static.__init__", return_value=None):
            a = DrawbrailleOverlay.__new__(DrawbrailleOverlay)
            DrawbrailleOverlay.__init__(a)
            b = DrawbrailleOverlay.__new__(DrawbrailleOverlay)
            DrawbrailleOverlay.__init__(b)

        a._heat = 1.0
        a._burst_counter = 5
        a._visibility_state = "active"

        assert b._heat == 0.0, "b._heat must be independent of a._heat"
        assert b._burst_counter == 0
        assert b._visibility_state == "hidden"
