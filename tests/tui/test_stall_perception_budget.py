"""Tests for TB-M5: stall perception budget (§455 motion-freeze at 1.5s).

Test layout:
    TestMotionStateBoundaries   — 4 tests: pure compute_motion_state logic
    TestPulseCadenceOnFreeze    — 2 tests: _update_microcopy sets/clears _pulse_paused
    TestMicrocopyUnaffected     — 1 test: no microcopy emitted between 1.5s and 5s
"""
from __future__ import annotations

import contextlib
import time
import types
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from hermes_cli.tui.stall_level import (
    MotionState,
    StallLevel,
    compute_motion_state,
    _stall_level_for,
)


# ---------------------------------------------------------------------------
# TestMotionStateBoundaries
# ---------------------------------------------------------------------------

class TestMotionStateBoundaries:
    def test_motion_state_active_below_1_5s(self):
        assert compute_motion_state(0.5) == MotionState.ACTIVE

    def test_motion_state_frozen_at_1_5s(self):
        assert compute_motion_state(1.5) == MotionState.FROZEN

    def test_motion_state_frozen_above_1_5s(self):
        assert compute_motion_state(10.0) == MotionState.FROZEN

    def test_stall_level_unaffected_by_motion_state(self):
        # StallLevel thresholds unchanged; 1.5s still maps to NONE
        assert _stall_level_for(1.5) == StallLevel.NONE
        # _stall_level_for uses strict ">", so SOFT begins just above 5.0
        assert _stall_level_for(5.1) == StallLevel.SOFT


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_streaming_block(elapsed_since_line: float, elapsed_since_start: float = 1.0):
    """Return a minimal StreamingToolBlock stub for _update_microcopy tests.

    .app is a read-only DOMNode property — callers must use the
    _app_patch() context manager to stub it.
    """
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

    block = StreamingToolBlock.__new__(StreamingToolBlock)

    now = time.monotonic()
    block._stream_started_at = now - elapsed_since_start
    block._last_line_time = now - elapsed_since_line if elapsed_since_line >= 0 else 0.0
    block._completed = False
    block._abandoned = False
    block._stall_frozen = False
    block._stall_level = StallLevel.NONE
    block._shimmer_phase = 0.0
    block._total_received = 1
    block._bytes_received = 100
    block._last_http_status = None
    block._tool_name = "bash"
    block._render_timer = None
    block._skeleton_widget = None
    block._microcopy_shown = False
    block._rate_samples = []  # _bytes_per_second reads this

    block._header = types.SimpleNamespace(
        _pulse_paused=False,
        _stall_glyph_active=False,
    )
    block._body = MagicMock()
    block._body.set_microcopy = MagicMock()
    block.post_message = MagicMock()

    return block


@contextlib.contextmanager
def _update_microcopy_patches(block, *, reduced_motion=False, microcopy_return=""):
    """Patch all lazy-imported callees inside _update_microcopy.

    Yields (block, mock_microcopy_line).
    """
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

    mock_spec = MagicMock()
    mock_spec_for = MagicMock(return_value=mock_spec)
    mock_state_cls = MagicMock(return_value=MagicMock())
    mock_microcopy_line = MagicMock(return_value=microcopy_return)
    mock_skin_colors = MagicMock()
    mock_skin_colors.from_app = MagicMock(return_value=None)
    mock_app = types.SimpleNamespace(_reduced_motion=reduced_motion)

    with patch("hermes_cli.tui.tool_category.spec_for", mock_spec_for), \
         patch("hermes_cli.tui.streaming_microcopy.microcopy_line", mock_microcopy_line), \
         patch("hermes_cli.tui.streaming_microcopy.StreamingState", mock_state_cls), \
         patch("hermes_cli.tui.body_renderers._grammar.SkinColors", mock_skin_colors), \
         patch.object(StreamingToolBlock, "app", new_callable=PropertyMock,
                      return_value=mock_app):
        yield block, mock_microcopy_line


# ---------------------------------------------------------------------------
# TestPulseCadenceOnFreeze
# ---------------------------------------------------------------------------

class TestPulseCadenceOnFreeze:
    def test_pulse_paused_after_1_5s(self):
        """_pulse_paused becomes True when elapsed_since_line >= 1.5s."""
        block = _make_streaming_block(elapsed_since_line=1.6)

        with _update_microcopy_patches(block) as (b, _):
            b._update_microcopy()

        assert block._header._pulse_paused is True

    def test_chunk_resumes_pulse(self):
        """_pulse_paused cleared when a recent chunk resets elapsed_since_line to ~0."""
        block = _make_streaming_block(elapsed_since_line=0.05)
        block._header._pulse_paused = True  # pre-set: was frozen

        with _update_microcopy_patches(block) as (b, _):
            b._update_microcopy()

        assert block._header._pulse_paused is False


# ---------------------------------------------------------------------------
# TestMicrocopyUnaffected
# ---------------------------------------------------------------------------

class TestMicrocopyUnaffected:
    def test_no_microcopy_between_1_5s_and_5s(self):
        """MotionState.FROZEN in [1.5s, 5s) must NOT call set_microcopy (no text produced)."""
        block = _make_streaming_block(elapsed_since_line=2.0)

        with _update_microcopy_patches(block, microcopy_return="") as (b, _):
            b._update_microcopy()

        # microcopy_line returned "" → set_microcopy must not be called
        block._body.set_microcopy.assert_not_called()
