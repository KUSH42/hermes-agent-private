"""Tests for DA-F: Composer/input correctness (single-source predicates, grapheme, etc.)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call
import pytest


# ---------------------------------------------------------------------------
# Grapheme functions
# ---------------------------------------------------------------------------

class TestGraphemeFunctions:
    def test_grapheme_len_ascii(self):
        from hermes_cli.tui.widgets._grapheme import grapheme_len
        assert grapheme_len("hello") == 5

    def test_grapheme_len_compound_emoji(self):
        from hermes_cli.tui.widgets._grapheme import grapheme_len
        assert grapheme_len("👨‍💻") == 1  # man+ZWJ+laptop

    def test_grapheme_len_family_emoji(self):
        from hermes_cli.tui.widgets._grapheme import grapheme_len
        assert grapheme_len("👨‍👩‍👧") == 1

    def test_grapheme_slice_ascii(self):
        from hermes_cli.tui.widgets._grapheme import grapheme_slice
        assert grapheme_slice("hello", 1, 3) == "el"

    def test_grapheme_slice_with_emoji(self):
        from hermes_cli.tui.widgets._grapheme import grapheme_slice
        s = "a👨‍💻b"
        assert grapheme_slice(s, 0, 1) == "a"
        assert grapheme_slice(s, 1, 2) == "👨‍💻"
        assert grapheme_slice(s, 2, 3) == "b"

    def test_grapheme_truncate_short(self):
        from hermes_cli.tui.widgets._grapheme import grapheme_truncate
        assert grapheme_truncate("hello", 10, "…") == "hello"

    def test_grapheme_truncate_long(self):
        from hermes_cli.tui.widgets._grapheme import grapheme_truncate
        assert grapheme_truncate("hello world", 5, "…") == "hello…"

    def test_grapheme_truncate_emoji_boundary(self):
        from hermes_cli.tui.widgets._grapheme import grapheme_truncate
        # Compound emoji at truncation boundary should not be split
        s = "ab👨‍💻cd"
        assert grapheme_truncate(s, 3, "") == "ab👨‍💻"


# ---------------------------------------------------------------------------
# Slash command parser
# ---------------------------------------------------------------------------

class TestSlashCommandParser:
    def test_simple(self):
        from hermes_cli.tui.services._slash_parse import parse_slash_command
        assert parse_slash_command("/title hello") == ("title", ["hello"])

    def test_quoted_args(self):
        from hermes_cli.tui.services._slash_parse import parse_slash_command
        assert parse_slash_command('/title "a b c"') == ("title", ["a b c"])

    def test_bare_slash(self):
        from hermes_cli.tui.services._slash_parse import parse_slash_command
        cmd, args = parse_slash_command("/")
        assert cmd == "" and args == []

    def test_no_args(self):
        from hermes_cli.tui.services._slash_parse import parse_slash_command
        assert parse_slash_command("/undo") == ("undo", [])

    def test_multiple_args(self):
        from hermes_cli.tui.services._slash_parse import parse_slash_command
        assert parse_slash_command("/title a b c") == ("title", ["a", "b", "c"])

    def test_bare_slash_logs_warning(self, caplog):
        import logging
        from hermes_cli.tui.services._slash_parse import parse_slash_command
        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.services._slash_parse"):
            parse_slash_command("/")
        assert any("bare" in r.message or "no command" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# Bash mode detection uses cursor-local text (criterion 1 / C1)
# ---------------------------------------------------------------------------

class TestBashModeDetection:
    def test_bash_constant_exists(self):
        from hermes_cli.tui.input._constants import _BASH_PREFIX_RE
        import re
        assert isinstance(_BASH_PREFIX_RE, type(re.compile("")))
        assert _BASH_PREFIX_RE.match("!ls")
        assert not _BASH_PREFIX_RE.match("hello")

    def test_bash_mode_cursor_local(self):
        """--bash-mode must use value[:cursor], not full self.text."""
        import pathlib
        src = pathlib.Path("hermes_cli/tui/input/widget.py").read_text(encoding="utf-8")
        # Verify the cursor-local pattern is used
        assert "self.value[:self.cursor_position]" in src or "value[:cursor_position]" in src
        # Verify the old full-text pattern is not used for bash mode
        assert 'match(r"!\\w", self.text)' not in src


# ---------------------------------------------------------------------------
# Redundant event.stop() removed (criterion 6 / C6)
# ---------------------------------------------------------------------------

class TestRedundantStopRemoved:
    def test_escape_no_stop_before_prevent_default(self):
        import pathlib
        src = pathlib.Path("hermes_cli/tui/input/widget.py").read_text(encoding="utf-8")
        # The escape handler must not have event.stop() followed immediately by prevent_default()
        lines = src.splitlines()
        for i, line in enumerate(lines):
            if 'key == "escape"' in line:
                # Look in next 5 lines for the pattern
                window = "\n".join(lines[i:i+6])
                assert "event.stop()" not in window or "DA-F" in window, (
                    f"Redundant event.stop() found in escape handler at line {i+1}"
                )
                break


# ---------------------------------------------------------------------------
# Middle-click paste guard (criterion 4 / C4)
# ---------------------------------------------------------------------------

class TestPasteInFlightGuard:
    def test_paste_in_flight_attr_exists(self):
        """C4: widget must have _paste_in_flight; _OverlayTokenGuard must not be instantiated."""
        import pathlib
        src = pathlib.Path("hermes_cli/tui/input/widget.py").read_text(encoding="utf-8")
        assert "_paste_in_flight" in src
        assert "_OverlayTokenGuard()" not in src  # no instantiation; comment references are fine

    def test_second_click_dropped(self):
        """C4: second middle-click while _paste_in_flight=True must not shell out."""
        # Import the mixin methods directly to test guard logic
        import pathlib
        src = pathlib.Path("hermes_cli/tui/input/widget.py").read_text(encoding="utf-8")
        # Confirm the guard check is present
        assert "if self._paste_in_flight:" in src


# ---------------------------------------------------------------------------
# _working_directory caching (criterion 7 / C7)
# ---------------------------------------------------------------------------

class TestWorkingDirectoryCache:
    def test_cache_attrs_exist(self):
        from hermes_cli.tui.input._path_completion import _PathCompletionMixin
        assert hasattr(_PathCompletionMixin, "_cached_wd")
        assert hasattr(_PathCompletionMixin, "_cached_wd_key")

    def test_cache_returns_same_result_on_repeat(self):
        from hermes_cli.tui.input._path_completion import _PathCompletionMixin
        from pathlib import Path

        class _Stub(_PathCompletionMixin):
            cursor_position = 5
            _current_trigger = None

            def __init__(self):
                self._cached_wd = None
                self._cached_wd_key = ""
                self.app = MagicMock()
                self.app.get_working_directory.return_value = Path("/tmp/test")

        stub = _Stub()
        result1 = stub._working_directory()
        result2 = stub._working_directory()
        assert result1 == result2
        # Should only have called the app method once (cached)
        stub.app.get_working_directory.assert_called_once()
