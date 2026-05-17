"""Phase constants for agent lifecycle — A1.

STR-AGENT-PHASE-STRINGS: StrEnum catches typos in callers at import time
(isinstance checks, .value access, and string comparisons all work unchanged
since StrEnum members compare equal to their string value).
"""
from __future__ import annotations

from enum import StrEnum


class Phase(StrEnum):
    """Agent lifecycle phase. StrEnum so existing string comparisons still work."""
    IDLE      = "idle"
    REASONING = "reasoning"
    STREAMING = "streaming"
    TOOL_EXEC = "tool_exec"
    ERROR     = "error"
