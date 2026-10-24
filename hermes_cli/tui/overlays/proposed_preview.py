"""ProposedPreviewModal — ephemeral ModalScreen for APV-OP-2.

Opened by the `o` key in InterruptOverlay (APPROVAL) when the current awaiting tool block has a
FileRenderer (previewable=True). Shows proposed content before user decides.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Static

if TYPE_CHECKING:
    from hermes_cli.tui.services.tools import ToolCallViewState

_log = logging.getLogger(__name__)

_NO_PREVIEW = "⚠ No preview available"  # il-glyph-exempt: pre-DSR literal
_PROPOSED_BANNER = "── PROPOSED — NOT YET APPLIED ──"


class ProposedPreviewModal(ModalScreen[None]):
    """Ephemeral modal showing proposed file content for an awaiting tool call."""

    BINDINGS = [
        Binding("escape", "dismiss", "Close", priority=True, show=True),
    ]

    DEFAULT_CSS = """
    ProposedPreviewModal {
        align: center middle;
    }
    ProposedPreviewModal > VerticalScroll {
        width: 90%;
        max-width: 120;
        height: 80%;
        background: $surface;
        border: tall $primary 40%;
        padding: 0 1;
    }
    ProposedPreviewModal #ppm-banner {
        color: $warning;
        text-style: bold;
        height: 1;
    }
    ProposedPreviewModal #ppm-header {
        color: $accent;
        height: 1;
    }
    """

    def __init__(self, view: "ToolCallViewState") -> None:
        super().__init__()
        self._view = view

    def compose(self) -> ComposeResult:
        tool_name = getattr(self._view, "tool_name", "") or ""
        args = getattr(self._view, "args", {}) or {}
        header_text = tool_name
        if args:
            arg_summary = ", ".join(f"{k}={str(v)[:40]}" for k, v in list(args.items())[:3])
            header_text = f"{tool_name}({arg_summary})"

        content = self._extract_proposed_content(args)

        with VerticalScroll():
            yield Static(header_text, id="ppm-header")
            yield Static(_PROPOSED_BANNER, id="ppm-banner")
            if content:
                try:
                    from rich.syntax import Syntax
                    path = args.get("path", args.get("file_path", ""))
                    ext = path.rsplit(".", 1)[-1] if path and "." in str(path) else "text"
                    yield Static(Syntax(content, ext, theme="monokai", line_numbers=True), id="ppm-content")
                except Exception:  # il-ex-1-exempt: Syntax render failure; fallback to plain text preserves preview usability
                    _log.debug("ProposedPreviewModal: Syntax render failed; falling back to plain text", exc_info=True)
                    yield Static(content, id="ppm-content")
            else:
                yield Static(_NO_PREVIEW, id="ppm-content")

    @staticmethod
    def _extract_proposed_content(args: dict) -> str:
        for key in ("content", "new_content", "patch", "diff"):
            val = args.get(key)
            if val and isinstance(val, str):
                return val
        return ""

    def action_dismiss(self) -> None:
        self.dismiss(None)
