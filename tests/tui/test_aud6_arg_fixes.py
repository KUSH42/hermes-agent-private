"""Tests for AUD6-ARG: _format_arg_summary redundancy suppression."""
from __future__ import annotations

import pytest

from hermes_cli.tui._arg_restate import _BODY_RESTATES_ARG, _arg_summary_skip_keys
from hermes_cli.tui.tool_panel._completion import (
    _fmt_arg_preview,
    _ToolPanelCompletionMixin,
)


# ---------------------------------------------------------------------------
# Module-level helper tests
# ---------------------------------------------------------------------------

class TestArgSummarySkipKeys:
    def test_browser_scroll_direction_in_skip(self):
        assert "direction" in _arg_summary_skip_keys("browser_scroll")

    def test_browser_navigate_url_in_skip(self):
        assert "url" in _arg_summary_skip_keys("browser_navigate")

    def test_browser_snapshot_full_in_skip(self):
        assert "full" in _arg_summary_skip_keys("browser_snapshot")

    def test_skill_name_in_skip(self):
        assert "name" in _arg_summary_skip_keys("skill")

    def test_skill_skill_in_skip(self):
        assert "skill" in _arg_summary_skip_keys("skill")

    def test_bash_not_in_map_returns_empty(self):
        assert _arg_summary_skip_keys("Bash") == frozenset()

    def test_unknown_tool_returns_empty(self):
        assert _arg_summary_skip_keys("unknown_tool_xyz") == frozenset()

    def test_mcp_prefixed_browser_scroll_normalized(self):
        assert "direction" in _arg_summary_skip_keys("mcp__playwright__browser_scroll")

    def test_empty_string_returns_empty(self):
        assert _arg_summary_skip_keys("") == frozenset()


class TestFmtArgPreview:
    def test_newline_replaced_with_space(self):
        assert "\n" not in _fmt_arg_preview("line1\nline2")

    def test_strip_leading_trailing_whitespace(self):
        assert _fmt_arg_preview("  hello  ") == "hello"

    def test_truncates_at_120(self):
        long_s = "x" * 130
        result = _fmt_arg_preview(long_s)
        assert result.endswith("…")
        assert len(result) == 121  # 120 + ellipsis

    def test_no_ellipsis_at_exact_120(self):
        s = "x" * 120
        result = _fmt_arg_preview(s)
        assert not result.endswith("…")

    def test_converts_non_string(self):
        assert _fmt_arg_preview(42) == "42"


# ---------------------------------------------------------------------------
# _format_arg_summary method tests
# ---------------------------------------------------------------------------

class _Stub(_ToolPanelCompletionMixin):
    def __init__(self, tool_name: str, args: dict):
        self._tool_name = tool_name
        self._tool_args = args


class TestMArg1SuppressRestatedArgs:
    def test_browser_scroll_direction_suppressed(self):
        s = _Stub("browser_scroll", {"direction": "down"})
        assert s._format_arg_summary() == ""

    def test_browser_navigate_url_suppressed(self):
        s = _Stub("browser_navigate", {"url": "https://apnews.com"})
        assert s._format_arg_summary() == ""

    def test_browser_snapshot_full_bool_suppressed(self):
        s = _Stub("browser_snapshot", {"full": False})
        assert s._format_arg_summary() == ""

    def test_skill_name_suppressed(self):
        s = _Stub("skill", {"name": "news"})
        assert s._format_arg_summary() == ""

    def test_skill_with_args_kwarg_shows_args(self):
        s = _Stub("skill", {"name": "news", "args": "top stories"})
        assert s._format_arg_summary() == "top stories"

    def test_browser_snapshot_with_selector_shows_selector(self):
        s = _Stub("browser_snapshot", {"full": False, "selector": ".main"})
        assert s._format_arg_summary() == ".main"

    def test_bash_command_unchanged(self):
        s = _Stub("Bash", {"command": "ls -la"})
        assert s._format_arg_summary() == "ls -la"

    def test_mcp_prefixed_tool_name_normalized(self):
        s = _Stub("mcp__playwright__browser_scroll", {"direction": "up"})
        assert s._format_arg_summary() == ""

    def test_empty_args_returns_empty(self):
        s = _Stub("Bash", {})
        assert s._format_arg_summary() == ""

    def test_none_args_returns_empty(self):
        s = _Stub("Bash", None)
        assert s._format_arg_summary() == ""


class TestMArg2BoolNormalization:
    def test_bool_true_renders_yes(self):
        s = _Stub("unknown_tool", {"verbose": True})
        assert s._format_arg_summary() == "yes"

    def test_bool_false_renders_no(self):
        s = _Stub("unknown_tool", {"flag": False})
        assert s._format_arg_summary() == "no"

    def test_int_zero_unchanged(self):
        s = _Stub("unknown_tool", {"count": 0})
        assert s._format_arg_summary() == "0"

    def test_int_nonzero_unchanged(self):
        s = _Stub("unknown_tool", {"count": 5})
        assert s._format_arg_summary() == "5"


class TestLArg1NewlineStrip:
    def test_multiline_value_collapses(self):
        s = _Stub("skill", {"name": "news", "args": "line1\nline2"})
        result = s._format_arg_summary()
        assert "\n" not in result
        assert result == "line1 line2"

    def test_known_priority_key_also_stripped(self):
        s = _Stub("Bash", {"command": "echo 'hello\nworld'"})
        result = s._format_arg_summary()
        assert "\n" not in result
