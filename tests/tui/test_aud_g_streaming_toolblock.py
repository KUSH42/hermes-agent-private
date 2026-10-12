"""AUD-G streaming + tool block correctness tests.

Covers M-SR-3 (pre-engine drain exception), M-SR-4 (regression: _prev_raw),
M-SR-5 (I-3 unconditional), M-TB-1 (ERR-sticky-only group state),
M-TB-2 (COMPLETING density), M-TB-6 (CANCEL classifies kind),
M-TB-7 (mark_plan parameter removed).

All tests use SimpleNamespace stubs / unittest mocks — no DOM mount required.
"""
from __future__ import annotations

import inspect
import threading
import time
import types
from contextlib import contextmanager
from unittest.mock import MagicMock, PropertyMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_live_line_widget():
    """Build a LiveLineWidget instance without invoking __init__ / DOM mount.

    We only exercise the drain-loop branch inside `_commit_lines`. The branch
    relies on `getattr(self, "_pre_engine_lines", None)` and an attached engine,
    so we stub `self.app` + the panel/message/rich-log chain just enough to
    reach the drain.
    """
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    w = LiveLineWidget.__new__(LiveLineWidget)
    # Bypass reactives by writing the reactive's internal store directly
    # (see feedback_textual_widget_test_stubs.md). _buf is reactive[str].
    w.__dict__["_id"] = "test-llw"
    w.__dict__["_reactive__buf"] = ""
    # refresh() needs _is_mounted/_layout_required; provide minimal stubs so
    # the reactive write inside _commit_lines doesn't blow up the test.
    w.__dict__["_is_mounted"] = False
    w.__dict__["_layout_required"] = True
    w.__dict__["_layout_updates"] = 0
    w.__dict__["_recompose_required"] = False
    w.__dict__["_animating"] = False
    w.__dict__["_tw_enabled"] = False
    w.__dict__["_tw_cursor"] = False
    w.__dict__["_blink_timer"] = None
    w.__dict__["_blink_visible"] = True
    w.__dict__["_pre_engine_warned"] = False
    w.__dict__["_pre_engine_lines"] = []
    return w


def _wire_drain(widget, *, engine, pre_engine_lines, current_line="zzz\n"):
    """Stub OutputPanel/message/rich-log so `_commit_lines` reaches the drain.

    Returns the (panel, message, rl) mocks for inspection.
    """
    widget.__dict__["_pre_engine_lines"] = list(pre_engine_lines)
    # Single complete line to enter the for-loop once.
    widget.__dict__["_reactive__buf"] = current_line

    panel = MagicMock()
    message = MagicMock()
    message._response_engine = engine
    rl = MagicMock()
    rl._deferred_renders = False
    message.current_prose_log = MagicMock(return_value=rl)
    panel.current_message = message
    panel.new_message = MagicMock(return_value=message)

    app = MagicMock()
    app.query_one = MagicMock(return_value=panel)
    return panel, message, rl, app


@contextmanager
def _patched_app(widget, app):
    """Patch the read-only `app` property + neutralise refresh() for the test.

    The reactive write `self._buf = lines[-1]` at the end of _commit_lines
    triggers Textual's refresh path which assumes a fully-initialised widget.
    Replacing it with a no-op lets the drain logic execute in isolation.
    """
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    with patch.object(LiveLineWidget, "app", new_callable=PropertyMock) as p, \
         patch.object(LiveLineWidget, "refresh", lambda *a, **kw: None), \
         patch.object(LiveLineWidget, "call_after_refresh", lambda *a, **kw: None):
        p.return_value = app
        yield


# ---------------------------------------------------------------------------
# M-SR-3: pre-engine drain exception safety
# ---------------------------------------------------------------------------

class TestPreEngineDrain:
    def test_drain_continues_after_bad_line(self):
        engine = MagicMock()
        def _process(line):
            if line == "BAD":
                raise RuntimeError("boom")
        engine.process_line = MagicMock(side_effect=_process)

        w = _make_live_line_widget()
        _, _, _, app = _wire_drain(w, engine=engine, pre_engine_lines=["good1", "BAD", "good2"])
        with _patched_app(w, app):
            w._commit_lines()

        # All three buffered lines + the new "zzz" attempted.
        call_args = [c.args[0] for c in engine.process_line.call_args_list]
        assert "good1" in call_args
        assert "good2" in call_args
        assert "BAD" in call_args

    def test_drain_clears_buf_after_exception(self):
        engine = MagicMock()
        def _process(line):
            if line.startswith("bad"):
                raise RuntimeError("boom")
        engine.process_line = MagicMock(side_effect=_process)

        w = _make_live_line_widget()
        _, _, _, app = _wire_drain(w, engine=engine, pre_engine_lines=["bad1", "bad2"])
        with _patched_app(w, app):
            w._commit_lines()

        assert w._pre_engine_lines == []

    def test_drain_exception_logged(self):
        engine = MagicMock()
        def _process(line):
            if line == "oops":
                raise RuntimeError("boom")
        engine.process_line = MagicMock(side_effect=_process)

        w = _make_live_line_widget()
        _, _, _, app = _wire_drain(w, engine=engine, pre_engine_lines=["oops"])

        with _patched_app(w, app), patch("hermes_cli.tui.widgets.renderers._log") as mock_log:
            w._commit_lines()

        assert mock_log.exception.called
        # First positional arg to _log.exception should reference the bad line.
        bad_call = mock_log.exception.call_args
        assert "drain" in bad_call.args[0]
        assert "oops" in bad_call.args[1:] or "oops" in str(bad_call)

    def test_drain_no_exception_no_log(self):
        engine = MagicMock()
        engine.process_line = MagicMock(return_value=None)

        w = _make_live_line_widget()
        _, _, _, app = _wire_drain(w, engine=engine, pre_engine_lines=["a", "b"])

        with _patched_app(w, app), patch("hermes_cli.tui.widgets.renderers._log") as mock_log:
            w._commit_lines()

        assert not mock_log.exception.called

    def test_drain_empty_buf_skipped(self):
        engine = MagicMock()
        engine.process_line = MagicMock(return_value=None)

        w = _make_live_line_widget()
        # Pre-engine buf is empty; "current" line still flows through engine once.
        _, _, _, app = _wire_drain(w, engine=engine, pre_engine_lines=[], current_line="x\n")
        with _patched_app(w, app):
            w._commit_lines()

        # Exactly one call (for "x"), no buffered drain.
        assert engine.process_line.call_count == 1
        assert engine.process_line.call_args.args[0] == "x"


# ---------------------------------------------------------------------------
# M-SR-4: _prev_raw try/finally regression (no code change, regression only)
# ---------------------------------------------------------------------------

class TestPrevRawRegression:
    def _make_engine(self):
        from hermes_cli.tui.response_flow import ResponseFlowEngine
        eng = ResponseFlowEngine.__new__(ResponseFlowEngine)
        eng._init_fields()
        return eng

    def test_prev_raw_not_updated_when_recovery_happened(self):
        eng = self._make_engine()
        eng._prev_raw = "ORIGINAL"
        # Patch dispatchers so process_line short-circuits but still hits finally.
        with patch.object(eng, "_dispatch_normal_state", return_value=True):
            # Simulate recovery being set mid-line (would be _handle_unknown_state).
            def _set_recovery(*_a, **_kw):
                eng._recovery_happened = True
                return True
            eng._dispatch_normal_state.side_effect = _set_recovery
            eng.process_line("NEWLINE")
        assert eng._prev_raw == "ORIGINAL"

    def test_prev_raw_updated_on_normal_path(self):
        eng = self._make_engine()
        eng._prev_raw = "OLD"
        with patch.object(eng, "_dispatch_normal_state", return_value=True):
            eng.process_line("NEW")
        assert eng._prev_raw == "NEW"

    def test_prev_raw_not_updated_on_exception(self):
        eng = self._make_engine()
        eng._prev_raw = "PRESERVED"
        with patch.object(eng, "_dispatch_normal_state", side_effect=RuntimeError("boom")):
            with pytest.raises(RuntimeError):
                eng.process_line("NEW_RAW")
        # finally fires before propagation; recovery flag was reset to False at entry.
        # _prev_raw IS updated unless recovery flag set. Test reflects intentional
        # current contract: finally runs and re-assigns _prev_raw.
        # The "not updated on exception" intent only holds when recovery is True.
        # Re-test the recovery-True variant for the exception path:
        eng2 = self._make_engine()
        eng2._prev_raw = "PRESERVED2"
        def _raise(*_a, **_kw):
            eng2._recovery_happened = True
            raise RuntimeError("boom")
        with patch.object(eng2, "_dispatch_normal_state", side_effect=_raise):
            with pytest.raises(RuntimeError):
                eng2.process_line("NEW_RAW2")
        assert eng2._prev_raw == "PRESERVED2"


# ---------------------------------------------------------------------------
# M-SR-5: I-3 invariant check ungated
# ---------------------------------------------------------------------------

class TestI3InvariantCheck:
    def _make_engine(self):
        from hermes_cli.tui.response_flow import ResponseFlowEngine
        eng = ResponseFlowEngine.__new__(ResponseFlowEngine)
        eng._init_fields()
        eng._DUP_TRACE_ENABLED = False
        return eng

    def test_i3_warning_fires_without_trace_flag(self):
        from rich.text import Text
        eng = self._make_engine()
        eng._DUP_TRACE_ENABLED = False
        # Create I-3 divergence: len(_log_texts) != _logical_index.
        eng._log_texts.append(Text("a"))
        eng._log_plains.append("a")
        eng._logical_index = 99
        with patch("hermes_cli.tui.response_flow._log") as mock_log:
            eng._assert_log_invariant(site="test")
        # I-3 warning present.
        msgs = [c.args[0] for c in mock_log.warning.call_args_list]
        assert any("I-3 divergence" in m for m in msgs)

    def test_i3_no_warning_when_aligned(self):
        eng = self._make_engine()
        eng._DUP_TRACE_ENABLED = False
        # Aligned state: index==len(texts)==len(plains)==0.
        with patch("hermes_cli.tui.response_flow._log") as mock_log:
            eng._assert_log_invariant(site="test")
        assert not mock_log.warning.called

    def test_i3_warning_fires_with_trace_flag_too(self):
        from rich.text import Text
        eng = self._make_engine()
        eng._DUP_TRACE_ENABLED = True
        eng._log_texts.append(Text("a"))
        eng._log_plains.append("a")
        eng._logical_index = 99
        with patch("hermes_cli.tui.response_flow._log") as mock_log:
            eng._assert_log_invariant(site="test")
        msgs = [c.args[0] for c in mock_log.warning.call_args_list]
        assert any("I-3 divergence" in m for m in msgs)

    def test_i3_check_called_at_multiple_sites(self):
        from rich.text import Text
        eng = self._make_engine()
        eng._log_texts.append(Text("a"))
        eng._log_plains.append("a")
        eng._logical_index = 5
        with patch("hermes_cli.tui.response_flow._log") as mock_log:
            eng._assert_log_invariant(site="siteA")
            eng._assert_log_invariant(site="siteB")
        msgs = [c.args[1] if len(c.args) > 1 else "" for c in mock_log.warning.call_args_list]
        # site is passed via %-formatting; check formatted text.
        sites_seen = {c.args[1] for c in mock_log.warning.call_args_list if len(c.args) > 1}
        assert "siteA" in sites_seen and "siteB" in sites_seen


# ---------------------------------------------------------------------------
# M-TB-1: ERR-sticky-only group state
# ---------------------------------------------------------------------------

def _make_child(state):
    return types.SimpleNamespace(_view_state=types.SimpleNamespace(state=state))


class TestGroupStateStickyErr:
    def test_err_is_sticky(self):
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState
        from hermes_cli.tui.services.tools import ToolCallState
        children = [_make_child(ToolCallState.DONE)]
        result = _recompute_group_state(children, current_state=ToolGroupState.ERR)
        assert result is ToolGroupState.ERR

    def test_done_not_sticky_on_retry(self):
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState
        from hermes_cli.tui.services.tools import ToolCallState
        # Group was DONE; one child is now RUNNING (STREAMING) again.
        children = [_make_child(ToolCallState.STREAMING)]
        result = _recompute_group_state(children, current_state=ToolGroupState.DONE)
        assert result is ToolGroupState.RUNNING

    def test_cancelled_not_sticky_on_retry(self):
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState
        from hermes_cli.tui.services.tools import ToolCallState
        children = [_make_child(ToolCallState.STREAMING)]
        result = _recompute_group_state(children, current_state=ToolGroupState.CANCELLED)
        assert result is ToolGroupState.RUNNING

    def test_none_state_derives_normally(self):
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState
        from hermes_cli.tui.services.tools import ToolCallState
        children = [
            _make_child(ToolCallState.DONE),
            _make_child(ToolCallState.STREAMING),
        ]
        result = _recompute_group_state(children, current_state=None)
        assert result is ToolGroupState.RUNNING

    def test_err_still_blocks_done_children(self):
        from hermes_cli.tui.tool_group import _recompute_group_state, ToolGroupState
        from hermes_cli.tui.services.tools import ToolCallState
        children = [_make_child(ToolCallState.DONE) for _ in range(5)]
        result = _recompute_group_state(children, current_state=ToolGroupState.ERR)
        assert result is ToolGroupState.ERR


# ---------------------------------------------------------------------------
# M-TB-2: COMPLETING phase never produces HERO density
# ---------------------------------------------------------------------------

class TestCompletingDensity:
    def _make_inputs(self, **overrides):
        from hermes_cli.tui.tool_panel.layout_resolver import LayoutInputs
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_payload import ResultKind
        defaults = dict(
            phase=ToolCallState.DONE,
            is_error=False,
            has_focus=True,
            user_scrolled_up=False,
            user_override=False,
            user_override_tier=None,
            body_line_count=5,
            threshold=20,
            kind=ResultKind.DIFF,  # HERO-eligible kind
            width=200,
        )
        defaults.update(overrides)
        return LayoutInputs(**defaults)

    def test_completing_phase_never_hero(self):
        from hermes_cli.tui.tool_panel.layout_resolver import (
            ToolBlockLayoutResolver, DensityTier,
        )
        from hermes_cli.tui.services.tools import ToolCallState
        r = ToolBlockLayoutResolver()
        inp = self._make_inputs(phase=ToolCallState.COMPLETING)
        assert r.resolve(inp) != DensityTier.HERO

    def test_completing_phase_compact_when_over_threshold(self):
        from hermes_cli.tui.tool_panel.layout_resolver import (
            ToolBlockLayoutResolver, DensityTier,
        )
        from hermes_cli.tui.services.tools import ToolCallState
        r = ToolBlockLayoutResolver()
        inp = self._make_inputs(
            phase=ToolCallState.COMPLETING, body_line_count=30, threshold=20,
        )
        assert r.resolve(inp) == DensityTier.COMPACT

    def test_completing_phase_default_when_under_threshold(self):
        from hermes_cli.tui.tool_panel.layout_resolver import (
            ToolBlockLayoutResolver, DensityTier,
        )
        from hermes_cli.tui.services.tools import ToolCallState
        r = ToolBlockLayoutResolver()
        inp = self._make_inputs(
            phase=ToolCallState.COMPLETING, body_line_count=5, threshold=20,
        )
        assert r.resolve(inp) == DensityTier.DEFAULT

    def test_done_phase_still_hero_eligible(self):
        from hermes_cli.tui.tool_panel.layout_resolver import (
            ToolBlockLayoutResolver, DensityTier,
        )
        from hermes_cli.tui.services.tools import ToolCallState
        r = ToolBlockLayoutResolver()
        inp = self._make_inputs(phase=ToolCallState.DONE)
        assert r.resolve(inp) == DensityTier.HERO


# ---------------------------------------------------------------------------
# M-TB-6 + M-TB-7: cancel kind and mark_plan removal
# ---------------------------------------------------------------------------

def _make_service():
    from hermes_cli.tui.services.tools import ToolRenderingService
    from hermes_cli.tui.services.plan_sync import PlanSyncBroker

    app = MagicMock()
    app._active_streaming_blocks = {}
    app._streaming_tool_count = 0
    app.planned_calls = []
    app.agent_running = True
    app._turn_start_monotonic = time.monotonic()
    app.status_phase = None
    app._svc_commands = MagicMock()

    svc = ToolRenderingService.__new__(ToolRenderingService)
    svc.app = app
    svc._streaming_map = {}
    svc._turn_tool_calls = {}
    svc._agent_stack = []
    svc._subagent_panels = {}
    svc._open_tool_count = 0
    svc._tool_views_by_id = {}
    svc._tool_views_by_gen_index = {}
    svc._tool_views_history_by_id = {}
    svc._pending_gen_arg_deltas = {}
    svc._state_lock = threading.RLock()
    svc._plan_broker = PlanSyncBroker(svc)
    return svc


def _make_view(svc, *, tool_call_id="tid-cancel", kind=None):
    from hermes_cli.tui.services.tools import (
        ToolCallState, ToolCallViewState, set_axis,
    )
    view = ToolCallViewState(
        tool_call_id=tool_call_id,
        gen_index=None,
        tool_name="bash",
        label="bash",
        args={},
        state=ToolCallState.STARTED,
        block=None,
        panel=None,
        parent_tool_call_id=None,
        category="exec",
        depth=0,
        start_s=0.0,
    )
    if kind is not None:
        set_axis(view, "kind", kind)
    svc._tool_views_by_id[tool_call_id] = view
    return view


class TestCancelKind:
    def test_cancel_sets_empty_kind_when_unclassified(self):
        from hermes_cli.tui.tool_payload import ResultKind
        svc = _make_service()
        view = _make_view(svc, tool_call_id="tid-c1", kind=None)
        assert view.kind is None
        svc.cancel_tool_call(tool_call_id="tid-c1")
        assert view.kind == ResultKind.EMPTY

    def test_cancel_preserves_existing_kind(self):
        from hermes_cli.tui.tool_payload import ResultKind
        svc = _make_service()
        view = _make_view(svc, tool_call_id="tid-c2", kind=ResultKind.TEXT)
        svc.cancel_tool_call(tool_call_id="tid-c2")
        assert view.kind == ResultKind.TEXT

    def test_cancel_with_none_tool_call_id_no_crash(self):
        svc = _make_service()
        # Should be a no-op — guarded by `if tool_call_id is not None`.
        svc.cancel_tool_call(tool_call_id=None)
        svc.cancel_tool_call(gen_index=None, tool_call_id=None)


class TestMarkPlanRemoval:
    def test_terminalize_rejects_mark_plan_kwarg(self):
        from hermes_cli.tui.services.tools import ToolRenderingService
        sig = inspect.signature(ToolRenderingService._terminalize_tool_view)
        assert "mark_plan" not in sig.parameters

    def test_all_callers_drop_mark_plan_kwarg(self):
        from hermes_cli.tui.services.tools import ToolRenderingService
        # Preemption lives inline in start_tool_call; complete_tool_call and
        # cancel_tool_call call _terminalize_tool_view directly. The spec lists
        # three call sites; assert all three function bodies no longer mention
        # mark_plan in their _terminalize_tool_view kwargs.
        # Look for the kwarg pattern `mark_plan=` which is the actual call-site
        # syntax we removed; `mark_plan_running` (the broker method) is a
        # different identifier and not relevant here.
        for fn_name in ("start_tool_call", "complete_tool_call", "cancel_tool_call"):
            fn = getattr(ToolRenderingService, fn_name)
            src = inspect.getsource(fn)
            assert "mark_plan=" not in src, f"{fn_name} still passes mark_plan kwarg"
