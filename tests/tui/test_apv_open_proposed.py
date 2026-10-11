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


class _FakePane:
    """Duck-typed BodyPane: same installed_renderer contract, reports to the service."""

    def __init__(self, svc=None):
        self._svc = svc
        self._renderer = None
        self._err_body_locked = False
        self._installed_renderer = None
        self.children = []
        self.clears = 0

    @property
    def installed_renderer(self):
        return self._installed_renderer

    def _set_installed_renderer(self, renderer):
        self._installed_renderer = renderer
        if self._svc is not None:
            self._svc.on_installed_renderer_changed(self)

    def clear_streaming_lines(self):
        self.clears += 1

    def mount(self, widget):
        self.children.append(widget)


def _make_svc_view(awaiting=True):
    """Real ToolRenderingService with one real view bound to a duck-typed panel."""
    from types import SimpleNamespace
    from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallViewState, ToolCallState

    svc = object.__new__(ToolRenderingService)
    view = ToolCallViewState(
        tool_call_id="t1", gen_index=0, tool_name="write_file", label="write_file",
        args={"path": "a.py", "content": "x=1"}, state=ToolCallState.COMPLETING,
        block=None, panel=None, parent_tool_call_id=None, category="file", depth=0, start_s=0.0,
    )
    view.awaiting_user_input = awaiting
    pane = _FakePane(svc)
    view.panel = SimpleNamespace(_body_pane=pane)
    svc._tool_views_by_id = {"t1": view}
    return svc, view, pane


def _swap_with_real_code(view_state, renderer_cls, pane=None, *, build_raises=False,
                         replace_raises=False, fallback_raises=False, supports_streaming=None,
                         has_block=True):
    """Run the real _swap_renderer on a minimal host."""
    from types import SimpleNamespace
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

    host = MagicMock(spec=_ToolPanelCompletionMixin)
    host._swap_renderer = _ToolPanelCompletionMixin._swap_renderer.__get__(host, _ToolPanelCompletionMixin)
    host._swap_renderer_impl = _ToolPanelCompletionMixin._swap_renderer_impl.__get__(host, _ToolPanelCompletionMixin)
    host._body_pane = pane if pane is not None else _FakePane()
    host._block = MagicMock() if has_block else None
    if has_block:
        host._block._renderer_swapped = False
        host._block._visible_cap = None
        host._block._owns_rendering = False  # MagicMock attr is truthy and would skip the swap
        if replace_raises:
            host._block.replace_body_widget.side_effect = RuntimeError("replace failed")
    host._view_state = view_state
    host._lookup_view_state = MagicMock(return_value=None)
    host.app = MagicMock()

    class _Renderer(renderer_cls):
        def __init__(self, *a, **kw):
            pass

        def build_widget(self, **kw):
            if build_raises:
                raise RuntimeError("build failed")
            return MagicMock()

    if supports_streaming is not None:
        _Renderer.supports_streaming = supports_streaming

    class _Fallback:
        def __init__(self, *a, **kw):
            pass

        def build_widget(self, **kw):
            if fallback_raises:
                raise RuntimeError("fallback build failed")
            return MagicMock()

    payload = SimpleNamespace(output_raw="", tool_name="write_file")
    with patch("hermes_cli.tui.body_renderers.fallback.FallbackRenderer", _Fallback):
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
        cls_result = ClassificationResult(kind=list(ResultKind)[0], confidence=1.0)
        host._swap_renderer(_Renderer, payload, cls_result)
    return _Renderer, _Fallback


def test_swap_renderer_sets_previewable_renderer_when_awaiting():
    """The user can press `o` to preview a proposed write only if a swap to FileRenderer while awaiting approval makes the service mark the view previewable."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    svc, view, pane = _make_svc_view(awaiting=True)
    _swap_with_real_code(view, FileRenderer, pane)

    assert view.previewable_renderer is True


def test_swap_renderer_does_not_set_previewable_when_not_awaiting():
    """A swap outside approval must leave the service-owned flag False, or `o` would open a preview for a finished tool."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    svc, view, pane = _make_svc_view(awaiting=False)
    _swap_with_real_code(view, FileRenderer, pane)

    assert view.previewable_renderer is False


# ---------------------------------------------------------------------------
# L-A1 installed-body owner and service-owned eligibility
# ---------------------------------------------------------------------------


def test_pending_write_preview_keeps_permission_pending():
    """Preview of a supported pending write must open the modal without answering the permission."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer
    from hermes_cli.tui.overlays.interrupt import InterruptKind
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal

    svc, view, pane = _make_svc_view(awaiting=False)
    _swap_with_real_code(view, FileRenderer, pane)       # body installed before approval opens
    svc.mark_awaiting_user_input("t1", True)             # trigger 1
    app = MagicMock()
    app._svc_tools = svc
    stub = _OverlayStub(InterruptKind.APPROVAL, app)
    stub.dismiss_current = MagicMock()

    stub.action_open_proposed()

    assert isinstance(app.push_screen.call_args[0][0], ProposedPreviewModal)
    stub.dismiss_current.assert_not_called()
    assert view.awaiting_user_input is True


def test_preview_payload_limits_preserve_pending_approval():
    """An empty payload must show the placeholder and never answer the permission."""
    from hermes_cli.tui.overlays.proposed_preview import ProposedPreviewModal

    from hermes_cli.tui.overlays.interrupt import InterruptKind

    for args in ({}, {"content": ""}, {"unsupported": 1}):
        assert ProposedPreviewModal._extract_proposed_content(args) == ""
    app = MagicMock()
    view = MagicMock()
    view.previewable_renderer = True
    view.args = {"unsupported": 1}
    app._svc_tools.live_awaiting_view.return_value = view
    stub = _OverlayStub(InterruptKind.APPROVAL, app)
    stub.dismiss_current = MagicMock()
    stub.action_open_proposed()
    app.push_screen.assert_called_once()  # placeholder modal opens
    stub.dismiss_current.assert_not_called()


def test_late_mount_enables_inspection_without_answering_approval():
    """A body mounted after approval opened must still make `o` eligible, or late panels get a dead key."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    svc, view, pane = _make_svc_view(awaiting=True)
    assert view.previewable_renderer is False            # no body yet
    _swap_with_real_code(view, FileRenderer, pane)       # BodyPane change triggers refresh

    assert view.previewable_renderer is True
    assert view.awaiting_user_input is True


@pytest.mark.parametrize("mode", ["fallback", "dual_failure", "replace_failure"])
def test_effective_renderer_controls_preview_after_swap_failure(mode):
    """An uninstalled candidate must never make a write previewable, or `o` previews content the user cannot see."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    svc, view, pane = _make_svc_view(awaiting=True)
    _swap_with_real_code(
        view, FileRenderer, pane,
        build_raises=mode in ("fallback", "dual_failure"),
        fallback_raises=mode == "dual_failure",
        replace_raises=mode == "replace_failure",
    )

    assert view.previewable_renderer is False


def test_regression_l_a1_dual_build_failure_disables_preview():
    """L-A1: dual build failure after the streaming clear removed a previewable body must disable `o`."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    svc, view, pane = _make_svc_view(awaiting=True)
    pane._set_installed_renderer(FileRenderer.__new__(FileRenderer))
    assert view.previewable_renderer is True

    _swap_with_real_code(view, FileRenderer, pane, build_raises=True, fallback_raises=True,
                         supports_streaming=False)

    assert pane.clears == 1
    assert pane.installed_renderer is None
    assert view.previewable_renderer is False


def test_density_fallback_uses_attached_renderer_for_preview():
    """After a density-path fallback build the attached body is not the renderer's, so `o` must be off."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer
    svc, view, pane = _make_svc_view(awaiting=True)
    pane._set_installed_renderer(FileRenderer.__new__(FileRenderer))
    assert view.previewable_renderer is True
    # The density fallback in _mount_body_with_deadline reports built_by=None.
    pane._set_installed_renderer(None)

    assert view.previewable_renderer is False


def test_worker_fallback_invalidates_preview_during_placeholder():
    """A slow-render placeholder or worker fallback must not keep a stale previewable renderer."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer
    from hermes_cli.tui.tool_panel._footer import BodyPane

    svc, view, pane = _make_svc_view(awaiting=True)
    pane._set_installed_renderer(FileRenderer.__new__(FileRenderer))
    pane._set_installed_renderer(None)                   # placeholder mounted
    assert view.previewable_renderer is False

    real = BodyPane.__new__(BodyPane)
    real._slow_worker_active = True
    real._hard_timer = None
    real._clear_slow_placeholder = MagicMock()
    real._set_installed_renderer = pane._set_installed_renderer
    with patch.object(BodyPane, "is_mounted", new=True), patch.object(BodyPane, "mount"):
        BodyPane._swap_in_real_widget(real, MagicMock(), None)   # worker built a fallback widget
    assert view.previewable_renderer is False
    with patch.object(BodyPane, "is_mounted", new=True), patch.object(BodyPane, "mount"):
        real._slow_worker_active = True
        BodyPane._swap_in_real_widget(real, MagicMock(), FileRenderer.__new__(FileRenderer))
    assert view.previewable_renderer is True


def test_terminal_cleanup_removes_preview_eligibility():
    """Denied or completed views must lose eligibility, and a later swap must not restore it."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    for end in ("false", "denied"):
        svc, view, pane = _make_svc_view(awaiting=True)
        _swap_with_real_code(view, FileRenderer, pane)
        assert view.previewable_renderer is True
        if end == "false":
            svc.mark_awaiting_user_input("t1", False)
        else:
            svc.mark_tool_denied("t1")
        assert view.previewable_renderer is False
        _swap_with_real_code(view, FileRenderer, pane)   # swap at completion
        assert view.previewable_renderer is False


@pytest.mark.parametrize("previewable_view", [None, "off"])
def test_open_proposed_hint_when_no_preview(previewable_view):
    """`o` with nothing to preview must tell the user why, and leave the approval pending."""
    from hermes_cli.tui.overlays.interrupt import InterruptKind

    app = MagicMock()
    view = None
    if previewable_view == "off":
        view = MagicMock()
        view.previewable_renderer = False
    app._svc_tools.live_awaiting_view.return_value = view
    stub = _OverlayStub(InterruptKind.APPROVAL, app)
    stub.dismiss_current = MagicMock()

    stub.action_open_proposed()

    app._flash_hint.assert_called_once_with("No preview for this approval")
    app.push_screen.assert_not_called()
    stub.dismiss_current.assert_not_called()


class _StubRenderer:
    """Renderer stub for BodyPane mutation tests."""

    previewable = True
    kind_icon = "?"
    cls_result = None
    payload = None

    def build_widget(self, **kw):
        from textual.widgets import Static
        return Static("body")

    def summary_line(self, **kw):
        return "summary"


def _run_mutation_case(case):
    """Drive one mutation-table row on a real BodyPane; return (installed, renderer)."""
    import asyncio
    from textual.app import App
    from textual.widgets import Static
    from hermes_cli.tui.tool_panel._footer import BodyPane
    from hermes_cli.tui.tool_panel.layout_resolver import DensityTier

    seen = []

    class _Svc:
        def on_installed_renderer_changed(self, pane):
            seen.append(pane.installed_renderer)

    class _App(App):
        _svc_tools = _Svc()

        def compose(self):
            yield BodyPane()

    async def go():
        app = _App()
        async with app.run_test() as pilot:
            pane = app.query_one(BodyPane)
            renderer = _StubRenderer()
            assert pane.installed_renderer is None          # initial mount, category None
            pane._renderer = renderer
            if case == "normal_tier":
                pane.apply_density(DensityTier.DEFAULT)
            elif case == "clamp0":
                pane._set_installed_renderer(renderer)
                pane.apply_density(DensityTier.TRACE)  # clamp 0
            elif case == "compact":
                pane._set_installed_renderer(renderer)
                pane.apply_density(DensityTier.COMPACT)
            elif case == "mount_static":
                pane._set_installed_renderer(renderer)
                pane.mount_static(Static("err"))
            elif case == "unlock_err_body":
                pane._set_installed_renderer(renderer)
                pane._err_body_locked = True
                pane._unlock_err_body()
            elif case == "worker_real":
                pane._slow_worker_active = True
                pane._swap_in_real_widget(Static("w"), renderer)
            elif case == "worker_fallback":
                pane._set_installed_renderer(renderer)
                pane._slow_worker_active = True
                pane._swap_in_real_widget(Static("w"), None)
            await pilot.pause()
            return pane.installed_renderer, renderer

    return asyncio.run(go()), seen


@pytest.mark.parametrize("case,installed_is_renderer", [
    ("normal_tier", True),
    ("clamp0", False),
    ("compact", False),
    ("mount_static", False),
    ("unlock_err_body", False),
    ("worker_real", True),
    ("worker_fallback", False),
])
def test_installed_renderer_follows_mutation_table(case, installed_is_renderer):
    """`o` must follow the body the user sees: only a real renderer body counts as installed."""
    (installed, renderer), seen = _run_mutation_case(case)

    assert (installed is renderer) is installed_is_renderer
    assert seen, "service was never told about the change"


def test_installed_renderer_direct_mount_branch():
    """The no-ToolBlock swap branch mounts directly and must still record the renderer."""
    from hermes_cli.tui.body_renderers.streaming import FileRenderer

    svc, view, pane = _make_svc_view(awaiting=True)
    renderer_cls, _ = _swap_with_real_code(view, FileRenderer, pane, has_block=False)

    assert isinstance(pane.installed_renderer, renderer_cls)
    assert view.previewable_renderer is True
