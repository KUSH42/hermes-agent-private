"""PFR-1/2/3 — Prose vs Code Fence Routing Hardening tests.

14 tests across three classes:
  TestStrictFenceDetection  — 8 tests (PFR-1)
  TestUnclosedFenceDemote   — 3 tests (PFR-2)
  TestEmojiInProseFlow      — 3 tests (PFR-3)

Run with:
    pytest -o "addopts=" tests/tui/test_prose_fence_routing.py -v
"""
from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch

import pytest

from tests.tui.test_response_flow import make_engine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _feed(engine, *lines: str) -> None:
    """Feed one or more raw lines into the engine."""
    for line in lines:
        engine.process_line(line)


def _patch_block_complete(engine) -> None:
    """Replace _active_block.complete/flush with no-ops so tests don't need a Textual app."""
    block = engine._active_block
    if block is not None:
        block.complete = MagicMock()
        block.flush = MagicMock()


# ---------------------------------------------------------------------------
# PFR-1 — Harden streaming state machine transitions
# ---------------------------------------------------------------------------

class TestStrictFenceDetection:

    def test_indented_continuation_without_blank_line_is_prose(self):
        """Indented line immediately following prose does NOT open IN_INDENTED_CODE.

        CommonMark §4.4 requires the preceding line to be blank.
        """
        engine, log, panel = make_engine()
        _feed(engine, "chat msg", "    indented continuation")
        engine.flush()
        assert engine._state == "NORMAL"
        assert engine._active_block is None
        assert panel._mount_nonprose_block.call_count == 0

    def test_indented_block_after_blank_line_is_code(self):
        """Indented block preceded by a blank line opens IN_INDENTED_CODE (CommonMark §4.4)."""
        engine, log, panel = make_engine()
        _feed(engine, "chat msg", "")
        assert engine._state == "NORMAL", "blank line itself must not open code"
        engine.process_line("    code line")
        assert engine._state == "IN_INDENTED_CODE"
        assert engine._active_block is not None

    def test_fenced_code_block_open_close(self):
        """Backtick fence opens IN_CODE; matching close returns to NORMAL."""
        engine, log, panel = make_engine()
        engine.process_line("```py")
        assert engine._state == "IN_CODE"
        assert engine._active_block is not None
        _patch_block_complete(engine)
        engine.process_line("x = 1")
        engine.process_line("```")
        assert engine._state == "NORMAL"
        assert engine._active_block is None

    def test_fenced_tilde_block_open_close(self):
        """Tilde fence opens IN_CODE and closes on matching tilde fence."""
        engine, log, panel = make_engine()
        engine.process_line("~~~python")
        assert engine._state == "IN_CODE"
        assert engine._active_block is not None
        _patch_block_complete(engine)
        engine.process_line("x = 1")
        engine.process_line("~~~")
        assert engine._state == "NORMAL"
        assert engine._active_block is None

    def test_fenced_close_requires_matching_length(self):
        """A short close fence (3 backticks) does NOT close a longer open fence (4 backticks)."""
        engine, log, panel = make_engine()
        engine.process_line("````py")
        assert engine._state == "IN_CODE"
        assert engine._fence_depth == 4
        engine.process_line("```")   # 3 backticks — insufficient to close a depth-4 open
        assert engine._state == "IN_CODE", "short close must not terminate longer open"

    def test_two_space_indent_is_prose(self):
        """A line with only 2 leading spaces never opens IN_INDENTED_CODE (need 4+)."""
        engine, log, panel = make_engine()
        _feed(engine, "", "  two spaces")
        assert engine._state == "NORMAL"
        assert engine._active_block is None

    def test_inline_code_does_not_open_block(self):
        """Backtick-delimited inline code keeps state NORMAL."""
        engine, log, panel = make_engine()
        engine.process_line("`inline`")
        assert engine._state == "NORMAL"
        assert engine._active_block is None

    def test_source_like_lines_are_prose(self):
        """Two consecutive 'source-like' lines (import statements) stay in NORMAL.

        IN_SOURCE_LIKE heuristic removed — arbitrary prose must not enter code renderer.
        """
        engine, log, panel = make_engine()
        engine.process_line("import os")
        engine.process_line("import sys")
        assert engine._state == "NORMAL"
        assert engine._active_block is None
        assert panel._mount_nonprose_block.call_count == 0
        engine.flush()
        # Prose log received the lines (went through prose path, not code renderer)
        assert any("import" in line for line in log._plain_lines)


# ---------------------------------------------------------------------------
# PFR-2 — Close unclosed fence gracefully at message finalization
# ---------------------------------------------------------------------------

class TestUnclosedFenceDemote:

    def test_unclosed_backtick_fence_closes_at_finalize(self):
        """flush() gracefully closes an unclosed fenced code block."""
        engine, log, panel = make_engine()
        engine.process_line("```py")
        assert engine._state == "IN_CODE"
        # Patch complete/flush on the active block so flush() can call it without a live app
        _patch_block_complete(engine)
        engine.flush()
        assert engine._state == "NORMAL"
        assert engine._active_block is None

    def test_unclosed_fence_logs_warning(self, caplog):
        """flush() emits a WARNING containing 'unclosed code fence' and 'fence_char'."""
        engine, log, panel = make_engine()
        engine.process_line("```py")
        _patch_block_complete(engine)
        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.response_flow"):
            engine.flush()
        warning_messages = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert any("unclosed code fence" in m for m in warning_messages), (
            f"Expected 'unclosed code fence' warning; got: {warning_messages}"
        )
        assert any("fence_char" in m for m in warning_messages), (
            f"Expected 'fence_char' in warning; got: {warning_messages}"
        )

    def test_closed_fence_not_affected_at_finalize(self, caplog):
        """A properly closed fence leaves no WARNING on flush()."""
        engine, log, panel = make_engine()
        engine.process_line("```py")
        _patch_block_complete(engine)
        engine.process_line("x = 1")
        engine.process_line("```")
        assert engine._state == "NORMAL"
        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.response_flow"):
            engine.flush()
        warning_messages = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert not any("unclosed code fence" in m for m in warning_messages), (
            f"Unexpected 'unclosed code fence' warning after proper close: {warning_messages}"
        )


# ---------------------------------------------------------------------------
# PFR-3 — Emoji shortcode expansion regression gate
# ---------------------------------------------------------------------------

class TestEmojiInProseFlow:

    def test_prose_emoji_shortcode_expanded(self):
        """':tea:' fed as plain prose routes through the prose path, not the code renderer.

        With PFR-1 in place, no heuristic can divert it to a code block.
        The prose log receives the line; no code block is mounted.
        """
        engine, log, panel = make_engine()
        engine.process_line(":tea:")
        engine.flush()
        assert engine._state == "NORMAL"
        assert engine._active_block is None
        assert panel._mount_nonprose_block.call_count == 0
        # Text reached prose log (not swallowed by code renderer)
        assert log._plain_lines, "prose log must receive :tea: line"
        assert any(":tea:" in line for line in log._plain_lines)

    def test_code_block_emoji_shortcode_literal(self):
        """':tea:' inside a fenced code block is not expanded — code renderer appends raw text."""
        engine, log, panel = make_engine()
        engine.process_line("```")
        assert engine._state == "IN_CODE"
        active = engine._active_block
        assert active is not None
        # Patch complete/flush so we can close without a live app
        active.complete = MagicMock()
        active.flush = MagicMock()
        engine.process_line(":tea:")
        engine.process_line("```")
        assert engine._state == "NORMAL"
        # The raw ':tea:' line was stored in the code block's _code_lines, not prose log
        assert active._code_lines == [":tea:"], (
            f"Code block must store raw ':tea:'; got {active._code_lines!r}"
        )
        # Prose log must be empty (nothing routed to prose)
        assert log._plain_lines == []

    def test_integration_indented_prose_with_shortcode(self):
        """Indented ':tea:' without preceding blank line goes to prose (not IN_INDENTED_CODE).

        This is the key regression gate: before PFR-1 the indented line was routed to the
        code renderer, which left ':tea:' literal and unnumbered expansion impossible.
        After PFR-1 the blank-line gate ensures the line stays in prose.
        """
        engine, log, panel = make_engine()
        _feed(engine, "chat msg", "    :tea: continuation")
        engine.flush()
        assert engine._state == "NORMAL"
        assert engine._active_block is None
        assert panel._mount_nonprose_block.call_count == 0
        # Both lines must be in prose log (indented line did NOT open code block)
        all_prose = " ".join(log._plain_lines)
        assert ":tea:" in all_prose, (
            f"':tea:' must appear in prose log; got plain_lines={log._plain_lines!r}"
        )
