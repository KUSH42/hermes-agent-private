"""Tests for AUD2-ST streaming/tools fixes.

Covers H-ST-1..3, M-ST-1..15, L-ST-1..6.

Test layout:
    TestHST1MainThreadGuard     — H-ST-1: worker raises, main thread ok (2)
    TestHST2OrphanDrop          — H-ST-2: orphan drops+logs, tracked passes F-1 (2)
    TestHST3TurnAbortMarshall   — H-ST-3: threadsafe marshal (2)
    TestMSTToolsServiceLeaks    — M-ST-2..3, M-ST-6..8, L-ST-1 (8)
    TestMSTFeedbackChokepoints  — M-ST-4, M-ST-9 (3)
    TestMSTResponseFlow         — M-ST-1 ISPD-1 (3)
    TestMSTMicrocopy            — M-ST-5, M-ST-13 (3)
    TestMSTSmallFixes           — M-ST-10..12, M-ST-14..15 (6)
    TestLSTPolish               — L-ST-1..6 (6)
"""
from __future__ import annotations

import inspect
import threading
import time
import weakref
from collections import deque
from typing import Any
from unittest.mock import MagicMock, PropertyMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_mock_app(**kwargs):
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
    for k, v in kwargs.items():
        setattr(app, k, v)
    return app


def _make_service(app=None, **app_kwargs):
    from hermes_cli.tui.services.tools import ToolRenderingService
    if app is None:
        app = _make_mock_app(**app_kwargs)
    svc = ToolRenderingService.__new__(ToolRenderingService)
    svc.app = app
    svc._streaming_map = {}
    svc._turn_tool_calls = {}
    svc._agent_stack = []
    svc._subagent_panels = {}
    svc._nested_child_panels_by_tool_call_id = {}
    svc._open_tool_count = 0
    svc._tool_views_by_id = {}
    svc._tool_views_by_gen_index = {}
    svc._pending_gen_by_name = {}
    svc._tool_views_history_by_id = {}
    svc._pending_gen_arg_deltas = {}
    svc._state_lock = threading.Lock()
    from hermes_cli.tui.services.plan_sync import PlanSyncBroker
    svc._plan_broker = PlanSyncBroker(svc)
    return svc


def _make_view(tool_call_id="tcid-1", state=None):
    from hermes_cli.tui.services.tools import ToolCallViewState, ToolCallState
    v = ToolCallViewState.__new__(ToolCallViewState)
    v.tool_call_id = tool_call_id
    v.state = state or ToolCallState.STARTED
    v.gen_index = None
    v.block = MagicMock()
    v.panel = MagicMock()
    v.kind = None
    v.density = None
    v.error_category = None
    v.user_kind_override = None
    v.tool_name = "test_tool"
    v.label = "test"
    v.category = "unknown"
    v.depth = 0
    v.parent_tool_call_id = None
    v.start_s = 0.0
    v.args = {}
    # Required by set_axis — watcher list
    v._watchers = []
    v._in_set_axis = False
    return v


# ---------------------------------------------------------------------------
# H-ST-1: _set_view_state main-thread guard
# ---------------------------------------------------------------------------

class TestHST1MainThreadGuard:
    """H-ST-1: _set_view_state must be called only from the main thread."""

    def test_h_st_1_worker_thread_call_raises(self):
        """Calling _set_view_state from a worker thread must raise RuntimeError.

        WHY: widget mutations (set_block_state, set_timer, flash) are scheduled
        from _set_view_state; off-loop calls race with the Textual event loop.
        """
        from hermes_cli.tui.services.tools import ToolCallState
        svc = _make_service()
        view = _make_view()
        svc._tool_views_by_id[view.tool_call_id] = view

        errors = []
        def _worker():
            try:
                svc._set_view_state(view, ToolCallState.STREAMING)
            except RuntimeError as e:
                errors.append(e)

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2.0)
        assert len(errors) == 1
        assert "main thread" in str(errors[0])

    def test_h_st_1_main_thread_call_runs_set_block_state(self):
        """Calling _set_view_state from the main thread invokes block.set_block_state.

        WHY: on success the block's visual state must be updated synchronously
        while the event loop is running.
        """
        from hermes_cli.tui.services.tools import ToolCallState
        svc = _make_service()
        view = _make_view()
        block = MagicMock()
        view.block = block
        svc._tool_views_by_id[view.tool_call_id] = view
        svc._plan_broker = None  # skip broker

        # Main thread — must not raise
        svc._set_view_state(view, ToolCallState.STREAMING)
        block.set_block_state.assert_called_once_with(ToolCallState.STREAMING)


# ---------------------------------------------------------------------------
# H-ST-2: append_tool_output orphan guard
# ---------------------------------------------------------------------------

class TestHST2OrphanDrop:
    """H-ST-2: orphan tool_call_ids must be dropped, not passed to append_streaming_line."""

    def test_h_st_2_orphan_drops_and_logs(self, caplog):
        """Orphan tool_call_id triggers debug log and skips append_streaming_line.

        WHY: without the early return, the line is appended to an untracked block,
        bypassing F-1 phase enforcement.
        """
        import logging
        svc = _make_service()
        svc.append_streaming_line = MagicMock()

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tools"):
            svc.append_tool_output("unregistered-id", "some line")

        svc.append_streaming_line.assert_not_called()
        assert any("orphan" in r.message for r in caplog.records)

    def test_h_st_2_tracked_id_passes_through_f1(self):
        """Registered view in STARTED state triggers STREAMING transition and append.

        WHY: F-1 phase gate (STARTED→STREAMING on first line) must fire for tracked ids.
        """
        from hermes_cli.tui.services.tools import ToolCallState
        svc = _make_service()
        view = _make_view(state=ToolCallState.STARTED)
        svc._tool_views_by_id["tcid-1"] = view
        svc._set_view_state = MagicMock()
        svc.append_streaming_line = MagicMock()

        svc.append_tool_output("tcid-1", "output line")

        svc._set_view_state.assert_called_once_with(view, ToolCallState.STREAMING)
        svc.append_streaming_line.assert_called_once_with("tcid-1", "output line")


# ---------------------------------------------------------------------------
# H-ST-3: _handle_turn_abort marshalling
# ---------------------------------------------------------------------------

class TestHST3TurnAbortMarshall:
    """H-ST-3: _handle_turn_abort must use call_soon_threadsafe."""

    def _make_io_service(self, event_loop=None, queue=None):
        from hermes_cli.tui.services.io import IOService, _TURN_ABORT_SENTINEL
        app = MagicMock()
        app._event_loop = event_loop or MagicMock()
        app._output_queue = queue or MagicMock()
        app._stream_ingress = None  # legacy queue path; ingress/transcript paths do not use call_soon_threadsafe
        app._svc_transcript = None
        svc = IOService.__new__(IOService)
        svc.app = app
        return svc, app

    def test_h_st_3_uses_call_soon_threadsafe_from_worker(self):
        """_handle_turn_abort calls call_soon_threadsafe with the sentinel.

        WHY: asyncio.Queue.put_nowait from a worker thread won't wake the selector;
        using call_soon_threadsafe is the correct cross-thread scheduling path.
        """
        from hermes_cli.tui.services.io import _TURN_ABORT_SENTINEL
        svc, app = self._make_io_service()

        svc._handle_turn_abort()

        app._event_loop.call_soon_threadsafe.assert_called_once_with(
            app._output_queue.put_nowait, _TURN_ABORT_SENTINEL
        )

    def test_h_st_3_event_loop_none_no_op(self):
        """_handle_turn_abort is a no-op when _event_loop is None.

        WHY: the service must not crash during teardown when the event loop
        is already gone; sentinel drop is acceptable in that state.
        """
        svc, app = self._make_io_service()
        app._event_loop = None

        # Should not raise
        svc._handle_turn_abort()
        app._event_loop = None  # still None
        # No call_soon_threadsafe possible since loop is None; assert not called
        # (MagicMock call was on the original mock, now replaced with None)


# ---------------------------------------------------------------------------
# M-ST-2..3, M-ST-6..8, L-ST-1: ToolRenderingService leaks and logging
# ---------------------------------------------------------------------------

class TestMSTToolsServiceLeaks:
    """Covers M-ST-2 (arg-delta leak), M-ST-3 (turn-state leak),
    M-ST-6 (double flash), M-ST-7 (recursion context), M-ST-8 (orphan plan),
    and L-ST-1 (recursion severity).
    """

    # M-ST-2
    def test_m_st_2_cancel_drains_pending_arg_deltas(self):
        """cancel_tool_call drains _pending_gen_arg_deltas for the cancelled gen.

        WHY: buffered deltas for cancelled gens are otherwise retained for the
        service lifetime, growing unboundedly across tool calls.
        """
        svc = _make_service()
        gen_index = 42
        svc._pending_gen_arg_deltas[gen_index] = [("delta", "accum")]
        svc._tool_views_by_gen_index[gen_index] = MagicMock()

        svc.cancel_tool_call(gen_index=gen_index)

        assert gen_index not in svc._pending_gen_arg_deltas

    # M-ST-3
    def test_m_st_3_turn_end_clears_turn_tool_calls(self):
        """lc_clear_turn_state empties _turn_tool_calls.

        WHY: _turn_tool_calls grows across turns and is never GC'd without
        the lifecycle hook.
        """
        svc = _make_service()
        svc._turn_tool_calls["a"] = MagicMock()
        svc._turn_tool_calls["b"] = MagicMock()

        svc.lc_clear_turn_state()

        assert len(svc._turn_tool_calls) == 0

    def test_m_st_3_prune_leaves_live_panels(self):
        """lc_clear_turn_state keeps panels for live tool_call_ids, prunes stale.

        WHY: _subagent_panels holds references; stale entries after turn end
        prevent GC of unmounted widget trees.
        """
        svc = _make_service()
        live_view = _make_view(tool_call_id="live-id")
        svc._tool_views_by_id["live-id"] = live_view
        svc._subagent_panels["live-id"] = MagicMock()
        svc._subagent_panels["stale-id"] = MagicMock()

        svc.lc_clear_turn_state()

        assert "live-id" in svc._subagent_panels
        assert "stale-id" not in svc._subagent_panels

    # M-ST-6
    def test_m_st_6_single_flash_on_preempt(self):
        """start_tool_call fires exactly one flash ('↩ replaced') on preemption.

        WHY: the second 'preempted' flash immediately preempts the first
        before the user can read the '↩ replaced' message.
        """
        from hermes_cli.tui.services.tools import ToolCallState
        svc = _make_service()
        # Pre-populate a live view so preemption path triggers
        existing_view = _make_view(tool_call_id="tcid-preempt", state=ToolCallState.STARTED)
        existing_view.panel = MagicMock()
        svc._tool_views_by_id["tcid-preempt"] = existing_view
        svc.app.feedback = MagicMock()
        svc.app.feedback.flash = MagicMock()
        svc._terminalize_tool_view = MagicMock()
        svc._pop_pending_gen_for = MagicMock(return_value=None)
        svc._get_output_panel = MagicMock(return_value=None)
        svc._compute_parent_depth = MagicMock(return_value=(None, 0))
        svc._make_view_category = MagicMock(return_value="unknown")

        try:
            svc.start_tool_call("tcid-preempt", "test_tool", {})
        except Exception:
            pass  # block mounting may fail without a real app; we only check terminalize

        # Flash now lives inside _terminalize_tool_view (M-TB-7 single source).
        # Verify that _terminalize_tool_view was called with REMOVED state (which
        # triggers the "↩ replaced" flash) and that start_tool_call doesn't fire
        # a second flash directly.
        svc._terminalize_tool_view.assert_called_once()
        call_kwargs = svc._terminalize_tool_view.call_args.kwargs
        assert call_kwargs.get("terminal_state") == ToolCallState.REMOVED, (
            f"Expected REMOVED terminal_state; got {call_kwargs}"
        )
        # No direct flash from start_tool_call itself
        assert svc.app.feedback.flash.call_count == 0, (
            f"start_tool_call must not flash directly (delegates to _terminalize_tool_view); "
            f"got {svc.app.feedback.flash.call_args_list}"
        )

    # M-ST-7 + L-ST-1 (same site)
    def test_m_st_7_logs_caller_context(self, caplog):
        """Recursive _set_view_state logs tool_call_id and current state.

        WHY: without caller context, debugging recursive-entry in production
        is impossible; the log record must identify which view triggered it.
        """
        import logging
        from hermes_cli.tui.services.tools import ToolCallState, _set_view_state_local
        svc = _make_service()
        view = _make_view(state=ToolCallState.STARTED)
        svc._plan_broker = None

        # Simulate reentrant call by setting depth >= 1
        _set_view_state_local.depth = 1
        try:
            with caplog.at_level(logging.ERROR, logger="hermes_cli.tui.services.tools"):
                svc._set_view_state(view, ToolCallState.STREAMING)
        finally:
            _set_view_state_local.depth = 0

        error_records = [r for r in caplog.records if r.levelno == logging.ERROR]
        assert len(error_records) >= 1
        assert view.tool_call_id in error_records[0].message

    def test_l_st_1_recursion_logs_error(self, caplog):
        """Recursive entry logs at ERROR level (not WARNING).

        WHY: recursive _set_view_state is an invariant violation; WARNING
        is too weak for a contract breach that corrupts tool-call state.
        """
        import logging
        from hermes_cli.tui.services.tools import ToolCallState, _set_view_state_local
        svc = _make_service()
        view = _make_view(state=ToolCallState.STARTED)
        svc._plan_broker = None

        _set_view_state_local.depth = 1
        try:
            with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tools"):
                svc._set_view_state(view, ToolCallState.STREAMING)
        finally:
            _set_view_state_local.depth = 0

        # Must log at ERROR, not WARNING
        assert any(r.levelno == logging.ERROR for r in caplog.records)
        assert not any(r.levelno == logging.WARNING and "recursive" in r.message for r in caplog.records)

    # M-ST-8
    def _fake_plan_call(self, tool_call_id, state):
        from hermes_cli.tui.plan_types import PlannedCall, PlanState
        return PlannedCall(
            tool_call_id=tool_call_id,
            tool_name="test",
            label="test",
            category="unknown",
            args_preview="",
            state=state,
            started_at=None,
            ended_at=None,
            parent_tool_call_id=None,
            depth=0,
        )

    def test_m_st_8_orphan_running_logs_debug(self, caplog):
        """mark_plan_running logs DEBUG when tool_call_id not in plan rows.

        WHY: silent no-op made it impossible to distinguish "plan transition
        happened" from "id was not in the plan at all".
        """
        import logging
        svc = _make_service()
        svc.app.planned_calls = []

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tools"):
            svc.mark_plan_running("nonexistent-id")

        assert any("not in plan rows" in r.message for r in caplog.records)

    def test_m_st_8_orphan_done_logs_debug(self, caplog):
        """mark_plan_done logs DEBUG when tool_call_id not in plan rows."""
        import logging
        svc = _make_service()
        svc.app.planned_calls = []

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tools"):
            svc.mark_plan_done("nonexistent-id", is_error=False, dur_ms=0)

        assert any("not in plan rows" in r.message for r in caplog.records)

    def test_m_st_8_orphan_cancelled_logs_debug(self, caplog):
        """mark_plan_cancelled logs DEBUG when tool_call_id not in plan rows."""
        import logging
        svc = _make_service()
        svc.app.planned_calls = []

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tools"):
            svc.mark_plan_cancelled("nonexistent-id")

        assert any("not in plan rows" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# M-ST-4, M-ST-9: FeedbackService chokepoints
# ---------------------------------------------------------------------------

class TestMSTFeedbackChokepoints:
    """M-ST-4 prune gate, M-ST-9 priority bypass."""

    def _make_feedback(self):
        from hermes_cli.tui.services.feedback import FeedbackService

        class FakeScheduler:
            def after(self, delay, fn):
                return MagicMock()

        svc = FeedbackService(FakeScheduler())
        return svc

    def test_m_st_4_prune_runs_every_16th_call(self):
        """Dead channels are pruned on every 16th flash() call, not every call.

        WHY: per-call O(N) prune is expensive at high flash rates; gating
        reduces overhead while still reclaiming GC'd channel refs.
        """
        from hermes_cli.tui.services.feedback import ChannelAdapter, NORMAL

        svc = self._make_feedback()

        # object() doesn't support weakref; use a simple class instance
        class Dummy:
            pass

        dead_obj = Dummy()
        dead_ref = weakref.ref(dead_obj)

        class DeadAdapter(ChannelAdapter):
            def apply(self, state):
                pass
            def restore(self):
                pass

        adapter = DeadAdapter()
        svc.register_channel("dead-ch", adapter)

        # Force the widget_ref to point to a dead ref
        from hermes_cli.tui.services.feedback import _ChannelRecord
        svc._channels["dead-ch"] = _ChannelRecord(
            adapter=adapter, lifecycle_aware=False, widget_ref=dead_ref
        )
        del dead_obj  # let ref go dead

        class OkAdapter(ChannelAdapter):
            def apply(self, state):
                from hermes_cli.tui.services.feedback import FlashState
                pass
            def restore(self):
                pass
            @property
            def widget(self):
                return None

        svc.register_channel("ok-ch", OkAdapter())

        # Call flash 15 times on ok-ch — dead channel should still be there
        for _ in range(15):
            try:
                svc.flash("ok-ch", "msg", priority=NORMAL)
            except Exception:
                pass

        assert "dead-ch" in svc._channels, "Dead channel pruned too early (before 16th call)"

        # 16th call — should prune
        try:
            svc.flash("ok-ch", "msg", priority=NORMAL)
        except Exception:
            pass

        assert "dead-ch" not in svc._channels, "Dead channel not pruned on 16th call"

    def test_m_st_9_error_bypasses_settled(self):
        """priority=ERROR flashes bypass settled-suppression.

        WHY: error-severity messages must reach the user even when a block
        is in settled (finalised) state; suppressing errors silently loses
        critical information.
        """
        from hermes_cli.tui.services.feedback import (
            FeedbackService, ChannelAdapter, FlashState, ERROR, NORMAL,
            SettledAware,
        )

        svc = self._make_feedback()

        class SettledWidget:
            def is_settled(self) -> bool:
                return True

        settled = SettledWidget()

        class SettledAdapter(ChannelAdapter):
            @property
            def widget(self):
                return settled
            def apply(self, state):
                pass
            def restore(self):
                pass

        svc.register_channel("settled-ch", SettledAdapter())
        handle = svc.flash("settled-ch", "error!", priority=ERROR)
        assert handle.displayed is True

    def test_m_st_9_warn_suppressed_on_settled(self):
        """priority=WARN is suppressed on a settled block.

        WHY: WARN priority is below ERROR threshold; incidental flashes
        at WARN on settled blocks should remain suppressed (FS-3 contract).
        """
        from hermes_cli.tui.services.feedback import (
            FeedbackService, ChannelAdapter, WARN,
        )

        svc = self._make_feedback()

        class SettledWidget:
            def is_settled(self) -> bool:
                return True

        settled = SettledWidget()

        class SettledAdapter(ChannelAdapter):
            @property
            def widget(self):
                return settled
            def apply(self, state):
                pass
            def restore(self):
                pass

        svc.register_channel("settled2-ch", SettledAdapter())
        handle = svc.flash("settled2-ch", "warn msg", priority=WARN)
        assert handle.displayed is False


# ---------------------------------------------------------------------------
# M-ST-1: ISPD-1 centralised in commit_paragraph
# ---------------------------------------------------------------------------

class TestMSTResponseFlow:
    """M-ST-1: ISPD-1 fires via commit_paragraph for prose, inline, not rewrite_append."""

    def _make_engine(self):
        from hermes_cli.tui.response_flow import ResponseFlowEngine
        engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
        engine._log_texts = []
        engine._log_plains = []
        engine._logical_index = 0
        engine._last_prose_idx = None
        engine._dup_body_ring = {}
        engine._dup_body_ring_maxlen = 64
        engine._scp2_passthrough_norm = None
        engine._DUP_TRACE_ENABLED = False
        engine._hr_logical_indices = set()
        prose_log = MagicMock()
        # _apply_write_to_log compares scroll_offset.y < max_scroll_y;
        # give them concrete int values to avoid TypeError.
        from types import SimpleNamespace
        prose_log.scroll_offset = SimpleNamespace(y=0)
        prose_log.max_scroll_y = 0
        engine._prose_log = prose_log
        engine._injecting_section_blank = False
        return engine

    def test_m_st_1_ispd1_fires_prose_path(self):
        """Trailing-emoji dup via prose path returns False from commit_paragraph.

        WHY: ISPD-1 must catch re-emits where one side has a trailing emoji;
        the centralised check ensures all prose paths are covered.
        """
        from rich.text import Text
        engine = self._make_engine()

        plain_no_emoji = "Hello world"
        engine._log_plains.append(plain_no_emoji)
        engine._log_texts.append(Text(plain_no_emoji))
        engine._logical_index = 1

        # Second commit has trailing emoji — normalises to same as first
        plain_with_emoji = "Hello world 🎉"
        result = engine.commit_paragraph(Text(plain_with_emoji), plain_with_emoji, kind="prose")
        assert result is False, "ISPD-1 should reject trailing-emoji dup via prose path"

    def test_m_st_1_ispd1_fires_inline_path(self):
        """Trailing-emoji dup via inline path returns False from commit_paragraph.

        WHY: ISPD-1 must also cover inline commits (not just prose).
        """
        from rich.text import Text
        engine = self._make_engine()

        plain_no_emoji = "Some content"
        engine._log_plains.append(plain_no_emoji)
        engine._log_texts.append(Text(plain_no_emoji))
        engine._logical_index = 1

        plain_with_emoji = "Some content ✅"
        result = engine.commit_paragraph(Text(plain_with_emoji), plain_with_emoji, kind="inline")
        assert result is False, "ISPD-1 should reject trailing-emoji dup via inline path"

    def test_m_st_1_rewrite_append_not_affected(self):
        """kind='rewrite_append' bypasses ISPD-1; both writes land.

        WHY: rewrite paths intentionally re-emit normalised text; ISPD-1
        must not interfere with scrolled-up rewrite commits.
        """
        from rich.text import Text
        engine = self._make_engine()

        plain_no_emoji = "Rewrite base"
        engine._log_plains.append(plain_no_emoji)
        engine._log_texts.append(Text(plain_no_emoji))
        engine._logical_index = 1

        plain_with_emoji = "Rewrite base 🎉"
        write_fn_called = []

        def write_fn(rt, p):
            write_fn_called.append(p)
            return None  # None treated as True

        result = engine.commit_paragraph(
            Text(plain_with_emoji), plain_with_emoji,
            kind="rewrite_append", write_fn=write_fn,
        )
        assert result is True, "rewrite_append should return True regardless of emoji match"
        assert plain_with_emoji in write_fn_called


# ---------------------------------------------------------------------------
# M-ST-5, M-ST-13: microcopy
# ---------------------------------------------------------------------------

class TestMSTMicrocopy:
    """M-ST-5 VISION branch, M-ST-13 narrow-terminal shimmer skip."""

    def _make_spec(self, category_name):
        from hermes_cli.tui.tool_category import ToolCategory, ToolSpec
        cat = getattr(ToolCategory, category_name)
        spec = MagicMock()
        spec.category = cat
        spec.name = "test_tool"
        spec.primary_result = "lines"
        spec.provenance = None
        return spec

    def _make_state(self):
        from hermes_cli.tui.streaming_microcopy import StreamingState
        state = StreamingState(
            elapsed_s=1.0,
            lines_received=5,
            bytes_received=100,
            rate_bps=None,
            matches_so_far=None,
            last_status=None,
        )
        return state

    def test_m_st_5_vision_produces_nonempty_text(self):
        """ToolCategory.VISION returns non-empty microcopy.

        WHY: without the VISION branch, all vision tools fell through to the
        warning log + empty Text return, producing blank microcopy.
        """
        from hermes_cli.tui.streaming_microcopy import microcopy_line
        spec = self._make_spec("VISION")
        state = self._make_state()
        result = microcopy_line(spec, state)
        assert result.plain.strip() != "", "VISION microcopy must be non-empty"

    def test_m_st_5_unknown_category_raises(self):
        """Unhandled ToolCategory value triggers assert_exhaustive (AssertionError).

        WHY: future new ToolCategory members that forget a microcopy branch
        must fail loudly at runtime rather than producing silent empty Text.
        """
        from hermes_cli.tui.streaming_microcopy import microcopy_line
        spec = MagicMock()
        spec.category = "not-a-real-category"  # not a ToolCategory member
        spec.name = "fake"
        state = self._make_state()
        with pytest.raises(AssertionError):
            microcopy_line(spec, state)

    def test_m_st_13_narrow_skips_shimmer(self):
        """On narrow terminals, _thinking_shimmer is called at most once (probe only).

        WHY: computing the full shimmer only to discard it when it's too wide
        wastes CPU; probing first avoids the wasted computation.
        """
        from hermes_cli.tui.streaming_microcopy import microcopy_line
        spec = self._make_spec("AGENT")
        state = self._make_state()

        call_count = []
        original_shimmer = None

        import hermes_cli.tui.streaming_microcopy as _sm

        original = _sm._thinking_shimmer

        def counting_shimmer(*args, **kwargs):
            call_count.append(1)
            return original(*args, **kwargs)

        with patch.object(_sm, "_thinking_shimmer", side_effect=counting_shimmer):
            result = microcopy_line(spec, state, reduced_motion=False, width=10)

        # At narrow width=10, shimmer probe fires and detects it's too wide;
        # the actual full shimmer must NOT be called (probe uses elapsed=0.0).
        # Total calls: 1 (probe only) or 0 if shimmer is empty; never 2.
        assert len(call_count) <= 1, (
            f"Expected at most 1 shimmer call (probe only) on narrow terminal, got {len(call_count)}"
        )


# ---------------------------------------------------------------------------
# M-ST-10..12, M-ST-14..15: small independent fixes
# ---------------------------------------------------------------------------

class TestMSTSmallFixes:
    """M-ST-10 duration, M-ST-11 gauge, M-ST-12 write_fn, M-ST-14 constant, M-ST-15 comment."""

    def test_m_st_10_uses_caller_duration(self):
        """complete() uses caller-provided duration when non-empty.

        WHY: server-reported elapsed differs from monotonic local elapsed;
        if callers provide a pre-formatted duration it must not be silently discarded.
        """
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        block = StreamingToolBlock.__new__(StreamingToolBlock)
        block._header = MagicMock()
        block._header._duration = ""
        block._header._duration_seconds = 0.0
        block._header._elapsed_ms = 0.0
        block._stream_started_at = time.monotonic() - 5.0  # 5 seconds ago

        # complete() is large; stub out everything else
        block._completed = False
        block._stop_all_managed = MagicMock()
        block._dismiss_skeleton = MagicMock()
        block._render_timer = None
        block._duration_timer = None
        block._header._pulse_stop = MagicMock()
        block._header._streaming_phase = True
        block._header.set_error = MagicMock()
        block._flush_pending = MagicMock()
        block._tail = MagicMock()
        block._header._is_complete = False
        block._header._line_count = 0
        block._header._truncated_line_count = 0
        block._total_received = 0
        block._truncated_line_count = 0
        block._header._has_affordances = False
        block._header.refresh = MagicMock()
        block._clear_microcopy_on_complete = MagicMock()
        block._secondary_args_snapshot = ""
        block._body = MagicMock()
        block._detected_cwd = None
        block._line_err_count = 0
        block._is_unmounted = False
        block._settled = False
        block._settled_timer = None
        block._was_generated = False
        block._all_plain = []
        block._all_rich = []
        block._try_mount_media = MagicMock(return_value=False)

        # complete() calls add_class which requires Textual internals;
        # patch it to a no-op so the duration logic runs to completion.
        with patch.object(type(block), "add_class", lambda self, *a, **kw: None):
            block.complete(duration="1m 30s")

        assert block._header._duration == "1m 30s", (
            f"Expected '1m 30s' but got '{block._header._duration}'"
        )

    def test_m_st_11_inflight_gauge_increments(self):
        """_classify_with_timeout increments _pool_inflight_count while in flight.

        WHY: without the gauge, pool saturation is invisible; callers cannot
        detect that all workers are busy and classification latency is rising.
        """
        import hermes_cli.tui.services.tools as _tools_mod
        from hermes_cli.tui.services.tools import _classify_with_timeout

        inflight_during = []
        original_submit = _tools_mod._CLASSIFIER_EXECUTOR.submit

        # We'll patch submit to inspect the gauge mid-flight
        def mock_submit(fn, *args, **kwargs):
            # Read gauge immediately after submit is called
            inflight_during.append(_tools_mod._pool_inflight_count)
            return original_submit(fn, *args, **kwargs)

        with patch.object(_tools_mod._CLASSIFIER_EXECUTOR, "submit", side_effect=mock_submit):
            try:
                _classify_with_timeout("hello world test payload")
            except Exception:
                pass  # don't care about the result

        # During submit, gauge should have been > 0
        assert inflight_during, "submit was never called"
        assert inflight_during[0] >= 1, (
            f"Expected gauge >= 1 during submit, got {inflight_during[0]}"
        )
        # After call completes, gauge should be back to 0
        assert _tools_mod._pool_inflight_count == 0

    def test_m_st_12_write_fn_false_does_not_advance(self):
        """commit_paragraph returns False when write_fn returns False for rewrite_append.

        WHY: write_fn can reject a write (dup guard); ignoring its return value
        causes state advancement even when the write was rejected.
        """
        from rich.text import Text
        from hermes_cli.tui.response_flow import ResponseFlowEngine

        engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
        engine._log_texts = []
        engine._log_plains = []
        engine._logical_index = 0
        engine._last_prose_idx = None
        engine._dup_body_ring = {}
        engine._dup_body_ring_maxlen = 64
        engine._scp2_passthrough_norm = None
        engine._DUP_TRACE_ENABLED = False
        engine._prose_log = MagicMock()
        engine._injecting_section_blank = False

        def rejecting_write_fn(rt, p):
            return False

        result = engine.commit_paragraph(
            Text("some text"), "some text",
            kind="rewrite_append",
            write_fn=rejecting_write_fn,
        )
        assert result is False, "commit_paragraph must return False when write_fn returns False"

    def test_m_st_14_worker_call_uses_call_soon_threadsafe(self):
        """write_output uses call_soon_threadsafe (not direct put_nowait).

        WHY: asyncio.Queue.put_nowait from a non-event-loop thread won't wake
        the selector; items may not be processed until the next timer tick.
        """
        from hermes_cli.tui.services.io import IOService
        app = MagicMock()
        app._event_loop = MagicMock()
        app._stream_ingress = None  # legacy queue path; ingress path bypasses call_soon_threadsafe
        app._output_queue = MagicMock()
        app._io_dropped_event = MagicMock()
        app._io_dropped_event.is_set.return_value = False
        app._io_pressure_event = MagicMock()
        app._io_pressure_event.is_set.return_value = False
        app._output_queue.qsize.return_value = 0
        app._output_queue.maxsize = 100

        svc = IOService.__new__(IOService)
        svc.app = app

        svc.write_output("hello")

        # write_output wraps put_nowait in a _put_or_drop closure so QueueFull
        # is handled on the event-loop thread (not in the calling worker).
        app._event_loop.call_soon_threadsafe.assert_called_once()
        args = app._event_loop.call_soon_threadsafe.call_args.args
        assert len(args) == 1 and callable(args[0]), (
            "call_soon_threadsafe must receive exactly one callable (_put_or_drop closure)"
        )

    def test_m_st_14_cpython_fast_path_removed(self):
        """_CPYTHON_FAST_PATH must not exist in hermes_cli.tui.app_utils.

        WHY: the dead constant was a footgun — any future change to True would
        silently re-introduce unsafe cross-thread put_nowait calls.
        """
        import hermes_cli.tui.app_utils as app_utils_mod
        assert not hasattr(app_utils_mod, "_CPYTHON_FAST_PATH"), (
            "_CPYTHON_FAST_PATH was not removed from app_utils"
        )

    def test_m_st_15_comment_present(self):
        """_flush_pending contains the Textual-timer threading safety comment.

        WHY: without the comment, the re-prepend ordering assumption is invisible;
        future readers may 'fix' it to a thread-safe pattern that breaks the design.
        """
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        src = inspect.getsource(StreamingToolBlock._flush_pending)
        assert "Textual timer fires on the event loop" in src, (
            "Safety comment missing from _flush_pending"
        )


# ---------------------------------------------------------------------------
# L-ST-1..6: low-priority polish
# ---------------------------------------------------------------------------

class TestLSTPolish:
    """L-ST-1..6: logging severity, docstrings, batching, concept doc."""

    def test_l_st_1_recursion_logs_error(self, caplog):
        """Recursive _set_view_state entry logs at ERROR not WARNING.

        WHY: recursive entry is an invariant violation (TBM-4 contract breach),
        not a recoverable warning.
        """
        import logging
        from hermes_cli.tui.services.tools import ToolCallState, _set_view_state_local
        svc = _make_service()
        view = _make_view(state=ToolCallState.STARTED)
        svc._plan_broker = None

        _set_view_state_local.depth = 1
        try:
            with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.services.tools"):
                svc._set_view_state(view, ToolCallState.STREAMING)
        finally:
            _set_view_state_local.depth = 0

        assert any(r.levelno == logging.ERROR for r in caplog.records), (
            "Expected ERROR log record for recursive _set_view_state"
        )

    def test_l_st_2_docstring_documents_swallow(self):
        """handle_subagent_event docstring contains 'advisory'.

        WHY: the swallow contract must be documented so future reviewers
        understand why exceptions are not re-raised.
        """
        from hermes_cli.tui.services.tools import ToolRenderingService
        doc = ToolRenderingService.handle_subagent_event.__doc__
        assert doc is not None
        assert "advisory" in doc, f"Expected 'advisory' in docstring; got: {doc}"

    def test_l_st_3_batched_post_rate(self):
        """200 append_line calls produce fewer than 200 StreamingLineAppended messages.

        WHY: per-line posting at high rate (shell/file tools) saturates the
        Textual message queue; batching reduces overhead by ~10x.
        """
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        block = StreamingToolBlock.__new__(StreamingToolBlock)
        block._broken = False
        block._completed = False
        block._stall_frozen = False
        block._is_unmounted = False
        block._renderer_swapped = False
        block._line_byte_cap = 2000
        block._visible_cap = 200
        block._should_strip_cwd = False
        block._pending = []
        block._all_plain = []
        block._all_rich = []
        block._visible_start = 0
        block._visible_count = 0
        block._total_received = 0
        block._bytes_received = 0
        block._last_line_time = 0.0
        block._flush_slow = False
        block._rate_samples = deque(maxlen=60)
        block._last_http_status = None
        block._follow_tail = False
        block._follow_tail_dirty = False
        block._history_capped = False
        block._truncated_line_count = 0
        block._detected_cwd = None
        block._MAX_HISTORY_LINES = 2000
        block._EVICT_CHUNK = 200
        block._HTTP_STATUS_LINE_RE = __import__('re').compile(r"HTTP/\d\.\d (\d+ \w+)")
        block._line_msg_pending = 0
        block._line_msg_err_pending = 0
        block.post_message = MagicMock()
        block._render_timer = None
        block._replace_timer = MagicMock(return_value=MagicMock())

        # append_line reads self.app for the anim clock; a bare stub has no active app.
        with patch.object(StreamingToolBlock, "app", new_callable=PropertyMock, return_value=MagicMock()):
            for i in range(200):
                block.append_line(f"line {i}")

        # _flush_line_messages hasn't been called yet (timer hasn't fired);
        # pending count should be 200 but zero messages posted
        assert block.post_message.call_count == 0, (
            f"Expected 0 direct posts (batching pending); got {block.post_message.call_count}"
        )
        assert block._line_msg_pending == 200

        # Simulate timer flush
        block._flush_line_messages()
        assert block.post_message.call_count == 1, "Expected exactly 1 batched post"
        call_args = block.post_message.call_args
        msg = call_args.args[0] if call_args.args else call_args[0][0]
        assert msg.count == 200

    def test_l_st_4_dup_body_ring_preserved_across_log_switch(self):
        """_reset_log_state() must PRESERVE _dup_body_ring across prose-log switches.

        Per-turn freshness comes from engine lifetime (new engine per
        MessagePanel = new turn). Clearing the ring mid-turn on a prose-log
        switch (tool-block boundary, MEDIA: split) let model-retransmitted
        blocks bypass CSDP-2 and commit again as fresh.
        """
        from hermes_cli.tui.response_flow import ResponseFlowEngine

        engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
        engine._dup_body_ring = {"key1": None, "key2": None}
        engine._dup_body_ring_maxlen = 64
        engine._log_texts = []
        engine._log_plains = []
        engine._logical_index = 0
        engine._last_prose_idx = None
        engine._guard_last_plain = None
        engine._guard_tracking = False
        engine._section_rule_pending_blank = False
        engine._injecting_section_blank = False
        engine._hr_logical_indices = set()
        engine._footnote_divider_indices = set()

        engine._reset_log_state()

        assert engine._dup_body_ring == {"key1": None, "key2": None}, (
            f"_dup_body_ring must survive _reset_log_state; got {engine._dup_body_ring}"
        )

    def test_l_st_5_assert_log_invariant_logs_warning(self):
        """_assert_log_invariant violations log at WARNING level (not ERROR).

        WHY: violations are internal consistency checks during development;
        they should not mark the turn as failed (ERROR would be too strong).
        """
        import logging
        from hermes_cli.tui.response_flow import ResponseFlowEngine

        engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
        engine._log_texts = [MagicMock()]  # len=1
        engine._log_plains = []            # len=0 — mismatch triggers warning
        engine._logical_index = 0
        engine._DUP_TRACE_ENABLED = False

        # _assert_log_invariant should log WARNING and NOT raise
        with patch.object(logging.getLogger("hermes_cli.tui.response_flow"), "warning") as mock_warn:
            engine._assert_log_invariant("test-site")
        assert mock_warn.called, (
            "Expected _assert_log_invariant to call logger.warning on len mismatch"
        )

    def test_l_st_6_hint_bar_adapter_none_comment(self):
        """ChannelAdapter.widget docstring explains None means app-level adapter.

        WHY: without documentation, subclass authors don't know when to return
        None vs a widget; incorrect override would accidentally enable or disable
        settled-suppression on unintended channels.
        """
        from hermes_cli.tui.services.feedback import ChannelAdapter
        doc = ChannelAdapter.widget.fget.__doc__
        assert doc is not None
        assert "None for app-level" in doc, (
            f"Expected 'None for app-level' in ChannelAdapter.widget docstring; got: {doc}"
        )
