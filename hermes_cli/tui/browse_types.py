"""Browse-mode shared types — BrowseAnchorType, BrowseAnchor, helpers.  # il-glyph-exempt: pre-DSR literal

Extracted from app.py so _app_browse.py can import them without a circular
import (app.py → _app_browse.py → app.py).  app.py re-exports everything here.
"""
from __future__ import annotations

import dataclasses
import enum
import logging
import weakref
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from textual.widget import Widget

from hermes_cli.tui.constants import GLYPH_CHEVRON

logger = logging.getLogger(__name__)


class BrowseAnchorType(enum.Enum):
    TURN_START   = "turn_start"    # UserMessagePanel
    CODE_BLOCK   = "code_block"    # StreamingCodeBlock (completed)
    TOOL_BLOCK   = "tool_block"    # ToolHeader
    MEDIA        = "media"         # InlineMediaWidget
    SUBAGENT_ROOT = "subagent_root"  # SubAgentPanel (depth 0)


# Status-bar glyph per anchor type (mixed 1-2 cell width)
# HYG3-18: renamed from _BROWSE_TYPE_GLYPH to make the mixed-width nature explicit.
_BROWSE_TYPE_GLYPH_WIDE: dict[str, str] = {
    "turn_start":    GLYPH_CHEVRON,  # ❯ (1 cell)
    "code_block":    "‹›",       # ‹› (2 cells)
    "tool_block":    "▣",        # ▣ (1 cell)
    "media":         "▶",        # ▶ (1 cell)  # il-glyph-exempt: pre-DSR literal
    "subagent_root": "🤖",       # robot face (2 cells)
}

# Single-cell variants for the 1-column minimap. Width-2 glyphs collapsed to
# their lead char; emoji collapsed to a single-cell BMP fallback.
_BROWSE_TYPE_GLYPH_NARROW: dict[str, str] = {
    "turn_start":    GLYPH_CHEVRON,
    "code_block":    "‹",
    "tool_block":    "▣",
    "media":         "▶",  # il-glyph-exempt: pre-DSR literal
    "subagent_root": "◆",   # narrow stand-in for 🤖  # il-glyph-exempt: pre-DSR literal
}


def _is_in_reasoning(widget: object) -> bool:
    """Return True if widget is a descendant of a ReasoningPanel."""
    try:
        from hermes_cli.tui.widgets import ReasoningPanel as _RP
        for ancestor in widget.ancestors_with_self:  # type: ignore[union-attr]
            if isinstance(ancestor, _RP):
                return True
    except Exception:
        logger.debug("_is_in_reasoning: ancestry check failed", exc_info=True)
    return False


@dataclasses.dataclass(init=False)
class BrowseAnchor:
    anchor_type: BrowseAnchorType
    widget: "Widget"
    label: str
    turn_id: int
    locator: object = None

    def __init__(self,anchor_type,widget,label,turn_id,locator=None):
        self.anchor_type,self.label,self.turn_id,self.locator = anchor_type,label,turn_id,locator
        self._widget = weakref.ref(widget) if locator is not None and widget is not None else widget

    @property
    def widget(self):
        return self._widget() if isinstance(self._widget,weakref.ReferenceType) else self._widget
