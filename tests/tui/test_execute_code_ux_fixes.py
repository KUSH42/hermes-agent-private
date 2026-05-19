"""Tests for execute_code UX fixes: H-SKL-EC-1, M-ERR-HDR-1, M-SEP-1."""
from __future__ import annotations

from unittest.mock import MagicMock, patch, PropertyMock

import pytest


# ---------------------------------------------------------------------------
# H-SKL-EC-1: skeleton dismissed on complete()
# ---------------------------------------------------------------------------

class TestSkeletonDismissed:
    def _make_block(self):
        from hermes_cli.tui.execute_code_block import ExecuteCodeBlock
        from textual.css.query import NoMatches

        block = ExecuteCodeBlock.__new__(ExecuteCodeBlock)
        # Satisfy all attributes accessed by complete()
        block._completed = False
        block._code_state = "finalized"
        block._code_lines = []
        block._line_scratch = ""
        block._code_line_count = 0
        block._user_toggled = False
        block._total_received = 0
        block._content_line_count = 0
        block._cached_cursor = MagicMock()   # avoids query_one("#code-live-cursor") call
        block._cached_code_log = None
        block._cached_output_log = None
        block._pre_mount_chunks = []
        block._skeleton_widget = None
        block._skeleton_timer = None
        block._skeleton_pulse_timer = None
        header = MagicMock()
        header._header_args = {}
        block._header = header
        block._tail = MagicMock()
        body = MagicMock()
        body.styles = MagicMock()
        block._body = body
        block._no_matches = NoMatches
        return block, NoMatches

    def test_regression_h_skl_ec_1_skeleton_dismissed_on_error(self):
        """complete(is_error=True) must clear _skeleton_widget."""
        block, NoMatches = self._make_block()
        mock_skeleton = MagicMock()
        mock_skeleton.is_mounted = True
        block._skeleton_widget = mock_skeleton

        with (
            patch.object(type(block), "_stop_all_managed", lambda self: None),
            patch.object(type(block), "_flush_pending", lambda self: None),
            patch.object(type(block), "query_one", side_effect=NoMatches()),
            patch.object(type(block), "_deregister_timer", lambda self, t: None),
        ):
            block.complete(duration="0.1s", is_error=True)

        assert block._skeleton_widget is None, "skeleton_widget must be cleared after complete()"
        mock_skeleton.remove.assert_called_once()

    def test_regression_h_skl_ec_1_skeleton_dismissed_on_success(self):
        """complete(is_error=False) must also clear _skeleton_widget."""
        block, NoMatches = self._make_block()
        mock_skeleton = MagicMock()
        mock_skeleton.is_mounted = True
        block._skeleton_widget = mock_skeleton

        with (
            patch.object(type(block), "_stop_all_managed", lambda self: None),
            patch.object(type(block), "_flush_pending", lambda self: None),
            patch.object(type(block), "query_one", side_effect=NoMatches()),
            patch.object(type(block), "_deregister_timer", lambda self, t: None),
            patch.object(type(block), "_try_mount_media", lambda self: None),
        ):
            block.complete(duration="0.1s", is_error=False)

        assert block._skeleton_widget is None, "skeleton_widget must be cleared after complete(success)"
        mock_skeleton.remove.assert_called_once()


# ---------------------------------------------------------------------------
# M-ERR-HDR-1: error category chip suppressed for RUNTIME / UNKNOWN
# ---------------------------------------------------------------------------

class TestErrorCategoryText:
    def _make_header_with_category(self, category):
        """Return a ToolHeader-like object with _error_category_text wired to a view_state."""
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        header = ToolHeader.__new__(ToolHeader)
        vs = MagicMock()
        vs.error_category = category
        panel = MagicMock()
        panel._view_state = vs
        header._panel = panel
        return header

    def test_regression_m_err_hdr_1_runtime_category_elided(self):
        """RUNTIME category must return empty string — no double-label."""
        from hermes_cli.tui.services.error_taxonomy import ErrorCategory
        header = self._make_header_with_category(ErrorCategory.RUNTIME)
        result = header._error_category_text()
        assert result == "", f"Expected '' for RUNTIME, got {result!r}"

    def test_regression_m_err_hdr_1_unknown_category_elided(self):
        """UNKNOWN category must return empty string."""
        from hermes_cli.tui.services.error_taxonomy import ErrorCategory
        header = self._make_header_with_category(ErrorCategory.UNKNOWN)
        result = header._error_category_text()
        assert result == "", f"Expected '' for UNKNOWN, got {result!r}"

    def test_regression_m_err_hdr_1_timeout_category_shown(self):
        """TIMEOUT is a meaningful category — chip text must be non-empty."""
        from hermes_cli.tui.services.error_taxonomy import ErrorCategory
        header = self._make_header_with_category(ErrorCategory.TIMEOUT)
        result = header._error_category_text()
        assert result != "", "TIMEOUT category should produce chip text"
        assert "timeout" in result.lower()


# ---------------------------------------------------------------------------
# M-SEP-1: OutputSeparator fills available width
# ---------------------------------------------------------------------------

class TestOutputSeparator:
    def test_regression_m_sep_1_separator_fills_block_width(self):
        """render() at width=80 must produce exactly 80 chars."""
        from hermes_cli.tui.execute_code_block import OutputSeparator
        from rich.text import Text
        from textual.geometry import Size
        sep = OutputSeparator.__new__(OutputSeparator)
        with patch.object(type(sep), "size", new_callable=PropertyMock, return_value=Size(80, 1)):
            result = sep.render()
        assert isinstance(result, Text)
        plain = result.plain
        assert len(plain) == 80, f"Expected 80 chars, got {len(plain)}: {plain!r}"

    def test_regression_m_sep_1_separator_short_width(self):
        """render() at small width must not crash and clamps to at least 10 chars."""
        from hermes_cli.tui.execute_code_block import OutputSeparator
        from textual.geometry import Size
        sep = OutputSeparator.__new__(OutputSeparator)
        # size.width=5 → clamped to max(5, 10)=10, so length is 10
        with patch.object(type(sep), "size", new_callable=PropertyMock, return_value=Size(5, 1)):
            result = sep.render()
        plain = result.plain
        assert len(plain) == 10, f"Clamped width=10, expected 10 chars, got {len(plain)}"
