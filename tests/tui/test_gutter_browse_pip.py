"""GUT-D: Browse pip & rail interaction tests.

Covers H-GUT-5 (pip wins focus/category cascade), M-GUT-2 (vkey not outer),
M-GUT-8 (base accent rule removed — no flash), L-GUT-2 (no border-top on code pip).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).parent.parent.parent
HERMES_TCSS = REPO / "hermes_cli" / "tui" / "hermes.tcss"


def _css() -> str:
    return HERMES_TCSS.read_text()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_rules(css: str) -> list[tuple[str, str]]:
    """Return list of (selector, block) for each rule in the stylesheet.

    Handles single-line rules like `Foo { prop: val; }` and multi-line blocks.
    """
    rules = []
    # Match { ... } blocks with their preceding selector
    for m in re.finditer(r'([^{}/]+)\{([^}]*)\}', css):
        selector = m.group(1).strip()
        # Skip comment bodies (captured inside /* ... */ that hit our regex)
        if selector.startswith('*') or selector.endswith('*/') or selector.startswith('/'):
            continue
        block = m.group(2).strip()
        rules.append((selector, block))
    return rules


def _pip_rules(css: str) -> list[tuple[str, str]]:
    """Return rules whose selector contains '--anchor-pip-'."""
    return [(sel, blk) for sel, blk in _parse_rules(css) if '--anchor-pip-' in sel]


def _pip_positions(css: str) -> dict[str, int]:
    """Map selector text to character offset in the stylesheet."""
    positions = {}
    for m in re.finditer(r'([^\n{]+--anchor-pip-[^\n{]+)\{', css):
        selector = m.group(1).strip()
        positions[selector] = m.start()
    return positions


def _category_block_end(css: str) -> int:
    """Return character offset of the end of the last category-*.tool-panel--accent rule."""
    last_end = 0
    for m in re.finditer(r'ToolPanel\.category-\w+\.tool-panel--accent\s*\{[^}]*\}', css):
        last_end = m.end()
    assert last_end > 0, "no category-*.tool-panel--accent rules found"
    return last_end


# ---------------------------------------------------------------------------
# TestBrowsePipFocusCollision — H-GUT-5
# ---------------------------------------------------------------------------

class TestBrowsePipFocusCollision:
    """Browse pip rules must beat category and focus rules in cascade."""

    def test_browse_pip_wins_over_category_rail(self):
        """H-GUT-5: pip rule selector includes ToolPanel + tool-panel--accent (specificity 0,2,1)."""
        css = _css()
        pip_rules = _pip_rules(css)
        tp_pip_rules = [
            sel for sel, _blk in pip_rules
            if 'ToolPanel' in sel and 'tool-panel--accent' in sel
        ]
        assert len(tp_pip_rules) >= 6, (
            f"Expected at least 6 ToolPanel.tool-panel--accent pip rules, got {len(tp_pip_rules)}: "
            f"{tp_pip_rules}"
        )

    def test_browse_pip_declared_after_category_block(self):
        """H-GUT-5: pip rules declared after category rules — wins cascade tie at same specificity."""
        css = _css()
        cat_end = _category_block_end(css)
        pip_positions = _pip_positions(css)
        # Filter to ToolPanel pip rules only (not StreamingCodeBlock)
        tp_pip = {
            sel: pos for sel, pos in pip_positions.items()
            if 'ToolPanel' in sel
        }
        assert tp_pip, "No ToolPanel pip rules found"
        for sel, pos in tp_pip.items():
            assert pos > cat_end, (
                f"Pip rule '{sel}' at offset {pos} is before category block end at {cat_end}. "
                "Pip rules must come after category rules to win cascade ties."
            )

    def test_browse_pip_not_present_when_unanchored(self):
        """H-GUT-5: without --anchor-pip-* class, no pip rule fires — category rule is sole source."""
        css = _css()
        # Without any --anchor-pip-* class, no pip selector matches the panel.
        # The category rules (category-file etc.) should be the only border-left source.
        # Verify category rules are still present and precede pip rules.
        cat_pattern = re.compile(r'ToolPanel\.category-\w+\.tool-panel--accent\s*\{[^}]*border-left')
        assert cat_pattern.search(css), (
            "No category-*.tool-panel--accent rules with border-left found. "
            "Category rail broken for unanchored panels."
        )


# ---------------------------------------------------------------------------
# TestBrowsePipLayoutStyle — M-GUT-2
# ---------------------------------------------------------------------------

class TestBrowsePipLayoutStyle:
    """All browse pip rules must use vkey (visual-only) not outer (layout-affecting)."""

    def test_browse_pip_uses_vkey_style(self):
        """M-GUT-2: all --anchor-pip-* rules use vkey border style."""
        css = _css()
        pip_rules = _pip_rules(css)
        assert pip_rules, "No --anchor-pip-* rules found in stylesheet"
        for sel, blk in pip_rules:
            # Must contain 'vkey' in the border-left declaration
            assert 'vkey' in blk, (
                f"Rule '{sel}' does not use vkey style — got block: {blk!r}"
            )

    def test_browse_pip_no_outer_style(self):
        """M-GUT-2: no --anchor-pip-* rule uses 'outer' border style (causes layout shift)."""
        css = _css()
        # Find all lines containing --anchor-pip- and check none have 'outer'
        for line in css.splitlines():
            if '--anchor-pip-' in line and 'outer' in line:
                pytest.fail(
                    f"Found 'outer' border in pip rule (causes layout shift): {line.strip()!r}"
                )


# ---------------------------------------------------------------------------
# TestToolPanelAccentFlash — M-GUT-8
# ---------------------------------------------------------------------------

class TestToolPanelAccentFlash:
    """Bare ToolPanel.tool-panel--accent rule must be removed to eliminate streaming flash."""

    def test_tool_panel_accent_base_rule_removed(self):
        """M-GUT-8: no bare ToolPanel.tool-panel--accent rule with border-left (flash source gone)."""
        css = _css()
        # Match the specific flash rule: ToolPanel.tool-panel--accent without any other class
        # selector immediately preceding or following (i.e. it's the bare form, not category-X or pip)
        bare_rule = re.compile(
            r'(?<![.\w])ToolPanel\.tool-panel--accent\s*\{'
        )
        m = bare_rule.search(css)
        if m:
            # Extract the block to confirm it has border-left
            after = css[m.end():]
            block_m = re.match(r'([^}]*)\}', after)
            block = block_m.group(1) if block_m else ""
            if 'border-left' in block:
                pytest.fail(
                    f"M-GUT-8: bare 'ToolPanel.tool-panel--accent {{ border-left: ... }}' rule still "
                    f"present — this causes a teal flash on streaming start. Remove it. "
                    f"Block content: {block.strip()!r}"
                )

    def test_tool_panel_always_has_category_class(self):
        """M-GUT-8 invariant: ToolCategory enum covers all category-* CSS class names."""
        from hermes_cli.tui.tool_category import ToolCategory

        css = _css()
        # Find all category-X selectors used in hermes.tcss
        css_categories = set(re.findall(r'category-(\w+)', css))
        # Enum values are the CSS suffixes (e.g. ToolCategory.FILE → "file" → "category-file")
        enum_values = {tc.value for tc in ToolCategory}
        missing = css_categories - enum_values
        assert not missing, (
            f"CSS uses category-* classes not present in ToolCategory enum: {missing}. "
            "Either add the enum member or remove the CSS class."
        )


# ---------------------------------------------------------------------------
# TestBrowsePipSymmetry — L-GUT-2
# ---------------------------------------------------------------------------

class TestBrowsePipSymmetry:
    """Pip rules must be left-rail only — no border-top, border-right, or border-bottom."""

    def test_code_pip_no_border_top(self):
        """L-GUT-2: StreamingCodeBlock.--anchor-pip-code must not declare border-top."""
        css = _css()
        m = re.search(
            r'StreamingCodeBlock\.--anchor-pip-code\s*\{([^}]*)\}',
            css
        )
        assert m, "StreamingCodeBlock.--anchor-pip-code rule not found in stylesheet"
        block = m.group(1)
        assert 'border-top' not in block, (
            f"L-GUT-2: StreamingCodeBlock.--anchor-pip-code has border-top (asymmetric). "
            f"Block: {block.strip()!r}"
        )

    def test_pip_visual_weight_symmetric(self):
        """L-GUT-2: every --anchor-pip-* rule declares only border-left (no other borders)."""
        css = _css()
        pip_rules = _pip_rules(css)
        assert pip_rules, "No --anchor-pip-* rules found"
        for sel, blk in pip_rules:
            for side in ('border-top', 'border-right', 'border-bottom'):
                assert side not in blk, (
                    f"L-GUT-2: pip rule '{sel}' has '{side}' (should be left-rail only). "
                    f"Block: {blk.strip()!r}"
                )
