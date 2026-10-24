"""APV-E: FileRenderer awaiting-approval placeholder tests.

Covers:
- APV-E-1: view_state kwarg on BodyRenderer.__init__ (additive, backward-compatible)
- APV-E-2: view_state threaded through _swap_renderer's two instantiation sites
- APV-E-3: FileRenderer.build() renders placeholder when awaiting; existing path unchanged otherwise
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


def _make_payload(output_raw: str = "proposed body"):
    from hermes_cli.tui.tool_payload import ToolPayload
    from hermes_cli.tui.tool_category import ToolCategory
    return ToolPayload(
        tool_name="write_file",
        category=ToolCategory.FILE,
        args={},
        input_display=None,
        output_raw=output_raw,
        line_count=output_raw.count("\n") + 1,
    )


def _make_cls_result():
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    return ClassificationResult(kind=ResultKind.DIFF, confidence=1.0)


# ---------------------------------------------------------------------------
# APV-E-1: view_state kwarg on BodyRenderer.__init__
# ---------------------------------------------------------------------------

class TestApvE1ViewStateKwarg:
    def test_apv_e_1_view_state_stored(self):
        """view_state kwarg is stored as self._view_state."""
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        view = SimpleNamespace(awaiting_user_input=False, state=_STATE, density=_DENSITY)
        r = FallbackRenderer(_make_payload(), _make_cls_result(), view_state=view)
        assert r._view_state is view

    def test_apv_e_1_view_state_defaults_none(self):
        """Omitting view_state leaves self._view_state as None (backward compat)."""
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        r = FallbackRenderer(_make_payload(), _make_cls_result())
        assert r._view_state is None


# ---------------------------------------------------------------------------
# APV-E-2: view_state threaded through _swap_renderer
# ---------------------------------------------------------------------------

from hermes_cli.tui.services.tools import ToolCallState as _TCS
from hermes_cli.tui.tool_panel.density import DensityTier as _DT

_STATE = _TCS.COMPLETING
_DENSITY = _DT.DEFAULT


class TestApvE2InstantiationThreading:
    """Verify the two _swap_renderer instantiation sites pass view_state."""

    def _make_panel(self, view_state):
        """Build a minimal _swap_renderer host."""
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

        host = MagicMock(spec=_ToolPanelCompletionMixin)
        # Bind the real _swap_renderer to the mock.
        host._swap_renderer = _ToolPanelCompletionMixin._swap_renderer.__get__(host, _ToolPanelCompletionMixin)
        # _swap_renderer delegates to _swap_renderer_impl; a spec'd mock would swallow the call.
        host._swap_renderer_impl = _ToolPanelCompletionMixin._swap_renderer_impl.__get__(host, _ToolPanelCompletionMixin)
        host._body_pane = MagicMock()
        host._body_pane._err_body_locked = False
        host._body_pane._renderer = None
        host._block = MagicMock()
        host._block._renderer_swapped = False
        host._block._visible_cap = None
        host._block._owns_rendering = False  # MagicMock attr is truthy and would skip the swap
        host._view_state = view_state
        host._lookup_view_state = MagicMock(return_value=None)
        host.app = MagicMock()
        return host

    def test_apv_e_2_view_state_passed_on_primary_instantiation(self):
        """Primary renderer construction receives view_state kwarg."""
        view = SimpleNamespace(awaiting_user_input=False, state=_STATE, density=_DENSITY)
        host = self._make_panel(view)
        captured = {}

        class _Capture:
            supports_streaming = True
            visible_cap_override = None

            def __init__(self, payload, cls_result, *, app=None, view_state=None, **kw):
                captured["view_state"] = view_state

            def build_widget(self):
                return MagicMock()

        host._swap_renderer(_Capture, _make_payload(), _make_cls_result())
        assert captured.get("view_state") is view

    def test_apv_e_2_view_state_passed_on_fallback_instantiation(self):
        """When primary build_widget raises, FallbackRenderer is constructed with the same view_state."""
        view = SimpleNamespace(awaiting_user_input=True, failed_renderer_classes=set(), state=_STATE, density=_DENSITY)
        host = self._make_panel(view)
        fallback_captured = {}

        class _BrokenPrimary:
            supports_streaming = True
            visible_cap_override = None

            def __init__(self, *a, **kw):
                pass

            def build_widget(self):
                raise RuntimeError("boom")

        # Patch FallbackRenderer to capture its view_state kwarg.
        import hermes_cli.tui.body_renderers.fallback as fb_mod

        real_fallback = fb_mod.FallbackRenderer

        class _CapturingFallback(real_fallback):
            def __init__(self, payload, cls_result, *, app=None, view_state=None, **kw):
                fallback_captured["view_state"] = view_state
                super().__init__(payload, cls_result, app=app, view_state=view_state, **kw)

            def build_widget(self):
                return MagicMock()

        fb_mod.FallbackRenderer = _CapturingFallback
        try:
            host._swap_renderer(_BrokenPrimary, _make_payload(), _make_cls_result())
        finally:
            fb_mod.FallbackRenderer = real_fallback
        assert fallback_captured.get("view_state") is view


# ---------------------------------------------------------------------------
# APV-E-3: FileRenderer.build() conditional placeholder
# ---------------------------------------------------------------------------

class TestApvE3FileRenderer:
    def _build(self, *, awaiting: bool | None, output: str = "proposed body"):
        from hermes_cli.tui.body_renderers.streaming import FileRenderer
        if awaiting is None:
            view = None
        else:
            view = SimpleNamespace(awaiting_user_input=awaiting)
        r = FileRenderer(_make_payload(output), _make_cls_result(), view_state=view)
        return r.build(), r

    def test_apv_e_3_awaiting_renders_placeholder(self):
        result, _ = self._build(awaiting=True)
        assert "Awaiting approval" in str(result)

    def test_apv_e_3_no_proposed_content_in_placeholder(self):
        proposed = "secret_proposed_payload_marker_xyz"
        result, _ = self._build(awaiting=True, output=proposed)
        assert proposed not in str(result)

    def test_apv_e_3_awaiting_takes_precedence_over_present_result(self):
        """Even if payload.output_raw looks like a completed result, awaiting wins."""
        proposed = "looks_like_committed_result_zzz"
        result, _ = self._build(awaiting=True, output=proposed)
        assert "Awaiting approval" in str(result)
        assert proposed not in str(result)

    def test_apv_e_3_none_view_state_renders_normally(self):
        proposed = "normal_path_output_aaa"
        result, _ = self._build(awaiting=None, output=proposed)
        assert proposed in str(result)
