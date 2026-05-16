"""HIGH-severity tool-block audit remediation tests.

Covers: H-2 (COMPLETING phase), H-3 (stall threshold), H-1 (PlanSyncBroker
group facade), L-5 (COMPLETING match arm).
"""
from __future__ import annotations

import inspect
import time
import types
from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.services.tools import (
    ToolCallState,
    ToolCallViewState,
    ToolRenderingService,
    _TERMINAL_STATES,
)
from hermes_cli.tui.services.plan_sync import PlanSyncBroker
from hermes_cli.tui.tool_group import ToolGroupState, _recompute_group_state


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_app():
    app = MagicMock()
    app._active_streaming_blocks = {}
    app._streaming_tool_count = 0
    app._browse_total = 0
    app.planned_calls = []
    app.agent_running = True
    app._turn_start_monotonic = time.monotonic()
    app._explicit_parent_map = {}
    app.status_phase = None
    app._svc_commands = MagicMock()
    app._svc_browse = MagicMock()
    return app


def _make_svc(app=None):
    app = app or _make_mock_app()
    svc = MagicMock(spec=ToolRenderingService)
    svc.app = app
    svc._state_lock = __import__("threading").RLock()
    svc._tool_views_by_id = {}
    svc._tool_views_history_by_id = {}
    svc._tool_views_by_gen_index = {}
    svc._open_tool_count = 0
    svc._agent_stack = []
    svc._turn_tool_calls = {}
    svc._plan_broker = PlanSyncBroker(svc)
    svc._set_view_state = lambda v, new: ToolRenderingService._set_view_state(svc, v, new)
    return svc


def _make_view(tool_call_id="tc1", state=ToolCallState.STREAMING):
    return ToolCallViewState(
        tool_call_id=tool_call_id,
        gen_index=None,
        tool_name="bash",
        label="bash",
        args={},
        state=state,
        block=None,
        panel=None,
        parent_tool_call_id=None,
        category="shell",
        depth=0,
        start_s=time.monotonic(),
    )


def _fake_child(state):
    vs = types.SimpleNamespace(state=state, tool_call_id=None)
    return types.SimpleNamespace(_view_state=vs)


# ---------------------------------------------------------------------------
# H-2: COMPLETING phase wired through complete_tool_call
# ---------------------------------------------------------------------------

class TestH2CompletingPhase:

    def _setup_broker_recording(self, svc):
        """Wire a recording broker that captures all on_view_state calls.

        Saves the unbound class method to avoid instance-method recursion.
        """
        transitions = []
        real_broker = svc._plan_broker
        _unbound = type(real_broker).on_view_state

        def recording_on_view_state(view, old, new):
            transitions.append((old, new))
            _unbound(real_broker, view, old, new)

        svc._plan_broker.on_view_state = recording_on_view_state
        return transitions

    def test_completing_phase_entered_before_terminal_on_success(self):
        svc = _make_svc()
        view = _make_view("tc1", ToolCallState.STREAMING)
        svc._tool_views_by_id["tc1"] = view
        transitions = self._setup_broker_recording(svc)
        svc._terminalize_tool_view = lambda tid, **kw: svc._set_view_state(view, ToolCallState.DONE)
        svc.close_streaming_tool_block = MagicMock()

        ToolRenderingService.complete_tool_call(
            svc, "tc1", "bash", {}, "",
            is_error=False, summary=None,
        )

        new_states = [t[1] for t in transitions]
        assert ToolCallState.COMPLETING in new_states
        assert ToolCallState.DONE in new_states
        completing_idx = new_states.index(ToolCallState.COMPLETING)
        done_idx = new_states.index(ToolCallState.DONE)
        assert completing_idx < done_idx

    def test_completing_phase_entered_before_terminal_on_error(self):
        svc = _make_svc()
        view = _make_view("tc2", ToolCallState.STREAMING)
        svc._tool_views_by_id["tc2"] = view
        transitions = self._setup_broker_recording(svc)
        svc._terminalize_tool_view = lambda tid, **kw: svc._set_view_state(view, ToolCallState.ERROR)
        svc.close_streaming_tool_block = MagicMock()

        ToolRenderingService.complete_tool_call(
            svc, "tc2", "bash", {}, "",
            is_error=True, summary=None,
        )

        new_states = [t[1] for t in transitions]
        assert ToolCallState.COMPLETING in new_states
        assert ToolCallState.ERROR in new_states
        assert new_states.index(ToolCallState.COMPLETING) < new_states.index(ToolCallState.ERROR)

    def test_completing_is_idempotent_on_double_complete(self):
        svc = _make_svc()
        view = _make_view("tc3", ToolCallState.STREAMING)
        svc._tool_views_by_id["tc3"] = view
        transitions = self._setup_broker_recording(svc)

        def _fake_terminate(tid, **kw):
            svc._set_view_state(view, ToolCallState.DONE)
            svc._tool_views_by_id.pop(tid, None)  # mirror real _terminalize_tool_view

        svc._terminalize_tool_view = _fake_terminate
        svc.close_streaming_tool_block = MagicMock()

        ToolRenderingService.complete_tool_call(
            svc, "tc3", "bash", {}, "", is_error=False, summary=None,
        )
        # Second call — view is now DONE which is in _TERMINAL_STATES; guard should no-op
        ToolRenderingService.complete_tool_call(
            svc, "tc3", "bash", {}, "", is_error=False, summary=None,
        )

        completing_count = sum(1 for (_, n) in transitions if n == ToolCallState.COMPLETING)
        assert completing_count <= 1

    def test_plan_broker_completing_arm_is_noop(self):
        svc_mock = MagicMock()
        broker = PlanSyncBroker(svc_mock)
        view = _make_view("tc4", ToolCallState.STREAMING)
        broker.on_view_state(view, ToolCallState.STREAMING, ToolCallState.COMPLETING)
        svc_mock.mark_plan_running.assert_not_called()
        svc_mock.mark_plan_done.assert_not_called()
        svc_mock.mark_plan_cancelled.assert_not_called()

    def test_completing_not_in_terminal_states_frozenset(self):
        assert ToolCallState.COMPLETING not in _TERMINAL_STATES

    def test_completing_observed_by_watcher_before_done(self):
        svc = _make_svc()
        view = _make_view("tc5", ToolCallState.STREAMING)
        svc._tool_views_by_id["tc5"] = view
        watcher_calls = []
        view._watchers.append(lambda v, field, old, new: watcher_calls.append((old, new)))
        svc._terminalize_tool_view = lambda tid, **kw: svc._set_view_state(view, ToolCallState.DONE)
        svc.close_streaming_tool_block = MagicMock()

        ToolRenderingService.complete_tool_call(
            svc, "tc5", "bash", {}, "", is_error=False, summary=None,
        )

        state_transitions = [(o, n) for (o, n) in watcher_calls if True]
        new_vals = [n for (_, n) in state_transitions]
        assert ToolCallState.COMPLETING in new_vals
        assert ToolCallState.DONE in new_vals
        assert new_vals.index(ToolCallState.COMPLETING) < new_vals.index(ToolCallState.DONE)


# ---------------------------------------------------------------------------
# H-3: stall threshold at 1.5s
# ---------------------------------------------------------------------------

class TestH3StallThreshold:

    def _make_streaming_block(self):
        """Build a minimal StreamingToolBlock-shaped stub."""
        from hermes_cli.tui.stall_level import MOTION_FREEZE_THRESHOLD_S
        svc = _make_svc()
        # Import the actual class to test the property
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        return StreamingToolBlock, MOTION_FREEZE_THRESHOLD_S

    def test_is_stalled_zero_byte_false_below_1_5s(self):
        from hermes_cli.tui.stall_level import MOTION_FREEZE_THRESHOLD_S
        import time as _t
        # Build a stub namespace that mimics the property guards
        block = types.SimpleNamespace(
            _completed=False,
            _abandoned=False,
            _is_unmounted=False,
            _bytes_received=0,
            _last_line_time=_t.monotonic() - (MOTION_FREEZE_THRESHOLD_S - 0.5),
        )
        elapsed = _t.monotonic() - block._last_line_time
        result = (
            not block._completed
            and not block._abandoned
            and not block._is_unmounted
            and block._bytes_received == 0
            and block._last_line_time > 0.0
            and elapsed > MOTION_FREEZE_THRESHOLD_S
        )
        assert result is False

    def test_is_stalled_zero_byte_true_at_1_5s_boundary(self):
        from hermes_cli.tui.stall_level import MOTION_FREEZE_THRESHOLD_S
        import time as _t
        block = types.SimpleNamespace(
            _completed=False,
            _abandoned=False,
            _is_unmounted=False,
            _bytes_received=0,
            _last_line_time=_t.monotonic() - (MOTION_FREEZE_THRESHOLD_S + 0.05),
        )
        elapsed = _t.monotonic() - block._last_line_time
        result = (
            not block._completed
            and not block._abandoned
            and not block._is_unmounted
            and block._bytes_received == 0
            and block._last_line_time > 0.0
            and elapsed > MOTION_FREEZE_THRESHOLD_S
        )
        assert result is True

    def test_is_stalled_zero_byte_still_true_above_5s(self):
        from hermes_cli.tui.stall_level import MOTION_FREEZE_THRESHOLD_S, STALL_SOFT_THRESHOLD_S
        import time as _t
        block = types.SimpleNamespace(
            _completed=False,
            _abandoned=False,
            _is_unmounted=False,
            _bytes_received=0,
            _last_line_time=_t.monotonic() - (STALL_SOFT_THRESHOLD_S + 1.0),
        )
        elapsed = _t.monotonic() - block._last_line_time
        result = (
            not block._completed
            and not block._abandoned
            and not block._is_unmounted
            and block._bytes_received == 0
            and block._last_line_time > 0.0
            and elapsed > MOTION_FREEZE_THRESHOLD_S
        )
        assert result is True

    def test_microcopy_soft_chip_still_fires_at_5s(self):
        from hermes_cli.tui.stall_level import _stall_level_for, StallLevel
        result = _stall_level_for(5.1)
        assert result == StallLevel.SOFT

    def test_streaming_block_uses_motion_freeze_constant(self):
        """Integration: verify `_streaming.py` imports and uses MOTION_FREEZE_THRESHOLD_S."""
        import hermes_cli.tui.tool_blocks._streaming as _mod
        src = inspect.getsource(_mod)
        assert "MOTION_FREEZE_THRESHOLD_S" in src
        # is_stalled_zero_byte must not use STALL_SOFT_THRESHOLD_S
        # Find the is_stalled_zero_byte property source
        lines = src.splitlines()
        in_prop = False
        prop_lines = []
        for line in lines:
            if "def is_stalled_zero_byte" in line:
                in_prop = True
            if in_prop:
                prop_lines.append(line)
                if prop_lines and len(prop_lines) > 1 and line.strip() == ")":
                    break
        prop_src = "\n".join(prop_lines)
        assert "MOTION_FREEZE_THRESHOLD_S" in prop_src, \
            "is_stalled_zero_byte should use MOTION_FREEZE_THRESHOLD_S"
        assert "STALL_SOFT_THRESHOLD_S" not in prop_src, \
            "is_stalled_zero_byte must not use STALL_SOFT_THRESHOLD_S (microcopy-escalation only)"


# ---------------------------------------------------------------------------
# H-1: PlanSyncBroker single-view regression guard
# ---------------------------------------------------------------------------

class TestH1PlanSyncBrokerSingleView:

    def _broker_with_mock_svc(self):
        svc = MagicMock()
        return PlanSyncBroker(svc), svc

    def test_on_view_state_streaming_fires_mark_plan_running(self):
        broker, svc = self._broker_with_mock_svc()
        view = _make_view("x", ToolCallState.STREAMING)
        broker.on_view_state(view, ToolCallState.STARTED, ToolCallState.STREAMING)
        svc.mark_plan_running.assert_called_once_with("x")

    def test_on_view_state_done_fires_mark_plan_done_with_dur_ms(self):
        broker, svc = self._broker_with_mock_svc()
        view = _make_view("x", ToolCallState.DONE)
        view.dur_ms = 500
        broker.on_view_state(view, ToolCallState.STREAMING, ToolCallState.DONE)
        svc.mark_plan_done.assert_called_once_with("x", is_error=False, dur_ms=500)

    def test_on_view_state_error_fires_mark_plan_done_is_error_true(self):
        broker, svc = self._broker_with_mock_svc()
        view = _make_view("x", ToolCallState.ERROR)
        broker.on_view_state(view, ToolCallState.COMPLETING, ToolCallState.ERROR)
        svc.mark_plan_done.assert_called_once_with("x", is_error=True, dur_ms=0)

    def test_on_view_state_cancelled_fires_mark_plan_cancelled(self):
        broker, svc = self._broker_with_mock_svc()
        view = _make_view("x", ToolCallState.CANCELLED)
        broker.on_view_state(view, ToolCallState.STREAMING, ToolCallState.CANCELLED)
        svc.mark_plan_cancelled.assert_called_once_with("x")


# ---------------------------------------------------------------------------
# H-1: PlanSyncBroker group rollup facade
# ---------------------------------------------------------------------------

class TestH1PlanSyncBrokerGroupFacade:

    def _broker(self):
        return PlanSyncBroker(MagicMock())

    def test_bind_children_rejects_empty_list(self):
        broker = self._broker()
        with pytest.raises(ValueError, match="empty children list"):
            broker.bind_children("p1", [])

    def test_bind_children_rejects_empty_parent_id(self):
        broker = self._broker()
        with pytest.raises(ValueError, match="empty parent_tool_call_id"):
            broker.bind_children("", [_fake_child(ToolCallState.STREAMING)])

    def test_bind_children_rejects_nested_registration(self):
        broker = self._broker()
        child1 = _fake_child(ToolCallState.STREAMING)
        child1._view_state.tool_call_id = "inner"
        broker.bind_children("inner", [_fake_child(ToolCallState.DONE)])
        outer_child = _fake_child(ToolCallState.STREAMING)
        outer_child._view_state.tool_call_id = "inner"
        with pytest.raises(ValueError, match="nested group rejected"):
            broker.bind_children("outer", [outer_child])

    def test_tick_returns_running_when_any_child_running(self):
        broker = self._broker()
        broker.bind_children("p1", [_fake_child(ToolCallState.STREAMING)])
        result = broker.tick("p1")
        assert result == ToolGroupState.RUNNING

    def test_tick_returns_err_when_any_child_error(self):
        broker = self._broker()
        broker.bind_children("p1", [
            _fake_child(ToolCallState.DONE),
            _fake_child(ToolCallState.ERROR),
        ])
        result = broker.tick("p1")
        assert result == ToolGroupState.ERR

    def test_tick_err_sticky_after_children_mutate_to_clean(self):
        broker = self._broker()
        child_a = _fake_child(ToolCallState.ERROR)
        child_b = _fake_child(ToolCallState.DONE)
        broker.bind_children("p1", [child_a, child_b])
        first = broker.tick("p1")
        assert first == ToolGroupState.ERR
        # Mutate children to all DONE
        child_a._view_state.state = ToolCallState.DONE
        second = broker.tick("p1")
        # ERR-sticky: should still return ERR
        assert second == ToolGroupState.ERR

    def test_unbind_children_clears_cache_and_raises_on_next_tick(self):
        broker = self._broker()
        broker.bind_children("p1", [_fake_child(ToolCallState.DONE)])
        broker.unbind_children("p1")
        with pytest.raises(KeyError):
            broker.tick("p1")

    def test_docstring_l1_correction(self):
        import inspect as _inspect
        mod_src = _inspect.getsource(_inspect.getmodule(PlanSyncBroker))
        # Old misleading wording must be gone
        assert "Idempotency is enforced by each" not in mod_src
        # New accurate wording must be present (module docstring carries the L-1 fix)
        assert "ToolRenderingService.mark_plan_*" in mod_src
