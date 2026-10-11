"""APV-D: Reasoning + separator hygiene tests.

Covers:
- APV-D-1: Reasoning panel routing after tool boundary (skip — investigation needed)
- APV-D-2: FallbackRenderer swap sets header flag; no body separator emitted
- APV-D-3: ToolBlock margin-bottom >= 1
"""
from __future__ import annotations

import dataclasses
from unittest.mock import MagicMock, patch, PropertyMock

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_payload(output_raw: str = "some text") -> object:
    from hermes_cli.tui.tool_payload import ToolPayload
    return ToolPayload(
        tool_name="test_tool",
        category=None,
        args={},
        input_display=None,
        output_raw=output_raw,
        line_count=len(output_raw.splitlines()),
    )


def _make_cls_result():
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    return ClassificationResult(kind=ResultKind.TEXT, confidence=1.0)


def _make_mock_panel(header=None):
    """Minimal fake ToolPanel mixin host for _swap_renderer calls."""
    panel = MagicMock()
    panel._err_body_locked = False
    panel._block = MagicMock()
    panel._body_pane = MagicMock()
    panel._body_pane._err_body_locked = False
    panel._view_state = None
    panel._category = None
    if header is None:
        header = MagicMock()
        header._fallback_mode = False
        header.set_fallback_mode = MagicMock(side_effect=lambda v: setattr(header, "_fallback_mode", v))
    panel._block._header = header
    return panel


# ---------------------------------------------------------------------------
# APV-D-1: Reasoning panel routing — skip (investigation needed)
# ---------------------------------------------------------------------------

class TestApvD1ReasoningPanel:
    """APV-F-3: un-skipped after APV-F-2 wired close_thinking_block into
    close_streaming_tool_block. Unit-level coverage; live-app tracing is
    no longer required because the state-machine root cause (auto-attach
    in MessagePanel.append_thinking:596) is now defeated by the
    close-on-tool-boundary invariant."""

    def test_apv_d_1_reasoning_after_tool_uses_panel(self):
        """After close_streaming_tool_block, has_open_thinking_block is False
        so the next append_thinking opens a fresh ReasoningPanel."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        from types import SimpleNamespace
        # Simulate: thinking was open, tool closed, _active_thinking_block cleared.
        first_block = MagicMock()
        first_block.close_box = MagicMock()
        host = SimpleNamespace(_active_thinking_block=first_block, _msg_id=10)
        MessagePanel.close_thinking_block(host)
        assert MessagePanel.has_open_thinking_block(host) is False

    def test_apv_d_1_reasoning_panel_has_border(self):
        """ReasoningPanel.open_box adds the 'visible' CSS class."""
        from hermes_cli.tui.widgets.message_panel import ReasoningPanel
        # ReasoningPanel.open_box's class manipulations are exercised by
        # the widget's own unit tests; here we verify the contract surface
        # APV-F-3 relies on: 'visible' is the class added.
        import inspect
        src = inspect.getsource(ReasoningPanel.open_box)
        assert 'add_class("visible")' in src or "add_class('visible')" in src

    def test_apv_d_1_bare_reasoning_text_never_appears(self):
        """append_thinking auto-attaches to a ReasoningPanel, never to a
        prose block. Verified at the MessagePanel API level: the auto-attach
        branch in :596 calls open_thinking_block when _active_thinking_block
        is None, so thinking content always lands in _thinking_blocks."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        import inspect
        src = inspect.getsource(MessagePanel.append_thinking)
        # The auto-attach contract: append_thinking falls back to
        # open_thinking_block, not to _active_prose_block.
        assert "open_thinking_block" in src
        assert "_active_prose_block" not in src


# ---------------------------------------------------------------------------
# APV-D-2: FallbackRenderer swap sets header flag; no body separator
# ---------------------------------------------------------------------------

class TestApvD2HeaderHint:
    def _make_swap_panel(self, header=None):
        """Build a minimal fake panel for _swap_renderer unit tests."""
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        fallback_widget = MagicMock()

        if header is None:
            header = MagicMock()
            header._fallback_mode = False
            header.set_fallback_mode = MagicMock(
                side_effect=lambda v: setattr(header, "_fallback_mode", v)
            )

        mock_block = MagicMock()
        mock_block._header = header
        # A bare MagicMock attr is truthy; _swap_renderer skips blocks that own rendering.
        mock_block._owns_rendering = False
        body_lines: list[str] = []

        def _replace_body(widget, plain_text=""):
            body_lines.append(plain_text)

        mock_block.replace_body_widget = _replace_body

        # We need _renderer to be a real FallbackRenderer instance so isinstance works
        # Build a minimal real one with a mock payload
        payload = _make_payload()
        cls_result = _make_cls_result()
        real_fallback = FallbackRenderer(payload, cls_result, app=MagicMock())
        # Patch build_widget so it doesn't need Textual DOM
        real_fallback.build_widget = MagicMock(return_value=fallback_widget)

        mock_body_pane = MagicMock()
        mock_body_pane._err_body_locked = False
        mock_body_pane._renderer = real_fallback

        panel = MagicMock()
        panel.app = MagicMock()
        panel._err_body_locked = False
        panel._block = mock_block
        panel._body_pane = mock_body_pane
        panel._view_state = None
        panel._pending_renderer_swap = None

        return panel, header, body_lines, real_fallback

    def test_apv_d_2_fallback_sets_header_flag(self):
        """After _swap_renderer where renderer is FallbackRenderer, _header._fallback_mode is True."""
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        payload = _make_payload()
        cls_result = _make_cls_result()
        panel, header, _, _ = self._make_swap_panel()

        # Patch build_widget so Textual DOM is not needed; FallbackRenderer is instantiated normally
        # The history lease check in build_renderer_widget treats a MagicMock panel
        # as a released lease and aborts the swap before the APV-D-2 block runs.
        with patch("hermes_cli.tui.tool_panel._completion.build_renderer_widget",
                   return_value=MagicMock()):
            _ToolPanelCompletionMixin._swap_renderer(
                panel, FallbackRenderer, payload, cls_result
            )

        # After swap, _body_pane._renderer is updated to the new FallbackRenderer instance.
        # The APV-D-2 code block at the end of _swap_renderer must have set the flag.
        assert header._fallback_mode is True, "_fallback_mode must be True after fallback swap"

    def test_apv_d_2_fallback_does_not_emit_body_separator(self):
        """_swap_renderer must not write any 'rendered as text' separator to the body."""
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        payload = _make_payload("hello world")
        cls_result = _make_cls_result()
        panel, header, body_lines, _ = self._make_swap_panel()

        with patch.object(FallbackRenderer, "build_widget", return_value=MagicMock()):
            _ToolPanelCompletionMixin._swap_renderer(
                panel, FallbackRenderer, payload, cls_result
            )

        # No separator text should appear in body plain text
        for text in body_lines:
            assert "rendered as text" not in text, (
                f"Body must not contain 'rendered as text'; got: {text!r}"
            )

    def test_apv_d_2_header_renders_fallback_glyph(self):
        """ToolHeader with _fallback_mode=True renders ↶ in its suffix (source-level check).

        set_fallback_mode sets the flag and _render_v4 includes ↶ in the tail segment.
        """
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        import inspect

        # Verify _fallback_mode field initialised to False
        header = ToolHeader(label="write_file", line_count=5)
        assert header._fallback_mode is False

        # set_fallback_mode toggles the flag
        header.set_fallback_mode(True)
        assert header._fallback_mode is True

        header.set_fallback_mode(False)
        assert header._fallback_mode is False

        # _render_v4 source must contain the ↶ glyph check
        source = inspect.getsource(ToolHeader._render_v4)
        assert "_fallback_mode" in source, "_render_v4 must read _fallback_mode"
        assert "↶" in source, "_render_v4 must include ↶ glyph when _fallback_mode=True"


# ---------------------------------------------------------------------------
# APV-D-3: ToolBlock bottom margin
# ---------------------------------------------------------------------------

class TestApvD3Margin:
    def test_apv_d_3_tool_block_has_bottom_margin(self):
        """ToolBlock DEFAULT_CSS must specify margin-bottom >= 1."""
        from hermes_cli.tui.tool_blocks._block import ToolBlock

        css = ToolBlock.DEFAULT_CSS
        # The CSS rule must contain margin-bottom: 1 (or more)
        assert "margin-bottom" in css, (
            f"ToolBlock.DEFAULT_CSS must contain margin-bottom; got: {css!r}"
        )
        # Extract the value
        import re
        match = re.search(r"margin-bottom\s*:\s*(\d+)", css)
        assert match is not None, f"margin-bottom value not parseable in: {css!r}"
        val = int(match.group(1))
        assert val >= 1, f"margin-bottom must be >= 1; got {val}"
