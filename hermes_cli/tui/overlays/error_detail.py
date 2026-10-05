"""WIRE-12: ErrorDetailModal — surface recent flash events with full detail.

Opened from F10, right-click on the HintBar, or `/errors`. Lists the most
recent N entries from `HermesApp._flash_history` on the left; selecting an
entry shows its full message and (if present) traceback in the right pane.
"""
from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Sequence

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Label, ListItem, ListView, Static

if TYPE_CHECKING:
    from hermes_cli.tui._flash_event import FlashEvent

_log = logging.getLogger(__name__)

# Short message preview cap in the ListView column.
_LIST_MESSAGE_CAP: int = 60


def _level_label(level: int) -> str:
    if level >= 30:
        return "ERROR"
    if level >= 20:
        return "WARN "
    return "INFO "


def _format_row(event: "FlashEvent") -> str:
    ts = time.strftime("%H:%M:%S", time.localtime(event.timestamp))
    msg = event.message
    if len(msg) > _LIST_MESSAGE_CAP:
        msg = msg[: _LIST_MESSAGE_CAP - 1] + "…"
    lvl = _level_label(event.level)
    # Plain double-space join — bracket-hotkey notation reserved for chip_format.py (IL-CHIP-1).
    return ts + "  " + lvl + "  " + msg


class _ErrorListItem(ListItem):
    """ListItem that carries the original FlashEvent for the highlight handler."""

    def __init__(self, event: "FlashEvent") -> None:
        super().__init__(Label(_format_row(event)))
        self.event = event


class ErrorDetailModal(ModalScreen[None]):
    """Modal: scrollable list of recent flash events + detail pane.

    Layout (Horizontal):
      - Left (30%): ListView of FlashEvent rows
      - Right (70%): Static showing selected event's full text + traceback
    """

    BINDINGS = [
        Binding("escape", "dismiss", "Close", show=True),
    ]

    DEFAULT_CSS = """
    ErrorDetailModal {
        align: center middle;
    }
    ErrorDetailModal > Horizontal {
        width: 90%;
        max-width: 160;
        height: 80%;
        background: $surface;
        border: tall $primary 40%;
    }
    ErrorDetailModal #edm-list {
        width: 35%;
        border-right: solid $primary 30%;
    }
    ErrorDetailModal #edm-detail-wrap {
        width: 65%;
        padding: 0 1;
    }
    ErrorDetailModal #edm-detail {
        height: auto;
    }
    """

    def __init__(self, events: "Sequence[FlashEvent]") -> None:
        super().__init__()
        # Display newest first; preserve a stable list for tests.
        self._events: list = list(events)
        self._detail_pane: "Static | None" = None

    def compose(self) -> ComposeResult:
        items = [_ErrorListItem(ev) for ev in reversed(self._events)]
        with Horizontal():
            yield ListView(*items, id="edm-list")
            with Vertical(id="edm-detail-wrap"):
                initial = ""
                if items:
                    ev = items[0].event
                    initial = ev.traceback or ev.message
                self._detail_pane = Static(initial, id="edm-detail")
                yield self._detail_pane

    def on_list_view_highlighted(self, message: "ListView.Highlighted") -> None:
        item = message.item
        if item is None:
            return
        event = getattr(item, "event", None)
        if event is None or self._detail_pane is None:
            return
        self._detail_pane.update(event.traceback or event.message)

    def action_dismiss(self) -> None:  # type: ignore[override]
        self.dismiss(None)
