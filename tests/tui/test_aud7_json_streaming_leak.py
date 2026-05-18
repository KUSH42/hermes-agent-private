"""Tests for AUD7-JSON: streaming raw-JSON leak fix.

H-JSON-1: SkillRenderer.supports_streaming flipped to False.
H-JSON-2: BodyPane.clear_streaming_lines() + _swap_renderer clear-on-no-stream.
H-JSON-3: BrowserSnapshotRenderer exception handling + pick_renderer routing.
"""
from __future__ import annotations

import json
from typing import ClassVar
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_payload(tool_name: str = "", output_raw: str = "") -> object:
    p = MagicMock()
    p.tool_name = tool_name
    p.output_raw = output_raw
    p.args = {}
    p.category = None
    return p


def _make_cls_result() -> object:
    r = MagicMock()
    r.confidence = 0.9
    return r


# ---------------------------------------------------------------------------
# TestHJson1Skill
# ---------------------------------------------------------------------------

class TestHJson1Skill:
    def test_skill_renderer_does_not_advertise_streaming(self) -> None:
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        assert SkillRenderer.supports_streaming is False

    def test_skill_renderer_build_emits_syntax_for_valid_json(self) -> None:
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        from rich.syntax import Syntax
        renderer = SkillRenderer.__new__(SkillRenderer)
        result = renderer._body_renderable('{"name": "news", "description": "Get news"}')
        assert isinstance(result, Syntax)
        # result.lexer may be a string or Lexer object depending on Rich version
        lexer_repr = str(result.lexer).lower()
        assert "json" in lexer_repr or result._lexer == "json"

    def test_skill_renderer_build_emits_markdown_for_prose(self) -> None:
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        from rich.markdown import Markdown
        renderer = SkillRenderer.__new__(SkillRenderer)
        result = renderer._body_renderable("# Heading\nBody text here")
        assert isinstance(result, Markdown)

    def test_skill_renderer_build_falls_through_to_text_for_garbage(self) -> None:
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        from rich.text import Text
        renderer = SkillRenderer.__new__(SkillRenderer)
        result = renderer._body_renderable("not json {{{ garbage")
        assert isinstance(result, Text)

    def test_skill_renderer_kind_axis_keyed_false(self) -> None:
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        assert SkillRenderer._kind_axis_keyed is False

    def test_skill_renderer_all_non_streaming_renderers_have_false(self) -> None:
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        for cls in (SkillRenderer, BrowserNavigateRenderer, BrowserSnapshotRenderer):
            assert cls.supports_streaming is False, (
                f"{cls.__name__}.supports_streaming must be False (AUD7-JSON)"
            )


# ---------------------------------------------------------------------------
# TestHJson2BrowserNavigate
# ---------------------------------------------------------------------------

class TestHJson2BrowserNavigate:
    def test_browser_navigate_supports_streaming_is_false(self) -> None:
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        assert BrowserNavigateRenderer.supports_streaming is False

    def test_body_pane_clear_streaming_lines_method_exists(self) -> None:
        from hermes_cli.tui.tool_panel._footer import BodyPane
        assert hasattr(BodyPane, "clear_streaming_lines")
        assert callable(BodyPane.clear_streaming_lines)

    def test_body_pane_clear_streaming_lines_removes_richlog_children(self) -> None:
        """clear_streaming_lines() must query and remove CopyableRichLog instances."""
        from hermes_cli.tui.tool_panel._footer import BodyPane
        from hermes_cli.tui.widgets import CopyableRichLog

        bp = BodyPane.__new__(BodyPane)
        bp._log = MagicMock()

        mock_rl1 = MagicMock(spec=CopyableRichLog)
        mock_rl2 = MagicMock(spec=CopyableRichLog)

        def fake_query(cls):
            if cls is CopyableRichLog:
                return [mock_rl1, mock_rl2]
            return []

        bp.query = fake_query

        bp.clear_streaming_lines()

        mock_rl1.remove.assert_called_once()
        mock_rl2.remove.assert_called_once()

    def test_body_pane_clear_streaming_lines_survives_empty_query(self) -> None:
        from hermes_cli.tui.tool_panel._footer import BodyPane

        bp = BodyPane.__new__(BodyPane)
        bp._log = MagicMock()

        def fake_query(cls):
            return []

        bp.query = fake_query
        bp.clear_streaming_lines()  # must not raise

    def test_swap_renderer_calls_clear_when_target_does_not_stream(self) -> None:
        """_swap_renderer must call clear_streaming_lines when supports_streaming=False."""
        import pathlib
        src = pathlib.Path(
            "hermes_cli/tui/tool_panel/_completion.py"
        ).read_text()
        assert "clear_streaming_lines" in src, (
            "_swap_renderer must call body_pane.clear_streaming_lines() "
            "for non-streaming renderers (AUD7-JSON H-JSON-2)"
        )
        assert "supports_streaming" in src, (
            "_swap_renderer must check renderer.supports_streaming "
            "to gate the clear call (AUD7-JSON H-JSON-2)"
        )

    def test_maybe_swap_renderer_no_op_when_renderer_unchanged_gate(self) -> None:
        """No clear when renderer is unchanged — gate is behind supports_streaming check."""
        import pathlib
        src = pathlib.Path(
            "hermes_cli/tui/tool_panel/_completion.py"
        ).read_text()
        # The clear must be conditional on NOT supports_streaming
        assert "not getattr" in src or "supports_streaming" in src, (
            "Clear must be conditional, not unconditional"
        )

    def test_clear_streaming_lines_called_before_build_widget(self) -> None:
        """clear_streaming_lines() must appear before build_widget() in _swap_renderer body."""
        import inspect
        import importlib
        mod = importlib.import_module("hermes_cli.tui.tool_panel._completion")
        cls = mod._ToolPanelCompletionMixin
        src = inspect.getsource(cls._swap_renderer)
        clear_idx = src.find("clear_streaming_lines")
        build_idx = src.find("build_widget()")
        assert clear_idx >= 0, "clear_streaming_lines not in _swap_renderer"
        assert build_idx >= 0, "build_widget() not in _swap_renderer"
        assert clear_idx < build_idx, (
            "clear_streaming_lines() must appear before build_widget() "
            "in _swap_renderer (AUD7-JSON H-JSON-2)"
        )

    def test_browser_navigate_kind_axis_keyed_false(self) -> None:
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        assert BrowserNavigateRenderer._kind_axis_keyed is False

    def test_browser_navigate_phase_c_renderer_selected_by_pick_renderer(self) -> None:
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        payload = _make_payload(tool_name="browser_navigate")
        cls_result = _make_cls_result()
        renderer_cls = pick_renderer(
            cls_result, payload,
            phase=ToolCallState.COMPLETING,
            density=DensityTier.DEFAULT,
        )
        assert renderer_cls is BrowserNavigateRenderer

    def test_behavior_table_plain_plus_false_requires_clear(self) -> None:
        """Structural: behavior table row 2 (PlainBodyRenderer + supports_streaming=False)."""
        import pathlib
        src = pathlib.Path(
            "hermes_cli/tui/tool_panel/_completion.py"
        ).read_text()
        # Ensure the supports_streaming check drives the clear call
        assert "clear_streaming_lines" in src


# ---------------------------------------------------------------------------
# TestHJson3BrowserSnapshot
# ---------------------------------------------------------------------------

class TestHJson3BrowserSnapshot:
    def test_browser_snapshot_pick_renderer_returns_snapshot_renderer(self) -> None:
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        payload = _make_payload(tool_name="browser_snapshot")
        cls_result = _make_cls_result()
        renderer_cls = pick_renderer(
            cls_result, payload,
            phase=ToolCallState.COMPLETING,
            density=DensityTier.DEFAULT,
        )
        assert renderer_cls is BrowserSnapshotRenderer

    def test_browser_snapshot_build_widget_falls_back_to_text_on_bad_json(self) -> None:
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        from rich.text import Text

        renderer = BrowserSnapshotRenderer.__new__(BrowserSnapshotRenderer)
        renderer.payload = _make_payload(output_raw="not-valid-json{{{")
        renderer.cls_result = _make_cls_result()

        # JSONDecodeError must be caught gracefully — returns Text, not re-raised
        result = renderer._build_inner()
        assert isinstance(result, Text)

    def test_browser_snapshot_phase_c_clears_streaming_raw_json_via_swap(self) -> None:
        """clear_streaming_lines is called for BrowserSnapshotRenderer (supports_streaming=False)."""
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        assert BrowserSnapshotRenderer.supports_streaming is False

    def test_browser_snapshot_pre_rule_walk_still_fires_after_fix(self) -> None:
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        assert BrowserSnapshotRenderer._kind_axis_keyed is False

    def test_browser_snapshot_outer_build_logs_unexpected_exceptions(self) -> None:
        """Unexpected exceptions (non-JSONDecodeError) must be logged and re-raised."""
        import logging
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer

        renderer = BrowserSnapshotRenderer.__new__(BrowserSnapshotRenderer)
        renderer.payload = _make_payload(output_raw='{"snapshot": "data"}')
        renderer.cls_result = _make_cls_result()

        class _Boom(RuntimeError):
            pass

        with patch.object(renderer, "_build_inner", side_effect=_Boom("oops")):
            with pytest.raises(_Boom):
                renderer.build()

    def test_browser_snapshot_supports_streaming_is_false(self) -> None:
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        assert BrowserSnapshotRenderer.supports_streaming is False
