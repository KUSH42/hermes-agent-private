"""Tests for spec GUT-E: Nested rail inheritance & sub-agent skinning.

Covers M-GUT-3 (SubAgentHeader connector via SkinColors),
       M-GUT-4 (MathBlockWidget/InlineCodeFence inherit parent category),
       M-GUT-5 (ToolGroup suppresses inner ToolPanel rail),
       L-GUT-1 (stale comment replaced in _header.py),
       L-GUT-6 (ReasoningPanel StreamingCodeBlock left-rail only).
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
_TUI = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
_TCSS = _TUI / "hermes.tcss"
_HEADER_PY = _TUI / "tool_blocks" / "_header.py"


# ---------------------------------------------------------------------------
# M-GUT-3 — SubAgentHeader connector via SkinColors
# ---------------------------------------------------------------------------

class TestSubAgentConnectorSkin:
    """SubAgentHeader connector uses SkinColors.subagent_connector."""

    def _make_header(self, connector_color: str = "#888888", tier=None):
        """Build a SubAgentHeader-like object with a mocked SkinColors."""
        from hermes_cli.tui.sub_agent_panel import SubAgentHeader
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier

        header = SubAgentHeader.__new__(SubAgentHeader)
        # Inject a mock parent with a density_tier
        mock_parent = MagicMock()
        mock_parent.density_tier = tier if tier is not None else DensityTier.DEFAULT
        header._node_parent = mock_parent  # type: ignore[attr-defined]

        # Patch app to return our custom SkinColors
        mock_app = MagicMock()
        mock_colors = SkinColors._fallback()
        # Replace subagent_connector with our test color
        import dataclasses
        mock_colors = dataclasses.replace(mock_colors, subagent_connector=connector_color)

        with patch(
            "hermes_cli.tui.body_renderers._grammar.SkinColors.from_app",
            return_value=mock_colors,
        ):
            # Temporarily set .app and .parent so _connector_text can read them
            header.__dict__["app"] = mock_app
            header.__dict__["parent"] = mock_parent
            text = header._connector_text("top")

        return text

    def _make_connector(self, kind: str, tier, connector_color: str | None = None):
        """Helper: build a SubAgentHeader and call _connector_text.

        .app and .parent are Textual properties that throw when not mounted.
        We patch both via PropertyMock so _connector_text can read density_tier
        and use the correct SkinColors._fallback().
        """
        from hermes_cli.tui.sub_agent_panel import SubAgentHeader
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        from unittest.mock import PropertyMock
        import dataclasses

        header = SubAgentHeader.__new__(SubAgentHeader)
        mock_parent = MagicMock()
        mock_parent.density_tier = tier

        if connector_color is not None:
            custom_colors = dataclasses.replace(SkinColors._fallback(), subagent_connector=connector_color)
            fallback_patch = patch.object(SkinColors, "_fallback", return_value=custom_colors)
        else:
            fallback_patch = patch.object(SkinColors, "_fallback", return_value=SkinColors._fallback())

        with fallback_patch, \
             patch.object(type(header), "parent", new_callable=PropertyMock, return_value=mock_parent), \
             patch.object(type(header), "app", new_callable=PropertyMock, side_effect=LookupError):
            return header._connector_text(kind)  # type: ignore[arg-type]

    def test_subagent_connector_uses_skin_token(self):
        """SubAgentHeader._connector_text returns a Text styled with subagent_connector color."""
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier

        custom_color = "#FF0000"
        text = self._make_connector("top", DensityTier.DEFAULT, connector_color=custom_color)

        from rich.text import Text
        assert isinstance(text, Text)
        # The style should reference the custom color
        style_repr = repr(text)
        assert custom_color in style_repr, f"Expected {custom_color} in text repr: {style_repr}"

    def test_subagent_connector_tier_compact(self):
        """COMPACT tier connector glyph is exactly 3 cells wide."""
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier

        text = self._make_connector("top", DensityTier.COMPACT)
        assert len(text.plain) == 3, f"Expected 3-cell glyph, got {len(text.plain)!r}: {text.plain!r}"

    def test_subagent_connector_tier_trace(self):
        """TRACE tier connector glyph is exactly 1 cell wide."""
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier

        text = self._make_connector("top", DensityTier.TRACE)
        assert len(text.plain) == 1, f"Expected 1-cell glyph, got {len(text.plain)!r}: {text.plain!r}"


# ---------------------------------------------------------------------------
# M-GUT-4 — Nested rails inherit parent category
# ---------------------------------------------------------------------------

class TestNestedRailCategoryInherit:
    """MathBlockWidget and InlineCodeFence inherit ToolPanel category color."""

    _css = None

    @classmethod
    def _get_css(cls) -> str:
        if cls._css is None:
            cls._css = _TCSS.read_text()
        return cls._css

    def test_math_block_inherits_shell_category(self):
        """ToolPanel.category-shell MathBlockWidget rule is present with $warning color."""
        css = self._get_css()
        assert "ToolPanel.category-shell" in css and "MathBlockWidget" in css
        # Find the rule
        match = re.search(
            r"ToolPanel\.category-shell\s+MathBlockWidget\s*\{[^}]+border-left:\s*vkey\s+\$warning",
            css,
        )
        assert match, "Expected ToolPanel.category-shell MathBlockWidget { border-left: vkey $warning ... }"

    def test_inline_code_fence_inherits_file_category(self):
        """ToolPanel.category-file InlineCodeFence rule is present with $accent color."""
        css = self._get_css()
        match = re.search(
            r"ToolPanel\.category-file\s+InlineCodeFence\s*\{[^}]+border-left:\s*vkey\s+\$accent",
            css,
        )
        assert match, "Expected ToolPanel.category-file InlineCodeFence { border-left: vkey $accent ... }"

    def test_nested_rail_falls_back_to_accent_when_no_category(self):
        """Default MathBlockWidget rule still uses $accent (standalone fallback)."""
        css = self._get_css()
        # The bare rule (no category selector) should still use $accent
        match = re.search(
            r"^MathBlockWidget\s*\{[^}]+border-left:\s*vkey\s+\$accent",
            css,
            re.MULTILINE,
        )
        assert match, "Expected bare MathBlockWidget { border-left: vkey $accent ... }"


# ---------------------------------------------------------------------------
# M-GUT-5 — ToolGroup suppresses inner ToolPanel rail
# ---------------------------------------------------------------------------

class TestToolGroupSuppressInnerRail:
    """ToolGroup > ToolPanel has border-left: none; standalone ToolPanels still have rails."""

    _css = None

    @classmethod
    def _get_css(cls) -> str:
        if cls._css is None:
            cls._css = _TCSS.read_text()
        return cls._css

    def test_grouped_tool_panel_no_inner_rail(self):
        """ToolGroup > ToolPanel rule suppresses border-left."""
        css = self._get_css()
        match = re.search(
            r"ToolGroup\s*>\s*ToolPanel\s*\{[^}]+border-left:\s*none",
            css,
        )
        assert match, "Expected 'ToolGroup > ToolPanel { border-left: none }' rule in hermes.tcss"

    def test_standalone_tool_panel_still_has_rail(self):
        """Category rules still specify border-left colors for standalone ToolPanels.

        The bare ToolPanel.tool-panel--accent fallback was removed by GUT-D (M-GUT-8)
        to eliminate the flash. Category rules are the authoritative rail source.
        """
        css = self._get_css()
        assert re.search(
            r"ToolPanel\.category-shell\.tool-panel--accent\s*\{[^}]+border-left:\s*vkey\s+\$warning",
            css,
        ), "Expected ToolPanel.category-shell.tool-panel--accent { border-left: vkey $warning ... }"
        assert re.search(
            r"ToolPanel\.category-file\.tool-panel--accent\s*\{[^}]+border-left:\s*vkey\s+\$accent",
            css,
        ), "Expected ToolPanel.category-file.tool-panel--accent { border-left: vkey $accent ... }"


# ---------------------------------------------------------------------------
# L-GUT-1 — Stale comment replaced
# ---------------------------------------------------------------------------

class TestStaleCommentReplaced:
    """_header.py comment updated to reference LP-COL-2."""

    def test_child_panel_comment_present(self):
        """_header.py contains the updated LP-COL-2 comment near the ChildPanel gutter."""
        source = _HEADER_PY.read_text()
        assert "LP-COL-2" in source, (
            "Expected '# Child panel: 2-cell pad — aligns with body column (LP-COL-2)' "
            "in tool_blocks/_header.py"
        )
        assert "was 1" not in source, (
            "Stale '(was 1)' comment should have been removed from _header.py"
        )


# ---------------------------------------------------------------------------
# L-GUT-6 — ReasoningPanel StreamingCodeBlock left rail only
# ---------------------------------------------------------------------------

class TestReasoningCodeBlockBorder:
    """ReasoningPanel StreamingCodeBlock uses border-left only, not full box border."""

    def test_reasoning_code_block_left_rail_only(self):
        """ReasoningPanel StreamingCodeBlock has border-left but no border or border-top."""
        css = _TCSS.read_text()

        # Extract the rule block
        match = re.search(
            r"ReasoningPanel\s+StreamingCodeBlock\s*\{([^}]+)\}",
            css,
        )
        assert match, "Expected ReasoningPanel StreamingCodeBlock { ... } rule in hermes.tcss"

        block = match.group(1)

        # Must have border-left
        assert "border-left:" in block, "Expected border-left in ReasoningPanel StreamingCodeBlock"

        # Must NOT have a bare 'border:' declaration (full-box border)
        # Careful: 'border-left' contains 'border' so use word-boundary check
        assert not re.search(r"\bborder\s*:", block), (
            "ReasoningPanel StreamingCodeBlock must not have a bare 'border:' declaration"
        )

        # Must NOT have border-top
        assert "border-top:" not in block, (
            "ReasoningPanel StreamingCodeBlock must not have border-top"
        )
