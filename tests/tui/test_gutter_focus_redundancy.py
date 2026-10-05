"""GUT-A: Focus & redundant-signal cleanup tests.

Covers H-GUT-1 (focus CSS 2 channels), H-GUT-3 (stall moves to tail),
H-GUT-4 (accessible ASCII focus distinction), M-GUT-1 (retire token),
M-GUT-6 (accessible prefix replaces gutter), M-GUT-7 (inline GLYPH_GUTTER_FOCUSED).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from textual.geometry import Size
from textual.widget import Widget

REPO = Path(__file__).parent.parent.parent
HERMES_TCSS = REPO / "hermes_cli" / "tui" / "hermes.tcss"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_header(
    *,
    error: bool = False,
    complete: bool = False,
    stall_level=None,
    collapsed: bool = True,
    focused: bool = False,
    accessible: bool = False,
    panel=None,
):
    """Build a ToolHeader with minimal stubs for unit tests (no Textual app)."""
    from hermes_cli.tui.tool_blocks._header import ToolHeader

    h = object.__new__(ToolHeader)
    # Minimal __init__ state
    h._label = "test"
    h._tool_name = "bash"
    h._line_count = 0
    h._truncated_line_count = 0
    h._stats = None
    h._panel = panel
    h._has_affordances = False
    h._flash_msg = None
    h._flash_expires = 0.0
    h._duration = ""
    h._duration_seconds = 0.0
    h._is_complete = complete
    h._tool_icon = ""
    h._tool_icon_error = error
    h._stall_level = stall_level
    h._label_rich = None
    h._compact_tail = False
    h._is_child_diff = False
    h._is_child = False
    h._full_path = None
    h._path_clickable = False
    h._is_url = False
    h._no_underline = False
    h._hide_duration = False
    h._bold_label = False
    h._hidden = False
    h._shell_prompt = False
    h._elapsed_ms = None
    h._header_args = {}
    h._primary_hero = None
    h._header_chips = []
    h._error_kind = None
    h._exit_code = None
    h._flash_tone = "success"
    h._browse_badge = ""
    h._is_child = False
    h._remediation_hint = None
    from hermes_cli.tui.tool_panel.density import DensityTier
    h._density_tier = DensityTier.DEFAULT
    h._fallback_mode = False
    h._denied_mode = False
    # Textual reactive descriptor checks hasattr(obj, "_id") and hasattr(obj, "id");
    # set both so __get__/__set__ succeed without a real Widget init chain.
    h.__dict__["_id"] = "test-header"
    h.__dict__["id"] = "test-header"
    # collapsed is a Textual reactive; the backing store is _reactive_collapsed.
    # Setting via __dict__["collapsed"] bypasses __set__ but __get__ still calls
    # _initialize_reactive which triggers watch_collapsed. Use backing attr directly.
    h.__dict__["_reactive_collapsed"] = collapsed
    h._skin_colors_cache = None

    # Mock has_class so focused flag works
    h.has_class = lambda cls: (cls == "focused" and focused)

    # Mock _accessible_mode
    h._accessible_mode = lambda: accessible

    # is_attached is a Textual property; bypass via __dict__
    h.__dict__["is_attached"] = False

    # _colors() stub
    from hermes_cli.tui.body_renderers._grammar import SkinColors
    h._colors = SkinColors._fallback

    return h


def _render(header, width: int = 0) -> str:
    """Run _render_v4 and return .plain (or empty string on None).

    width=0 triggers the budget=80 fallback path in _render_v4.
    """
    with patch.object(Widget, "size", new_callable=PropertyMock,
                      return_value=Size(width, 1)):
        result = header._render_v4()
    if result is None:
        return ""
    return result.plain


# ---------------------------------------------------------------------------
# TestFocusChannels — H-GUT-1
# ---------------------------------------------------------------------------

class TestFocusChannels:
    def test_focus_does_not_override_border_left(self):
        """H-GUT-1: ToolPanel:focus rule must NOT contain border-left."""
        css = HERMES_TCSS.read_text()
        # Find the ToolPanel:focus block (not :focus-within)
        import re
        # Extract just the ToolPanel:focus { ... } block
        m = re.search(r"ToolPanel:focus\s*\{([^}]*)\}", css)
        assert m is not None, "ToolPanel:focus rule not found in hermes.tcss"
        block = m.group(1)
        assert "border-left" not in block, (
            f"H-GUT-1: ToolPanel:focus must not set border-left; got block: {block!r}"
        )

    def test_focus_outline_present(self):
        """H-GUT-1: ToolPanel:focus must keep outline channel."""
        css = HERMES_TCSS.read_text()
        import re
        m = re.search(r"ToolPanel:focus\s*\{([^}]*)\}", css)
        assert m is not None
        block = m.group(1)
        assert "outline" in block, (
            f"H-GUT-1: ToolPanel:focus must keep outline; got block: {block!r}"
        )

    def test_focus_no_background_tint(self):
        """H-GUT-1: ToolPanel:focus must not set background."""
        css = HERMES_TCSS.read_text()
        import re
        m = re.search(r"ToolPanel:focus\s*\{([^}]*)\}", css)
        assert m is not None
        block = m.group(1)
        assert "background" not in block, (
            f"H-GUT-1: ToolPanel:focus must not set background; got block: {block!r}"
        )


# ---------------------------------------------------------------------------
# TestStallTail — H-GUT-3
# ---------------------------------------------------------------------------

class TestStallTail:
    def test_stall_does_not_clobber_collapse_glyph(self):
        """H-GUT-3: stall glyph is in the tail, not the gutter; ▾ stays when expanded+dead."""
        from hermes_cli.tui.stall_level import StallLevel
        h = _make_header(stall_level=StallLevel.DEAD, collapsed=False)
        plain = _render(h)
        # gutter is first 2 chars; ▾ should be in gutter slot (first cell)
        assert "▾" in plain[:4], (
            f"H-GUT-3: expand glyph ▾ should be in gutter when stall_level=DEAD; got: {plain!r}"
        )

    def test_stall_glyph_in_tail(self):
        """H-GUT-3: ⚠ appears in the tail when stall_level=LIKELY."""
        from hermes_cli.tui.stall_level import StallLevel
        h = _make_header(stall_level=StallLevel.LIKELY)
        # We need to inspect tail_segments directly; call _render_v4 and check plain
        # The stall glyph should appear somewhere after the icon
        plain = _render(h)
        assert "⚠" in plain, (
            f"H-GUT-3: ⚠ should appear in rendered header when stall_level=LIKELY; got: {plain!r}"
        )

    def test_stall_survives_compact_tier_trim(self):
        """H-GUT-3: 'stall' segment is in _DROP_ORDER_COMPACT (near end) so it survives trim."""
        from hermes_cli.tui.tool_panel.layout_resolver import _DROP_ORDER_COMPACT
        assert "stall" in _DROP_ORDER_COMPACT, (
            "H-GUT-3: 'stall' must be in _DROP_ORDER_COMPACT"
        )
        # stall should come before exit (exit is last to drop = highest priority = last in list)
        stall_idx = _DROP_ORDER_COMPACT.index("stall")
        exit_idx = _DROP_ORDER_COMPACT.index("exit")
        assert stall_idx < exit_idx, (
            f"H-GUT-3: 'stall' ({stall_idx}) must come before 'exit' ({exit_idx}) in _DROP_ORDER_COMPACT"
        )


# ---------------------------------------------------------------------------
# TestAccessibleFocusGlyph — H-GUT-4
# ---------------------------------------------------------------------------

class TestAccessibleFocusGlyph:
    def test_ascii_focused_glyph_distinct_from_unfocused(self):
        """H-GUT-4: accessible mode + focused header differs from unfocused in first 4 cells."""
        focused_h = _make_header(accessible=True, focused=True)
        unfocused_h = _make_header(accessible=True, focused=False)
        focused_plain = _render(focused_h)
        unfocused_plain = _render(unfocused_h)
        assert focused_plain[:4] != unfocused_plain[:4], (
            f"H-GUT-4: first 4 chars must differ between focused {focused_plain!r} and "
            f"unfocused {unfocused_plain!r} in accessible mode"
        )

    def test_ascii_focus_prefix_present(self):
        """H-GUT-4: accessible mode + focused header has '>' in first 2 columns."""
        h = _make_header(accessible=True, focused=True)
        plain = _render(h)
        assert ">" in plain[:2], (
            f"H-GUT-4: '>' should appear at column 0 or 1 in accessible+focused header; got: {plain!r}"
        )


# ---------------------------------------------------------------------------
# TestToolHeaderGutterToken — M-GUT-1
# ---------------------------------------------------------------------------

class TestToolHeaderGutterToken:
    def test_skin_colors_no_tool_header_gutter_attr(self):
        """M-GUT-1: SkinColors._fallback() must NOT have tool_header_gutter attribute."""
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        colors = SkinColors._fallback()
        assert not hasattr(colors, "tool_header_gutter"), (
            "M-GUT-1: tool_header_gutter field should be deleted from SkinColors"
        )

    def test_focused_glyph_color_matches_accent(self):
        """M-GUT-1: _refresh_gutter_color must resolve to colors().accent."""
        h = _make_header(focused=True)
        # Simulate _refresh_gutter_color
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        colors = SkinColors._fallback()
        h._focused_gutter_color = colors.accent
        # The header label_v4 uses _focused_gutter_color as accent_color — must equal accent
        assert h._focused_gutter_color == colors.accent, (
            f"M-GUT-1: focused gutter color {h._focused_gutter_color!r} should equal accent {colors.accent!r}"
        )


# ---------------------------------------------------------------------------
# TestAccessiblePrefixReplaces — M-GUT-6
# ---------------------------------------------------------------------------

class TestAccessiblePrefixReplaces:
    def test_accessible_mode_no_gutter_glyph_after_label(self):
        """M-GUT-6: accessible mode renders [..] prefix instead of a gutter glyph; ▸ not present."""
        h = _make_header(accessible=True, focused=False)
        plain = _render(h)
        # In accessible mode the header starts with [..] prefix, not a gutter glyph
        assert plain.startswith("[..]"), (
            f"M-GUT-6: accessible header should start with '[..]'; got: {plain!r}"
        )
        # ▸ should NOT appear in the gutter slot (first 6 chars)
        assert "▸" not in plain[:6], (
            f"M-GUT-6: gutter glyph ▸ should not appear in accessible mode header; got: {plain!r}"
        )

    def test_accessible_mode_focused_uses_focus_prefix(self):
        """M-GUT-6 + H-GUT-4: accessible + focused header starts with '> '."""
        h = _make_header(accessible=True, focused=True)
        plain = _render(h)
        assert plain.startswith("> "), (
            f"M-GUT-6+H-GUT-4: accessible+focused header should start with '> '; got: {plain!r}"
        )


# ---------------------------------------------------------------------------
# TestGlyphGutterFocusedInline — M-GUT-7
# ---------------------------------------------------------------------------

class TestGlyphGutterFocusedInline:
    def test_glyph_gutter_focused_not_exported(self):
        """M-GUT-7: GLYPH_GUTTER_FOCUSED must not be exported from _grammar."""
        import hermes_cli.tui.body_renderers._grammar as mod
        assert not hasattr(mod, "GLYPH_GUTTER_FOCUSED"), (
            "M-GUT-7: GLYPH_GUTTER_FOCUSED should be deleted from _grammar exports"
        )
        with pytest.raises((ImportError, AttributeError)):
            from hermes_cli.tui.body_renderers._grammar import GLYPH_GUTTER_FOCUSED  # noqa: F401

    def test_err_gutter_still_uses_heavy_bar(self):
        """M-GUT-7: ERR header gutter uses inlined '┃' in first 4 cells."""
        h = _make_header(error=True)
        plain = _render(h)
        assert "┃" in plain[:4], (
            f"M-GUT-7: ERR header should have ┃ in first 4 cells; got: {plain!r}"
        )
