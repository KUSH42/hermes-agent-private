"""Shared helpers for Textual Pilot integration tests.

All helpers must be called from within an `async with app.run_test()` block
so they execute on the Textual event loop.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hermes_cli.tui.widgets.message_panel import MessagePanel, ReasoningPanel


async def inject_reasoning_chunk(msg_panel: "MessagePanel", text: str) -> None:
    """Append a reasoning delta to msg_panel (opens block if needed)."""
    msg_panel.append_thinking(text)


async def inject_close_thinking(msg_panel: "MessagePanel") -> None:
    """Close the active thinking block on msg_panel."""
    msg_panel.close_thinking_block()
