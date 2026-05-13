"""Phase constants for agent lifecycle — A1."""
from __future__ import annotations

from enum import StrEnum


class Phase(StrEnum):
    """Agent lifecycle phase. StrEnum so existing string comparisons still work."""
    IDLE      = "idle"
    REASONING = "reasoning"
    STREAMING = "streaming"
    TOOL_EXEC = "tool_exec"
    ERROR     = "error"
