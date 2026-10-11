"""Tests for APV-OP: [o] open-proposed-view hint."""
from __future__ import annotations

import dataclasses
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# APV-OP-3 capability flag tests
# ---------------------------------------------------------------------------


def test_body_renderer_previewable_default_false():
    from hermes_cli.tui.body_renderers.base import BodyRenderer
    assert BodyRenderer.previewable is False


def test_file_renderer_previewable_true():
    from hermes_cli.tui.body_renderers.streaming import FileRenderer
    assert FileRenderer.previewable is True


def test_browser_renderer_previewable_false():
    from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
    assert BrowserNavigateRenderer.previewable is False


# ---------------------------------------------------------------------------
# APV-OP-1 keybinding presence
# ---------------------------------------------------------------------------


def test_o_binding_present_in_interrupt_overlay():
    from hermes_cli.tui.overlays.interrupt import InterruptOverlay
    keys = [b.key for b in InterruptOverlay.BINDINGS]
    assert "o" in keys


# ---------------------------------------------------------------------------
# APV-OP-1 action_open_proposed — guards
# ---------------------------------------------------------------------------


class _OverlayStub:
    """Duck-typed stub for testing action_open_proposed without a mounted Textual widget."""

    def __init__(self, kind, app_mock=None):
        from hermes_cli.tui.overlays.interrupt import InterruptKind
        self.current_kind = kind
        self.app = app_mock or MagicMock()

    def action_open_proposed(self):
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay
        # Call the unbound method on this stub; Python does not enforce self type.
        InterruptOverlay.action_open_proposed(self)


def test_o_action_no_op_when_not_approval_kind():
    """action_open_proposed returns early when current_kind != APPROVAL."""
    from hermes_cli.tui.overlays.interrupt import InterruptKind
    app_mock = MagicMock()
    app_mock._svc_tools.live_awaiting_view.return_value = None
    stub = _OverlayStub(InterruptKind.CLARIFY, app_mock)

    stub.action_open_proposed()

    app_mock._svc_tools.live_awaiting_view.assert_not_called()
    app_mock.push_screen.assert_not_called()


def test_o_action_no_op_when_no_previewable_renderer():
    """action_open_proposed returns early when view.previewable_renderer=False."""
    from hermes_cli.tui.overlays.interrupt import InterruptKind
    view = MagicMock()
    view.previewable_renderer = False
    app_mock = MagicMock()
    app_mock._svc_tools.live_awaiting_view.return_value = view
    stub = _OverlayStub(InterruptKind.APPROVAL, app_mock)

    stub.action_open_proposed()

    app_mock.push_screen.assert_not_called()


def test_o_action_no_op_when_no_awaiting_view():
    """action_open_proposed returns early when live_awaiting_view returns None."""
    from hermes_cli.tui.overlays.interrupt import InterruptKind
    app_mock = MagicMock()
    app_mock._svc_tools.live_awaiting_view.return_value = None
    stub = _OverlayStub(InterruptKind.APPROVAL, app_mock)

    stub.action_open_proposed()

    app_mock.push_screen.assert_not_called()


def test_o_action_pushes_modal_with_awaiting_view():
    """action_open_proposed pushes ProposedPreviewModal when conditions are met."""
    from hermes_cli.tui.overlays.interrupt import InterruptKind
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal

    view = MagicMock()
    view.previewable_renderer = True
    view.tool_name = "write_file"
    view.args = {"path": "foo.py", "content": "x = 1\n"}
    app_mock = MagicMock()
    app_mock._svc_tools.live_awaiting_view.return_value = view
    stub = _OverlayStub(InterruptKind.APPROVAL, app_mock)

    stub.action_open_proposed()

    app_mock.push_screen.assert_called_once()
    pushed_modal = app_mock.push_screen.call_args[0][0]
    assert isinstance(pushed_modal, ProposedPreviewModal)
    assert pushed_modal._view is view


# ---------------------------------------------------------------------------
# APV-OP-1 live_awaiting_view
# ---------------------------------------------------------------------------


def test_live_awaiting_view_returns_none_when_no_awaiting():
    from hermes_cli.tui.services.tools import ToolRenderingService
    svc = object.__new__(ToolRenderingService)
    svc._tool_views_by_id = {}
    assert svc.live_awaiting_view() is None


def test_live_awaiting_view_returns_view_when_awaiting():
    from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallViewState, ToolCallState
    from hermes_cli.tui.tool_panel.density import DensityTier

    svc = object.__new__(ToolRenderingService)
    view = ToolCallViewState(
        tool_call_id="t1",
        gen_index=0,
        tool_name="write_file",
        label="write_file",
        args={"path": "a.py", "content": "x=1"},
        state=ToolCallState.COMPLETING,
        block=None,
        panel=None,
        parent_tool_call_id=None,
        category="file",
        depth=0,
        start_s=0.0,
    )
    view.awaiting_user_input = True
    svc._tool_views_by_id = {"t1": view}
    assert svc.live_awaiting_view() is view


# ---------------------------------------------------------------------------
# APV-OP-2 ProposedPreviewModal
# ---------------------------------------------------------------------------


def _make_view(tool_name="write_file", args=None):
    view = MagicMock()
    view.tool_name = tool_name
    view.args = args or {"path": "foo.py", "content": "print('hello')\n"}
    return view


def test_modal_renders_proposed_content():
    """ProposedPreviewModal extracts content from view.args."""
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal
    view = _make_view(args={"content": "x = 42\n"})
    modal = ProposedPreviewModal(view)
    content = ProposedPreviewModal._extract_proposed_content({"content": "x = 42\n"})
    assert content == "x = 42\n"


def test_modal_extract_patch_key():
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal
    content = ProposedPreviewModal._extract_proposed_content({"patch": "@@ -1,1 +1,1 @@\n-old\n+new\n"})
    assert "old" in content


def test_modal_extract_returns_empty_when_no_key():
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal
    content = ProposedPreviewModal._extract_proposed_content({"irrelevant": "data"})
    assert content == ""


def test_modal_header_shows_tool_name():
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal
    view = _make_view(tool_name="write_file", args={"path": "x.py", "content": "a=1"})
    modal = ProposedPreviewModal(view)
    assert modal._view.tool_name == "write_file"


def test_modal_banner_present():
    from hermes_cli.tui.overlays.proposed_preview import _PROPOSED_BANNER
    assert "PROPOSED" in _PROPOSED_BANNER
    assert "NOT YET APPLIED" in _PROPOSED_BANNER


def test_modal_no_preview_available_when_empty():
    from hermes_cli.tui.overlays.proposed_preview import _NO_PREVIEW, ProposedPreviewModal
    content = ProposedPreviewModal._extract_proposed_content({})
    assert content == ""
    assert "No preview" in _NO_PREVIEW


def test_modal_is_modal_screen():
    from textual.screen import ModalScreen
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal
    assert issubclass(ProposedPreviewModal, ModalScreen)


def test_modal_dismiss_binding_present():
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal
    keys = [b.key for b in ProposedPreviewModal.BINDINGS]
    assert "escape" in keys


# ---------------------------------------------------------------------------
# APV-OP-3 previewable_renderer wired in _swap_renderer
# ---------------------------------------------------------------------------


def _swap_with_real_code(view_state, renderer_cls):
    """Run the real _swap_renderer on a minimal host and return nothing."""
    from types import SimpleNamespace
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

    host = MagicMock(spec=_ToolPanelCompletionMixin)
    host._swap_renderer = _ToolPanelCompletionMixin._swap_renderer.__get__(host, _ToolPanelCompletionMixin)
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

    class _Renderer(renderer_cls):
        def __init__(self, *a, **kw):
            pass

        def build_widget(self):
            return MagicMock()

    payload = SimpleNamespace(output_raw="", tool_name="write_file")
    host._swap_renderer(_Renderer, payload, MagicMock())


def test_swap_renderer_sets_previewable_renderer_when_awaiting():
    """The user can press `o` to preview a proposed write only if the real swap marks FileRenderer previewable while awaiting approval."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    view_state = MagicMock()
    view_state.awaiting_user_input = True
    view_state.previewable_renderer = False

    _swap_with_real_code(view_state, FileRenderer)

    assert view_state.previewable_renderer is True


def test_swap_renderer_does_not_set_previewable_when_not_awaiting():
    """A swap outside approval must not flip the flag, or `o` would open a preview for a finished tool."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    view_state = MagicMock()
    view_state.awaiting_user_input = False
    view_state.previewable_renderer = False

    _swap_with_real_code(view_state, FileRenderer)

    assert view_state.previewable_renderer is False
