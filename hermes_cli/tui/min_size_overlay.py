"""Minimum-size floor overlay — shown when terminal is too small to render."""

from __future__ import annotations

import logging

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static

_log = logging.getLogger(__name__)

from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
from hermes_cli.tui.resize_utils import THRESHOLD_MIN_HEIGHT, THRESHOLD_ULTRA_NARROW
from hermes_cli.tui.services.feedback import terminal_size_message as _terminal_size_message


class MinSizeBox(Widget):
    """Inner content box with the warning message."""

    DEFAULT_CSS = """
    MinSizeBox {
        width: auto;
        height: auto;
        min-width: 26;
        min-height: 4;
        border: round $warning;
        padding: 0 2;
        background: $surface;
    }
    """

    def __init__(self, w: int, h: int) -> None:
        super().__init__()
        self._w = w
        self._h = h

    def compose(self) -> ComposeResult:
        # VOC-4: terminal_size_message for text; ⚠ kept as separate prefix (VOC-1 wires level=WARN)
        _msg = _terminal_size_message(
            min_cols=THRESHOLD_ULTRA_NARROW, min_rows=THRESHOLD_MIN_HEIGHT
        )
        yield Static(
            f"⚠  {_msg} ({self._w}×{self._h})",  # il-glyph-exempt: pre-mount terminal-too-small banner; runs before glyph registry init
            classes="min-size-warning",
        )
        yield Static(
            f"Resize to ≥{THRESHOLD_ULTRA_NARROW}×{THRESHOLD_MIN_HEIGHT}",
            classes="min-size-hint",
        )

    def update_size(self, w: int, h: int) -> None:
        self._w = w
        self._h = h
        try:
            _msg = _terminal_size_message(
                min_cols=THRESHOLD_ULTRA_NARROW, min_rows=THRESHOLD_MIN_HEIGHT
            )
            self.query_one(".min-size-warning", Static).update(
                f"⚠  {_msg} ({w}×{h})"  # il-glyph-exempt: pre-mount terminal-too-small banner; runs before glyph registry init
            )
        except Exception:
            _log.debug("MinSizeBox.update_size: widget update failed", exc_info=True)


class MinSizeBackdrop(ModalOverlayMixin, Widget):
    """Full-screen overlay shown when terminal falls below the minimum viable size.

    Mounts on Screen.overlay layer so it covers all content.  ``can_focus=False``
    so keyboard events pass through to the underlying app — the user can still
    resize back without being trapped.

    WID2-1: participates in ModalOverlayMixin contract with _push_modal_on_mount=False
    so that push/pop remains manual (only when window is too small), while on_unmount
    from the mixin handles pop_modal automatically when the widget is removed.
    """

    can_focus = False
    ALLOW_MAXIMIZE = False
    _push_modal_on_mount: bool = False  # manual push in _evaluate_min_size_overlay

    DEFAULT_CSS = """
    MinSizeBackdrop {
        layer: overlay;
        width: 100%;
        height: 100%;
        background: $surface 70%;
        align: center middle;
    }
    """

    def __init__(self, w: int, h: int) -> None:
        super().__init__()
        self._box = MinSizeBox(w, h)

    def compose(self) -> ComposeResult:
        yield self._box

    def dismiss_overlay(self) -> None:
        raise NotImplementedError(
            "MinSizeBackdrop cannot be dismissed programmatically; resize the terminal"
        )

    def action_dismiss_modal(self) -> None:  # CMO5-15: make backdrop non-dismissable via Esc
        pass  # consume and ignore — user must resize the terminal

    def update_size(self, w: int, h: int) -> None:
        self._box.update_size(w, h)
