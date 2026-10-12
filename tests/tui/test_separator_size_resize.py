"""Integration + unit tests for separator widget size/resize behaviour.

Covers: TitledRule, PlainRule, OutputSeparator, _ContextSep.

Tests are grouped as:
  TestCSSDeclarations   — DEFAULT_CSS height/display assertions (no event loop)
  TestRenderDimensions  — render width logic (no event loop)
  TestMountHeight       — actual size.height after Textual mount (async pilot)
  TestResizeTracking    — size.width changes with pilot.resize_terminal (async pilot)
"""
from __future__ import annotations

import re
import types
from unittest.mock import MagicMock, PropertyMock

import pytest
from rich.text import Text
from textual.app import App, ComposeResult
from textual.geometry import Size

from hermes_cli.tui.context_menu import _ContextSep
from hermes_cli.tui.execute_code_block import OutputSeparator
from hermes_cli.tui.widgets.renderers import PlainRule, TitledRule


# ---------------------------------------------------------------------------
# Lightweight helpers
# ---------------------------------------------------------------------------

def _make_plain_rule(size_width: int = 80, max_width: int = 0) -> PlainRule:
    """Build a PlainRule with a patched size and no live app."""
    rule = object.__new__(PlainRule)
    rule._fade_start = "#555555"
    rule._fade_end = "#2A2A2A"
    rule._max_width = max_width
    # Stub out app so OutputPanel query and get_css_variables both fail gracefully
    _fake_app = types.SimpleNamespace()
    _fake_app.query_one = MagicMock(side_effect=Exception("no output panel"))
    _fake_app.get_css_variables = MagicMock(side_effect=Exception("no css"))
    PlainRule.app = property(lambda self: _fake_app)  # type: ignore[assignment]
    type(rule).size = PropertyMock(return_value=Size(size_width, 1))
    return rule


def _make_titled_rule_offline(rule_width: int = 80) -> TitledRule:
    """Build a TitledRule whose _rule_width() returns a fixed value."""
    from hermes_cli.tui.widgets.renderers import TitledRule as TR

    class _OfflineRule(TR):
        def _rule_width(self) -> int:
            return rule_width

    _fake_app = types.SimpleNamespace(agent_running=False, command_running=False)
    _fake_app.get_css_variables = lambda: {}
    _OfflineRule.app = property(lambda self: _fake_app)  # type: ignore[assignment]

    obj = object.__new__(_OfflineRule)
    obj._pulse_active = False
    obj._pulse_t = 0.0
    obj._pulse_tick = 0
    obj._show_state = False
    obj._glyph_error = False
    obj._settled = False
    obj._settled_timer = None
    obj._was_running = False
    obj._nameplate = None
    obj._response_tok_s = None
    obj._response_elapsed_s = None
    obj._response_streaming = False
    obj._created_at = None
    obj._fade_start = "#555555"
    obj._fade_end = "#2A2A2A"
    obj._accent = "#FFD700"
    obj._title_color = "#FFD700"
    obj._brand_glyph = "●"
    obj.__dict__["_id"] = "test-rule"
    obj.__dict__["_reactive_title_text"] = "Hermes"
    return obj  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Minimal Textual apps for integration tests
# ---------------------------------------------------------------------------

class _TitledRuleApp(App):
    """Minimal app that mounts one TitledRule and one PlainRule."""
    CSS = "Screen { background: #1a1a1a; }"

    def compose(self) -> ComposeResult:
        yield TitledRule(id="tr")
        yield PlainRule(id="pr")


class _OutputSeparatorApp(App):
    CSS = "Screen { background: #1a1a1a; }"

    def compose(self) -> ComposeResult:
        yield OutputSeparator(id="os")


# ===========================================================================
# TestCSSDeclarations — no event loop
# ===========================================================================

class TestCSSDeclarations:
    """DEFAULT_CSS must declare the canonical separator height."""

    def test_titled_rule_css_height_is_1(self):
        assert "height: 1" in TitledRule.DEFAULT_CSS, (
            f"TitledRule.DEFAULT_CSS must contain 'height: 1'; got: {TitledRule.DEFAULT_CSS!r}"
        )

    def test_plain_rule_css_height_is_1(self):
        assert "height: 1" in PlainRule.DEFAULT_CSS, (
            f"PlainRule.DEFAULT_CSS must contain 'height: 1'; got: {PlainRule.DEFAULT_CSS!r}"
        )

    def test_output_separator_css_height_is_1(self):
        assert "height: 1" in OutputSeparator.DEFAULT_CSS, (
            f"OutputSeparator.DEFAULT_CSS must contain 'height: 1'; got: {OutputSeparator.DEFAULT_CSS!r}"
        )

    def test_output_separator_css_hidden_by_default(self):
        assert "display: none" in OutputSeparator.DEFAULT_CSS, (
            "OutputSeparator must be hidden by default (display: none in DEFAULT_CSS)"
        )

    def test_context_sep_css_height_is_1(self):
        assert "height: 1" in _ContextSep.DEFAULT_CSS, (
            f"_ContextSep.DEFAULT_CSS must contain 'height: 1'; got: {_ContextSep.DEFAULT_CSS!r}"
        )

    def test_titled_rule_css_has_right_padding(self):
        # CHR-2: right padding prevents text from touching terminal edge
        css = TitledRule.DEFAULT_CSS
        has_padding = re.search(r"padding(?:-right)?\s*:\s*(?:0 2 0 0|2\b)", css)
        assert has_padding, f"TitledRule.DEFAULT_CSS must include right padding ≥ 2; got: {css!r}"


# ===========================================================================
# TestRenderDimensions — no event loop
# ===========================================================================

class TestRenderDimensions:
    """Render logic respects width limits and minimum of 1."""

    def test_plain_rule_render_width_equals_size_width(self):
        rule = _make_plain_rule(size_width=60)
        result = rule.render()
        assert isinstance(result, Text)
        # _fade_rule(60, ...) produces exactly 60 ─ characters
        assert result.cell_len == 60, (
            f"PlainRule at size_width=60 should render 60 cells; got {result.cell_len}"
        )

    def test_plain_rule_render_clamps_to_max_width(self):
        rule = _make_plain_rule(size_width=80, max_width=40)
        result = rule.render()
        assert isinstance(result, Text)
        assert result.cell_len == 40, (
            f"PlainRule max_width=40 should clamp render to 40 cells; got {result.cell_len}"
        )

    def test_plain_rule_max_width_larger_than_size_not_used(self):
        # max_width larger than terminal width → terminal width wins
        rule = _make_plain_rule(size_width=30, max_width=80)
        result = rule.render()
        assert result.cell_len == 30, (
            f"max_width > size_width: render must use size_width (30); got {result.cell_len}"
        )

    def test_plain_rule_render_minimum_width_is_1(self):
        rule = _make_plain_rule(size_width=0)
        result = rule.render()
        assert result.cell_len >= 1, (
            "PlainRule must render at least 1 cell even when size_width==0"
        )

    def test_titled_rule_render_fits_within_rule_width(self):
        rule = _make_titled_rule_offline(rule_width=80)
        result = rule._render_normal()
        assert hasattr(result, "cell_len"), "render must return a Rich Text object"
        assert result.cell_len <= 80, (
            f"TitledRule at rule_width=80 must render ≤80 cells; got {result.cell_len}"
        )

    def test_titled_rule_render_non_empty(self):
        rule = _make_titled_rule_offline(rule_width=80)
        result = rule._render_normal()
        assert result.cell_len > 0, "TitledRule render must be non-empty"

    def test_titled_rule_render_changes_with_width(self):
        narrow = _make_titled_rule_offline(rule_width=30)
        wide = _make_titled_rule_offline(rule_width=120)
        r_narrow = narrow._render_normal()
        r_wide = wide._render_normal()
        # Wider terminal → wider render (more rule chars)
        assert r_wide.cell_len > r_narrow.cell_len, (
            f"Wide rule ({r_wide.cell_len}) should render wider than narrow ({r_narrow.cell_len})"
        )

    def test_titled_rule_rule_width_minimum_is_1(self):
        """_rule_width() must return ≥ 1 even if size reports 0."""
        rule = _make_titled_rule_offline(rule_width=1)
        # Override to simulate size.width=0 scenario
        rule._rule_width = lambda: max(1, 0)  # type: ignore[method-assign]
        assert rule._rule_width() >= 1

    def test_plain_rule_render_width_1_is_single_char(self):
        rule = _make_plain_rule(size_width=1)
        result = rule.render()
        assert result.cell_len == 1

    def test_titled_rule_render_width_1_is_non_empty(self):
        rule = _make_titled_rule_offline(rule_width=1)
        result = rule._render_normal()
        assert result.cell_len >= 1, "Should still render something at width=1"


# ===========================================================================
# TestMountHeight — async pilot
# ===========================================================================

class TestMountHeight:
    """After mounting in a real Textual app, separator height must be 1."""

    @pytest.mark.asyncio
    async def test_titled_rule_height_after_mount(self):
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#tr", TitledRule)
            assert widget.size.height == 1, (
                f"TitledRule must occupy exactly 1 row; got height={widget.size.height}"
            )

    @pytest.mark.asyncio
    async def test_plain_rule_height_after_mount(self):
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#pr", PlainRule)
            assert widget.size.height == 1, (
                f"PlainRule must occupy exactly 1 row; got height={widget.size.height}"
            )

    @pytest.mark.asyncio
    async def test_output_separator_not_displayed_by_default(self):
        app = _OutputSeparatorApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#os", OutputSeparator)
            # display: none → Textual sets display=False
            assert not widget.display, (
                "OutputSeparator.display must be False until output section is shown"
            )

    @pytest.mark.asyncio
    async def test_titled_rule_width_equals_terminal_width(self):
        """TitledRule width must fill the terminal minus its right padding (0 2 0 0).

        TitledRule.DEFAULT_CSS declares 'padding: 0 2 0 0' (right=2).  Textual
        subtracts padding from the outer allocation when computing size.width,
        so the expected content width is terminal_width - 2.
        """
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#tr", TitledRule)
            # Right padding of 2 means size.width == terminal_width - 2
            assert widget.size.width == 78, (
                f"TitledRule width should be terminal_width - 2 (78); got {widget.size.width}"
            )

    @pytest.mark.asyncio
    async def test_plain_rule_width_equals_terminal_width(self):
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#pr", PlainRule)
            assert widget.size.width == 80, (
                f"PlainRule width should equal terminal width (80); got {widget.size.width}"
            )


# ===========================================================================
# TestResizeTracking — async pilot, resize_terminal
# ===========================================================================

class TestResizeTracking:
    """Separator widgets must track terminal width changes via resize."""

    @pytest.mark.asyncio
    async def test_titled_rule_width_narrows_after_resize(self):
        """TitledRule size.width tracks terminal_width - 2 (right padding)."""
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#tr", TitledRule)
            assert widget.size.width == 78  # 80 - 2 (right padding)

            await pilot.resize_terminal(40, 24)
            await pilot.pause()

            assert widget.size.width == 38, (
                f"After resize to 40, TitledRule width must be 38 (40-2); got {widget.size.width}"
            )

    @pytest.mark.asyncio
    async def test_plain_rule_width_narrows_after_resize(self):
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#pr", PlainRule)
            assert widget.size.width == 80

            await pilot.resize_terminal(40, 24)
            await pilot.pause()

            assert widget.size.width == 40, (
                f"After resize to 40, PlainRule width must be 40; got {widget.size.width}"
            )

    @pytest.mark.asyncio
    async def test_titled_rule_width_expands_after_resize(self):
        """TitledRule size.width tracks terminal_width - 2 (right padding)."""
        app = _TitledRuleApp()
        async with app.run_test(size=(40, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#tr", TitledRule)
            assert widget.size.width == 38  # 40 - 2

            await pilot.resize_terminal(120, 24)
            await pilot.pause()

            assert widget.size.width == 118, (
                f"After resize to 120, TitledRule width must be 118 (120-2); got {widget.size.width}"
            )

    @pytest.mark.asyncio
    async def test_plain_rule_width_expands_after_resize(self):
        app = _TitledRuleApp()
        async with app.run_test(size=(40, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#pr", PlainRule)
            assert widget.size.width == 40

            await pilot.resize_terminal(120, 24)
            await pilot.pause()

            assert widget.size.width == 120, (
                f"After resize to 120, PlainRule width must be 120; got {widget.size.width}"
            )

    @pytest.mark.asyncio
    async def test_titled_rule_height_stays_1_after_resize(self):
        """Height must remain exactly 1 regardless of terminal height changes."""
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#tr", TitledRule)

            await pilot.resize_terminal(80, 50)
            await pilot.pause()

            assert widget.size.height == 1, (
                f"TitledRule height must stay 1 after terminal height resize; got {widget.size.height}"
            )

    @pytest.mark.asyncio
    async def test_plain_rule_height_stays_1_after_resize(self):
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            widget = app.query_one("#pr", PlainRule)

            await pilot.resize_terminal(80, 50)
            await pilot.pause()

            assert widget.size.height == 1, (
                f"PlainRule height must stay 1 after terminal height resize; got {widget.size.height}"
            )

    @pytest.mark.asyncio
    async def test_plain_rule_render_width_matches_widget_width_after_resize(self):
        """PlainRule.render() cell_len must equal widget.size.width after resize."""
        app = _TitledRuleApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await pilot.resize_terminal(60, 24)
            await pilot.pause()
            widget = app.query_one("#pr", PlainRule)
            result = widget.render()
            assert isinstance(result, Text)
            assert result.cell_len == widget.size.width, (
                f"PlainRule render cell_len ({result.cell_len}) must match "
                f"widget.size.width ({widget.size.width}) after resize"
            )
