"""SCLB — Shortcode Line-Boundary Substitution tests.

Covers the two previously-unguarded _write_prose call sites:
  - _flush_pending_heading  (SCLB-1)
  - _render_cite_dim        (SCLB-1)
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from rich.text import Text as RichText


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

class _FakeRegistry:
    def __init__(self, known: set[str]):
        self._known = {n.lower() for n in known}

    def get(self, name: str):
        return MagicMock() if name.lower() in self._known else None


class _FakeProseLog:
    def __init__(self):
        self.written_plains: list[str] = []

    def write_with_source(self, rich_text: RichText, plain: str) -> None:
        self.written_plains.append(plain)

    def write_inline(self, spans: list) -> None:
        pass


def _make_engine(registry=None):
    """Minimal ResponseFlowEngine for heading/cite-dim path tests."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    prose_log = _FakeProseLog()
    prose_log.scrollable_content_region = MagicMock(width=80)

    engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
    engine._emoji_registry = registry
    engine._emoji_images_enabled = True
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
    engine._detached = False
    engine._has_image_support = lambda: True
    engine._block_buf = MagicMock()
    engine._flush_code_fence_buffer = MagicMock()
    engine._assert_log_invariant = lambda *a: None
    engine._sync_prose_log = lambda: None
    engine._get_prose_width = lambda: 80

    write_prose_calls: list[tuple[RichText, str]] = []
    engine._write_prose = lambda rt, p: write_prose_calls.append((rt, p))

    return engine, write_prose_calls


# ---------------------------------------------------------------------------
# TestSCLB1MissingSiteSubstitution
# ---------------------------------------------------------------------------

class TestSCLB1MissingSiteSubstitution:

    def test_sclb1_skull_in_pending_heading(self):
        """_flush_pending_heading must substitute :skull: → 💀."""
        engine, calls = _make_engine(registry=None)
        plain = "HANTASUS :skull:"
        rt = RichText(plain)
        engine._pending_heading = (rt, plain)
        engine._flush_pending_heading()
        assert calls, "_write_prose must have been called"
        _, out_plain = calls[0]
        assert "💀" in out_plain, f"Expected 💀 in plain, got {out_plain!r}"
        assert ":skull:" not in out_plain

    def test_sclb1_known_shortcode_in_cite_dim(self):
        """_render_cite_dim must substitute :thinking: → 🤔."""
        engine, calls = _make_engine(registry=None)
        engine._flush_pending_heading = lambda: None  # stub out; not under test
        engine._render_cite_dim(":thinking: hot topic")
        assert calls, "_write_prose must have been called"
        _, out_plain = calls[0]
        assert "🤔" in out_plain, f"Expected 🤔 in plain, got {out_plain!r}"
        assert ":thinking:" not in out_plain

    def test_sclb1_unknown_shortcode_unchanged_heading(self):
        """:not_a_thing: in stashed heading passes through as literal."""
        engine, calls = _make_engine(registry=None)
        plain = "Section :not_a_thing:"
        rt = RichText(plain)
        engine._pending_heading = (rt, plain)
        engine._flush_pending_heading()
        assert calls, "_write_prose must have been called"
        _, out_plain = calls[0]
        assert ":not_a_thing:" in out_plain

    def test_sclb1_no_double_substitute_inline_emoji_path(self):
        """Lines through _write_prose_inline_emojis still produce exactly one substitution."""
        from hermes_cli.tui.response_flow import _substitute_unicode_shortcodes

        plain = ":fire: hot"
        rt = RichText(plain)
        # Simulate one call (as the inline-emoji path does)
        out_plain, out_rt = _substitute_unicode_shortcodes(plain, rt, None)
        # Simulate a second call (double-substitute guard)
        out_plain2, out_rt2 = _substitute_unicode_shortcodes(out_plain, out_rt, None)
        # Only one 🔥 — no double glyph
        assert out_plain2.count("🔥") == 1
        assert ":fire:" not in out_plain2

    def test_sclb2_mixed_image_and_unicode_shortcodes_on_same_line(self):
        """SCLB-2 regression: when a prose line has BOTH an image-registered
        shortcode (e.g. :fire:) AND a unicode-only shortcode (e.g. :alien:),
        _write_prose_inline_emojis must still substitute the unicode-only ones
        rather than leaving them as literal :alien: in the TextSpan."""
        from hermes_cli.tui.inline_prose import ImageSpan, TextSpan
        from hermes_cli.tui.response_flow import ResponseFlowEngine

        captured_spans: list[list] = []

        class _ImgProseLog:
            def write_inline(self, spans):
                captured_spans.append(list(spans))

            def write_with_source(self, rt, p):
                pass

        # Only :fire: is image-claimed; :alien: must fall through to unicode.
        registry = _FakeRegistry(known={"fire"})
        for entry_name in ("fire",):
            entry = registry.get(entry_name)
            entry.path = "/tmp/fire.png"
            entry.cell_width = 2
            entry.cell_height = 1

        engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
        engine._emoji_registry = registry
        engine._emoji_images_enabled = True
        engine._prose_log = _ImgProseLog()
        engine._tracked_prose_log = engine._prose_log
        engine._log_texts = []
        engine._log_plains = []
        engine._logical_index = 0
        engine._last_prose_idx = None
        engine._pending_heading = None
        engine._prose_callback = None
        engine._section_rule_pending_blank = False
        engine._has_image_support = lambda: True
        engine._flush_pending_heading = lambda: None
        engine._do_commit = lambda *a, **kw: None
        engine._apply_write_to_log = lambda *a, **kw: None
        engine._commit_to_log_inline = lambda spans, rt, p: captured_spans.append(list(spans))
        engine._assert_log_invariant = lambda *a: None

        plain = ":fire: meets :alien: in the wild"
        rt = RichText(plain)
        result = engine._write_prose_inline_emojis(rt, plain)
        assert result is True, "image path must take ownership when :fire: matches"
        assert captured_spans, "expected at least one captured spans batch"
        spans = captured_spans[-1]
        flat = "".join(
            s.text.plain if isinstance(s, TextSpan) else f"<IMG:{s.alt_text}>"
            for s in spans
        )
        # The image shortcode lives in an ImageSpan; the unicode-only one must
        # be a glyph, not a literal :alien: in any TextSpan.
        assert "👽" in flat, f"expected 👽 substitution, got {flat!r}"
        assert ":alien:" not in flat, f":alien: leaked as literal: {flat!r}"
        assert "<IMG:" in flat, "image shortcode must still emit an ImageSpan"

    def test_sclb1_null_registry_uses_unicode_table(self):
        """registry=None: _substitute_unicode_shortcodes doesn't crash; known names map to glyph."""
        from hermes_cli.tui.response_flow import _substitute_unicode_shortcodes

        plain = ":skull:"
        rt = RichText(plain)
        out_plain, out_rt = _substitute_unicode_shortcodes(plain, rt, None)
        # Must not raise; known shortcode must resolve
        assert "💀" in out_plain
        assert ":skull:" not in out_plain

        # Unknown shortcode with null registry → literal passes through
        plain2 = ":zorblax:"
        rt2 = RichText(plain2)
        out2, _ = _substitute_unicode_shortcodes(plain2, rt2, None)
        assert ":zorblax:" in out2
