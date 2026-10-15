"""APV-F: Reasoning panel boundary hygiene tests.

Covers:
- APV-F-1: has_open_thinking_block() predicate + DEBUG probes on MessagePanel
- APV-F-2: close_streaming_tool_block closes any open thinking block so
           reasoning content after a tool boundary opens a fresh ReasoningPanel
- APV-F-3: regression mirror of the APV-D-1 stubs rewired in
           test_reasoning_separator_hygiene.py — kept here too so APV-F's
           coverage stays self-contained if that file is renamed later
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# APV-F-1: has_open_thinking_block predicate
# ---------------------------------------------------------------------------

class TestApvF1HasOpenThinkingBlock:
    def test_apv_f_1_has_open_thinking_block_false_before_open(self):
        """Predicate returns False when _active_thinking_block is None."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        host = SimpleNamespace(_active_thinking_block=None)
        assert MessagePanel.has_open_thinking_block(host) is False

    def test_apv_f_1_has_open_thinking_block_true_after_open_false_after_close(self):
        """Predicate flips True when a block is assigned, False after clear."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        host = SimpleNamespace(_active_thinking_block=MagicMock())
        assert MessagePanel.has_open_thinking_block(host) is True
        host._active_thinking_block = None
        assert MessagePanel.has_open_thinking_block(host) is False


# ---------------------------------------------------------------------------
# APV-F-2: close_streaming_tool_block closes open thinking block
# ---------------------------------------------------------------------------

def _make_service_with_msg(*, has_open: bool):
    """Build a ToolRenderingService stub with a fake current_message_panel."""
    from hermes_cli.tui.services.tools import ToolRenderingService

    svc = ToolRenderingService.__new__(ToolRenderingService)
    svc.app = MagicMock()
    svc.app._active_streaming_blocks = {}
    svc.app._dismiss_turn_warning_banner = MagicMock()
    svc.app._streaming_tool_count = 0
    svc.app._active_tool_name = ""
    svc.app._svc_commands = MagicMock()
    svc.app.agent_running = False
    svc.app.call_after_refresh = MagicMock()
    svc._open_tool_count = 1
    svc._turn_tool_calls = {}
    svc._tool_views_by_id = {}  # PDD-3: release helper reads it

    msg = MagicMock()
    msg.has_open_thinking_block = MagicMock(return_value=has_open)
    msg.close_thinking_block = MagicMock()
    svc.current_message_panel = MagicMock(return_value=msg)
    svc._get_output_panel = MagicMock(return_value=None)
    return svc, msg


def _make_block():
    block = MagicMock()
    block._bytes_received = 1
    block._content_lines = []
    block.complete = MagicMock()
    return block


class TestApvF2CloseToolBoundary:
    def test_apv_f_2_close_tool_resets_thinking_state(self):
        """When a thinking block is open, close_streaming_tool_block closes it."""
        svc, msg = _make_service_with_msg(has_open=True)
        block = _make_block()
        svc.app._active_streaming_blocks["tc-1"] = block

        svc.close_streaming_tool_block("tc-1", "1s", is_error=False)

        msg.close_thinking_block.assert_called_once()

    def test_apv_f_2_no_open_thinking_block_is_noop(self):
        """When no thinking block is open, close_thinking_block is NOT called."""
        svc, msg = _make_service_with_msg(has_open=False)
        block = _make_block()
        svc.app._active_streaming_blocks["tc-2"] = block

        svc.close_streaming_tool_block("tc-2", "1s", is_error=False)

        msg.close_thinking_block.assert_not_called()

    def test_apv_f_2_post_tool_append_thinking_opens_fresh_panel(self):
        """After close_streaming_tool_block, _active_thinking_block is None so
        a subsequent append_thinking auto-attaches a fresh ReasoningPanel."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel

        # Use a real MessagePanel-shaped SimpleNamespace to exercise the
        # close_thinking_block / open_thinking_block / append_thinking sequence
        # without mounting (which would require Pilot).
        first_block = MagicMock()
        first_block.close_box = MagicMock()
        host = SimpleNamespace(
            _active_thinking_block=first_block,
            _msg_id=99,
        )
        # Simulate close_thinking_block's effect.
        MessagePanel.close_thinking_block(host)
        assert host._active_thinking_block is None

        # Verify the auto-attach branch would now have to open a NEW panel
        # because _active_thinking_block is None (the `or` operand fires).
        # We don't call open_thinking_block here because it requires mounting;
        # instead we assert the predicate that drives it.
        assert MessagePanel.has_open_thinking_block(host) is False


# ---------------------------------------------------------------------------
# APV-F-3: regression mirror of APV-D-1 stubs (kept self-contained)
# ---------------------------------------------------------------------------

class TestApvF3SeparatorHygieneMirror:
    def test_apv_f_3_close_idempotent_when_already_closed(self):
        """close_thinking_block is a no-op if no thinking block is open."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        host = SimpleNamespace(_active_thinking_block=None, _msg_id=1)
        MessagePanel.close_thinking_block(host)
        assert host._active_thinking_block is None

    def test_apv_f_3_close_clears_active_block(self):
        """close_thinking_block calls close_box and clears _active_thinking_block."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        block = MagicMock()
        block.close_box = MagicMock()
        host = SimpleNamespace(_active_thinking_block=block, _msg_id=2)
        MessagePanel.close_thinking_block(host)
        block.close_box.assert_called_once()
        assert host._active_thinking_block is None
