"""Regressions for the terminal tool block toggle and the user-turn gap.

The terminal ToolSpec hid its header, so the block had no click target and a
click only focused the panel. Compact density zeroed the UserMessagePanel
margin, so the agent output started directly under the user message.
"""
from __future__ import annotations

import queue
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.tool_panel import ToolPanel
from hermes_cli.tui.widgets.message_panel import MessagePanel, UserMessagePanel
from hermes_cli.tui.widgets.output_panel import OutputPanel


def _make_app() -> HermesApp:
    cli = MagicMock()
    cli._pending_input = queue.Queue()
    cli._attached_images = []
    return HermesApp(cli=cli)


async def _settle(pilot, n: int = 5) -> None:
    for _ in range(n):
        await pilot.pause()


@pytest.mark.asyncio
async def test_regression_terminal_header_click_toggles_collapse() -> None:
    """A click on a finished terminal block must collapse it, as for bash blocks."""
    app = _make_app()
    async with app.run_test(size=(100, 40)) as pilot:
        await pilot.pause()
        app.agent_running = True
        await pilot.pause()
        lines = [f"line {i}" for i in range(15)]
        app.tools.open_streaming_tool_block("t1", "git status", tool_name="terminal")
        await pilot.pause()
        for line in lines:
            app.tools.append_streaming_line("t1", line)
        app.tools.close_streaming_tool_block("t1", "0.3s", result_lines=lines)
        await _settle(pilot)
        app.agent_running = False
        await _settle(pilot)

        panel = app.query_one(ToolPanel)
        assert panel._block._header.size.height == 1
        assert panel.collapsed is False
        app.query_one(OutputPanel).scroll_home(animate=False)
        await _settle(pilot)

        await pilot.click(ToolPanel, offset=(5, 0))
        await _settle(pilot)
        assert panel.collapsed is True

        await pilot.click(ToolPanel, offset=(5, 0))
        await _settle(pilot)
        assert panel.collapsed is False


@pytest.mark.asyncio
async def test_regression_compact_density_keeps_gap_after_user_message() -> None:
    """Compact density must not remove the blank row between user and agent turns."""
    app = _make_app()
    async with app.run_test(size=(100, 40)) as pilot:
        await pilot.pause()
        app.compact = True
        await pilot.pause()
        assert app.has_class("density-compact")

        app.echo_user_message("hello")
        await pilot.pause()
        app.agent_running = True
        await _settle(pilot)

        output = app.query_one(OutputPanel)
        user = output.query_one(UserMessagePanel)
        reply = output.query(MessagePanel).last()
        assert reply.region.y - (user.region.y + user.region.height) == 1


@pytest.mark.asyncio
async def test_regression_compact_density_keeps_gap_after_agent_turn() -> None:
    """Compact density must not remove the blank row between an agent turn and the next user message."""
    app = _make_app()
    async with app.run_test(size=(100, 40)) as pilot:
        await pilot.pause()
        app.compact = True
        await pilot.pause()
        assert app.has_class("density-compact")

        app.echo_user_message("first")
        await pilot.pause()
        app.agent_running = True
        await _settle(pilot)
        app._svc_io.write_output("reply text\n")
        app._svc_io.flush_output()
        await _settle(pilot, 10)
        app.agent_running = False
        await _settle(pilot)
        app.echo_user_message("second")
        await _settle(pilot)

        output = app.query_one(OutputPanel)
        reply = output.query(MessagePanel).last()
        second = output.query(UserMessagePanel).last()
        assert reply.region.height > 0
        assert second.region.y - (reply.region.y + reply.region.height) == 1
