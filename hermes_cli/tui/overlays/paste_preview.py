"""WIRE-11: PastePreviewModal — gate large clipboard payloads before commit.

Opened by `services/context_menu.py::_paste_text_into_input` when the
incoming text exceeds `_PASTE_PREVIEW_THRESHOLD`, or unconditionally via the
`/paste` slash entry. Returns the original text on commit, `None` on cancel.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Static

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)

# Spec WIRE-11-OVERLAY-NEW: truncate preview to first 40 lines.
_PREVIEW_LINE_CAP: int = 40


class PastePreviewModal(ModalScreen["str | None"]):
    """Preview clipboard payload before commit.

    Returns the original text payload on commit, `None` on cancel.
    `image_path` is accepted but image rendering is deferred to existing
    inline-media facilities; the modal stores the path so callers can
    distinguish image vs. text payloads via the dismiss-result wiring.
    """

    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=True),
        Binding("enter", "commit", "Commit", show=True),
    ]

    DEFAULT_CSS = """
    PastePreviewModal {
        align: center middle;
    }
    PastePreviewModal > VerticalScroll {
        width: 90%;
        max-width: 120;
        height: 80%;
        background: $surface;
        border: tall $primary 40%;
        padding: 0 1;
    }
    PastePreviewModal #ppv-header {
        color: $accent;
        height: 1;
    }
    PastePreviewModal #ppv-body {
        height: auto;
    }
    PastePreviewModal Horizontal {
        height: 3;
        align: center middle;
    }
    PastePreviewModal Button {
        margin: 0 1;
    }
    """

    def __init__(
        self,
        *,
        text: "str | None" = None,
        image_path: "Path | None" = None,
    ) -> None:
        super().__init__()
        self._text = text
        self._image_path = image_path

    def compose(self) -> ComposeResult:
        with VerticalScroll():
            if self._image_path is not None:
                yield Static(f"Paste preview — image: {self._image_path.name}", id="ppv-header")
                yield Static(str(self._image_path), id="ppv-body")
            else:
                text = self._text or ""
                n_chars = len(text)
                lines = text.split("\n")
                n_lines = len(lines)
                preview = "\n".join(lines[:_PREVIEW_LINE_CAP])
                if n_lines > _PREVIEW_LINE_CAP:
                    preview = f"{preview}\n… ({n_lines - _PREVIEW_LINE_CAP} more lines)"
                yield Static(
                    f"Paste preview — {n_chars} chars, {n_lines} lines",
                    id="ppv-header",
                )
                yield Static(preview, id="ppv-body")
            with Horizontal():
                yield Button("Commit", id="commit", variant="primary")
                yield Button("Cancel", id="cancel")

    def action_commit(self) -> None:
        self.dismiss(self._text)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "commit":
            self.dismiss(self._text)
        elif event.button.id == "cancel":
            self.dismiss(None)
