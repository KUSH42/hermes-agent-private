"""Body slots inside SubAgentPanel for child reasoning + final response.

Spec C SANR-3 + SANR-4. Defined in concept v3.8 § "SubAgent body content".

Two regions, one file:
- SubAgentReasoningRegion — collects child reasoning text from
  ``subagent.reasoning_open / _delta / _close`` events. Italic + dim
  styling applied via TCSS class ``.--reasoning-text``, not via Rich
  styling on the Text — keeps the styling source single (DESIGN.md +
  hermes.tcss).
- SubAgentResponseRegion — mounted once on ``subagent.complete`` from
  ``kwargs["summary"]`` (delegate_tool.py:1761).
"""
from __future__ import annotations

import logging

_log = logging.getLogger(__name__)

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static

# Cap reasoning buffer length to keep Static.update cost bounded on long
# reasoning bursts. ~500 deltas × ~200 chars = 100 KB upper bound on
# re-render input. Older deltas drop off the head (rolling tail window —
# child's most recent thought is what the user wants).
_REASONING_BUFFER_CAP = 500


class SubAgentReasoningRegion(Vertical):
    """Hidden-by-default container; one per SubAgentPanel; holds child reasoning text.

    Lifecycle:
      - constructed on subagent.reasoning_open
      - append(text) called on each subagent.reasoning_delta
      - finalize() called on subagent.reasoning_close (advisory; deltas
        continue to append if more arrive after a non-canonical close)
    """

    DEFAULT_CSS = "SubAgentReasoningRegion { height: auto; }"

    def __init__(self) -> None:
        super().__init__()
        self._buffer: list[str] = []
        self._static: "Static | None" = None
        self._finalized: bool = False

    def compose(self) -> ComposeResult:
        # Empty Static — populated on first append() via update().
        self._static = Static("", classes="--reasoning-text")
        yield self._static

    def append(self, text: str) -> None:
        """Append a delta; cap buffer; re-render via Static.update.

        TCSS owns visual styling (italic + dim colour) via the
        ``.--reasoning-text`` class — do not pass a styled Text here, or
        styling double-applies.
        """
        if not text:
            return
        self._buffer.append(text)
        if len(self._buffer) > _REASONING_BUFFER_CAP:
            self._buffer = self._buffer[-_REASONING_BUFFER_CAP:]
        if self._static is None:
            return  # not mounted yet — append() called before compose()
        self._static.update("".join(self._buffer))

    def finalize(self) -> None:
        """Advisory close marker; deltas continue to append if more arrive."""
        self._finalized = True


class SubAgentResponseRegion(Vertical):
    """Body slot for the child agent's final response text.

    Mounted once on ``subagent.complete`` from ``kwargs["summary"]``.
    """

    DEFAULT_CSS = "SubAgentResponseRegion { height: auto; }"

    def __init__(self, text: str) -> None:
        super().__init__()
        self._text = text or ""

    def compose(self) -> ComposeResult:
        yield Static(self._text, classes="--response-text")
