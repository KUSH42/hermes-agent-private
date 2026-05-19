"""H-TB-1: stall chrome cleared on terminal state entry.

Covers StreamingToolBlock._clear_stall_chrome() being invoked at the
first non-terminal → terminal transition in set_block_state, and the
clear_streaming_caption() no-op hook added to BodyRenderer base.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call
import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_block():
    """Construct a StreamingToolBlock with minimal state, bypassing Textual widget lifecycle."""
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
    from hermes_cli.tui.stall_level import StallLevel

    block = StreamingToolBlock.__new__(StreamingToolBlock)
    # H-TB-1: attributes added by this spec
    block._last_set_state = None
    # Pre-existing attrs needed by set_block_state and _clear_stall_chrome
    block._stall_level = StallLevel.LIKELY
    block._was_generated = False
    block._header = MagicMock()
    block._body = MagicMock()
    block._body.__bool__ = lambda self: True  # `if self._body is not None`
    # is_attached is a read-only property; DONE/ERROR/CANCELLED/REMOVED branches
    # don't access it, so we don't need to set it on this block.
    return block


# ---------------------------------------------------------------------------
# TestTerminalClearsStall — 5 tests (DONE/ERROR/CANCELLED/REMOVED + stall level)
# ---------------------------------------------------------------------------

class TestTerminalClearsStall:

    def test_done_clears_stall_level(self):
        """set_block_state(DONE) resets _stall_level to NONE."""
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.stall_level import StallLevel

        block = _make_block()
        block._stall_level = StallLevel.LIKELY

        with patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.DONE)

        assert block._stall_level == StallLevel.NONE

    def test_done_calls_header_set_stall_level_none(self):
        """set_block_state(DONE) calls _header.set_stall_level(StallLevel.NONE)."""
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.stall_level import StallLevel

        block = _make_block()

        with patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.DONE)

        block._header.set_stall_level.assert_called_once_with(StallLevel.NONE)

    def test_error_clears_stall_chrome(self):
        """set_block_state(ERROR) clears the stall indicator."""
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.stall_level import StallLevel

        block = _make_block()
        block._stall_level = StallLevel.LIKELY

        with patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.ERROR)

        assert block._stall_level == StallLevel.NONE
        block._header.set_stall_level.assert_called_once_with(StallLevel.NONE)

    def test_cancelled_clears_stall_chrome(self):
        """set_block_state(CANCELLED) clears the stall indicator."""
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.stall_level import StallLevel

        block = _make_block()
        block._stall_level = StallLevel.LIKELY

        with patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.CANCELLED)

        assert block._stall_level == StallLevel.NONE
        block._header.set_stall_level.assert_called_once_with(StallLevel.NONE)

    def test_removed_clears_stall_chrome(self):
        """set_block_state(REMOVED) clears the stall indicator (before early return)."""
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.stall_level import StallLevel

        block = _make_block()
        block._stall_level = StallLevel.LIKELY

        block.set_block_state(ToolCallState.REMOVED)

        assert block._stall_level == StallLevel.NONE
        block._header.set_stall_level.assert_called_once_with(StallLevel.NONE)


# ---------------------------------------------------------------------------
# TestNonTerminalTransitions — 3 tests
# ---------------------------------------------------------------------------

class TestNonTerminalTransitions:

    def test_streaming_to_streaming_no_clear(self):
        """STREAMING → STREAMING does not invoke _clear_stall_chrome."""
        from hermes_cli.tui.services.tools import ToolCallState

        block = _make_block()
        block._last_set_state = ToolCallState.STREAMING

        with patch.object(block, "_clear_stall_chrome") as mock_clear:
            block.set_block_state(ToolCallState.STREAMING)

        mock_clear.assert_not_called()

    def test_terminal_to_terminal_no_double_clear(self):
        """DONE → REMOVED: _clear_stall_chrome called exactly once (first terminal transition only)."""
        from hermes_cli.tui.services.tools import ToolCallState

        block = _make_block()

        with patch.object(block, "_clear_stall_chrome") as mock_clear, \
             patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.DONE)
            block.set_block_state(ToolCallState.REMOVED)

        assert mock_clear.call_count == 1

    def test_pending_to_streaming_no_clear(self):
        """PENDING → STREAMING does not invoke _clear_stall_chrome."""
        from hermes_cli.tui.services.tools import ToolCallState

        block = _make_block()
        block._last_set_state = None  # simulates PENDING (never set)

        with patch.object(block, "_clear_stall_chrome") as mock_clear:
            block.set_block_state(ToolCallState.STREAMING)

        mock_clear.assert_not_called()


# ---------------------------------------------------------------------------
# TestRendererHook — 2 tests
# ---------------------------------------------------------------------------

class TestRendererHook:

    def test_renderer_without_clear_method_does_not_raise(self):
        """If _body._renderer has no clear_streaming_caption, set_block_state(DONE) succeeds."""
        from hermes_cli.tui.services.tools import ToolCallState

        block = _make_block()
        # Renderer with no clear_streaming_caption attribute
        block._body._renderer = object()
        block._body.configure_mock(**{"_renderer": object()})

        with patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.DONE)  # must not raise

    def test_clear_streaming_caption_called_on_terminal(self):
        """If _body._renderer.clear_streaming_caption exists, it is called on DONE."""
        from hermes_cli.tui.services.tools import ToolCallState

        block = _make_block()
        mock_renderer = MagicMock()
        block._body._renderer = mock_renderer
        # getattr on MagicMock returns truthy mock, hasattr returns True
        # set _body to a real object with _renderer attr
        block._body = MagicMock()
        block._body._renderer = mock_renderer

        with patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.DONE)

        mock_renderer.clear_streaming_caption.assert_called_once()


# ---------------------------------------------------------------------------
# TestBodyMicrocopy — 1 test
# ---------------------------------------------------------------------------

class TestBodyMicrocopy:

    def test_body_microcopy_cleared_on_terminal(self):
        """_body.clear_microcopy() is called when entering a terminal state."""
        from hermes_cli.tui.services.tools import ToolCallState

        block = _make_block()

        with patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.DONE)

        block._body.clear_microcopy.assert_called_once()


# ---------------------------------------------------------------------------
# TestRegression — 1 test (screenshot repro)
# ---------------------------------------------------------------------------

class TestRegression:

    def test_screenshot_repro_no_stall_text_after_done(self):
        """SS2 repro: stall level returns to NONE after DONE regardless of prior stall state.

        Simulates: block receives LIKELY stall, then receives DONE via set_block_state.
        Assert stall indicator is NONE and header.set_stall_level was called with NONE.
        """
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.stall_level import StallLevel

        block = _make_block()
        # Simulate: stall timer fired before complete()
        block._stall_level = StallLevel.LIKELY
        block._last_set_state = ToolCallState.STREAMING

        with patch.object(block, "_arm_settled_timer"):
            block.set_block_state(ToolCallState.DONE)

        assert block._stall_level == StallLevel.NONE
        # The header was told to clear the stall indicator
        calls = block._header.set_stall_level.call_args_list
        assert any(c == call(StallLevel.NONE) for c in calls), (
            f"Expected set_stall_level(NONE) among {calls}"
        )


# ---------------------------------------------------------------------------
# TestBaseHook — 2 tests (clear_streaming_caption on BodyRenderer base)
# ---------------------------------------------------------------------------

class TestBaseHook:

    def test_clear_streaming_caption_hook_exists_on_base(self):
        """BodyRenderer.clear_streaming_caption is defined on the base class."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        assert hasattr(BodyRenderer, "clear_streaming_caption")

    def test_clear_streaming_caption_noop_on_base(self):
        """BodyRenderer.clear_streaming_caption() returns None without raising."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        from hermes_cli.tui.tool_payload import ResultKind

        # Minimal concrete subclass — only implements the two abstract methods.
        class _ConcreteRenderer(BodyRenderer):
            kind = ResultKind.TEXT

            @classmethod
            def can_render(cls, cls_result, payload):
                return True

            def build(self):
                return None

        renderer = _ConcreteRenderer.__new__(_ConcreteRenderer)
        result = renderer.clear_streaming_caption()
        assert result is None
