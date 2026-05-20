"""tests/tui/test_plan_panel_mutations.py — WIRE-7/8 plan-panel mutation tests.

Covers:
- PlanSyncBroker.request_cancel/dismiss/promote + lookup_planned_call
- _PlanEntry c/x/p/d keybindings (action_* methods) and on_mount channel reg
- ContextMenuService._build_plan_entry_menu / _copy_plan_tool_name

Pure-unit; no run_test/async needed. Action methods are invoked directly
(BINDINGS routing is verified separately via the binding-table inspection).
"""
from __future__ import annotations

import os
import types
import unittest
from unittest.mock import MagicMock, patch, PropertyMock

os.environ.setdefault("HERMES_DETERMINISTIC", "1")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _bare_entry(tool_call_id: str | None = "tcid-abc", detail_text: str = ""):
    """Construct a _PlanEntry without mounting (skips Static.__init__)."""
    from hermes_cli.tui.widgets.plan_panel import _PlanEntry
    e = _PlanEntry.__new__(_PlanEntry)
    e._tool_call_id = tool_call_id
    e._detail_text = detail_text
    e._collapsed_text = None
    e._expanded = False
    e._base_text = ""
    return e


def _patch_app(entry, mock_app):
    from hermes_cli.tui.widgets.plan_panel import _PlanEntry
    p = patch.object(type(entry), "app", new_callable=PropertyMock, return_value=mock_app)
    p.start()
    return p


def _make_planned_call(tool_call_id="t1", tool_name="bash_run", state_name="PENDING"):
    from hermes_cli.tui.plan_types import PlanState
    c = MagicMock()
    c.tool_call_id = tool_call_id
    c.tool_name = tool_name
    c.args_preview = "--file=foo"
    c.state = getattr(PlanState, state_name)
    return c


# ---------------------------------------------------------------------------
# WIRE-7-BROKER-REVERSE
# ---------------------------------------------------------------------------

class TestPlanSyncBrokerReverse(unittest.TestCase):

    def _make_broker(self):
        from hermes_cli.tui.services.plan_sync import PlanSyncBroker
        svc = MagicMock()
        svc.app = MagicMock()
        svc.app.planned_calls = []
        return PlanSyncBroker(svc), svc

    def test_request_cancel_invokes_service_cancel_tool_call(self):
        b, svc = self._make_broker()
        svc.live_by_id.return_value = MagicMock()  # live view exists
        result = b.request_cancel("tid-1")
        svc.cancel_tool_call.assert_called_once_with(tool_call_id="tid-1")
        self.assertTrue(result)

    def test_request_cancel_empty_id_warns_and_returns_false(self):
        b, svc = self._make_broker()
        with patch("hermes_cli.tui.services.plan_sync._log") as mock_log:
            result = b.request_cancel("")
        self.assertFalse(result)
        svc.cancel_tool_call.assert_not_called()
        mock_log.warning.assert_called()

    def test_request_cancel_no_live_view_returns_false(self):
        """HIGH-3: cancel-after-complete — call succeeds but returns False."""
        b, svc = self._make_broker()
        svc.live_by_id.return_value = None  # already complete
        result = b.request_cancel("tid-2")
        # cancel_tool_call still invoked (it's idempotent), but result is False
        svc.cancel_tool_call.assert_called_once_with(tool_call_id="tid-2")
        self.assertFalse(result)

    def test_request_cancel_exception_returns_false_and_logs(self):
        b, svc = self._make_broker()
        svc.live_by_id.return_value = MagicMock()
        svc.cancel_tool_call.side_effect = RuntimeError("boom")
        with patch("hermes_cli.tui.services.plan_sync._log") as mock_log:
            result = b.request_cancel("tid-3")
        self.assertFalse(result)
        # _log.warning called with exc_info=True
        args, kwargs = mock_log.warning.call_args
        self.assertEqual(kwargs.get("exc_info"), True)

    def test_request_dismiss_returns_false_and_logs_info(self):
        b, _svc = self._make_broker()
        with patch("hermes_cli.tui.services.plan_sync._log") as mock_log:
            result = b.request_dismiss("tid-d")
        self.assertFalse(result)
        mock_log.info.assert_called()

    def test_request_promote_returns_false_and_logs_info(self):
        b, _svc = self._make_broker()
        with patch("hermes_cli.tui.services.plan_sync._log") as mock_log:
            result = b.request_promote("tid-p")
        self.assertFalse(result)
        mock_log.info.assert_called()

    def test_lookup_planned_call_returns_call_or_none(self):
        b, svc = self._make_broker()
        c = _make_planned_call("tid-x")
        svc.app.planned_calls = [c, _make_planned_call("other")]
        self.assertIs(b.lookup_planned_call("tid-x"), c)
        self.assertIsNone(b.lookup_planned_call("missing"))
        self.assertIsNone(b.lookup_planned_call(""))

    def test_broker_does_not_break_forward_on_view_state(self):
        """Reverse calls do not interfere with forward mirror."""
        from hermes_cli.tui.services.tools import ToolCallState
        b, svc = self._make_broker()
        b.request_dismiss("tid-1")
        b.request_promote("tid-1")
        view = MagicMock()
        view.tool_call_id = "tid-1"
        view.dur_ms = 0
        b.on_view_state(view, ToolCallState.STARTED, ToolCallState.DONE)
        svc.mark_plan_done.assert_called_once()


# ---------------------------------------------------------------------------
# WIRE-7-CANCEL: c key
# ---------------------------------------------------------------------------

class TestPlanEntryCancelKey(unittest.TestCase):

    def _setup(self, broker_result=True, broker_raises=False, tool_call_id="t1"):
        e = _bare_entry(tool_call_id)
        mock_app = MagicMock()
        broker = MagicMock()
        if broker_raises:
            broker.request_cancel.side_effect = RuntimeError("svc error")
        else:
            broker.request_cancel.return_value = broker_result
        mock_app._svc_tools._plan_broker = broker
        p = _patch_app(e, mock_app)
        return e, mock_app, broker, p

    def test_c_key_invokes_broker_request_cancel(self):
        e, _app, broker, p = self._setup()
        try:
            e.action_cancel()
        finally:
            p.stop()
        broker.request_cancel.assert_called_once_with("t1")

    def test_c_key_no_tool_call_id_is_noop(self):
        e = _bare_entry(None)
        mock_app = MagicMock()
        broker = MagicMock()
        mock_app._svc_tools._plan_broker = broker
        p = _patch_app(e, mock_app)
        try:
            e.action_cancel()
        finally:
            p.stop()
        broker.request_cancel.assert_not_called()

    def test_c_key_success_flashes_cancelled(self):
        e, app, _broker, p = self._setup(broker_result=True)
        try:
            e.action_cancel()
        finally:
            p.stop()
        # The flash message contains 'cancelled'
        args, kwargs = app.feedback.flash.call_args
        self.assertIn("cancelled", args[1])

    def test_c_key_already_complete_flashes_already_complete(self):
        """HIGH-3: broker returns False (no live view) → 'already complete'."""
        e, app, _broker, p = self._setup(broker_result=False)
        try:
            e.action_cancel()
        finally:
            p.stop()
        args, kwargs = app.feedback.flash.call_args
        self.assertIn("already complete", args[1])

    def test_c_key_exception_flashes_warning_and_logs(self):
        e, app, _broker, p = self._setup(broker_raises=True)
        with patch("hermes_cli.tui.widgets.plan_panel._log") as mock_log:
            try:
                e.action_cancel()
            finally:
                p.stop()
        args, kwargs = app.feedback.flash.call_args
        self.assertIn("cancel failed", args[1])
        self.assertEqual(kwargs.get("tone"), "warn")
        # _log.warning called with exc_info=True
        w_args, w_kwargs = mock_log.warning.call_args
        self.assertTrue(w_kwargs.get("exc_info"))

    def test_on_mount_registers_plan_entry_channel(self):
        """HIGH-1: on_mount registers a channel; on_unmount deregisters."""
        e = _bare_entry("t-channel")
        mock_app = MagicMock()
        p = _patch_app(e, mock_app)
        try:
            e.on_mount()
            e.on_unmount()
        finally:
            p.stop()
        reg_name = mock_app.feedback.register_channel.call_args[0][0]
        dereg_name = mock_app.feedback.deregister_channel.call_args[0][0]
        self.assertEqual(reg_name, "plan-entry::t-channel")
        self.assertEqual(dereg_name, "plan-entry::t-channel")


# ---------------------------------------------------------------------------
# WIRE-7-DISMISS: x key
# ---------------------------------------------------------------------------

class TestPlanEntryDismissKey(unittest.TestCase):

    def _setup(self, tool_call_id="t1"):
        e = _bare_entry(tool_call_id)
        mock_app = MagicMock()
        broker = MagicMock()
        broker.request_dismiss.return_value = False
        mock_app._svc_tools._plan_broker = broker
        p = _patch_app(e, mock_app)
        return e, mock_app, broker, p

    def test_x_key_invokes_broker_request_dismiss(self):
        e, _app, broker, p = self._setup()
        try:
            e.action_dismiss()
        finally:
            p.stop()
        broker.request_dismiss.assert_called_once_with("t1")

    def test_x_key_flashes_todo_hint(self):
        e, app, _broker, p = self._setup()
        try:
            e.action_dismiss()
        finally:
            p.stop()
        args, _kwargs = app.feedback.flash.call_args
        self.assertIn("not yet wired", args[1])

    def test_x_key_no_tool_call_id_is_noop(self):
        e = _bare_entry(None)
        mock_app = MagicMock()
        broker = MagicMock()
        mock_app._svc_tools._plan_broker = broker
        p = _patch_app(e, mock_app)
        try:
            e.action_dismiss()
        finally:
            p.stop()
        broker.request_dismiss.assert_not_called()


# ---------------------------------------------------------------------------
# WIRE-7-PROMOTE: p key
# ---------------------------------------------------------------------------

class TestPlanEntryPromoteKey(unittest.TestCase):

    def _setup(self, tool_call_id="t1", pending_count=3):
        e = _bare_entry(tool_call_id)
        mock_app = MagicMock()
        broker = MagicMock()
        broker.request_promote.return_value = False
        broker.planned_calls_pending.return_value = [
            _make_planned_call(f"p{i}") for i in range(pending_count)
        ]
        mock_app._svc_tools._plan_broker = broker
        p = _patch_app(e, mock_app)
        return e, mock_app, broker, p

    def test_p_key_invokes_broker_request_promote(self):
        e, _app, broker, p = self._setup()
        try:
            e.action_promote()
        finally:
            p.stop()
        broker.request_promote.assert_called_once_with("t1")

    def test_p_key_flashes_todo_hint(self):
        e, app, _broker, p = self._setup()
        try:
            e.action_promote()
        finally:
            p.stop()
        args, _kwargs = app.feedback.flash.call_args
        self.assertIn("not yet wired", args[1])

    def test_p_key_no_tool_call_id_is_noop(self):
        e = _bare_entry(None)
        mock_app = MagicMock()
        broker = MagicMock()
        mock_app._svc_tools._plan_broker = broker
        p = _patch_app(e, mock_app)
        try:
            e.action_promote()
        finally:
            p.stop()
        broker.request_promote.assert_not_called()

    def test_p_key_single_pending_flashes_nothing_to_promote(self):
        """MED-5: with only 1 pending, broker not called; 'nothing to promote' flash."""
        e, app, broker, p = self._setup(pending_count=1)
        try:
            e.action_promote()
        finally:
            p.stop()
        broker.request_promote.assert_not_called()
        args, _kwargs = app.feedback.flash.call_args
        self.assertIn("nothing to promote", args[1])


# ---------------------------------------------------------------------------
# WIRE-7-DETAIL: d key
# ---------------------------------------------------------------------------

class TestPlanEntryDetailKey(unittest.TestCase):

    def _make(self, detail_text="bash_run --file=foo"):
        e = _bare_entry("tcid-d", detail_text=detail_text)
        # Render renderable like Static does
        e.renderable = "● running tool"
        # Stub update/styles so action_detail can write without mounting.
        captured = {"text": e.renderable}

        def fake_update(text):
            captured["text"] = text
            e.renderable = text

        e.update = fake_update  # type: ignore[assignment]
        e.styles = types.SimpleNamespace(height=1)
        e._captured = captured
        return e

    def test_d_key_expands_entry(self):
        e = self._make()
        e.action_detail()
        self.assertTrue(e._expanded)
        self.assertEqual(e.styles.height, 2)
        self.assertIn("bash_run --file=foo", e._captured["text"])

    def test_d_key_collapses_after_second_press(self):
        e = self._make()
        original = str(e.renderable)
        e.action_detail()
        e.action_detail()
        self.assertFalse(e._expanded)
        self.assertEqual(e.styles.height, 1)
        self.assertEqual(e._captured["text"], original)

    def test_d_key_no_detail_text_is_noop_with_flash(self):
        e = self._make(detail_text="")
        mock_app = MagicMock()
        p = _patch_app(e, mock_app)
        try:
            e.action_detail()
        finally:
            p.stop()
        self.assertFalse(e._expanded)
        # Flash called with 'no detail available'
        args, _kwargs = mock_app.feedback.flash.call_args
        self.assertIn("no detail available", args[1])

    def test_d_key_preserves_tool_call_id(self):
        e = self._make()
        tid = e._tool_call_id
        e.action_detail()
        e.action_detail()
        self.assertEqual(e._tool_call_id, tid)

    def test_d_key_after_text_update_via_update_method(self):
        """MED-3: collapsed cache captured at first expand, not init."""
        e = self._make()
        # Mutate renderable BEFORE first expand
        e.update("● updated label")
        e.action_detail()       # expand — caches "● updated label"
        e.action_detail()       # collapse
        self.assertEqual(e._captured["text"], "● updated label")


# ---------------------------------------------------------------------------
# WIRE-8-CTXMENU: _PlanEntry branch in build_context_items
# ---------------------------------------------------------------------------

class TestPlanEntryContextMenu(unittest.TestCase):

    def _make_svc(self, live=True, planned=None):
        from hermes_cli.tui.services.context_menu import ContextMenuService
        svc = ContextMenuService.__new__(ContextMenuService)
        app = MagicMock()
        if live:
            app._svc_tools.live_by_id.return_value = MagicMock()
        else:
            app._svc_tools.live_by_id.return_value = None
        broker = MagicMock()
        if planned is None:
            planned = _make_planned_call("t1")
        broker.lookup_planned_call.return_value = planned
        app._svc_tools._plan_broker = broker
        svc.app = app
        return svc, app, broker

    def _entry(self, tid="t1"):
        e = _bare_entry(tid)
        return e

    def test_plan_entry_menu_has_four_items_when_live(self):
        svc, _app, _broker = self._make_svc(live=True)
        entry = self._entry()
        items = svc._build_plan_entry_menu(entry)
        labels = [it.label for it in items]
        self.assertEqual(len(items), 4)
        self.assertTrue(any("Jump to tool" in l for l in labels))
        self.assertTrue(any("Cancel" in l for l in labels))
        self.assertTrue(any("Copy tool name" in l for l in labels))
        self.assertTrue(any("View detail" in l for l in labels))

    def test_plan_entry_menu_empty_when_no_tool_call_id(self):
        svc, _app, _broker = self._make_svc(live=True)
        entry = self._entry(tid=None)
        items = svc._build_plan_entry_menu(entry)
        self.assertEqual(items, [])

    def test_plan_entry_menu_jump_action_invokes_jump(self):
        svc, _app, _broker = self._make_svc(live=True)
        entry = self._entry()
        entry._jump = MagicMock()
        items = svc._build_plan_entry_menu(entry)
        # first item = jump
        items[0].action()
        entry._jump.assert_called_once()

    def test_plan_entry_menu_copy_extracts_tool_name(self):
        svc, app, _broker = self._make_svc(live=True)
        entry = self._entry()
        items = svc._build_plan_entry_menu(entry)
        copy_item = next(it for it in items if "Copy tool name" in it.label)
        copy_item.action()
        app._svc_theme.copy_text_with_hint.assert_called_once_with("bash_run")

    def test_plan_entry_menu_disabled_when_live_view_gone(self):
        """LOW-2: terminal/archived view → only detail + copy items."""
        svc, _app, _broker = self._make_svc(live=False)
        entry = self._entry()
        items = svc._build_plan_entry_menu(entry)
        labels = [it.label for it in items]
        self.assertEqual(len(items), 2)
        self.assertTrue(any("View detail" in l for l in labels))
        self.assertTrue(any("Copy tool name" in l for l in labels))
        self.assertFalse(any("Cancel" in l for l in labels))
        self.assertFalse(any("Jump to tool" in l for l in labels))

    def test_build_context_items_routes_plan_entry(self):
        """Integration: build_context_items walks parents → hits _PlanEntry branch."""
        from hermes_cli.tui.widgets.plan_panel import _PlanEntry
        svc, _app, _broker = self._make_svc(live=True)
        entry = self._entry()
        event = types.SimpleNamespace(widget=entry)
        # Stub `parent` property to return None so the walk terminates after the
        # _PlanEntry isinstance branch matches.
        with patch.object(type(entry), "parent",
                          new_callable=PropertyMock, return_value=None):
            items = svc.build_context_items(event)
        self.assertEqual(len(items), 4)


# ---------------------------------------------------------------------------
# BINDINGS table presence
# ---------------------------------------------------------------------------

class TestPlanEntryBindings(unittest.TestCase):

    def test_bindings_contain_cxpd(self):
        from hermes_cli.tui.widgets.plan_panel import _PlanEntry
        keys = {b.key for b in _PlanEntry.BINDINGS}
        self.assertEqual(keys, {"c", "x", "p", "d"})


if __name__ == "__main__":
    unittest.main()
