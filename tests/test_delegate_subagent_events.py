"""Spec A SAEV-1 + SAEV-3 tests — subagent event vocabulary.

Tests the relay layer in `tools/delegate_tool.py:_build_child_progress_callback`:
- SAEV-1: TASK_TOOL_COMPLETED is now relayed as `subagent.tool_complete`.
- SAEV-3: TASK_THINKING dual-emits `subagent.thinking` + a
  `subagent.reasoning_open/_delta/_close` envelope; close fires at every
  non-reasoning branch.

All tests use a `Mock()` parent_cb; no real subagent spawn.
"""
from __future__ import annotations

from unittest.mock import Mock

import pytest

from tools.delegate_tool import (
    DelegateEvent,
    _build_child_progress_callback,
)


def _make_cb(parent_cb=None, spinner=None):
    """Construct a child progress callback for tests.

    `_build_child_progress_callback` returns None when both spinner and
    parent_cb are absent — tests always pass at least one.
    """
    # parent_agent stub: only `tool_progress_callback` is read.
    parent_agent = type("ParentAgent", (), {"tool_progress_callback": parent_cb})()
    # Inject spinner via the private attribute that the real code reads.
    parent_agent._delegate_spinner = spinner
    cb = _build_child_progress_callback(
        task_index=0,
        goal="run a tiny task",
        parent_agent=parent_agent,
        task_count=1,
        subagent_id="sub-1",
        parent_id=None,
        depth=1,
        model=None,
        toolsets=None,
    )
    return cb


def _event_types(parent_cb: Mock) -> list[str]:
    """Extract the ordered list of event_type strings parent_cb received."""
    return [call.args[0] for call in parent_cb.call_args_list]


# ─────────────────────────────────────────────────────────────────────────────
# SAEV-1: subagent.tool_complete relay
# ─────────────────────────────────────────────────────────────────────────────


class TestSAEV1ToolComplete:
    """SAEV-1 — relay TASK_TOOL_COMPLETED upstream as subagent.tool_complete.

    Why: child tool completions were dropped (delegate_tool.py:797 early
    return), so the TUI cannot mark nested tool blocks COMPLETED.
    """

    def test_tool_complete_relayed_legacy_string(self):
        parent_cb = Mock()
        cb = _make_cb(parent_cb=parent_cb)
        cb("tool.completed", "read_file", None, None, is_error=False, duration=1.2)
        # legacy string maps to TASK_TOOL_COMPLETED → subagent.tool_complete
        types = _event_types(parent_cb)
        assert "subagent.tool_complete" in types
        # Exactly one tool_complete (no double-emit)
        assert types.count("subagent.tool_complete") == 1

    def test_tool_complete_relayed_enum(self):
        parent_cb = Mock()
        cb = _make_cb(parent_cb=parent_cb)
        cb(DelegateEvent.TASK_TOOL_COMPLETED, "read_file", None, None,
           is_error=False, duration=1.2)
        types = _event_types(parent_cb)
        assert types.count("subagent.tool_complete") == 1

    def test_tool_complete_forwards_all_kwargs(self):
        """SAEV-1 must forward **kwargs verbatim so consumers see is_error,
        duration, error_kind, tool_call_id (SAEV-2 contract)."""
        parent_cb = Mock()
        cb = _make_cb(parent_cb=parent_cb)
        cb("tool.completed", "read_file", None, None,
           is_error=True, duration=1.2, error_kind="EACCES", tool_call_id="abc")
        calls = [c for c in parent_cb.call_args_list
                 if c.args[0] == "subagent.tool_complete"]
        assert len(calls) == 1
        kw = calls[0].kwargs
        assert kw.get("is_error") is True
        assert kw.get("duration") == 1.2
        assert kw.get("error_kind") == "EACCES"
        assert kw.get("tool_call_id") == "abc"

    def test_tool_complete_no_relay_when_parent_cb_absent(self):
        """spinner-only mode: no parent_cb means no relay. Should not crash."""
        spinner = Mock()
        cb = _make_cb(parent_cb=None, spinner=spinner)
        # Should not raise
        cb("tool.completed", "read_file", None, None, is_error=False, duration=1.2)
        # spinner has no completion side-effect today (verified by reading
        # the TASK_TOOL_COMPLETED branch — no spinner.print_above call there)
        spinner.print_above.assert_not_called()


# ─────────────────────────────────────────────────────────────────────────────
# SAEV-3: reasoning span vocabulary + dual-emit
# ─────────────────────────────────────────────────────────────────────────────


class TestSAEV3Reasoning:
    """SAEV-3 — reasoning_open/_delta/_close envelope around TASK_THINKING.

    Why: TUI needs span-scoped reasoning rendering inside SubAgentPanel body.
    Legacy `subagent.thinking` is dual-emitted to satisfy existing test at
    tests/agent/test_subagent_progress.py:160 and any external consumers.
    """

    def test_reasoning_open_fires_once_per_span(self):
        """Three consecutive THINKING → 1 reasoning_open, 3 reasoning_delta,
        0 reasoning_close (span still open at end)."""
        parent_cb = Mock()
        cb = _make_cb(parent_cb=parent_cb)
        for text in ("hmm", "let me think", "trying X"):
            cb("reasoning.available", "_thinking", text, None)
        types = _event_types(parent_cb)
        assert types.count("subagent.reasoning_open") == 1
        assert types.count("subagent.reasoning_delta") == 3
        assert types.count("subagent.reasoning_close") == 0

    def test_reasoning_close_on_tool_start_then_reopen_on_next_thinking(self):
        """Span closes when leaving reasoning, reopens cleanly on next THINKING."""
        parent_cb = Mock()
        cb = _make_cb(parent_cb=parent_cb)
        cb("reasoning.available", "_thinking", "thought 1", None)
        cb("tool.started", "read_file", "file.py", {"path": "file.py"})
        cb("reasoning.available", "_thinking", "thought 2", None)
        types = _event_types(parent_cb)
        # Sequence: thinking, open, delta, tool, close, thinking, open, delta
        i_close = types.index("subagent.reasoning_close")
        i_tool = types.index("subagent.tool")  # tool.started → subagent.tool
        # close must come AFTER tool relay (close fires at top of TASK_TOOL_STARTED
        # branch BEFORE the tool relay) — actually close fires BEFORE the tool
        # relay because _close_reasoning_span_if_open() is called first.
        # So close index < tool index.
        assert i_close < i_tool
        # Then a second open after the tool
        i_open_2 = types.index("subagent.reasoning_open", i_tool)
        assert i_open_2 > i_tool

    def test_reasoning_close_on_subagent_complete(self):
        """Span closes on subagent.complete before complete is relayed."""
        parent_cb = Mock()
        cb = _make_cb(parent_cb=parent_cb)
        cb("reasoning.available", "_thinking", "final thought", None)
        cb("subagent.complete", preview="done", status="completed",
           duration_seconds=1.0, summary="all good")
        types = _event_types(parent_cb)
        i_close = types.index("subagent.reasoning_close")
        i_complete = types.index("subagent.complete")
        assert i_close < i_complete

    def test_legacy_thinking_still_emitted(self):
        """`subagent.thinking` must still fire (regression test for
        tests/agent/test_subagent_progress.py:160)."""
        parent_cb = Mock()
        cb = _make_cb(parent_cb=parent_cb)
        cb("reasoning.available", "_thinking", "hmm", None)
        types = _event_types(parent_cb)
        assert "subagent.thinking" in types
        # Exactly one per THINKING input
        assert types.count("subagent.thinking") == 1

    def test_spinner_prints_per_delta(self):
        """CLI UX preserved: spinner prints on every THINKING (not gated on span)."""
        parent_cb = Mock()
        spinner = Mock()
        cb = _make_cb(parent_cb=parent_cb, spinner=spinner)
        cb("reasoning.available", "_thinking", "a", None)
        cb("reasoning.available", "_thinking", "b", None)
        cb("reasoning.available", "_thinking", "c", None)
        assert spinner.print_above.call_count == 3
