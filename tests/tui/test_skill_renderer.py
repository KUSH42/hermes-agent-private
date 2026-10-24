"""Tests for SkillRenderer (SKL-1), is_skill_tool (SKL-2), and label composition (SKL-3)."""
from __future__ import annotations

import types

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _payload(tool_name="Skill", args=None, output_raw="", category=None):
    from hermes_cli.tui.tool_category import ToolCategory
    return types.SimpleNamespace(
        tool_name=tool_name,
        args=args or {},
        output_raw=output_raw,
        category=category or ToolCategory.AGENT,
    )


def _cls_result():
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    return ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)


# ---------------------------------------------------------------------------
# TestCanRender (SKL-1)
# ---------------------------------------------------------------------------

class TestCanRender:
    def test_can_render_exact_skill(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        assert SkillRenderer.can_render(_cls_result(), _payload("Skill")) is True

    def test_can_render_lowercase_skill(self):
        # Hermes registers the Skill tool as lowercase "skill" (tool_category.py:564).
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        assert SkillRenderer.can_render(_cls_result(), _payload("skill")) is True

    def test_can_render_mcp_skill_substring(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        assert SkillRenderer.can_render(_cls_result(), _payload("mcp__foo__skill-runner")) is True

    def test_can_render_mcp_no_skill_substring(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        assert SkillRenderer.can_render(_cls_result(), _payload("mcp__foo__bar")) is False

    def test_can_render_mcp_caveman_commit_rejected(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        # tok "caveman-commit" has no "skill"
        assert SkillRenderer.can_render(_cls_result(), _payload("mcp__caveman__caveman-commit")) is False

    def test_can_render_non_mcp_with_skill_in_name_rejected(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        assert SkillRenderer.can_render(_cls_result(), _payload("my_skill")) is False

    def test_can_render_empty_tool_name(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        assert SkillRenderer.can_render(_cls_result(), _payload("")) is False


# ---------------------------------------------------------------------------
# TestBuild (SKL-1)
# ---------------------------------------------------------------------------

class TestBuild:
    def test_build_header_uses_skill_arg(self):
        from rich.text import Text
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        p = _payload("Skill", args={"skill": "review"}, output_raw="some output")
        r = SkillRenderer(p, _cls_result())
        group = r.build()
        # First renderable is the title Text; must contain "review"
        title = group._renderables[0]
        assert isinstance(title, Text)
        plain = title.plain
        assert "review" in plain

    def test_build_header_falls_back_to_tool_token(self):
        from rich.text import Text
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        p = _payload("mcp__foo__skill-runner", args={}, output_raw="output")
        r = SkillRenderer(p, _cls_result())
        group = r.build()
        title = group._renderables[0]
        assert isinstance(title, Text)
        assert "skill-runner" in title.plain

    def test_build_markdown_branch(self):
        from rich.markdown import Markdown
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        p = _payload("Skill", output_raw="# Title\n\nSome content")
        r = SkillRenderer(p, _cls_result())
        group = r.build()
        # Last renderable in group should be Markdown
        last = group._renderables[-1]
        assert isinstance(last, Markdown)

    def test_build_plain_text_branch(self):
        from rich.text import Text
        from rich.markdown import Markdown
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        p = _payload("Skill", output_raw="plain text without markdown markers")
        r = SkillRenderer(p, _cls_result())
        group = r.build()
        last = group._renderables[-1]
        assert isinstance(last, Text)
        assert not isinstance(last, Markdown)


# ---------------------------------------------------------------------------
# TestAcceptsAllPhases (SKL-1)
# ---------------------------------------------------------------------------

class TestAcceptsAllPhases:
    def test_accepts_streaming_phases(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier
        density = DensityTier.DEFAULT
        assert SkillRenderer.accepts(ToolCallState.STARTED, density) is True
        assert SkillRenderer.accepts(ToolCallState.STREAMING, density) is True

    def test_accepts_phase_c_phases(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier
        density = DensityTier.DEFAULT
        assert SkillRenderer.accepts(ToolCallState.COMPLETING, density) is True
        assert SkillRenderer.accepts(ToolCallState.DONE, density) is True


# ---------------------------------------------------------------------------
# TestClassifyTool (SKL-2)
# ---------------------------------------------------------------------------

class TestClassifyTool:
    def test_classify_skill_builtin_is_agent(self):
        from hermes_cli.tui.tool_category import classify_tool, ToolCategory
        assert classify_tool("Skill") == ToolCategory.AGENT

    def test_classify_mcp_skill_is_agent(self):
        from hermes_cli.tui.tool_category import classify_tool, ToolCategory
        assert classify_tool("mcp__foo__skill-runner") == ToolCategory.AGENT

    def test_classify_mcp_no_skill_substring_unchanged(self):
        from hermes_cli.tui.tool_category import classify_tool, ToolCategory
        assert classify_tool("mcp__foo__bar") == ToolCategory.MCP

    def test_classify_mcp_caveman_commit_unchanged(self):
        from hermes_cli.tui.tool_category import classify_tool, ToolCategory
        # tok "caveman-commit" has no "skill" — should stay MCP
        assert classify_tool("mcp__caveman__caveman-commit") == ToolCategory.MCP

    def test_classify_existing_registry_tool_unchanged(self):
        from hermes_cli.tui.tool_category import classify_tool, ToolCategory
        # "bash" is in TOOL_REGISTRY as SHELL; is_skill_tool("bash") → False → falls through
        assert classify_tool("bash") == ToolCategory.SHELL

    def test_classify_skill_in_arg_only_not_matched(self):
        from hermes_cli.tui.tool_category import classify_tool, ToolCategory
        # Name "foo" has no "skill" — args are not consulted by is_skill_tool
        result = classify_tool("foo")
        assert result in (ToolCategory.UNKNOWN, ToolCategory.MCP)

    def test_is_skill_tool_shared_with_renderer(self):
        from hermes_cli.tui.tool_category import is_skill_tool
        from hermes_cli.tui.body_renderers.skill import SkillRenderer

        cases = [
            ("Skill", True),
            ("skill", True),
            ("mcp__foo__skill-runner", True),
            ("mcp__foo__skill-help", True),
            ("mcp__caveman__caveman-commit", False),
            ("mcp__caveman__caveman", False),
            ("mcp__foo__bar", False),
            ("my_skill_runner", False),
            ("", False),
        ]
        for name, expected in cases:
            p = _payload(name)
            renderer_result = SkillRenderer.can_render(_cls_result(), p)
            predicate_result = is_skill_tool(name)
            assert predicate_result == expected, f"is_skill_tool({name!r}) expected {expected}"
            assert renderer_result == expected, f"SkillRenderer.can_render({name!r}) expected {expected}"


# ---------------------------------------------------------------------------
# TestLabelComposition (SKL-3)
# ---------------------------------------------------------------------------

class TestLabelComposition:
    def test_compose_label_skill_with_skill_arg(self):
        from hermes_cli.tui.services.tools import _compose_skill_label
        result = _compose_skill_label("Skill", {"skill": "review"})
        assert result == "Skill · review"

    def test_compose_label_skill_without_skill_arg(self):
        from hermes_cli.tui.services.tools import _compose_skill_label
        result = _compose_skill_label("Skill", {})
        assert result == "Skill"

    def test_compose_label_non_skill_returns_none(self):
        from hermes_cli.tui.services.tools import _compose_skill_label
        assert _compose_skill_label("Read", {}) is None

    def test_compose_label_mcp_skill_with_skill_arg(self):
        from hermes_cli.tui.services.tools import _compose_skill_label
        # MCP skill tools: base comes from get_display_name, skill arg appended
        result = _compose_skill_label("mcp__foo__skill-runner", {"skill": "run"})
        assert result is not None
        assert "run" in result
        assert "·" in result
