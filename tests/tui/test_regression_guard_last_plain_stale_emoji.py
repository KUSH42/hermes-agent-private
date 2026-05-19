"""Regression: _guard_last_plain stale after _write_prose_inline_emojis causes spaces-variant duplicate.

Bug: when a streaming line like "foo :pepepunch: bar" arrives via the emoji path
(_write_prose_inline_emojis), _guard_last_plain was not updated. A subsequent
spaces-variant duplicate "foo     bar" (where the shortcode was replaced by spaces)
arrived via the prose path, where _guard_cumulative_prefix saw it as a forward
extension of the stale partial "foo " baseline — bypassing the CSDP-2 ring check
entirely, committing a visible duplicate.

Fix: _write_prose_inline_emojis now sets self._guard_last_plain = plain after
every commit path so the guard is anchored to the full emoji line.
"""
from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from rich.text import Text

from hermes_cli.tui.response_flow import ResponseFlowEngine
from hermes_cli.tui.emoji_registry import EmojiEntry


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------


class _StubProseLog:
    def __init__(self, width: int = 186) -> None:
        self._content_width = width
        self.calls: list[tuple] = []
        self._inline_lines: dict = {}
        self.scroll_offset = SimpleNamespace(y=0)
        self.max_scroll_y = 0

    @property
    def scrollable_content_region(self):
        from textual.geometry import Region
        return Region(0, 0, self._content_width, 100)

    @property
    def size(self):
        from textual.geometry import Size
        return Size(self._content_width, 100)

    @property
    def app(self):
        return SimpleNamespace(size=SimpleNamespace(width=self._content_width + 6))

    def write_with_source(self, styled, plain, *a, **kw) -> None:
        self.calls.append(("wws", plain))

    def write(self, content, *a, **kw) -> None:
        self.calls.append(("write",))

    def write_inline(self, spans, *a, **kw) -> bool:
        self.calls.append(("write_inline",))
        return True

    def clear(self) -> None:
        self.calls.append(("clear",))

    @property
    def lines(self):
        return []


class _StubRegistry:
    """Minimal dict-backed emoji registry stub."""

    def __init__(self, names: list[str]) -> None:
        self._entries = {
            name: EmojiEntry(
                name=name,
                path=Path("/dev/null"),
                description="",
                pil_image=None,
                cell_width=2,
                cell_height=1,
            )
            for name in names
        }

    def get(self, name: str) -> "EmojiEntry | None":
        return self._entries.get(name)


def _make_engine(registered_emojis: list[str] | None = None) -> tuple[ResponseFlowEngine, _StubProseLog]:
    stub = _StubProseLog()
    panel = MagicMock()
    panel.app._thread_id = threading.get_ident()
    panel.app.call_from_thread = MagicMock(side_effect=lambda fn, *a, **kw: fn(*a, **kw))
    panel.current_prose_log = MagicMock(return_value=stub)
    panel.response_log = stub
    eng = ResponseFlowEngine.__new__(ResponseFlowEngine)
    eng._init_fields()
    eng._panel = panel
    eng._prose_log = stub
    eng._tracked_prose_log = stub
    eng._skin_vars = {}
    eng._pygments_theme = "monokai"
    eng._math_enabled = False
    eng._math_renderer_mode = "unicode"
    eng._math_dpi = 150
    eng._math_max_rows = 12
    eng._mermaid_enabled = False
    eng._citations_enabled = False
    eng._emoji_images_enabled = True
    eng._DUP_TRACE_ENABLED = False
    if registered_emojis:
        eng._emoji_registry = _StubRegistry(registered_emojis)
        # _has_image_support() calls kitty_graphics.get_caps() which returns NONE in tests;
        # override so the emoji path is exercised without a real terminal.
        eng._has_image_support = lambda: True
    else:
        eng._emoji_registry = None
        eng._emoji_images_enabled = False
    return eng, stub


def _write_emoji_line(eng: ResponseFlowEngine, plain: str) -> bool:
    """Call _write_prose_inline_emojis directly."""
    return eng._write_prose_inline_emojis(Text(plain), plain)


def _write_prose_line(eng: ResponseFlowEngine, plain: str) -> None:
    """Call _write_prose directly (prose path, no emoji)."""
    eng._write_prose(Text(plain), plain)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestGuardLastPlainSyncAfterEmojiPath:
    def test_guard_last_plain_updated_after_apply_write_to_log(self) -> None:
        """After _write_prose_inline_emojis rewrites via _apply_write_to_log,
        _guard_last_plain must reflect the full emoji plain, not the old partial."""
        eng, _ = _make_engine(["pepepunch"])

        # Step 1: partial line arrives via prose path (streaming)
        _write_prose_line(eng, "There u go bestie ")
        assert eng._guard_last_plain == "There u go bestie "

        # Step 2: emoji extension arrives via emoji path (forward extension rewrite)
        full_plain = "There u go bestie :pepepunch: Rheinmetall's chart"
        result = _write_emoji_line(eng, full_plain)
        assert result is True

        # Guard must now be anchored to the full emoji line, not the stale partial
        assert eng._guard_last_plain == full_plain

    def test_spaces_variant_duplicate_dropped_after_emoji_commit(self) -> None:
        """The spaces-variant duplicate ('foo     bar' where ':emoji: ' was) must not
        be committed when the emoji line was already emitted and is in the ring."""
        eng, stub = _make_engine(["pepepunch"])

        # Step 1: partial streaming line
        _write_prose_line(eng, "There u go bestie ")
        initial_commits = len(eng._log_plains)

        # Step 2: emoji extension → rewrites log in place
        full_plain = "There u go bestie :pepepunch: Rheinmetall's chart"
        _write_emoji_line(eng, full_plain)

        after_emoji_commits = len(eng._log_plains)
        # No new entry — rewrite_to_log keeps same length
        assert after_emoji_commits == initial_commits

        # Step 3: duplicate arrives with spaces where shortcode was
        # cell_width=2 → 2 spaces, plus surrounding spaces = 5 total
        spaces_variant = "There u go bestie     Rheinmetall's chart"
        _write_prose_line(eng, spaces_variant)

        # Must NOT have grown the log
        assert len(eng._log_plains) == after_emoji_commits, (
            "spaces-variant duplicate was committed — _guard_last_plain was stale"
        )

    def test_guard_last_plain_updated_after_commit_to_log_inline_else(self) -> None:
        """When no prefix relation exists, _commit_to_log_inline is called.
        _guard_last_plain must still be updated to the full emoji plain."""
        eng, _ = _make_engine(["pepepunch"])

        # No previous line — first call goes to else: _commit_to_log_inline(...)
        full_plain = "Brand new line :pepepunch: tada"
        result = _write_emoji_line(eng, full_plain)
        assert result is True

        assert eng._guard_last_plain == full_plain

    def test_duplicate_dropped_when_emoji_line_is_first_commit(self) -> None:
        """Even when the emoji line is the first commit (else path), a subsequent
        spaces-variant duplicate must be dropped via CSDP-2."""
        eng, _ = _make_engine(["pepepunch"])

        full_plain = "Brand new line :pepepunch: tada"
        _write_emoji_line(eng, full_plain)
        after_emoji = len(eng._log_plains)

        spaces_variant = "Brand new line    tada"
        _write_prose_line(eng, spaces_variant)

        assert len(eng._log_plains) == after_emoji, (
            "spaces-variant duplicate committed when emoji line was the first entry"
        )

    def test_non_duplicate_prose_still_commits_after_emoji_line(self) -> None:
        """Distinct prose lines following an emoji line must still be committed."""
        eng, _ = _make_engine(["pepepunch"])

        _write_emoji_line(eng, "Hello :pepepunch: world")
        after_emoji = len(eng._log_plains)

        _write_prose_line(eng, "Totally different content here")

        assert len(eng._log_plains) > after_emoji
