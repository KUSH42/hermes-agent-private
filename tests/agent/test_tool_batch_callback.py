"""Batch and usage callbacks work without a configured external LLM provider."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from tests.agent.test_tool_blocked_callback import _make_agent


def test_aiagent_accepts_tool_batch_callback():
    """The agent must retain the callback that announces tool batches to its consumer."""
    callback = MagicMock()
    agent = _make_agent(tool_batch_callback=callback)
    assert agent.tool_batch_callback is callback


def test_aiagent_accepts_usage_callback():
    """The agent must retain the callback that reports usage to its consumer."""
    callback = MagicMock()
    agent = _make_agent(usage_callback=callback)
    assert agent.usage_callback is callback


def test_tool_batch_callback_default_none():
    """Consumers without batch support must be able to omit the callback."""
    assert _make_agent().tool_batch_callback is None


def test_usage_callback_default_none():
    """Consumers without usage reporting must be able to omit the callback."""
    assert _make_agent().usage_callback is None


def _run_sequential(agent):
    args = {"command": "printf synthetic"}
    message = SimpleNamespace(tool_calls=[SimpleNamespace(
        id="synthetic-call", function=SimpleNamespace(name="terminal", arguments=json.dumps(args)),
    )])
    messages = []
    with patch("run_agent.handle_function_call", return_value='{"output":"synthetic","exit_code":0}') as execute:
        agent._execute_tool_calls_sequential(message, messages, "synthetic-task")
    execute.assert_called_once()
    assert len(messages) == 1
    assert messages[0]["tool_call_id"] == "synthetic-call"
    assert json.loads(messages[0]["content"])["output"] == "synthetic"
    return args


def test_tool_batch_callback_fires_before_tool_start_sequential():
    """The display must receive the batch before a tool start consumes its slot."""
    call_order = []
    batch = MagicMock(side_effect=lambda *args: call_order.append("batch"))
    start = MagicMock(side_effect=lambda *args: call_order.append("start"))
    agent = _make_agent(tool_batch_callback=batch, tool_start_callback=start)
    args = _run_sequential(agent)
    assert call_order == ["batch", "start"]
    batch.assert_called_once_with([("synthetic-call", "terminal", args)])
    start.assert_called_once_with("synthetic-call", "terminal", args)


def test_tool_batch_callback_crash_does_not_crash_agent(caplog):
    """A display callback failure must log its traceback and allow tool execution to finish."""
    batch = MagicMock(side_effect=RuntimeError("synthetic display failure"))
    agent = _make_agent(tool_batch_callback=batch)
    _run_sequential(agent)
    batch.assert_called_once()
    assert any(record.message == "tool_batch_callback raised; ignoring" and record.exc_info
               for record in caplog.records)
