"""M-FR-1: FileRenderer → DiffRenderer swap — single-render-path contract.

The visual artefact from screenshot SS2 showed FileRenderer streaming lines
(including a finalize() rule separator) coexisting with the DiffRenderer widget
after ToolComplete. These tests verify the invariants that prevent that:

  1. DiffRenderer.supports_streaming is False → pre-swap clear fires.
  2. _swap_renderer calls clear_streaming_lines() when supports_streaming=False.
  3. replace_body_widget removes CopyableRichLog children before mounting.
  4. After swap, only the new renderer widget is visible in the block body.

If any of these properties break, the double-render artefact returns.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_payload(output_raw: str = "roses are mid\n") -> object:
    from hermes_cli.tui.tool_category import ToolCategory
    return types.SimpleNamespace(
        tool_name="write_file",
        args={"path": "/home/xush/.hermes/poem.txt"},
        output_raw=output_raw,
        category=ToolCategory.FILE,
    )


def _make_cls(kind=None) -> object:
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    if kind is None:
        kind = ResultKind.DIFF
    return ClassificationResult(kind=kind, confidence=0.9)


def _make_panel(mock_body_pane, mock_block):
    """Construct a minimal _ToolPanelCompletionMixin without mounting.

    _has_footer_content() reads self._result_summary_v4 — must be stubbed to
    None so the footer-detection short-circuits cleanly without raising.
    """
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

    panel = object.__new__(_ToolPanelCompletionMixin)
    panel._body_pane = mock_body_pane  # type: ignore[attr-defined]
    panel._block = mock_block  # type: ignore[attr-defined]
    panel._pending_renderer_swap = None  # type: ignore[attr-defined]
    panel._result_summary_v4 = None  # type: ignore[attr-defined]  # _has_footer_content() stub
    panel.app = MagicMock()  # type: ignore[attr-defined]
    return panel


def _make_mock_block():
    mock_block = MagicMock()
    mock_block._renderer_swapped = False
    mock_block.replace_body_widget = MagicMock()
    return mock_block


def _make_mock_body_pane():
    mock_body_pane = MagicMock()
    mock_body_pane._err_body_locked = False
    mock_body_pane._renderer = MagicMock()
    return mock_body_pane


# ---------------------------------------------------------------------------
# TestSwapClearsStreamingLines — 5 tests (M-FR-1 core)
# ---------------------------------------------------------------------------

class TestSwapClearsStreamingLines:
    """Verify _swap_renderer clears streaming content before mounting DiffRenderer.

    The double-render artefact (SS2) happens if streaming lines from FileRenderer
    persist beneath the DiffRenderer widget. These tests pin the clearing contract.
    """

    def test_swap_calls_clear_streaming_lines(self):
        """_swap_renderer must call clear_streaming_lines() when DiffRenderer is the target.

        DiffRenderer.supports_streaming=False is the signal. If the call is skipped,
        FileRenderer's streaming output remains visible after the swap.
        """
        from hermes_cli.tui.body_renderers.diff import DiffRenderer

        clear_calls: list = []

        mock_block = _make_mock_block()
        mock_body_pane = _make_mock_body_pane()
        mock_body_pane.clear_streaming_lines = lambda: clear_calls.append(1)

        panel = _make_panel(mock_body_pane, mock_block)
        panel._swap_renderer(DiffRenderer, _make_payload(), _make_cls())

        assert len(clear_calls) >= 1, (
            "clear_streaming_lines must be called at least once when swapping to "
            "DiffRenderer (supports_streaming=False); "
            f"called {len(clear_calls)} time(s). "
            "If this fires, the pre-swap clear path is broken and streaming "
            "content from FileRenderer will remain visible after swap (SS2 artefact)."
        )

    def test_swap_calls_clear_streaming_lines_twice(self):
        """_swap_renderer must call clear_streaming_lines() twice for DiffRenderer.

        Two calls: once pre-mount (to clear existing lines) and once post-mount
        (to drop any chunks that arrived between pre-mount clear and DOM mutation).
        Missing the second call leaves a race window where late-arriving FileRenderer
        chunks bleed into the Phase-C frame.
        """
        from hermes_cli.tui.body_renderers.diff import DiffRenderer

        clear_calls: list = []

        mock_block = _make_mock_block()
        mock_body_pane = _make_mock_body_pane()
        mock_body_pane.clear_streaming_lines = lambda: clear_calls.append(1)

        panel = _make_panel(mock_body_pane, mock_block)
        panel._swap_renderer(DiffRenderer, _make_payload(), _make_cls())

        assert len(clear_calls) == 2, (
            f"clear_streaming_lines must be called exactly twice (pre-mount + post-mount); "
            f"called {len(clear_calls)} time(s). "
            "The second call (post-mount) guards against the late-arrival race window."
        )

    def test_diff_renderer_only_output_after_swap(self):
        """After DiffRenderer swap, the new widget is mounted inside block body.

        This verifies the replace path wires the new renderer widget into the DOM
        rather than just clearing lines, leaving an empty body.
        """
        from hermes_cli.tui.body_renderers.diff import DiffRenderer

        mock_block = _make_mock_block()
        mock_body_pane = _make_mock_body_pane()
        mock_body_pane.clear_streaming_lines = MagicMock()

        panel = _make_panel(mock_body_pane, mock_block)
        panel._swap_renderer(DiffRenderer, _make_payload(), _make_cls())

        # replace_body_widget must be called with the new widget
        assert mock_block.replace_body_widget.called, (
            "replace_body_widget was not called after DiffRenderer.build_widget(). "
            "Without this call the new renderer widget is not mounted, leaving an empty body."
        )
        args, kwargs = mock_block.replace_body_widget.call_args
        new_widget = args[0]
        assert new_widget is not None, (
            "replace_body_widget was called with None as the widget argument. "
            "DiffRenderer.build_widget() must return a non-None widget."
        )

    def test_no_finalize_output_after_diff_swap(self):
        """clear_streaming_lines is called before build_widget, so finalize output is gone.

        The ordering matters: clear must precede mount so the FileRenderer rule
        separator (↻ rendered as text) cannot be visible beneath DiffRenderer.
        """
        from hermes_cli.tui.body_renderers.diff import DiffRenderer

        call_order: list[str] = []

        mock_block = _make_mock_block()
        mock_body_pane = _make_mock_body_pane()
        mock_body_pane.clear_streaming_lines = lambda: call_order.append("clear")

        original_replace = mock_block.replace_body_widget
        def _replace_recording(widget, **kw):
            call_order.append("mount")
            return original_replace(widget, **kw)
        mock_block.replace_body_widget = _replace_recording

        panel = _make_panel(mock_body_pane, mock_block)
        panel._swap_renderer(DiffRenderer, _make_payload(), _make_cls())

        # Must have at least one clear before the first mount
        assert "clear" in call_order, "clear_streaming_lines never called"
        assert "mount" in call_order, "replace_body_widget never called"
        first_clear = call_order.index("clear")
        first_mount = call_order.index("mount")
        assert first_clear < first_mount, (
            f"clear_streaming_lines must be called BEFORE replace_body_widget; "
            f"order was {call_order}. "
            "If mount comes first, the FileRenderer finalize() rule is still visible "
            "when DiffRenderer mounts (screenshot SS2 artefact)."
        )

    def test_replace_body_widget_removes_old_log(self):
        """replace_body_widget removes existing CopyableRichLog children before mounting.

        If old CopyableRichLog children are left in the DOM, the FileRenderer
        streaming content remains visible beneath the DiffRenderer widget.
        This test exercises the _block.py implementation directly.
        """
        from hermes_cli.tui.tool_blocks._block import ToolBlock
        from hermes_cli.tui.widgets.renderers import CopyableRichLog
        from unittest.mock import MagicMock, patch

        # Use object.__new__ to avoid compose/mount overhead
        block = object.__new__(ToolBlock)
        block._rendered_body_widget = None
        block._rendered_plain_text = ""

        mock_header = MagicMock()
        block._header = mock_header

        # _body is a mock that tracks query() calls for CopyableRichLog
        mock_old_log = MagicMock(spec=CopyableRichLog)
        mock_old_log.is_attached = True

        mock_body = MagicMock()
        mock_body.query = MagicMock(return_value=[mock_old_log])
        block._body = mock_body

        new_widget = MagicMock()
        block.replace_body_widget(new_widget, plain_text="roses are mid\n")

        # Old log must be removed
        mock_old_log.remove.assert_called_once_with()

        # New widget must be mounted
        mock_body.mount.assert_called_once_with(new_widget)


# ---------------------------------------------------------------------------
# TestDiffRendererContract — 1 test
# ---------------------------------------------------------------------------

class TestDiffRendererContract:
    """Verify DiffRenderer's class-level contract that drives the clearing logic."""

    def test_diff_renderer_supports_streaming_false(self):
        """DiffRenderer.supports_streaming must be False.

        This ClassVar is the predicate _swap_renderer uses to decide whether to
        call clear_streaming_lines(). If it is True, the pre-swap clear is skipped
        and the double-render artefact (SS2) appears. This property must never
        silently regress to True.
        """
        from hermes_cli.tui.body_renderers.diff import DiffRenderer

        assert DiffRenderer.supports_streaming is False, (
            "DiffRenderer.supports_streaming must be False (ClassVar). "
            "_swap_renderer gates clear_streaming_lines() on this flag. "
            "If it is True, FileRenderer streaming lines persist after swap."
        )


# ---------------------------------------------------------------------------
# TestRegression — 2 tests (screenshot SS2 repro + non-DiffRenderer path)
# ---------------------------------------------------------------------------

class TestRegression:
    """Regression guards against the specific SS2 double-render artefact."""

    def test_screenshot_repro_single_output(self):
        """_swap_renderer with DiffRenderer produces exactly one clear + one mount.

        Reproduces the exact call sequence from screenshot SS2: a write_file tool
        that streams FileRenderer lines, then swaps to DiffRenderer at ToolComplete.
        Asserts that at the end exactly one widget is mounted (not two).
        """
        from hermes_cli.tui.body_renderers.diff import DiffRenderer
        from hermes_cli.tui.tool_payload import ResultKind

        clear_count = 0

        mock_block = _make_mock_block()
        mock_body_pane = _make_mock_body_pane()

        def _clear():
            nonlocal clear_count
            clear_count += 1
        mock_body_pane.clear_streaming_lines = _clear

        mounted_widgets: list = []
        def _replace(widget, **kw):
            mounted_widgets.append(widget)
        mock_block.replace_body_widget = _replace

        payload = _make_payload("roses are mid\n")
        cls_result = _make_cls(ResultKind.DIFF)

        panel = _make_panel(mock_body_pane, mock_block)
        panel._swap_renderer(DiffRenderer, payload, cls_result)

        # Exactly 2 clears (pre + post) — no clears skipped, no extra clears
        assert clear_count == 2, (
            f"Expected 2 clear_streaming_lines calls (pre+post mount), got {clear_count}. "
            "Skipped clears allow SS2 double-render. Extra clears are harmless but "
            "indicate logic drift."
        )
        # Exactly one widget mounted — not zero (empty body) and not two (double render)
        assert len(mounted_widgets) == 1, (
            f"Expected exactly 1 replace_body_widget call, got {len(mounted_widgets)}. "
            "SS2 artefact is caused by having both FileRenderer and DiffRenderer "
            "content visible simultaneously."
        )

    def test_non_diff_swap_also_clears(self):
        """Any non-streaming renderer swap (not just DiffRenderer) triggers the clear.

        The clearing logic is keyed on supports_streaming=False, not on being
        DiffRenderer specifically. A custom renderer with supports_streaming=False
        must also receive the pre-swap and post-swap clear calls.
        """
        clear_calls: list = []

        mock_block = _make_mock_block()
        mock_body_pane = _make_mock_body_pane()
        mock_body_pane.clear_streaming_lines = lambda: clear_calls.append(1)

        # A non-DiffRenderer with supports_streaming=False
        class _OtherNonStreamingRenderer:
            supports_streaming = False

            def __init__(self, payload, cls_result, *, app=None, view_state=None, decision=None):
                pass

            def build_widget(self):
                return MagicMock()

        panel = _make_panel(mock_body_pane, mock_block)
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
        cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=0.5)
        panel._swap_renderer(_OtherNonStreamingRenderer, _make_payload(), cls_result)

        assert len(clear_calls) == 2, (
            f"Expected 2 clear_streaming_lines calls for any non-streaming renderer; "
            f"got {len(clear_calls)}. "
            "The clear contract must not be DiffRenderer-specific — "
            "it applies to all renderers with supports_streaming=False."
        )
