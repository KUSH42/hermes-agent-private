"""StallLevel enum and threshold helpers.

Extracted to a standalone module to avoid the circular import:
  streaming_microcopy → body_renderers → tool_blocks → _streaming → streaming_microcopy
"""
from __future__ import annotations

from enum import IntEnum

STALL_SOFT_THRESHOLD_S: float = 5.0
STALL_THRESHOLD_S: float = 30.0
STALL_DEAD_THRESHOLD_S: float = 90.0


class StallLevel(IntEnum):
    NONE   = 0  # < 5 s since last line
    SOFT   = 1  # 5 – 30 s    — "stalled?"
    LIKELY = 2  # 30 – 90 s   — "likely failed — ^C to cancel"
    DEAD   = 3  # > 90 s      — "no response (90s+)"


def _stall_level_for(elapsed_s: float) -> StallLevel:
    if elapsed_s > STALL_DEAD_THRESHOLD_S:
        return StallLevel.DEAD
    if elapsed_s > STALL_THRESHOLD_S:
        return StallLevel.LIKELY
    if elapsed_s > STALL_SOFT_THRESHOLD_S:
        return StallLevel.SOFT
    return StallLevel.NONE
