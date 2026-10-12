"""Phase constants for agent lifecycle — A1.

STR-AGENT-PHASE-STRINGS: StrEnum catches typos in callers at import time
(isinstance checks, .value access, and string comparisons all work unchanged
since StrEnum members compare equal to their string value).
"""
from __future__ import annotations

from enum import StrEnum


class Phase(StrEnum):
    """Agent lifecycle phase. StrEnum so existing string comparisons still work.

    Owner map (L-ST-7: documents which component drives each transition):
      IDLE      — IOService consumer on turn-end sentinel (None) when agent_running=False
      REASONING — IOService consumer on turn-end sentinel when agent_running=True;
                  also set by app when streaming ends mid-turn
      STREAMING — IOService consumer on first content chunk (_first_chunk_in_turn flip)
      TOOL_EXEC — ToolsService on tool-call open (services/tools.py:914, 1359, 1430)
      ERROR     — set by app on agent error path
    """
    IDLE      = "idle"
    REASONING = "reasoning"
    STREAMING = "streaming"
    TOOL_EXEC = "tool_exec"
    ERROR     = "error"
