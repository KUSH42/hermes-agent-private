"""StallLevel enum and threshold helpers.  # il-glyph-exempt: pre-DSR literal

Extracted to a standalone module to avoid the circular import:
  streaming_microcopy → body_renderers → tool_blocks._streaming → streaming_microcopy  # tool_blocks._streaming, not services/_streaming
"""
from __future__ import annotations

from enum import IntEnum

STALL_SOFT_THRESHOLD_S: float = 5.0
STALL_THRESHOLD_S: float = 30.0
STALL_DEAD_THRESHOLD_S: float = 90.0
MOTION_FREEZE_THRESHOLD_S: float = 1.5  # §455: motion channel only, no microcopy


class StallLevel(IntEnum):
    NONE   = 0  # < 5 s since last line
    SOFT   = 1  # 5 – 30 s    — "stalled?"
    LIKELY = 2  # 30 – 90 s   — "likely failed — ^C to cancel"
    DEAD   = 3  # > 90 s      — "no response (90s+)"


class MotionState(IntEnum):
    ACTIVE = 0   # age < 1.5 s
    FROZEN = 1   # age >= 1.5 s and no chunks; pulse paused, no microcopy


def compute_motion_state(elapsed_since_chunk_s: float) -> MotionState:
    """Return FROZEN if no chunk has arrived for >= 1.5s, else ACTIVE."""
    if elapsed_since_chunk_s >= MOTION_FREEZE_THRESHOLD_S:
        return MotionState.FROZEN
    return MotionState.ACTIVE


def _stall_level_for(elapsed_s: float) -> StallLevel:
    if elapsed_s >= STALL_DEAD_THRESHOLD_S:
        return StallLevel.DEAD
    if elapsed_s >= STALL_THRESHOLD_S:
        return StallLevel.LIKELY
    if elapsed_s >= STALL_SOFT_THRESHOLD_S:
        return StallLevel.SOFT
    return StallLevel.NONE
