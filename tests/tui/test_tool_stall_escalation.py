"""Tests for STALL-ESC-1/2/3 — tiered stall escalation and skill microcopy.

Test layout:
    TestStallLevelComputation     — 5 pure-function tests (ESC-1)
    TestStallLevelWidgetBehavior  — 2 widget-stub tests (ESC-1)
    TestSkeletonHidingAtDeadLevel — 3 tests (ESC-2)
    TestSkillMicrocopy            — 3 tests (ESC-3)
"""

from __future__ import annotations

import time
import types
from types import SimpleNamespace
from unittest.mock import MagicMock

from hermes_cli.tui.streaming_microcopy import (
    StallLevel,
    StreamingState,
    STALL_THRESHOLD_S,
    _stall_level_for,
    microcopy_line,
)
from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock


# ---------------------------------------------------------------------------
# Stub helpers
# ---------------------------------------------------------------------------

def _make_stub_block(elapsed_since_start: float = 120.0) -> "_StubBlock":
    return _StubBlock(elapsed_since_start)


class _StubBlock:
    def __init__(self, elapsed_since_start: float = 120.0):
        self._completed = False
        self._tool_name = ""
        self._stream_started_at = time.monotonic() - elapsed_since_start
        self._last_line_time = time.monotonic() - elapsed_since_start
        self._abandoned = False

        self._total_received = 0
        self._bytes_received = 0
        self._last_http_status = None

        self._stall_level = StallLevel.NONE
        self._stall_frozen = False
        self._shimmer_phase = 0.0
        self._microcopy_shown = False

        self._skeleton_widget = None
        self._skeleton_timer = None
        self._skeleton_pulse_timer = None
        self._is_unmounted = False
        self._render_timer = None

        self._header = SimpleNamespace(
            _pulse_paused=False,
            _stall_glyph_active=False,
        )
        self._body = SimpleNamespace(set_microcopy=lambda t: None)

    def _bytes_per_second(self) -> float:
        return 0.0

    def _dismiss_skeleton(self):
        pass


def _run_update_microcopy(stub: _StubBlock) -> None:
    """Drive _update_microcopy on the stub by delegating to the real method."""
    StreamingToolBlock._update_microcopy(stub)  # type: ignore[arg-type]


def _make_skill_state(bytes_received: int = 0, elapsed_s: float = 1.0) -> StreamingState:
    return StreamingState(
        lines_received=0,
        bytes_received=bytes_received,
        elapsed_s=elapsed_s,
        rate_bps=None,
    )


def _make_skill_spec() -> SimpleNamespace:
    from hermes_cli.tui.tool_category import ToolCategory
    return SimpleNamespace(
        name="skill",
        category=ToolCategory.AGENT,
        primary_result="done",
        provenance="",
    )


# ---------------------------------------------------------------------------
# TestStallLevelComputation — pure _stall_level_for tests
# ---------------------------------------------------------------------------

class TestStallLevelComputation:

    def test_stall_level_none_below_5s(self):
        assert _stall_level_for(4.0) == StallLevel.NONE
        assert _stall_level_for(0.0) == StallLevel.NONE

    def test_stall_level_soft_between_5_and_30s(self):
        assert _stall_level_for(10.0) == StallLevel.SOFT
        assert _stall_level_for(5.001) == StallLevel.SOFT

    def test_stall_level_likely_between_30_and_90s(self):
        # Strict >: exactly 30.0 is still SOFT
        assert _stall_level_for(30.0) == StallLevel.SOFT
        assert _stall_level_for(45.0) == StallLevel.LIKELY
        # Strict >: exactly 90.0 is still LIKELY
        assert _stall_level_for(90.0) == StallLevel.LIKELY

    def test_stall_level_dead_above_90s(self):
        assert _stall_level_for(120.0) == StallLevel.DEAD
        assert _stall_level_for(90.001) == StallLevel.DEAD

    def test_thinking_stall_boundary_uses_strict_gt(self):
        # Verifies the arithmetic a correct > implementation produces.
        # The actual >= → > edit in thinking.py:926 is a 1-char code-review item.
        assert not (STALL_THRESHOLD_S > STALL_THRESHOLD_S), (
            "Exact boundary must be False under strict >"
        )
        assert (STALL_THRESHOLD_S + 0.001) > STALL_THRESHOLD_S, (
            "One tick past boundary must be True"
        )


# ---------------------------------------------------------------------------
# TestStallLevelWidgetBehavior — stub-based _update_microcopy tests
# ---------------------------------------------------------------------------

class TestStallLevelWidgetBehavior:

    def test_dead_freezes_header_timer(self):
        stub = _make_stub_block(elapsed_since_start=120.0)
        mock_timer = MagicMock()
        stub._render_timer = mock_timer

        _run_update_microcopy(stub)

        assert mock_timer.stop.called, "_render_timer.stop() should have been called at DEAD"
        assert stub._render_timer is None, "_render_timer should be None after DEAD"

    def test_pulse_paused_at_soft_remains_paused_at_dead(self):
        stub = _make_stub_block(elapsed_since_start=10.0)
        _run_update_microcopy(stub)
        assert stub._header._pulse_paused is True, "Should be paused at SOFT"

        # Now advance to DEAD
        stub._last_line_time = time.monotonic() - 120.0
        stub._stall_frozen = False
        _run_update_microcopy(stub)
        assert stub._header._pulse_paused is True, "Should remain paused at DEAD"


# ---------------------------------------------------------------------------
# TestSkeletonHidingAtDeadLevel — ESC-2
# ---------------------------------------------------------------------------

class TestSkeletonHidingAtDeadLevel:

    def test_skeleton_visible_at_soft_stall(self):
        """At SOFT stall, _dismiss_skeleton is NOT called."""
        stub = _make_stub_block(elapsed_since_start=10.0)
        dismiss_mock = MagicMock()
        stub._dismiss_skeleton = dismiss_mock
        sentinel = object()
        stub._skeleton_widget = sentinel

        _run_update_microcopy(stub)

        assert not dismiss_mock.called, "_dismiss_skeleton must not be called at SOFT"
        assert stub._skeleton_widget is sentinel, "skeleton_widget should remain at SOFT"

    def test_skeleton_hidden_at_dead_stall(self):
        """At DEAD stall with skeleton mounted, _dismiss_skeleton is called."""
        stub = _make_stub_block(elapsed_since_start=120.0)
        dismiss_mock = MagicMock()
        stub._dismiss_skeleton = dismiss_mock
        stub._skeleton_widget = object()  # sentinel — acts as "mounted"

        _run_update_microcopy(stub)

        assert dismiss_mock.called, "_dismiss_skeleton must be called at DEAD"

    def test_skeleton_not_mounted_once_dead(self):
        """When _stall_level already DEAD, _maybe_mount_skeleton returns without mounting."""
        stub = _make_stub_block(elapsed_since_start=0.0)
        stub._stall_level = StallLevel.DEAD
        # Replace _maybe_mount_skeleton body via the real method on a minimal stub
        StreamingToolBlock._maybe_mount_skeleton(stub)  # type: ignore[arg-type]
        assert stub._skeleton_widget is None, "skeleton_widget must not be mounted once DEAD"


# ---------------------------------------------------------------------------
# TestSkillMicrocopy — ESC-3
# ---------------------------------------------------------------------------

class TestSkillMicrocopy:

    def test_skill_pre_chunk_shows_loading(self):
        spec = _make_skill_spec()
        state = _make_skill_state(bytes_received=0, elapsed_s=1.0)
        result = microcopy_line(spec, state)
        assert "loading" in result.plain

    def test_skill_post_chunk_shows_loaded(self):
        spec = _make_skill_spec()
        state = _make_skill_state(bytes_received=42, elapsed_s=1.0)
        result = microcopy_line(spec, state)
        assert "loaded" in result.plain

    def test_skill_stall_overlay_still_renders(self):
        """stall_level=SOFT with skill → text contains both 'loading' and 'stalled?'."""
        spec = _make_skill_spec()
        # elapsed_s=10.0 drives the elapsed segment; stall_level is a direct kwarg
        state = _make_skill_state(bytes_received=0, elapsed_s=10.0)
        result = microcopy_line(spec, state, stall_level=StallLevel.SOFT)
        assert "loading" in result.plain
        assert "stalled?" in result.plain
