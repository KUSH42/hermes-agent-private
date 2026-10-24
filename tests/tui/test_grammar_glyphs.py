"""CU-2 — accessibility glyph fallbacks for gutter glyphs added in GV-1.

M-GUT-7: GLYPH_GUTTER_FOCUSED removed from _grammar; heavy-bar "┃" is inlined
at the single ERR override site in _header.py with il-glyph-1-exempt comment.
"""
from __future__ import annotations


class TestAsciiGlyphFallback:
    def test_glyph_fallback_heavy_bar(self, monkeypatch):
        # M-GUT-7: heavy bar is still in _ASCII_GLYPHS even though GLYPH_GUTTER_FOCUSED is deleted
        from hermes_cli.tui.body_renderers._grammar import glyph, _ASCII_GLYPHS
        monkeypatch.setattr("hermes_cli.tui.constants.accessibility_mode", lambda: True)
        assert "┃" in _ASCII_GLYPHS
        assert glyph("┃") == "||"  # M-GUT-7 + H-GUT-4: double-bar in ASCII mode

    def test_glyph_fallback_group_gutter(self, monkeypatch):
        from hermes_cli.tui.body_renderers._grammar import glyph, GLYPH_GUTTER_GROUP
        monkeypatch.setattr("hermes_cli.tui.constants.accessibility_mode", lambda: True)
        assert glyph(GLYPH_GUTTER_GROUP) == ":"

    def test_glyph_fallback_child_diff_gutter(self, monkeypatch):
        from hermes_cli.tui.body_renderers._grammar import glyph, GLYPH_GUTTER_CHILD_DIFF
        monkeypatch.setattr("hermes_cli.tui.constants.accessibility_mode", lambda: True)
        assert glyph(GLYPH_GUTTER_CHILD_DIFF) == "\\-"

    def test_heavy_bar_unchanged_when_accessibility_off(self, monkeypatch):
        # M-GUT-7: symbol still works via glyph() even though the named export is gone
        from hermes_cli.tui.body_renderers._grammar import glyph
        monkeypatch.setattr("hermes_cli.tui.constants.accessibility_mode", lambda: False)
        assert glyph("┃") == "┃"
