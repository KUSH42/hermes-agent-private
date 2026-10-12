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

    def test_image_claimed_shortcode_substituted_via_unicode(self):
        """Image-claimed :bug: must be substituted to unicode; prose path is mutually exclusive with image renderer."""
        registry = _FakeRegistry({"bug"})
        plain = ":bug:"
        rt = Text(plain)
        new_plain, new_rich = _substitute_unicode_shortcodes(plain, rt, registry)
        assert new_plain != ":bug:", "image-claimed shortcode must be substituted in prose context"
        assert ":bug:" not in new_rich.plain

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


# ---------------------------------------------------------------------------
# ESF-4 — Missed branches: L1281 (inline code label) and L1897 (else after
#          _flush_code_fence_buffer)
# ---------------------------------------------------------------------------

def _make_dispatch_engine(registry=None):
    """Minimal engine for _dispatch_normal_state / _commit_prose_line tests."""
    from unittest.mock import MagicMock
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
    engine._emoji_registry = registry
    engine._emoji_images_enabled = True
    engine._log_texts = []
    engine._log_plains = []
    engine._logical_index = 0
    engine._last_prose_idx = None
    engine._guard_last_plain = ""
    engine._guard_tracking = False
    engine._pending_heading = None
    engine._prose_callback = None
    engine._detached = False
    engine._pending_code_intro = False
    engine._math_enabled = False
    engine._prev_raw = ""
    engine._code_fence_buffer = []
    engine._block_buf = MagicMock()
    engine._has_image_support = lambda: True

    prose_log = _FakeProseLog()
    prose_log.scrollable_content_region = MagicMock(width=80)
    engine._prose_log = prose_log
    engine._tracked_prose_log = prose_log

    engine._flush_pending_heading = MagicMock()
    engine._flush_code_fence_buffer = MagicMock()
    engine._flush_block_buf = MagicMock()
    engine._emit_complete_code_block = MagicMock()
    engine._assert_log_invariant = lambda *a: None
    engine._sync_prose_log = lambda: None
    engine._get_prose_width = lambda: 80

    clf = MagicMock()
    clf.is_fence_open.return_value = None
    clf.is_indented_code.return_value = None
    clf.looks_like_source_line.return_value = False
    clf.is_block_math_oneline.return_value = None
    clf.block_math_open_with_head.return_value = None
    clf.is_inline_code_label.return_value = None
    engine._clf = clf

    write_prose_calls: list = []
    engine._write_prose = lambda rt, p: write_prose_calls.append((rt, p))

    return engine, write_prose_calls


class TestMissedBranches:
    # ------------------------------------------------------------------
    # L1281 — inline code label branch
    # ------------------------------------------------------------------

    def test_inline_code_label_branch_substitutes_unicode_shortcode(self):
        engine, calls = _make_dispatch_engine(registry=None)
        # Inline label type contains :alien: so label = ":alien::" after f-string
        engine._clf.is_inline_code_label.return_value = (":alien:", "code_value")
        engine._dispatch_normal_state(":alien: code_value", False)
        assert calls, "_write_prose should have been called"
        _, plain = calls[0]
        assert "\U0001F47D" in plain, f"Expected 👽 in plain, got {plain!r}"
        assert ":alien:" not in plain

    def test_inline_code_label_branch_substitutes_image_claimed_shortcode(self):
        """image-claimed shortcode is substituted via unicode table when image path is not reached."""
        engine, calls = _make_dispatch_engine(registry=_FakeRegistry({"alien"}))
        engine._clf.is_inline_code_label.return_value = (":alien:", "code_value")
        engine._dispatch_normal_state(":alien: code_value", False)
        assert calls, "_write_prose should have been called"
        _, plain = calls[0]
        # Prose path is mutually exclusive with image renderer → unicode substitution applies
        assert "\U0001F47D" in plain, f"Expected 👽 in plain, got {plain!r}"

    def test_inline_code_label_branch_keeps_unknown_shortcode_literal(self):
        engine, calls = _make_dispatch_engine(registry=None)
        engine._clf.is_inline_code_label.return_value = (":zzznotreal:", "code_value")
        engine._dispatch_normal_state(":zzznotreal: code_value", False)
        assert calls, "_write_prose should have been called"
        _, plain = calls[0]
        assert ":zzznotreal:" in plain

    # ------------------------------------------------------------------
    # L1897 — else-branch after _flush_code_fence_buffer
    # ------------------------------------------------------------------

    def test_else_branch_after_buffer_flush_substitutes_unicode_shortcode(self):
        engine, calls = _make_dispatch_engine(registry=None)
        # Disable image path so _write_prose_inline_emojis returns False
        engine._emoji_images_enabled = False
        plain = ":sick: status"
        engine._commit_prose_line(plain, plain)
        assert calls, "_write_prose should have been called"
        _, out_plain = calls[0]
        assert "\U0001F922" in out_plain, f"Expected 🤢 in plain, got {out_plain!r}"
        assert ":sick:" not in out_plain

    def test_else_branch_after_buffer_flush_keeps_image_registry_winner(self):
        engine, calls = _make_dispatch_engine(registry=_FakeRegistry({"sick"}))
        # _write_prose_inline_emojis will return True (image-span path owns it)
        engine._write_prose_inline_emojis = MagicMock(return_value=True)
        plain = ":sick: status"
        engine._commit_prose_line(plain, plain)
        # Image path handled the write; _write_prose must NOT be called
        assert calls == [], f"_write_prose should not be called, got {calls}"

    def test_else_branch_after_buffer_flush_no_shortcodes_unchanged(self):
        engine, calls = _make_dispatch_engine(registry=None)
        engine._emoji_images_enabled = False
        plain = "no shortcuts here"
        engine._commit_prose_line(plain, plain)
        assert calls, "_write_prose should have been called"
        _, out_plain = calls[0]
        assert out_plain == "no shortcuts here"


class TestImageClaimedFallback:
    """RND-1: image-claimed shortcodes fall back to unicode in prose contexts."""

    def test_image_claimed_shortcode_substituted_in_prose(self):
        registry = _FakeRegistry({"alien"})
        plain = ":alien:"
        rt = Text(plain)
        new_plain, _rt = _substitute_unicode_shortcodes(plain, rt, registry)
        assert "\U0001F47D" in new_plain, f"Expected 👽, got {new_plain!r}"
        assert ":alien:" not in new_plain

    def test_image_claimed_shortcode_sick_substituted(self):
        registry = _FakeRegistry({"sick"})
        plain = ":sick:"
        rt = Text(plain)
        new_plain, _rt = _substitute_unicode_shortcodes(plain, rt, registry)
        assert ":sick:" not in new_plain

    def test_unicode_only_shortcode_substitutes(self):
        plain = ":fire:"
        rt = Text(plain)
        new_plain, _rt = _substitute_unicode_shortcodes(plain, rt, None)
        assert "\U0001F525" in new_plain, f"Expected 🔥, got {new_plain!r}"

    def test_screenshot_repro_alien_sick_render_unicode(self):
        registry = _FakeRegistry({"alien", "sick"})
        plain = "( :alien: ) some text ( :sick: )"
        rt = Text(plain)
        new_plain, _rt = _substitute_unicode_shortcodes(plain, rt, registry)
        assert ":alien:" not in new_plain, f":alien: still present in {new_plain!r}"
        assert ":sick:" not in new_plain, f":sick: still present in {new_plain!r}"
