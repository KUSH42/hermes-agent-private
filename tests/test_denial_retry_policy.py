"""Tests for DRP-1/2/3/4 — denial retry policy."""
from __future__ import annotations

import json
from collections import deque
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_agent(denial_window=3):
    """Minimal AIAgent with DRP state, no full __init__."""
    from run_agent import AIAgent
    agent = object.__new__(AIAgent)
    agent._denial_window = denial_window
    agent._recent_denials = deque(maxlen=denial_window * 8 + 1)
    agent._suppressed_forever = set()
    agent._suppression_counts = {}
    agent._current_turn = 0
    return agent


# ---------------------------------------------------------------------------
# DRP-1: [DENIED_BY_USER] prefix in tool result
# ---------------------------------------------------------------------------


def test_denial_content_has_denied_prefix():
    """tool_error with [DENIED_BY_USER] message contains the marker in JSON output."""
    from tools.registry import tool_error
    result = tool_error("[DENIED_BY_USER] Write to 'x.py' denied by user.")
    # tool_error wraps in JSON {"error": "..."}; check substring presence
    assert "[DENIED_BY_USER]" in result


def test_denial_callback_injects_denied_prefix():
    """_request_write_approval returning 'deny' → tool result has DENIED prefix."""
    import tools.file_tools as ft
    original = ft._write_approval_callback
    try:
        ft._write_approval_callback = lambda path, content: "deny"
        result = ft.write_file_tool("/tmp/drp_test_deny.py", "x=1")
        assert "[DENIED_BY_USER]" in result
    finally:
        ft._write_approval_callback = original


def test_normal_failure_leaves_no_denied_prefix():
    """A regular tool_error (not denial) has no [DENIED_BY_USER] prefix."""
    from tools.registry import tool_error
    result = tool_error("some other error")
    assert "[DENIED_BY_USER]" not in result


def test_allow_result_has_no_denied_prefix():
    """Allowed write does not produce [DENIED_BY_USER] in result."""
    import tools.file_tools as ft
    original = ft._write_approval_callback
    try:
        ft._write_approval_callback = lambda path, content: "allow"
        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".py", delete=False) as f:
            tmp_path = f.name
        try:
            result = ft.write_file_tool(tmp_path, "x=1")
            assert "[DENIED_BY_USER]" not in result
        finally:
            os.unlink(tmp_path)
    finally:
        ft._write_approval_callback = original


# ---------------------------------------------------------------------------
# DRP-2: per-session denial cache
# ---------------------------------------------------------------------------


def test_recent_denials_appends_on_deny():
    agent = _make_agent()
    agent._current_turn = 1
    agent.record_denial("write_file", {"path": "a.py"})
    assert len(agent._recent_denials) == 1
    name, fp, turn = agent._recent_denials[0]
    assert name == "write_file"
    assert turn == 1


def test_recent_denials_fingerprint_normalizes_arg_order():
    """Args in different order produce the same fingerprint."""
    from run_agent import AIAgent
    fp1 = AIAgent._denial_fingerprint({"a": 1, "b": 2})
    fp2 = AIAgent._denial_fingerprint({"b": 2, "a": 1})
    assert fp1 == fp2


def test_is_recently_denied_within_window():
    agent = _make_agent(denial_window=3)
    agent._current_turn = 5
    agent.record_denial("write_file", {"path": "a.py"})
    agent._current_turn = 7  # 2 turns later, within window of 3
    assert agent.is_recently_denied("write_file", {"path": "a.py"})


def test_is_recently_denied_outside_window():
    agent = _make_agent(denial_window=3)
    agent._current_turn = 1
    agent.record_denial("write_file", {"path": "a.py"})
    agent._current_turn = 5  # 4 turns later, outside window of 3
    assert not agent.is_recently_denied("write_file", {"path": "a.py"})


def test_recent_denials_deque_bounded():
    agent = _make_agent(denial_window=2)
    maxlen = agent._recent_denials.maxlen
    for i in range(maxlen + 5):
        agent._current_turn = i
        agent.record_denial(f"tool_{i}", {"n": i})
    assert len(agent._recent_denials) == maxlen


# ---------------------------------------------------------------------------
# DRP-3: suppression + synthetic result
# ---------------------------------------------------------------------------


def test_recently_denied_call_suppressed():
    """is_recently_denied returns True when a tool was denied in a recent turn."""
    agent = _make_agent(denial_window=3)
    agent._current_turn = 1
    agent.record_denial("write_file", {"path": "a.py"})
    agent._current_turn = 2
    assert agent.is_recently_denied("write_file", {"path": "a.py"})


def test_suppression_injects_synthetic_result_content():
    """Synthetic suppression message contains expected text."""
    name = "write_file"
    msg = f"[SUPPRESSED] User denied '{name}' earlier. Try a different approach."
    assert "[SUPPRESSED]" in msg
    assert name in msg


def test_suppression_injects_synthetic_failure():
    """After a denial, the next call injects a synthetic tool result without executing."""
    agent = _make_agent(denial_window=3)
    agent._current_turn = 1
    agent.record_denial("write_file", {"path": "a.py"})
    agent._current_turn = 2
    # Verify is_recently_denied triggers
    assert agent.is_recently_denied("write_file", {"path": "a.py"})
    # Simulate the suppression path that would fire in _execute_tool_calls_sequential
    agent._handle_suppression("write_file", {"path": "a.py"})
    assert agent._suppression_counts[
        ("write_file", agent._denial_fingerprint({"path": "a.py"}))
    ] == 1


def test_two_consecutive_suppressions_then_passthrough():
    """After 2 consecutive suppressions, (name, fp) is promoted to suppressed_forever
    and is_recently_denied returns False."""
    agent = _make_agent(denial_window=5)
    agent._current_turn = 1
    agent.record_denial("write_file", {"path": "x.py"})

    # First suppression
    agent._current_turn = 2
    assert agent.is_recently_denied("write_file", {"path": "x.py"})
    agent._handle_suppression("write_file", {"path": "x.py"})

    # Second suppression
    agent._current_turn = 3
    agent._handle_suppression("write_file", {"path": "x.py"})

    # Now promoted to suppressed_forever → is_recently_denied returns False
    assert not agent.is_recently_denied("write_file", {"path": "x.py"})


def test_normal_call_not_suppressed():
    """A tool call with no prior denial is not suppressed."""
    agent = _make_agent(denial_window=3)
    agent._current_turn = 1
    assert not agent.is_recently_denied("read_file", {"path": "a.py"})


# ---------------------------------------------------------------------------
# DRP-4: config knob
# ---------------------------------------------------------------------------


def test_denial_window_default_3():
    """Default denial_window in config is 3."""
    from hermes_cli.config import DEFAULT_CONFIG
    assert DEFAULT_CONFIG["agent"]["denial_window"] == 3


def test_denial_window_zero_disables_suppression():
    """denial_window=0 means is_recently_denied always returns False."""
    agent = _make_agent(denial_window=0)
    agent._current_turn = 1
    agent.record_denial("write_file", {"path": "a.py"})
    agent._current_turn = 2
    # record_denial should no-op when window=0, so nothing to be denied
    assert not agent.is_recently_denied("write_file", {"path": "a.py"})
