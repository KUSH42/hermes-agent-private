"""WIRE-12: FlashEvent dataclass for the per-app flash ring buffer.

A single flash event captures what `_flash_hint` rendered, at what severity,
and (optionally) the traceback of an originating exception. The HermesApp
keeps the most recent N events in a `_flash_history` deque so the
ErrorDetailModal can surface them later (via F10, right-click on the
HintBar, or `/errors`).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FlashEvent:
    """One entry in HermesApp._flash_history.

    - timestamp: time.time() captured at the moment _flash_hint was called.
    - message: raw user-visible text (no glyph prefix; the prefix is a
      level-dependent decoration that lives in the toast, not the record).
    - level: same numeric scale as _flash_hint(level=...): 0/20/30.
    - traceback: optional formatted traceback string. Callers inside an
      `except:` block that surface user-visible errors should pass
      `traceback=traceback.format_exc()`.
    """

    timestamp: float
    message: str
    level: int
    traceback: "str | None" = None
