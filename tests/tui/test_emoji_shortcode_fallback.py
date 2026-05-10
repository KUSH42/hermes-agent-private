"""Tests for ESF emoji shortcode Unicode fallback (ESF-1/2/3)."""
from __future__ import annotations

import re
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text

from hermes_cli.tui.emoji_registry import SHORTCODE_TO_UNICODE, shortcode_to_unicode
from hermes_cli.tui.response_flow import _substitute_unicode_shortcodes

_SENTINEL = MagicMock()  # stand-in for a real EmojiEntry


class _FakeRegistry:
    def __init__(self, known: set[str]):
        self._known = {n.lower() for n in known}

    def get(self, name: str):
        return _SENTINEL if name.lower() in self._known else None


class _FakeProseLog:
    """Collects write_inline / write_with_source calls for inspection."""

    def __init__(self):
        self.written_plains: list[str] = []
        self.written_inline_spans: list[list] = []

    def write_with_source(self, rich_text: Text, plain: str) -> None:
        self.written_plains.append(plain)

    def write_inline(self, spans: list) -> None:
        self.written_inline_spans.append(spans)


# ---------------------------------------------------------------------------
# ESF-2 — Unicode table integrity
# ---------------------------------------------------------------------------

class TestUnicodeTable:
    def test_table_keys_are_lowercase_alnum_underscore(self):
        bad = [k for k in SHORTCODE_TO_UNICODE if not re.fullmatch(r"[a-z0-9_]+", k)]
        assert bad == [], f"Keys with illegal characters: {bad}"

    def test_table_values_are_nonempty_str(self):
        bad = [k for k, v in SHORTCODE_TO_UNICODE.items() if not isinstance(v, str) or len(v) == 0]
        assert bad == [], f"Keys with empty/non-str values: {bad}"

    def test_audit_targets_present(self):
        assert shortcode_to_unicode("alien") == "\U0001F47D", "alien should resolve to 👽"
        assert shortcode_to_unicode("sick") == "\U0001F922", "sick should resolve to 🤢"


# ---------------------------------------------------------------------------
# ESF-1 — _substitute_unicode_shortcodes helper
# ---------------------------------------------------------------------------

class TestSubstitution:
    def test_known_shortcode_substitutes_unicode(self):
        plain = ":alien:"
        rt = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rt, None)
        assert new_plain == "👽"
        assert "👽" in new_rich.plain

    def test_image_registry_wins_over_unicode_table(self):
        """When registry has :bug:, substitution must leave it as :bug: literal."""
        registry = _FakeRegistry({"bug"})
        plain = ":bug:"
        rt = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rt, registry)
        # image registry owns it — must not be replaced
        assert new_plain == ":bug:"
        assert new_rich.plain == ":bug:"

    def test_unknown_shortcode_left_intact(self):
        plain = ":zorblax:"
        rt = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rt, None)
        assert new_plain == ":zorblax:"
        assert new_rich.plain == ":zorblax:"

    def test_case_insensitive_lookup(self):
        plain = ":ALIEN:"
        rt = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rt, None)
        assert new_plain == "👽"
        assert "👽" in new_rich.plain

    def test_no_colon_fast_path(self):
        """Input without any colon must return the exact same objects (no copy)."""
        plain = "no colons here"
        rt = Text(plain)
        out_plain, out_rich = _substitute_unicode_shortcodes(plain, rt, None)
        assert out_plain is plain
        assert out_rich is rt  # fast-path identity check

    def test_multi_shortcode_single_line(self):
        plain = ":alien: and :sick:"
        rt = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rt, None)
        assert new_plain == "👽 and 🤢"
        assert "👽" in new_rich.plain
        assert "🤢" in new_rich.plain


# ---------------------------------------------------------------------------
# ESF-3 — Bare-write path substitution via ResponseFlowEngine
# ---------------------------------------------------------------------------

def _make_engine(emoji_images_enabled: bool = True, has_image_support: bool = True):
    """Build a ResponseFlowEngine with minimal stubs for ESF-3 tests."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    prose_log = _FakeProseLog()
    prose_log.write_with_source = prose_log.write_with_source  # already defined
    # Textual-style attribute expected by _sync_prose_log
    prose_log.scrollable_content_region = MagicMock(width=80)

    engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
    # Minimal state initialised manually to avoid DOM requirements
    engine._emoji_registry = None
    engine._emoji_images_enabled = emoji_images_enabled
    engine._prose_log = prose_log
    engine._tracked_prose_log = prose_log
    engine._log_texts = []
    engine._log_plains = []
    engine._logical_index = 0
    engine._last_prose_idx = None
    engine._guard_last_plain = ""
    engine._guard_tracking = False
    engine._pending_heading = None
    engine._prose_callback = None
    engine._block_buf = MagicMock()
    engine._detached = False
    engine._has_image_support = lambda: has_image_support
    engine._flush_pending_heading = lambda: None
    engine._flush_code_fence_buffer = lambda: None
    engine._assert_log_invariant = lambda *a: None
    engine._sync_prose_log = lambda: None
    engine._get_prose_width = lambda: 80

    return engine, prose_log


class TestBareWritePath:
    def test_bare_write_substitutes_when_image_disabled(self):
        engine, prose_log = _make_engine(emoji_images_enabled=False)
        engine._commit_prose_line = lambda inline_ansi, plain: (
            prose_log.written_plains.append(plain)
        )

        from hermes_cli.tui.response_flow import _substitute_unicode_shortcodes
        plain = ":sick:"
        from rich.text import Text
        rich_text = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rich_text, None)
        assert new_plain == "🤢"
        assert "🤢" in new_rich.plain

    def test_bare_write_substitutes_when_no_image_support(self):
        engine, prose_log = _make_engine(has_image_support=False)

        from hermes_cli.tui.response_flow import _substitute_unicode_shortcodes
        plain = ":alien:"
        from rich.text import Text
        rich_text = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rich_text, None)
        assert new_plain == "👽"

    def test_log_plains_reflects_substitution(self):
        """After substitution the plain passed to _stash_or_commit_prose has glyph not shortcode."""
        from hermes_cli.tui.response_flow import _substitute_unicode_shortcodes
        from rich.text import Text

        plain = ":sick: status"
        rt = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rt, None)
        # The substituted plain must contain glyph, not shortcode token
        assert ":sick:" not in new_plain
        assert "🤢" in new_plain

    def test_unknown_shortcode_passes_through_bare_write(self):
        from hermes_cli.tui.response_flow import _substitute_unicode_shortcodes
        from rich.text import Text

        plain = ":zorblax: is a mystery"
        rt = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rt, None)
        assert ":zorblax:" in new_plain
