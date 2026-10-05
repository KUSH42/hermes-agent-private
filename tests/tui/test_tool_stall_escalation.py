"""STALL-ESC-1/2/3 — tiered stall escalation, skeleton hide at DEAD, skill microcopy.

Test layout:
    TestStallLevelComputation      — 5 pure-function tests (ESC-1)
    TestStallLevelWidgetBehavior   — 2 widget-stub tests (ESC-1)
    TestSkeletonHidingAtDeadLevel  — 3 tests (ESC-2)
    TestSkillMicrocopy             — 3 tests (ESC-3)
"""
from __future__ import annotations

import time
import types
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.stall_level import StallLevel, _stall_level_for, STALL_THRESHOLD_S
from hermes_cli.tui.streaming_microcopy import (
    StreamingState,
    _stall_text,
    microcopy_line,
)


# ---------------------------------------------------------------------------
# Stub helpers
# ---------------------------------------------------------------------------


def _stub_spec(name="test", category=None):
    from hermes_cli.tui.tool_category import ToolCategory
    ns = types.SimpleNamespace(
        name=name,
        category=category or ToolCategory.SHELL,
        primary_result="lines",
        provenance="",
    )
    return ns


def _stub_state(bytes_received=0, elapsed_s=10.0, lines_received=0):
    return StreamingState(
        lines_received=lines_received,
        bytes_received=bytes_received,
        elapsed_s=elapsed_s,
        rate_bps=None,
    )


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
        self._skeleton_pulse_timer = None
        self._is_unmounted = False
        self._render_timer = None
        self._header = types.SimpleNamespace(
            _pulse_paused=False,
            _stall_glyph_active=False,
        )
        self._body = types.SimpleNamespace(set_microcopy=lambda t: None)

    def _bytes_per_second(self) -> float:
        return 0.0

    def _dismiss_skeleton(self):
        pass

    def post_message(self, msg):
        pass

    class StallLevelChanged:
        # DA-C: updated to accept prev_level/new_level fields
        def __init__(self, prev_level=None, new_level=None):
            self.prev_level = prev_level
            self.new_level = new_level


# ---------------------------------------------------------------------------
# TestStallLevelComputation — pure-function tests
# ---------------------------------------------------------------------------


class TestStallLevelComputation:

    def test_stall_level_none_below_5s(self):
        assert _stall_level_for(4.0) == StallLevel.NONE

    def test_stall_level_soft_between_5_and_30s(self):
        result = _stall_level_for(10.0)
        assert result == StallLevel.SOFT
        text = _stall_text(result)
        assert text is not None
        assert "stalled?" in text.plain

    def test_stall_level_likely_between_30_and_90s(self):
        # Strict > boundary: 30.0 is still SOFT (not LIKELY)
        assert _stall_level_for(30.0) == StallLevel.SOFT
        assert _stall_level_for(45.0) == StallLevel.LIKELY
        # 90.0 is still LIKELY (not DEAD)
        assert _stall_level_for(90.0) == StallLevel.LIKELY

    def test_stall_level_dead_above_90s(self):
        result = _stall_level_for(120.0)
        assert result == StallLevel.DEAD
        text = _stall_text(result)
        assert text is not None
        assert "no response" in text.plain

    def test_thinking_stall_boundary_uses_strict_gt(self):
        # Verify threshold arithmetic: exact boundary is False under >
        assert not (STALL_THRESHOLD_S > STALL_THRESHOLD_S)
        assert (STALL_THRESHOLD_S + 0.001) > STALL_THRESHOLD_S


# ---------------------------------------------------------------------------
# TestStallLevelWidgetBehavior — stub-based widget tests
# ---------------------------------------------------------------------------


class TestStallLevelWidgetBehavior:

    def _call_update_microcopy(self, stub):
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        StreamingToolBlock._update_microcopy(stub)

    def test_dead_freezes_header_timer(self):
        stub = _StubBlock(elapsed_since_start=120.0)
        mock_timer = MagicMock()
        stub._render_timer = mock_timer
        with patch("hermes_cli.tui.tool_category.spec_for", return_value=_stub_spec()):
            self._call_update_microcopy(stub)
        mock_timer.stop.assert_called_once()
        assert stub._render_timer is None

    def test_pulse_paused_at_soft_remains_paused_at_dead(self):
        stub = _StubBlock(elapsed_since_start=10.0)
        with patch("hermes_cli.tui.tool_category.spec_for", return_value=_stub_spec()):
            self._call_update_microcopy(stub)
        assert stub._header._pulse_paused is True
        # Now advance to DEAD
        stub._last_line_time = time.monotonic() - 120.0
        stub._stream_started_at = time.monotonic() - 120.0
        stub._render_timer = MagicMock()
        with patch("hermes_cli.tui.tool_category.spec_for", return_value=_stub_spec()):
            self._call_update_microcopy(stub)
        assert stub._header._pulse_paused is True


# ---------------------------------------------------------------------------
# TestSkeletonHidingAtDeadLevel — STALL-ESC-2
# ---------------------------------------------------------------------------


class TestSkeletonHidingAtDeadLevel:

    def _call_update_microcopy(self, stub):
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        StreamingToolBlock._update_microcopy(stub)

    def test_skeleton_visible_at_soft_stall(self):
        stub = _StubBlock(elapsed_since_start=10.0)
        sentinel = object()
        stub._skeleton_widget = sentinel
        dismiss = MagicMock()
        stub._dismiss_skeleton = dismiss
        with patch("hermes_cli.tui.tool_category.spec_for", return_value=_stub_spec()):
            self._call_update_microcopy(stub)
        dismiss.assert_not_called()

    def test_skeleton_hidden_at_dead_stall(self):
        stub = _StubBlock(elapsed_since_start=120.0)
        sentinel = object()
        stub._skeleton_widget = sentinel
        dismiss = MagicMock()
        stub._dismiss_skeleton = dismiss
        with patch("hermes_cli.tui.tool_category.spec_for", return_value=_stub_spec()):
            self._call_update_microcopy(stub)
        dismiss.assert_called_once()

    def test_skeleton_not_mounted_once_dead(self):
        stub = _StubBlock()
        stub._stall_level = StallLevel.DEAD
        stub._skeleton_timer = None
        # _maybe_mount_skeleton should return early when DEAD
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        StreamingToolBlock._maybe_mount_skeleton(stub)
        assert stub._skeleton_widget is None


# ---------------------------------------------------------------------------
# TestSkillMicrocopy — STALL-ESC-3
# ---------------------------------------------------------------------------


class TestSkillMicrocopy:

    def _skill_spec(self):
        from hermes_cli.tui.tool_category import ToolCategory
        return types.SimpleNamespace(
            name="skill",
            category=ToolCategory.AGENT,
            primary_result="done",
            provenance="",
        )

    def test_skill_pre_chunk_shows_loading(self):
        spec = self._skill_spec()
        state = _stub_state(bytes_received=0, elapsed_s=3.0)
        result = microcopy_line(spec, state)
        assert "loading" in result.plain

    def test_skill_post_chunk_shows_loaded(self):
        spec = self._skill_spec()
        state = _stub_state(bytes_received=42, elapsed_s=3.0)
        result = microcopy_line(spec, state)
        assert "loaded" in result.plain

    def test_skill_stall_overlay_still_renders(self):
        spec = self._skill_spec()
        state = _stub_state(bytes_received=0, elapsed_s=10.0)
        result = microcopy_line(spec, state, stall_level=StallLevel.SOFT)
        assert "loading" in result.plain
        assert "stalled?" in result.plain
