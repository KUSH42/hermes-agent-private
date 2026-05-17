"""DA-C: Tool-block state coverage tests.

Covers:
    TestSetBlockStateAllStates  — parametrised: every ToolCallState × set_block_state
    TestRecomputeGroupState     — PENDING child → running; REMOVED terminal
    TestStallLevelChangedEvents — NONE→SOFT→LIKELY→DEAD emits three events w/ fields
    TestRecomputeLargeGroup     — 50-child group runs to completion (>20, ≤100)
"""
from __future__ import annotations

import time
import types
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.services.tools import ToolCallState


# ---------------------------------------------------------------------------
# Shared stubs
# ---------------------------------------------------------------------------

def _make_child(state: ToolCallState) -> object:
    """Minimal stub for a ToolPanel child with _view_state.state."""
    return types.SimpleNamespace(
        _view_state=types.SimpleNamespace(state=state)
    )


def _make_stb() -> "object":
    """Bare StreamingToolBlock with settled + stall attrs initialised.

    Mirrors the pattern from test_focus_and_settled.py::TestSettledState._make_stb.
    is_attached / is_mounted are read-only Textual properties; we leave them
    as-is (they return False/None on an unmounted widget) so guards in STARTED
    branch prevent any DOM access.
    """
    from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

    block = StreamingToolBlock.__new__(StreamingToolBlock)
    block._settled = False
    block._settled_timer = None
    block._is_unmounted = False
    block._was_generated = False
    block._omission_bar_top_mounted = False
    block._omission_bar_bottom_mounted = False
    block._remove_adopted_timer = None

    # Fake set_timer: record calls, return a handle with .stop()
    _timers: list = []

    def fake_set_timer(delay, cb):
        tok = MagicMock()
        tok._delay = delay
        tok._cb = cb
        _timers.append(tok)
        return tok

    block.set_timer = fake_set_timer
    block._timers = _timers
    return block


# ---------------------------------------------------------------------------
# TestSetBlockStateAllStates
# ---------------------------------------------------------------------------


_ALL_STATES = list(ToolCallState)


class TestSetBlockStateAllStates:
    """Every ToolCallState must not raise in set_block_state (no default path)."""

    @pytest.mark.parametrize("state", _ALL_STATES, ids=lambda s: s.name)
    def test_set_block_state_no_raise(self, state: ToolCallState) -> None:
        block = _make_stb()
        # Should not raise — any new unhandled state would hit assert_exhaustive
        block.set_block_state(state)

    def test_pending_does_not_arm_settled_timer(self) -> None:
        block = _make_stb()
        block.set_block_state(ToolCallState.PENDING)
        assert block._settled_timer is None, (
            "PENDING should not arm the settled timer"
        )

    def test_pending_keeps_was_generated(self) -> None:
        block = _make_stb()
        block._was_generated = True
        block.set_block_state(ToolCallState.PENDING)
        assert block._was_generated is True, (
            "PENDING must not clear _was_generated"
        )

    def test_removed_arms_settled_timer(self) -> None:
        block = _make_stb()
        block.set_block_state(ToolCallState.REMOVED)
        assert block._settled_timer is not None, (
            "REMOVED must arm the settled timer"
        )

    def test_removed_clears_was_generated(self) -> None:
        block = _make_stb()
        block._was_generated = True
        block.set_block_state(ToolCallState.REMOVED)
        assert block._was_generated is False, (
            "REMOVED must clear _was_generated"
        )

    def test_done_arms_settled_timer(self) -> None:
        block = _make_stb()
        block.set_block_state(ToolCallState.DONE)
        assert block._settled_timer is not None

    def test_error_arms_settled_timer(self) -> None:
        block = _make_stb()
        block.set_block_state(ToolCallState.ERROR)
        assert block._settled_timer is not None

    def test_cancelled_arms_settled_timer(self) -> None:
        block = _make_stb()
        block.set_block_state(ToolCallState.CANCELLED)
        assert block._settled_timer is not None


# ---------------------------------------------------------------------------
# TestRecomputeGroupState
# ---------------------------------------------------------------------------


class TestRecomputeGroupState:
    """_recompute_group_state handles PENDING and REMOVED correctly."""

    def test_pending_child_returns_running(self) -> None:
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState

        children = [
            _make_child(ToolCallState.DONE),
            _make_child(ToolCallState.DONE),
            _make_child(ToolCallState.PENDING),
        ]
        result = _recompute_group_state(children)
        assert result is ToolGroupState.RUNNING, (
            "A PENDING child must push group state to RUNNING (concept §834)"
        )

    def test_pending_only_returns_running(self) -> None:
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState

        children = [_make_child(ToolCallState.PENDING)]
        result = _recompute_group_state(children)
        assert result is ToolGroupState.RUNNING

    def test_removed_only_returns_done(self) -> None:
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState

        children = [_make_child(ToolCallState.REMOVED)]
        result = _recompute_group_state(children)
        assert result is ToolGroupState.DONE, (
            "REMOVED is terminal; all-terminal group with no CANCELLED/ERROR → DONE"
        )

    def test_removed_plus_done_returns_done(self) -> None:
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState

        children = [
            _make_child(ToolCallState.DONE),
            _make_child(ToolCallState.REMOVED),
        ]
        result = _recompute_group_state(children)
        assert result is ToolGroupState.DONE

    def test_removed_plus_cancelled_returns_cancelled(self) -> None:
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState

        children = [
            _make_child(ToolCallState.REMOVED),
            _make_child(ToolCallState.CANCELLED),
        ]
        result = _recompute_group_state(children)
        assert result is ToolGroupState.CANCELLED

    def test_every_state_does_not_raise(self) -> None:
        """All ToolCallState members must be handled (no assert_exhaustive fire)."""
        from hermes_cli.tui.tool_group import _recompute_group_state

        for state in ToolCallState:
            children = [_make_child(state)]
            # Should not raise
            _recompute_group_state(children)


# ---------------------------------------------------------------------------
# TestStallLevelChangedEvents
# ---------------------------------------------------------------------------


class TestStallLevelChangedEvents:
    """StallLevelChanged fires on every level change with prev_level/new_level."""

    def _make_update_microcopy_stub(self) -> "object":
        """Minimal stub for _update_microcopy that captures posted messages.

        Uses a bare class instead of SimpleNamespace so we can attach a nested
        StallLevelChanged class (required by `self.StallLevelChanged(...)` call).
        """
        from hermes_cli.tui.stall_level import StallLevel
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        class _Stub:
            class StallLevelChanged:
                def __init__(self, prev_level: object, new_level: object) -> None:
                    self.prev_level = prev_level
                    self.new_level = new_level

            def __init__(self) -> None:
                self._completed = False
                self._abandoned = False
                # _last_line_time=0.0 initially means elapsed_since_line=0 until
                # _advance_elapsed sets it to a non-zero value.
                self._last_line_time = 0.0
                # _stream_started_at must be non-None or _update_microcopy returns early.
                self._stream_started_at = time.monotonic() - 60.0
                self._stall_level = StallLevel.NONE
                self._stall_frozen = False
                self._shimmer_phase = 0.0
                self._skeleton_widget = None
                self._skeleton_pulse_timer = None
                self._is_unmounted = False
                self._render_timer = None
                self._total_received = 0
                self._bytes_received = 0
                self._last_http_status = None
                self._microcopy_shown = False
                self._tool_name = ""
                self._header = types.SimpleNamespace(
                    _pulse_paused=False,
                    _stall_glyph_active=False,
                    set_stall_level=MagicMock(),
                    _elapsed_ms=0.0,
                    _duration="",
                    _duration_seconds=0.0,
                    refresh=MagicMock(),
                )
                self._body = types.SimpleNamespace(set_microcopy=MagicMock())
                self._messages: list = []
                # expose .app = None so reduced_motion guard works
                self.app = None

            def post_message(self, msg: object) -> None:
                self._messages.append(msg)

            def _dismiss_skeleton(self) -> None:
                pass

            def _bytes_per_second(self) -> float:
                return 0.0

        return _Stub()

    def _advance_elapsed(self, stub: object, elapsed_s: float) -> None:
        """Set _last_line_time so elapsed_since_line == elapsed_s and call _update_microcopy."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        import unittest.mock as mock

        stub._last_line_time = time.monotonic() - elapsed_s
        with mock.patch("hermes_cli.tui.tool_category.spec_for",
                        return_value=types.SimpleNamespace(
                            name="test",
                            category=None,
                            primary_result="lines",
                            provenance="",
                        )):
            StreamingToolBlock._update_microcopy(stub)

    def test_stall_changed_carries_prev_and_new_fields(self) -> None:
        from hermes_cli.tui.stall_level import StallLevel

        stub = self._make_update_microcopy_stub()
        stub._last_line_time = 1.0  # very old → should escalate
        # Set elapsed that crosses into SOFT (>5s)
        self._advance_elapsed(stub, 10.0)

        assert stub._messages, "Expected at least one StallLevelChanged message"
        msg = stub._messages[-1]
        # Check duck-typed fields (stub's StallLevelChanged, not real one)
        assert hasattr(msg, "prev_level") and hasattr(msg, "new_level"), (
            "StallLevelChanged must carry prev_level and new_level"
        )
        assert msg.prev_level == StallLevel.NONE
        assert msg.new_level == StallLevel.SOFT

    def test_none_to_soft_to_likely_to_dead_fires_three_events(self) -> None:
        """NONE→SOFT→LIKELY→DEAD escalation must fire exactly three events."""
        from hermes_cli.tui.stall_level import StallLevel

        stub = self._make_update_microcopy_stub()

        # NONE → SOFT  (>5s)
        self._advance_elapsed(stub, 10.0)
        # SOFT → LIKELY (>30s)
        self._advance_elapsed(stub, 45.0)
        # LIKELY → DEAD (>90s)
        self._advance_elapsed(stub, 120.0)

        assert len(stub._messages) == 3, (
            f"Expected 3 StallLevelChanged events, got {len(stub._messages)}"
        )
        pairs = [(m.prev_level, m.new_level) for m in stub._messages]
        assert pairs[0] == (StallLevel.NONE, StallLevel.SOFT)
        assert pairs[1] == (StallLevel.SOFT, StallLevel.LIKELY)
        assert pairs[2] == (StallLevel.LIKELY, StallLevel.DEAD)

    def test_no_duplicate_event_at_same_level(self) -> None:
        """Calling _update_microcopy twice at the same elapsed should not re-fire."""
        stub = self._make_update_microcopy_stub()
        self._advance_elapsed(stub, 10.0)
        count_after_first = len(stub._messages)
        # Same elapsed → same level → no new event
        self._advance_elapsed(stub, 10.0)
        assert len(stub._messages) == count_after_first


# ---------------------------------------------------------------------------
# TestRecomputeLargeGroup
# ---------------------------------------------------------------------------


class TestRecomputeLargeGroup:
    """recompute_aggregate runs to completion for groups with 50 children (≤100 cap)."""

    def _make_group_stub(self, n: int) -> "object":
        """Bare ToolGroup with n fake ToolPanel children in _body."""
        from hermes_cli.tui.tool_group import ToolGroup, ToolGroupState
        from hermes_cli.tui.tool_panel import ToolPanel as _TP

        group = ToolGroup.__new__(ToolGroup)
        group._summary_rule = None
        group._last_header_kwargs = {}
        group._group_state = ToolGroupState.PENDING
        group._group_terminal_at = None
        group._terminal_err_count = 0
        group._running_diff_add = 0
        group._running_diff_del = 0

        # Fake header — store update_calls for assertions
        header_update_calls: list = []

        class _FakeHeader:
            _collapsed = False
            def update(self, **kw):
                header_update_calls.append(kw)
            def set_class(self, *a, **kw):
                pass

        group._header = _FakeHeader()
        group._header._update_calls = header_update_calls  # for test assertions

        # Fake ToolPanel children — must be real _TP instances (isinstance check).
        # Use __new__ to skip __init__; set minimal attrs directly.
        fake_children = []
        for i in range(n):
            child = _TP.__new__(_TP)
            child._view_state = types.SimpleNamespace(
                state=ToolCallState.DONE,
                density=None,
                kind=None,
            )
            child._result_summary = None
            child._result_summary_v4 = None
            child._start_time = float(i)
            child._completed_at = float(i) + 0.1
            fake_children.append(child)

        group._body = types.SimpleNamespace(children=fake_children)
        group._header_update_calls = header_update_calls

        return group

    def test_50_children_runs_to_completion(self) -> None:
        """recompute_aggregate with 50 children (≤100 cap) must not bail early."""
        import unittest.mock as mock
        from hermes_cli.tui.tool_group import ToolGroup, ToolGroupState

        group = self._make_group_stub(50)

        # Patch _apply_overflow_cap to avoid DOM queries
        group._apply_overflow_cap = lambda: None

        # collapsed is a Textual reactive — patch at instance level via property mock
        with mock.patch.object(type(group), "collapsed", new_callable=mock.PropertyMock, return_value=False):
            with mock.patch(
                "hermes_cli.tui.tool_group._build_summary_text",
                return_value="50 calls",
            ):
                ToolGroup.recompute_aggregate(group)

        assert group._header._update_calls, (
            "recompute_aggregate must call _header.update for 50-child group"
        )
        last = group._header._update_calls[-1]
        assert last["child_count"] == 50

    def test_101_children_uses_lite_path(self) -> None:
        """recompute_aggregate with 101 children must use _recompute_lite (skip full)."""
        import unittest.mock as mock
        from hermes_cli.tui.tool_group import ToolGroup

        group = self._make_group_stub(101)
        lite_calls: list = []
        group._recompute_lite = lambda children: lite_calls.append(len(children))

        with mock.patch.object(type(group), "collapsed", new_callable=mock.PropertyMock, return_value=False):
            with mock.patch("hermes_cli.tui.tool_group._build_summary_text", return_value="101"):
                ToolGroup.recompute_aggregate(group)

        assert lite_calls == [101], (
            "_recompute_lite must be called with all 101 children"
        )
        # Full header.update must NOT have been called via recompute_aggregate
        assert not group._header._update_calls, (
            "recompute_aggregate must not call _header.update for >100 children"
        )
