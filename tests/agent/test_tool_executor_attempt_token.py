"""Attempt tokens passed by the tool executor (stale-events spec C1-C3)."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from agent.tool_executor import _invoke_tool_callback


def test_executor_passes_attempt_only_to_declaring_callbacks():
    """api_server.py and tui_gateway pass 3-arg callbacks; a token there would raise TypeError."""
    plain_calls, declaring_calls = [], []

    def plain(tid, name, args):
        plain_calls.append((tid, name, args))

    def declaring(tid, name, args, *, attempt=None):
        declaring_calls.append((tid, name, args, attempt))

    _invoke_tool_callback(plain, "t", "n", {}, attempt="tok")
    _invoke_tool_callback(declaring, "t", "n", {}, attempt="tok")
    assert plain_calls == [("t", "n", {})]
    assert declaring_calls == [("t", "n", {}, "tok")]


def test_executor_kwargs_callback_gets_no_token():
    """A **kwargs callback has not opted in to the token (C3)."""
    seen = []

    def cb(*args, **kwargs):
        seen.append((args, kwargs))

    _invoke_tool_callback(cb, "t", "n", {}, attempt="tok")
    assert seen == [(("t", "n", {}), {})]


def test_executor_signature_failure_calls_without_token(caplog):
    """If the signature cannot be read, the call must still happen, without a token."""
    seen = []
    cb = MagicMock(side_effect=lambda *a, **k: seen.append((a, k)))
    with patch("agent.tool_executor.inspect.signature", side_effect=ValueError("no sig")), \
         caplog.at_level(logging.DEBUG, logger="agent.tool_executor"):
        _invoke_tool_callback(cb, "t", "n", {}, attempt="tok")
    assert seen == [(("t", "n", {}), {})]
    assert any(r.exc_info for r in caplog.records)


def test_executor_repeated_id_batch_uses_per_call_token():
    """One batch can repeat an ID; each start/complete pair must share its own token,
    so the CLI can tell the two attempts apart (C2)."""
    import agent.tool_executor as te

    starts, completes = [], []

    def tc():
        return SimpleNamespace(id="same-id", function=SimpleNamespace(name="web_search", arguments="{}"))

    agent = MagicMock()
    agent._interrupt_requested = False
    agent._tool_call_timeout = None
    agent._checkpoint_mgr.enabled = False
    agent._should_emit_quiet_tool_messages.return_value = False
    agent._invoke_tool.return_value = "ok"
    agent.tool_batch_callback = None
    agent.tool_progress_callback = None
    agent.verbose_logging = False
    agent.quiet_mode = True
    agent.tool_start_callback = lambda t, n, a, *, attempt=None: starts.append((t, attempt))
    agent.tool_complete_callback = lambda t, n, a, r, *, attempt=None: completes.append((t, attempt))
    message = SimpleNamespace(tool_calls=[tc(), tc()], content="")

    with patch.object(te, "_ra"):
        te.execute_tool_calls_concurrent(agent, message, [], "task")

    assert len(starts) == 2 and starts[0][1] != starts[1][1]
    assert all(token for _, token in starts)
    assert sorted(starts) == sorted(completes)
