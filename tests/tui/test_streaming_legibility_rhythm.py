"""Tests for spec_streaming_legibility_rhythm.md — SLR-1 / SLR-2 / SLR-3."""
from __future__ import annotations

import sys
import textwrap
import types
from dataclasses import field as _field
from unittest.mock import MagicMock, patch
import pytest

# Module-level CSS constant — class bodies cannot access instance/local variables.
# Verbatim copy of the SLR-1 rhythm block from hermes.tcss.
_SLR1_CSS = textwrap.dedent("""\
    ToolPanel { margin-bottom: 0; }
    ToolPanel.tool-panel--tier-hero,
    ToolPanel.tool-panel--tier-default { margin-bottom: 1; }
    ToolPanel.tool-panel--tier-compact,
    ToolPanel.tool-panel--tier-trace   { margin-bottom: 0; }
    ChildPanel.tool-panel--tier-hero,
    ChildPanel.tool-panel--tier-default,
    ChildPanel.tool-panel--tier-compact,
    ChildPanel.tool-panel--tier-trace { margin-bottom: 0; }
    ToolPanel.tool-panel--error,
    ChildPanel.tool-panel--error { margin-bottom: 1; }
""")


# ---------------------------------------------------------------------------
# SLR-1: block rhythm contract + tier-class application
# ---------------------------------------------------------------------------

class TestBlockRhythm:
    """SLR-1: tier-keyed margin contract + tier-class application."""

    @pytest.mark.asyncio
    async def test_tier_class_applied_via_apply_layout(self):
        """Each DensityTier produces exactly one matching CSS class, others removed."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._core import ToolPanel, _TIER_CLASS_NAMES
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        all_class_names = set(_TIER_CLASS_NAMES.values())

        class _Block(Widget):
            """Minimal block stub."""
            pass

        class _TestApp(App):
            CSS = "ToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ToolPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ToolPanel)
            for tier in (DensityTier.HERO, DensityTier.DEFAULT, DensityTier.COMPACT, DensityTier.TRACE):
                decision = LayoutDecision(tier=tier, footer_visible=False, width=80, reason="auto")
                panel._apply_layout(decision)
                await pilot.pause()
                expected = _TIER_CLASS_NAMES[tier]
                assert panel.has_class(expected), f"Expected {expected!r} for tier {tier}"
                for other in all_class_names - {expected}:
                    assert not panel.has_class(other), f"Did not expect {other!r} for tier {tier}"

    @pytest.mark.asyncio
    async def test_tier_class_toggles_on_d_keybind_path(self):
        """Calling _apply_layout twice with different tiers swaps the class correctly."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._core import ToolPanel, _TIER_CLASS_NAMES
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        class _Block(Widget):
            pass

        class _TestApp(App):
            CSS = "ToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ToolPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ToolPanel)
            d1 = LayoutDecision(tier=DensityTier.DEFAULT, footer_visible=True, width=80, reason="auto")
            panel._apply_layout(d1)
            await pilot.pause()
            assert panel.has_class(_TIER_CLASS_NAMES[DensityTier.DEFAULT])
            d2 = LayoutDecision(tier=DensityTier.COMPACT, footer_visible=False, width=80, reason="user")
            panel._apply_layout(d2)
            await pilot.pause()
            assert panel.has_class(_TIER_CLASS_NAMES[DensityTier.COMPACT])
            assert not panel.has_class(_TIER_CLASS_NAMES[DensityTier.DEFAULT])

    # CSS margin contract — use inline CSS on a minimal App shell.
    # HermesApp.run_test() crashes with VarSpec error (memory feedback_hermesapp_css_varspec_crash).
    # Textual type selectors match the widget's Python class name; tests must mount
    # actual ToolPanel / ChildPanel instances (not generic Widget subclasses).

    @pytest.mark.asyncio
    async def test_default_tier_has_rest_gap(self):
        """DEFAULT tier earns margin-bottom: 1."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        class _Block(Widget):
            pass

        class _TestApp(App):
            CSS = _SLR1_CSS + "\nToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ToolPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ToolPanel)
            d = LayoutDecision(tier=DensityTier.DEFAULT, footer_visible=True, width=80, reason="auto")
            panel._apply_layout(d)
            await pilot.pause()
            assert panel.styles.margin.bottom == 1

    @pytest.mark.asyncio
    async def test_compact_tier_packs_tight(self):
        """COMPACT tier → margin-bottom: 0."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        class _Block(Widget):
            pass

        class _TestApp(App):
            CSS = _SLR1_CSS + "\nToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ToolPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ToolPanel)
            d = LayoutDecision(tier=DensityTier.COMPACT, footer_visible=False, width=80, reason="user")
            panel._apply_layout(d)
            await pilot.pause()
            assert panel.styles.margin.bottom == 0

    @pytest.mark.asyncio
    async def test_err_class_overrides_compact_rhythm(self):
        """tool-panel--error forces margin-bottom: 1 even at COMPACT tier."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        class _Block(Widget):
            pass

        class _TestApp(App):
            CSS = _SLR1_CSS + "\nToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ToolPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ToolPanel)
            d = LayoutDecision(tier=DensityTier.COMPACT, footer_visible=False, width=80, reason="user")
            panel._apply_layout(d)
            panel.add_class("tool-panel--error")
            await pilot.pause()
            assert panel.styles.margin.bottom == 1

    @pytest.mark.asyncio
    async def test_child_panel_has_no_separator(self):
        """ChildPanel always has margin-bottom: 0 (group header is the rhythm landmark)."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._child import ChildPanel
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        class _Block(Widget):
            pass

        class _TestApp(App):
            CSS = _SLR1_CSS + "\nChildPanel { height: 4; } ToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ChildPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ChildPanel)
            d = LayoutDecision(tier=DensityTier.DEFAULT, footer_visible=True, width=80, reason="auto")
            panel._apply_layout(d)
            await pilot.pause()
            assert panel.styles.margin.bottom == 0

    @pytest.mark.asyncio
    async def test_child_panel_with_err_class_still_has_gap(self):
        """ChildPanel.tool-panel--error earns margin-bottom: 1 (last-rule wins)."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._child import ChildPanel
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        class _Block(Widget):
            pass

        class _TestApp(App):
            CSS = _SLR1_CSS + "\nChildPanel { height: 4; } ToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ChildPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ChildPanel)
            d = LayoutDecision(tier=DensityTier.COMPACT, footer_visible=False, width=80, reason="user")
            panel._apply_layout(d)
            panel.add_class("tool-panel--error")
            await pilot.pause()
            assert panel.styles.margin.bottom == 1

    @pytest.mark.asyncio
    async def test_trace_plus_err_still_has_gap(self):
        """TRACE + error class → margin-bottom: 1."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        class _Block(Widget):
            pass

        class _TestApp(App):
            CSS = _SLR1_CSS + "\nToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ToolPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ToolPanel)
            d = LayoutDecision(tier=DensityTier.TRACE, footer_visible=False, width=80, reason="auto")
            panel._apply_layout(d)
            panel.add_class("tool-panel--error")
            await pilot.pause()
            assert panel.styles.margin.bottom == 1

    @pytest.mark.asyncio
    async def test_hero_tier_has_rest_gap(self):
        """HERO tier earns margin-bottom: 1."""
        from textual.app import App, ComposeResult
        from textual.widget import Widget
        from hermes_cli.tui.tool_panel._core import ToolPanel
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier, LayoutDecision

        class _Block(Widget):
            pass

        class _TestApp(App):
            CSS = _SLR1_CSS + "\nToolPanel { height: 4; } _Block { height: 2; }"

            def compose(self) -> ComposeResult:
                yield ToolPanel(_Block(), tool_name="bash")

        async with _TestApp().run_test() as pilot:
            panel = pilot.app.query_one(ToolPanel)
            d = LayoutDecision(tier=DensityTier.HERO, footer_visible=True, width=80, reason="auto")
            panel._apply_layout(d)
            await pilot.pause()
            assert panel.styles.margin.bottom == 1


# ---------------------------------------------------------------------------
# SLR-2: render_concept_mocks.py smoke + idempotence
# ---------------------------------------------------------------------------

class TestColouredMockGenerator:
    """SLR-2: render_concept_mocks.py script — sentinel insert + idempotence."""

    def _run_script(self, concept_path, out_dir):
        """Import and run the generator against a temporary concept.md."""
        import importlib.util, sys
        from pathlib import Path
        script = Path(__file__).parent.parent.parent / "scripts" / "render_concept_mocks.py"
        spec = importlib.util.spec_from_file_location("render_concept_mocks", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod._update_concept_md(concept_path, out_dir)
        return mod

    def test_render_concept_mocks_script_creates_sentinels_when_missing(self, tmp_path):
        """Script inserts sentinels and SVG refs when none present."""
        concept = tmp_path / "concept.md"
        concept.write_text(
            "# Title\n\n## Canonical block mocks\n\nSome text here.\n",
            encoding="utf-8",
        )
        out_dir = tmp_path / "concept_mocks"
        mod = self._run_script(concept, out_dir)
        text = concept.read_text()
        assert "<!-- coloured-mocks-start -->" in text
        assert "<!-- coloured-mocks-end -->" in text
        assert "hero_streaming.svg" in text
        assert "default_err.svg" in text

    def test_render_concept_mocks_idempotent_with_sentinels_present(self, tmp_path):
        """Running the script twice produces identical output (no duplicated sentinels)."""
        concept = tmp_path / "concept.md"
        concept.write_text(
            "# Title\n\n## Canonical block mocks\n\nSome text.\n",
            encoding="utf-8",
        )
        out_dir = tmp_path / "concept_mocks"
        mod = self._run_script(concept, out_dir)
        first = concept.read_text()
        self._run_script(concept, out_dir)
        second = concept.read_text()
        assert first == second, "Second run must produce identical output"
        assert first.count("<!-- coloured-mocks-start -->") == 1
        assert first.count("<!-- coloured-mocks-end -->") == 1


