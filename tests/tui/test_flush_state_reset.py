"""Tests for flush() state reset hardening and _route_partial exception recovery.

Spec: 2026-05-13-tui-spec-08-flush-state-reset.md (STR-7, STR-11, STR-20)
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.response_flow import ResponseFlowEngine

# ---------------------------------------------------------------------------
# Shared stub builder (mirrors test_response_flow_no_duplication.py pattern)
# ---------------------------------------------------------------------------


def _make_engine() -> ResponseFlowEngine:
    """Construct a ResponseFlowEngine with minimal stubs — no Textual app required."""

    class _ProseLogStub:
        def write_with_source(self, styled, plain, *args, **kwargs) -> None:
            pass

        def write(self, content, *args, **kwargs) -> None:
            pass

        def write_inline(self, spans) -> None:
            pass

        def clear(self) -> None:
            pass

    prose_log = _ProseLogStub()
    panel = MagicMock()
    panel.current_prose_log.return_value = prose_log
    panel.show_response_rule = MagicMock()
    panel.app._thread_id = threading.get_ident()
    panel.app.call_from_thread = MagicMock()
    eng = ResponseFlowEngine(panel=panel)
    eng._prose_log = prose_log
    eng._tracked_prose_log = prose_log
    return eng


# ---------------------------------------------------------------------------
# TestFlushFieldResets — STR-7 / STR-20 (5 tests)
# ---------------------------------------------------------------------------


class TestFlushFieldResets:
    """flush() must reset all five per-line parser state fields to their init defaults."""

    def test_section_rule_pending_blank_cleared(self) -> None:
        eng = _make_engine()
        eng._section_rule_pending_blank = True
        eng.flush()
        assert eng._section_rule_pending_blank is False

    def test_prev_raw_cleared(self) -> None:
        eng = _make_engine()
        eng._prev_raw = "```py"
        eng.flush()
        assert eng._prev_raw == ""

    def test_pending_code_intro_cleared(self) -> None:
        eng = _make_engine()
        eng._pending_code_intro = True
        eng.flush()
        assert eng._pending_code_intro is False

    def test_list_cont_indent_cleared(self) -> None:
        eng = _make_engine()
        eng._list_cont_indent = "    "
        eng.flush()
        assert eng._list_cont_indent == ""

    def test_first_fence_in_turn_reset(self) -> None:
        eng = _make_engine()
        eng._first_fence_in_turn = False
        eng.flush()
        assert eng._first_fence_in_turn is True


# ---------------------------------------------------------------------------
# TestRoutePartialExceptionRecovery — STR-11 (1 test)
# ---------------------------------------------------------------------------


class TestRoutePartialExceptionRecovery:
    """_route_partial exception handler must reset _state to NORMAL immediately."""

    def test_route_partial_exception_resets_state(self) -> None:
        eng = _make_engine()
        eng._state = "IN_CODE"
        bad_block = MagicMock(spec=["feed_partial", "is_mounted"])
        bad_block.is_mounted = True
        bad_block.feed_partial.side_effect = RuntimeError("widget gone")
        eng._active_block = bad_block

        eng._route_partial("x")

        assert eng._state == "NORMAL", "_state must be NORMAL after feed_partial raises"
        assert eng._active_block is None, "_active_block must be cleared after feed_partial raises"

        # _clear_partial_preview must not raise: because _state == "NORMAL" the
        # IN_CODE/IN_INDENTED_CODE branch is skipped and only _partial = "" executes.
        eng._clear_partial_preview()  # must not raise
