"""Tests for AUD6-RND: _maybe_swap_renderer early-return bypasses name-keyed renderers."""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.body_renderers import REGISTRY, FallbackRenderer
from hermes_cli.tui.body_renderers.skill import SkillRenderer
from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
from hermes_cli.tui.tool_panel.density import DensityTier
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.tool_category import ToolCategory


def _cls(kind: ResultKind, confidence: float = 0.1) -> ClassificationResult:
    return ClassificationResult(kind=kind, confidence=confidence)


def _payload(tool_name: str, output_raw: str = "{}") -> types.SimpleNamespace:
    return types.SimpleNamespace(tool_name=tool_name, output_raw=output_raw)


def _view(
    override=None,
    state=ToolCallState.COMPLETING,
    density=DensityTier.DEFAULT,
    failed: frozenset | None = None,
):
    v = MagicMock()
    v.user_kind_override = override
    v.state = state
    v.density = density
    v.kind = None
    v.failed_renderer_classes = failed or frozenset()
    return v


class _StubMixin:
    """Minimal stand-in for _ToolPanelCompletionMixin that captures _swap_renderer calls."""

    def __init__(self, tool_name: str, category=ToolCategory.WEB, view=None):
        self._tool_name = tool_name
        self._category = category
        self._view_state = view
        self.swapped_to: type | None = None
        self.swap_count = 0

    def _swap_renderer(self, cls, payload, result):
        self.swapped_to = cls
        self.swap_count += 1

    def remove_class(self, name):
        pass

    @property
    def app(self):
        return MagicMock()


# Import after class def so the mixin module code executes once
from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin  # noqa: E402


class _Stub(_StubMixin, _ToolPanelCompletionMixin):
    pass


# ---------------------------------------------------------------------------
# H-RND-1 tests
# ---------------------------------------------------------------------------

class TestHRnd1SkillTextKindSwaps:
    def test_skill_text_kind_swaps_to_skill_renderer(self):
        stub = _Stub("skill", ToolCategory.MCP, view=_view())
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT), _payload("skill"))
        assert stub.swapped_to is SkillRenderer

    def test_browser_navigate_text_kind_swaps(self):
        stub = _Stub("browser_navigate", ToolCategory.WEB, view=_view())
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT), _payload("browser_navigate"))
        assert stub.swapped_to is BrowserNavigateRenderer

    def test_browser_snapshot_text_kind_swaps(self):
        stub = _Stub("browser_snapshot", ToolCategory.WEB, view=_view())
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT), _payload("browser_snapshot"))
        assert stub.swapped_to is BrowserSnapshotRenderer

    def test_mcp_prefixed_browser_snapshot_swaps(self):
        stub = _Stub("mcp__playwright__browser_snapshot", ToolCategory.MCP, view=_view())
        stub._maybe_swap_renderer(
            _cls(ResultKind.TEXT),
            _payload("mcp__playwright__browser_snapshot"),
        )
        assert stub.swapped_to is BrowserSnapshotRenderer

    def test_empty_kind_non_keyed_still_short_circuits(self):
        stub = _Stub("computer_use", ToolCategory.WEB, view=_view())
        stub._maybe_swap_renderer(_cls(ResultKind.EMPTY), _payload("computer_use"))
        assert stub.swapped_to is None

    def test_shell_category_no_keyed_match_short_circuits(self):
        stub = _Stub("Bash", ToolCategory.SHELL, view=_view())
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT), _payload("Bash"))
        assert stub.swapped_to is None

    def test_failed_renderer_set_honored_for_name_keyed(self):
        """When SkillRenderer is in failed_renderer_classes, no swap (returns early)."""
        v = _view(failed=frozenset({SkillRenderer}))
        stub = _Stub("skill", ToolCategory.MCP, view=v)
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT), _payload("skill"))
        # Falls through to FallbackRenderer; override is None → no swap
        assert stub.swapped_to is None

    def test_override_to_text_still_works(self):
        """User t-cycle override passes through regardless of tool name."""
        v = _view(override=ResultKind.TEXT)
        stub = _Stub("skill", ToolCategory.MCP, view=v)
        stub._maybe_swap_renderer(_cls(ResultKind.JSON), _payload("skill"))
        # With override, pick_renderer should return a text renderer or Fallback.
        # The important thing is that swap_count == 1 (override path not blocked).
        assert stub.swap_count == 1


# ---------------------------------------------------------------------------
# H-RND-2 tests
# ---------------------------------------------------------------------------

class TestHRnd2ShellCategoryWithNameKeyedRenderer:
    def test_shell_category_with_tool_name_keyed_renderer_swaps(self, monkeypatch):
        """Hypothetical SHELL-category tool with name-keyed renderer still swaps."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer

        class BashTableRenderer(BodyRenderer):
            _kind_axis_keyed = False
            kind_icon = "T"
            supports_streaming = False
            truncation_bias = "head"
            kind = None

            @classmethod
            def can_render(cls, cls_result, payload):
                return getattr(payload, "tool_name", "") == "Bash"

            @classmethod
            def accepts(cls, phase, density):
                return True

            def build(self):
                return MagicMock()

        old_registry = list(REGISTRY)
        # Prepend so pre-rule walk hits it first
        REGISTRY.insert(0, BashTableRenderer)
        try:
            v = _view()
            stub = _Stub("Bash", ToolCategory.SHELL, view=v)
            stub._maybe_swap_renderer(_cls(ResultKind.TEXT), _payload("Bash"))
            assert stub.swapped_to is BashTableRenderer
        finally:
            REGISTRY[:] = old_registry


# ---------------------------------------------------------------------------
# M-RND-1 invariant-style tests
# ---------------------------------------------------------------------------

class TestMRnd1:
    def test_pick_renderer_called_before_short_circuit(self):
        """pick_renderer must appear before the TEXT short-circuit in source."""
        import inspect
        from hermes_cli.tui.tool_panel import _completion as _comp
        src = inspect.getsource(_comp._ToolPanelCompletionMixin._maybe_swap_renderer)
        pick_idx = src.find("pick_renderer(")
        text_idx = src.find("ResultKind.TEXT")
        assert pick_idx >= 0, "pick_renderer call missing from _maybe_swap_renderer"
        if text_idx >= 0:
            assert pick_idx < text_idx, (
                "pick_renderer must be called BEFORE the TEXT short-circuit; "
                "otherwise tool-name-keyed renderers are silently bypassed "
                "(regresses AUD5-TR / AUD6-RND H-RND-1)"
            )

    def test_name_keyed_renderer_count_gte_3(self):
        """At least 3 tool-name-keyed renderers must be in REGISTRY."""
        name_keyed = [r for r in REGISTRY if not getattr(r, "_kind_axis_keyed", True)]
        names = [r.__name__ for r in name_keyed]
        assert len(name_keyed) >= 3, (
            f"Expected ≥3 tool-name-keyed renderers; found {names}"
        )

    def test_browser_snapshot_renderer_has_kind_axis_keyed_false(self):
        assert BrowserSnapshotRenderer._kind_axis_keyed is False

    def test_skill_renderer_has_kind_axis_keyed_false(self):
        assert SkillRenderer._kind_axis_keyed is False

    def test_browser_navigate_renderer_has_kind_axis_keyed_false(self):
        assert BrowserNavigateRenderer._kind_axis_keyed is False

    def test_regression_h_rnd_1_skill_renderer_swap_path_not_short_circuited(self):
        """Regression: TEXT kind for skill tool must NOT trigger early return."""
        stub = _Stub("skill", ToolCategory.MCP, view=_view())
        stub._maybe_swap_renderer(_cls(ResultKind.TEXT, confidence=0.05), _payload("skill"))
        assert stub.swapped_to is SkillRenderer, (
            "SkillRenderer was not swapped — TEXT early-return is incorrectly "
            "blocking the tool-name-keyed pre-rule walk (H-RND-1 regression)"
        )
