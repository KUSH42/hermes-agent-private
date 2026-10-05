"""WIRE-12 helpers — keep app.py under the ILAPP-1 LOC cap.

Pure functions consumed by HermesApp:
  - record_flash: append a FlashEvent to the bounded history deque.
  - open_error_detail_if_error: F10 / right-click / /errors entry point.
"""
from __future__ import annotations

import time
from collections import deque
from typing import TYPE_CHECKING

from hermes_cli.tui._flash_event import FlashEvent

if TYPE_CHECKING:
    pass

_FLASH_ERROR = 30


def record_flash(history: "deque", message: str, level: int, traceback: "str | None") -> None:
    """Append a FlashEvent to *history*. Bounded by the deque's maxlen."""
    history.append(
        FlashEvent(
            timestamp=time.time(),
            message=message,
            level=level,
            traceback=traceback,
        )
    )


def open_error_detail_if_error(app: "object") -> None:
    """Open ErrorDetailModal iff the most recent flash event is at ERROR level."""
    history = list(getattr(app, "_flash_history", []) or [])
    if not history or history[-1].level != _FLASH_ERROR:
        return
    from hermes_cli.tui.overlays.error_detail import ErrorDetailModal
    app.push_screen(ErrorDetailModal(history))  # type: ignore[attr-defined]
