"""L-R2 / LR2-1: AIAgent.retry_tool re-runs one tool outside a turn."""
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from agent import agent_runtime_helpers as arh
from tools import terminal_tool


def _agent(events, start=True, complete=True):
    def on_start(tc_id, name, args, *, attempt=None):
        events.append(("start", tc_id, attempt))

    def on_complete(tc_id, name, args, result, *, attempt=None):
        events.append(("complete", tc_id, attempt, result))

    return SimpleNamespace(
        tool_start_callback=on_start if start else None,
        tool_complete_callback=on_complete if complete else None,
        messages=[],
    )


def test_retry_tool_does_not_touch_messages():
    """A retry must not change model-visible history."""
    agent = _agent([])
    with patch.object(arh, "invoke_tool", return_value="ok") as inv:
        assert arh.retry_tool(agent, "t", {"a": 1}, "tc-1", "att-1", "sess") == "ok"
    assert inv.call_args.kwargs["messages"] is None
    assert agent.messages == []


def test_retry_tool_uses_invoke_tool_for_agent_level_tools():
    """`todo` retry must hit the agent store, so it goes through invoke_tool."""
    agent = _agent([])
    with patch.object(arh, "invoke_tool", return_value="{}") as inv:
        arh.retry_tool(agent, "todo", {"todos": []}, "tc-2", "att-2", "sess")
    assert inv.call_args.args[:5] == (agent, "todo", {"todos": []}, "sess", "tc-2")


def test_retry_tool_fires_callbacks_with_attempt_token():
    """Stale-event guards need the token on both events, start before complete."""
    events = []
    agent = _agent(events)
    with patch.object(arh, "invoke_tool", return_value="res"):
        arh.retry_tool(agent, "t", {}, "tc-3", "att-3", "sess")
    assert events == [("start", "tc-3", "att-3"), ("complete", "tc-3", "att-3", "res")]


def test_retry_tool_exception_reports_failure_and_clears_callbacks():
    """A crash must not leak thread-local approval callbacks or the tool-call ContextVar."""
    events = []
    agent = _agent(events)
    sentinel = object()
    with patch.object(arh, "invoke_tool", side_effect=RuntimeError("boom")):
        result = arh.retry_tool(
            agent, "t", {}, "tc-4", "att-4", "sess",
            approval_callback=sentinel, sudo_password_callback=sentinel,
        )
    assert json.loads(result)["error"] == "Error executing tool 't': boom"
    assert events[-1][0] == "complete"
    assert terminal_tool._current_tool_call_id.get(None) is None
    assert getattr(terminal_tool._callback_tls, "approval", None) is None
    assert getattr(terminal_tool._callback_tls, "sudo_password", None) is None

    # Start-callback failure: tool must not run, no complete event, cleanup still runs.
    def bad_start(*a, **k):
        raise RuntimeError("start")

    agent2 = _agent([])
    agent2.tool_start_callback = bad_start
    with patch.object(arh, "invoke_tool") as inv, pytest.raises(RuntimeError):
        arh.retry_tool(agent2, "t", {}, "tc-5", "att-5", "sess", approval_callback=sentinel)
    inv.assert_not_called()
    assert terminal_tool._current_tool_call_id.get(None) is None
    assert getattr(terminal_tool._callback_tls, "approval", None) is None
