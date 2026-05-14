"""MCL-1: Single chokepoint for tool-scoped footer microcopy.  # il-glyph-exempt: pre-DSR literal

# PRODUCER AUDIT (MCL-1.A step 1)
# grep -rn "'↓ \\|'↑ \\|'→ \\|paged\\|scrolled\\|set_microcopy\\|_log\\.write" hermes_cli/tui/ | grep -v __pycache__
#
# PRODUCER: tool_blocks/_streaming.py:508,510,512 — _mark_abandoned: internal self._body.set_microcopy()
# PRODUCER: tool_blocks/_streaming.py — _update_microcopy: calls should_emit_microcopy predicate;
#   cannot use emit_tool_microcopy directly (needs to set _microcopy_shown on self). MCL-1.C exempt.
# PRODUCER: widgets/output_panel.py:669 — W-11 OutputPanelScrollBadge.render(): "↓ scrolled" / "↓ N new"
#   NOTE: W-11 is a scroll-indicator widget, NOT a tool-microcopy producer. Layout/CSS issue if visible
#   as prose; see MCL-1.A step 0 conclusion.
#
# MCL-1.A STEP 0 CONCLUSION: "↓ scrolled" is produced only by W-11 (output_panel.py:669).
# No non-W-11 external producer confirmed. All set_microcopy calls are internal to _streaming.py.
# MCL-1.C producer migration: no migration needed (all producers already correctly isolated).
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from textual.app import App
    from hermes_cli.tui.tool_blocks import StreamingToolBlock

_log = logging.getLogger(__name__)


def _guardrail_active_for(app: "App", tool_call_id: str) -> bool:
    """Return True if any guardrail banner is currently mounted for this tool call."""
    banners: dict = getattr(app, "_guardrail_banners", {})
    return any(tid == tool_call_id for (_code, tid) in banners)


def should_emit_microcopy(text: str, *, guardrail_banner_active: bool) -> bool:
    """Shared predicate. Consulted by emit_tool_microcopy AND _streaming.py hot path."""
    if guardrail_banner_active:
        return False
    return True


def _find_tool_block(app: "App", tool_call_id: str) -> "StreamingToolBlock | None":
    from hermes_cli.tui.tool_blocks import StreamingToolBlock
    for block in app.query(StreamingToolBlock):
        if block._tool_call_id == tool_call_id:
            return block
    return None


def emit_tool_microcopy(
    app: "App", *, tool_call_id: str, text: str, channel: str = "footer"
) -> None:
    """Single chokepoint for tool-scoped microcopy.
    Drops the message if the referenced tool block is no longer open.
    """
    if not should_emit_microcopy(text, guardrail_banner_active=_guardrail_active_for(app, tool_call_id)):
        return
    block = _find_tool_block(app, tool_call_id)
    if block is None:
        _log.debug("tool microcopy dropped: block %s not found", tool_call_id)
        return
    if block._completed or block._broken or block._abandoned:
        _log.debug(
            "tool microcopy dropped: block %s closed (completed=%s broken=%s abandoned=%s)",
            tool_call_id, block._completed, block._broken, block._abandoned,
        )
        return
    if channel == "footer":
        block.set_microcopy(text)
    else:
        _log.debug("tool microcopy dropped: unknown channel %r for block %s", channel, tool_call_id)
