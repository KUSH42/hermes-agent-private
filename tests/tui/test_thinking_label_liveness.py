"""Activity must end connecting and prevent false stalls during tool execution."""
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.transcript.policy import TranscriptPolicy
from hermes_cli.tui.widgets.thinking import ThinkingMode
from tests.tui.test_thinking_widget_anim import _make_widget
from tests.tui.test_tool_call_lifecycle_regression import _make_service, _started_view, _svc_start


@pytest.fixture
def active_widget():
    """Keep one app attached across activation and every state tick."""
    w = _make_widget()
    w._base_label = "Thinking…"
    w._last_token_time = 1.0
    w._is_mounted = False
    service = SimpleNamespace(last_agent_activity_at=None, tool_running=False)
    app = MagicMock()
    app._svc_tools = service
    with ExitStack() as stack:
        for name, value in (("_resolve_mode", ThinkingMode.LINE),
                            ("_resolve_engine", "dna"), ("_resolve_effect", "breathe")):
            stack.enter_context(patch.object(type(w), name, return_value=value))
        for name in ("_refresh_colors", "_stop_all_managed", "_load_config"):
            stack.enter_context(patch.object(type(w), name))
        stack.enter_context(patch.object(type(w), "_register_timer", side_effect=lambda timer: timer))
        stack.enter_context(patch.object(w, "set_interval", return_value=MagicMock()))
        for name in ("mount", "add_class"):
            stack.enter_context(patch.object(w, name, return_value=MagicMock()))
        stack.enter_context(patch.object(w, "has_class", return_value=False))
        stack.enter_context(patch.object(type(w), "app", property(lambda self: app)))
        clock = stack.enter_context(patch("hermes_cli.tui.widgets.thinking.time.monotonic", return_value=100.0))
        w.activate(mode=ThinkingMode.LINE)
        w._label_line = None
        assert w._last_token_time is None
        yield w, service, clock


class TestTll1Activity:
    def test_tll_service_records_activity_on_reasoning_and_tools(self):
        """All admitted activity must reach the label, including archived reasoning."""
        svc = _make_service()
        svc.app._svc_transcript.enabled = True
        svc.app._svc_transcript.policy = TranscriptPolicy()
        with patch("hermes_cli.tui.services.tools._time.monotonic") as clock:
            for number, action in enumerate((
                svc.open_reasoning,
                lambda: svc.append_reasoning("reasoning"),
                lambda: _svc_start(svc, "tll-1", attempt="attempt-1"),
                lambda: svc.complete_tool_call("tll-1", "web_search", {}, "done",
                                               is_error=False, summary=None, attempt="attempt-1"),
            ), 1):
                clock.return_value = float(number)
                action()
                assert svc.last_agent_activity_at == float(number)

    def test_regression_tll_1_reasoning_ends_connecting_label(self, active_widget):
        """Visible model activity must stop claiming that a connection is pending."""
        w, service, clock = active_widget
        clock.return_value = 100.2
        service.last_agent_activity_at = w._activate_time + 0.1
        w._tick_state()
        assert w._substate == "WORKING"
        assert w._get_label_text() != "Connecting…"

    def test_tll_previous_turn_activity_does_not_skip_started(self, active_widget):
        """A previous turn must not hide the next turn's connecting phase."""
        w, service, clock = active_widget
        service.last_agent_activity_at = w._activate_time - 2.0
        service.tool_running = True
        clock.return_value = 101.0
        w._tick_state()
        assert w._substate == "STARTED"
        assert w._get_label_text() == "Connecting…"

    @pytest.mark.parametrize("event", ["duplicate", "archived", "stale", "missing"])
    def test_tll_rejected_tool_events_do_not_end_connecting(self, active_widget, event):
        """Rejected events must not turn stale activity into current-turn activity."""
        w, _, clock = active_widget
        svc = _make_service()
        svc.last_agent_activity_at = w._activate_time - 2.0
        w.app._svc_tools = svc
        live = _started_view("tll-1")
        live.attempt = "attempt-1"
        if event in ("duplicate", "stale"):
            svc._tool_views_by_id["tll-1"] = live
        elif event == "archived":
            live.state = ToolCallState.DONE
            svc._tool_views_history_by_id["tll-1"] = [live]
        clock.return_value = 101.0
        if event == "duplicate":
            svc.start_tool_call("tll-1", "terminal", {}, attempt="attempt-1")
        else:
            svc.complete_tool_call("tll-1", "terminal", {}, "done", is_error=False,
                                   summary=None, attempt="stale-attempt")
        assert svc.last_agent_activity_at == 98.0
        w._tick_state()
        assert w._substate == "STARTED"


class TestTll2ToolRunning:
    def test_tll_running_tool_hides_stall_marker(self, active_widget):
        """A tool that still runs must not produce a false stall warning."""
        w, service, clock = active_widget
        clock.return_value = 100.0
        w._substate = "LONG_WAIT"
        w._activate_time = 60.0
        service.last_agent_activity_at = w._last_token_time = 65.0
        service.tool_running = True
        w._tick_state()
        assert "◌" not in w._get_label_text()
        service.tool_running = False
        w._last_token_time = 65.0
        w._tick_state()
        assert "◌" in w._get_label_text()

    def test_tll_tool_running_counts_started_streaming_completing(self):
        """Generated arguments and terminal calls must not suppress a genuine stall."""
        svc = _make_service()
        assert svc.tool_running is False
        for state in ToolCallState:
            view = _started_view("tll-1")
            view.state = state
            svc._tool_views_by_id = {"tll-1": view}
            assert svc.tool_running is (state in (
                ToolCallState.STARTED, ToolCallState.STREAMING, ToolCallState.COMPLETING))
