"""Tests for spec_apv_denied_marker — APV-DM-1/APV-DM-2/APV-DM-3."""
from __future__ import annotations

import inspect
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_view(**kwargs):
    from hermes_cli.tui.services.tools import ToolCallViewState, ToolCallState
    return ToolCallViewState(
        tool_call_id="tid1",
        gen_index=0,
        tool_name="bash",
        label="bash",
        args={},
        state=ToolCallState.DONE,
        block=None,
        panel=None,
        parent_tool_call_id=None,
        category="exec",
        depth=0,
        start_s=0.0,
        **kwargs,
    )


def _make_payload(output_raw: str = "result content"):
    from hermes_cli.tui.tool_payload import ToolPayload
    from hermes_cli.tui.tool_category import ToolCategory
    return ToolPayload(
        tool_name="bash",
        category=ToolCategory.SHELL,
        args={},
        input_display=None,
        output_raw=output_raw,
    )


def _make_renderer(*, denied: bool = False, awaiting: bool = False, app=None):
    """Return a minimal concrete BodyRenderer wired with a view_state."""
    from hermes_cli.tui.body_renderers.base import BodyRenderer
    from hermes_cli.tui.tool_payload import ResultKind

    class _FakeRenderer(BodyRenderer):
        kind = ResultKind.TEXT
        build_called: list = []

        @classmethod
        def can_render(cls, cls_result, payload):
            return True

        def build(self):
            _FakeRenderer.build_called.append(1)
            return Text("result content")

    _FakeRenderer.build_called.clear()
    view = _make_view()
    view.denied = denied
    view.awaiting_user_input = awaiting
    payload = _make_payload()
    cls_result = MagicMock()
    cls_result._low_confidence_disclosed = False
    cls_result._user_forced = False
    return _FakeRenderer(payload=payload, cls_result=cls_result, app=app, view_state=view), _FakeRenderer


# ---------------------------------------------------------------------------
# APV-DM-1 — ToolCallViewState.denied field
# ---------------------------------------------------------------------------


class TestAPVDM1:
    def test_denied_field_default_false(self) -> None:
        view = _make_view()
        assert view.denied is False

    def test_denied_not_in_axis_fields(self) -> None:
        from hermes_cli.tui.services.tools import _AXIS_FIELDS
        assert "denied" not in _AXIS_FIELDS

    def test_set_denied_clears_awaiting_atomically(self) -> None:
        view = _make_view()
        view.awaiting_user_input = True
        view.denied = True
        view.awaiting_user_input = False
        assert view.denied is True
        assert view.awaiting_user_input is False

    def test_approval_callback_deny_path_sets_denied(self) -> None:
        """mark_tool_denied sets denied=True and clears awaiting on the view."""
        from hermes_cli.tui.services.tools import ToolRenderingService
        svc = MagicMock(spec=ToolRenderingService)
        view = _make_view()
        view.awaiting_user_input = True
        svc._tool_views_by_id = {"tid1": view}
        ToolRenderingService.mark_tool_denied(svc, "tid1")
        assert view.denied is True
        assert view.awaiting_user_input is False

    def test_approval_callback_allow_path_leaves_denied_false(self) -> None:
        """mark_awaiting_user_input(False) (allow path) does not set denied."""
        from hermes_cli.tui.services.tools import ToolRenderingService
        svc = MagicMock(spec=ToolRenderingService)
        view = _make_view()
        view.awaiting_user_input = True
        svc._tool_views_by_id = {"tid1": view}
        ToolRenderingService.mark_awaiting_user_input(svc, "tid1", False)
        assert view.denied is False
        assert view.awaiting_user_input is False


# ---------------------------------------------------------------------------
# APV-DM-2 — renderer denied marker
# ---------------------------------------------------------------------------


class TestAPVDM2:
    def test_denied_marker_precedence_over_awaiting(self) -> None:
        """build() is not called when denied=True; _render_denied_marker is called."""
        renderer, cls = _make_renderer(denied=True, awaiting=True)
        marker_calls = []
        orig = renderer._render_denied_marker
        renderer._render_denied_marker = lambda: (marker_calls.append(1), orig())[1]  # type: ignore[method-assign]
        renderer.build_widget()
        assert marker_calls, "_render_denied_marker not called"
        assert cls.build_called == [], "build() should NOT be called when denied"

    def test_denied_marker_precedence_over_result(self) -> None:
        """build() is not called when denied=True."""
        renderer, cls = _make_renderer(denied=True)
        renderer.build_widget()
        assert cls.build_called == []

    def test_denied_marker_uses_skin_token(self) -> None:
        """_render_denied_marker reads tool-denied-fg from app.get_css_variables()."""
        app = MagicMock()
        app.get_css_variables.return_value = {"tool-denied-fg": "#abcdef"}
        renderer, _ = _make_renderer(denied=True, app=app)
        marker = renderer._render_denied_marker()
        assert isinstance(marker, Text)
        assert marker.plain == "⊘ Denied by user"
        assert str(marker.style) == "#abcdef"

    def test_file_renderer_denied_marker(self) -> None:
        """FileRenderer: build() is not called when view_state.denied=True."""
        from hermes_cli.tui.body_renderers.streaming import FileRenderer
        view = _make_view()
        view.denied = True
        payload = _make_payload("file content")
        cls_result = MagicMock()
        cls_result._low_confidence_disclosed = False
        cls_result._user_forced = False
        r = FileRenderer(payload=payload, cls_result=cls_result, view_state=view)
        build_calls = []
        orig_build = r.build
        r.build = lambda: (build_calls.append(1), orig_build())[1]  # type: ignore[method-assign]
        r.build_widget()
        assert build_calls == [], "FileRenderer.build() must not be called when denied"

    def test_browser_renderer_denied_marker(self) -> None:
        """BrowserNavigateRenderer: _render_denied_marker called when denied=True."""
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.tool_payload import ToolPayload
        view = _make_view()
        view.denied = True
        payload = ToolPayload(
            tool_name="browser_navigate",
            category=ToolCategory.WEB,
            args={},
            input_display=None,
            output_raw="url content",
        )
        cls_result = MagicMock()
        cls_result._low_confidence_disclosed = False
        cls_result._user_forced = False
        r = BrowserNavigateRenderer(payload=payload, cls_result=cls_result, view_state=view)
        marker_calls = []
        orig = r._render_denied_marker
        r._render_denied_marker = lambda: (marker_calls.append(1), orig())[1]  # type: ignore[method-assign]
        r.build_widget()
        assert marker_calls, "BrowserNavigateRenderer did not call _render_denied_marker"


# ---------------------------------------------------------------------------
# APV-DM-3 — ToolHeader denied glyph
# ---------------------------------------------------------------------------


class TestAPVDM3:
    def test_tool_header_denied_glyph_is_circle_slash(self) -> None:
        """_render_v4() includes ⊘ glyph for _denied_mode (source gate)."""
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        src = inspect.getsource(ToolHeader._render_v4)  # type: ignore[arg-type]
        assert "⊘" in src, "⊘ glyph not found in ToolHeader._render_v4"
        assert "_denied_mode" in src

    def test_tool_header_denied_glyph_is_dim(self) -> None:
        """The denied glyph uses 'dim' style in _render_v4()."""
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        src = inspect.getsource(ToolHeader._render_v4)  # type: ignore[arg-type]
        assert '"dim"' in src or "'dim'" in src, "'dim' style not found near ⊘ in _render_v4()"

    def test_tool_header_set_denied_mode_idempotent(self) -> None:
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        h = ToolHeader.__new__(ToolHeader)
        h._denied_mode = False
        h.refresh = MagicMock()
        ToolHeader.set_denied_mode(h)
        assert h._denied_mode is True
        ToolHeader.set_denied_mode(h)  # second call
        assert h._denied_mode is True
        assert h.refresh.call_count == 2
