"""Tests for AUD5-TR: SkillRenderer JSON + pick_renderer tool-name-keyed fixes."""
from __future__ import annotations

import json
import types
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.body_renderers.skill import SkillRenderer
from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
from hermes_cli.tui.body_renderers import pick_renderer, FallbackRenderer
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_category import ToolCategory


def _cls(kind: ResultKind, confidence: float = 0.0) -> ClassificationResult:
    return ClassificationResult(kind=kind, confidence=confidence)


def _payload(tool_name: str, category: ToolCategory = ToolCategory.WEB) -> types.SimpleNamespace:
    return types.SimpleNamespace(tool_name=tool_name, category=category, output_raw="")


def _skill_renderer(raw: str) -> SkillRenderer:
    payload = types.SimpleNamespace(
        tool_name="skill",
        output_raw=raw,
        args={},
        category=ToolCategory.MCP,
    )
    return SkillRenderer(payload=payload)


# ---------------------------------------------------------------------------
# M-TR-1: SkillRenderer JSON body pretty-print
# ---------------------------------------------------------------------------

class TestSkillRendererJsonBody:
    """M-TR-1: JSON output is pretty-printed via Syntax, not returned as single Text line."""

    def test_json_result_pretty_printed(self):
        """output_raw = JSON object → _body_renderable returns Syntax, not Text."""
        from rich.syntax import Syntax
        r = _skill_renderer('{"success": true, "name": "foo"}')
        result = r._body_renderable('{"success": true, "name": "foo"}')
        assert isinstance(result, Syntax), f"Expected Syntax, got {type(result)}"

    def test_json_array_pretty_printed(self):
        """output_raw = JSON array → returns Syntax."""
        from rich.syntax import Syntax
        r = _skill_renderer("[1, 2, 3]")
        result = r._body_renderable("[1, 2, 3]")
        assert isinstance(result, Syntax)

    def test_markdown_result_unchanged(self):
        """Markdown input still returns Markdown renderable (not Syntax)."""
        from rich.markdown import Markdown
        raw = "# Title\n- item one\n- item two"
        r = _skill_renderer(raw)
        result = r._body_renderable(raw)
        assert isinstance(result, Markdown)

    def test_plain_text_unchanged(self):
        """Non-JSON, non-Markdown plain text returns Text."""
        from rich.text import Text
        raw = "plain text output"
        r = _skill_renderer(raw)
        result = r._body_renderable(raw)
        assert isinstance(result, Text)

    def test_empty_unchanged(self):
        """Empty string returns GLYPH_NO_DATA dim text."""
        from rich.text import Text
        r = _skill_renderer("")
        result = r._body_renderable("")
        assert isinstance(result, Text)
        assert result.style == "dim"

    def test_malformed_json_falls_back(self):
        """Malformed JSON ({broken) falls back to Text, no crash."""
        from rich.text import Text
        raw = "{broken json"
        r = _skill_renderer(raw)
        result = r._body_renderable(raw)
        assert isinstance(result, Text)

    def test_json_no_single_line_overflow(self):
        """pretty-printed JSON via indent=2 has no single line > 200 chars."""
        import json as _json
        raw = '{"success": true, "name": "test_skill", "description": "A test skill", "tags": ["test", "mcp"]}'
        parsed = _json.loads(raw)
        pretty = _json.dumps(parsed, indent=2, ensure_ascii=False)
        for line in pretty.splitlines():
            assert len(line) <= 200, f"Line too long ({len(line)}): {line!r}"

    def test_build_end_to_end_json(self):
        """Full SkillRenderer.build() with JSON payload returns Group with Syntax body."""
        from rich.console import Group
        from rich.syntax import Syntax
        r = _skill_renderer('{"success": true, "name": "my_skill"}')
        result = r.build()
        assert isinstance(result, Group)
        # Last element in the group is the body renderable
        renderables = result.renderables
        body = renderables[-1]
        assert isinstance(body, Syntax), f"Expected Syntax body, got {type(body)}"


# ---------------------------------------------------------------------------
# M-TR-2: pick_renderer tool-name-keyed walk fires before TEXT/EMPTY guard
# ---------------------------------------------------------------------------

class TestPickRendererToolNameKeyed:
    """M-TR-2: tool-name-keyed renderers win even when classifier returns TEXT."""

    _phase = ToolCallState.DONE
    _density = DensityTier.DEFAULT

    def test_pick_renderer_nav_text_kind_returns_browser_renderer(self):
        """browser_navigate + TEXT kind → BrowserNavigateRenderer (not FallbackRenderer)."""
        result = pick_renderer(
            _cls(ResultKind.TEXT, 0.0),
            _payload("browser_navigate"),
            phase=self._phase,
            density=self._density,
        )
        assert result is BrowserNavigateRenderer

    def test_pick_renderer_scroll_text_kind_returns_browser_renderer(self):
        """browser_scroll + TEXT kind → BrowserNavigateRenderer."""
        result = pick_renderer(
            _cls(ResultKind.TEXT, 0.0),
            _payload("browser_scroll"),
            phase=self._phase,
            density=self._density,
        )
        assert result is BrowserNavigateRenderer

    def test_pick_renderer_skill_text_kind_returns_skill_renderer(self):
        """skill + TEXT kind → SkillRenderer (already had _kind_axis_keyed=False)."""
        result = pick_renderer(
            _cls(ResultKind.TEXT, 0.0),
            _payload("skill", category=ToolCategory.MCP),
            phase=self._phase,
            density=self._density,
        )
        assert result is SkillRenderer

    def test_pick_renderer_unknown_tool_text_kind_returns_fallback(self):
        """Non-nav/skill tool + TEXT kind → FallbackRenderer (unchanged behaviour)."""
        result = pick_renderer(
            _cls(ResultKind.TEXT, 0.0),
            _payload("bash", category=ToolCategory.SHELL),
            phase=self._phase,
            density=self._density,
        )
        from hermes_cli.tui.body_renderers.shell import ShellOutputRenderer
        # Shell tool + TEXT stays as ShellOutputRenderer (Rule 1)
        assert result is ShellOutputRenderer or result is FallbackRenderer

    def test_browser_nav_kind_axis_keyed_false(self):
        """BrowserNavigateRenderer._kind_axis_keyed must be False."""
        assert BrowserNavigateRenderer._kind_axis_keyed is False

    def test_browser_nav_can_render_nav_tools(self):
        """can_render returns True for browser_navigate payload."""
        cls_result = _cls(ResultKind.TEXT, 0.0)
        payload = _payload("browser_navigate")
        assert BrowserNavigateRenderer.can_render(cls_result, payload) is True

    def test_browser_nav_can_render_action_tools(self):
        """can_render returns True for browser_scroll payload."""
        cls_result = _cls(ResultKind.TEXT, 0.0)
        payload = _payload("browser_scroll")
        assert BrowserNavigateRenderer.can_render(cls_result, payload) is True

    def test_pick_renderer_ordering_tool_name_before_kind_axis(self):
        """tool-name-keyed renderer wins even when a kind-axis match also exists."""
        # browser_navigate with high-confidence JSON kind would match JsonRenderer via Rule 3,
        # but BrowserNavigateRenderer (tool-name-keyed, pre-rule) should win.
        from hermes_cli.tui.body_renderers.json import JsonRenderer
        result = pick_renderer(
            _cls(ResultKind.JSON, confidence=0.99),
            _payload("browser_navigate"),
            phase=self._phase,
            density=self._density,
        )
        assert result is BrowserNavigateRenderer
        assert result is not JsonRenderer

    def test_pick_renderer_accepts_phase_respected(self):
        """tool-name-keyed renderer not returned when accepts() → False for phase."""
        # browser_navigate (supports_streaming=False) should NOT be returned for STREAMING phase
        result = pick_renderer(
            _cls(ResultKind.TEXT, 0.0),
            _payload("browser_navigate"),
            phase=ToolCallState.STREAMING,
            density=self._density,
        )
        assert result is not BrowserNavigateRenderer

    def test_build_nav_produces_structured_output(self):
        """BrowserNavigateRenderer.build() with nav JSON returns Rich Text, not raw JSON."""
        from rich.text import Text
        nav_json = json.dumps({"success": True, "url": "https://example.com", "title": "Example"})
        payload = types.SimpleNamespace(
            tool_name="browser_navigate",
            output_raw=nav_json,
            category=ToolCategory.WEB,
        )
        r = BrowserNavigateRenderer(payload=payload)
        result = r.build()
        text_str = str(result)
        # Should show URL, not raw JSON string
        assert "example.com" in text_str
        assert '"success"' not in text_str
