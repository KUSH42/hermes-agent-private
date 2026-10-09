"""L-R2 / LR2-2 and LR2-3: runtime retry route for failed tool calls."""
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from hermes_cli.tui.services.tools import ToolCallState, wait_for_retry_clear
from tests.tui.test_tool_call_lifecycle_regression import (
    _action_retry_panel,
    _lr1_view,
    _make_service,
    _new_token,
    _svc_start,
)


def _setup(state=ToolCallState.ERROR, **cli_kw):
    svc = _make_service()
    prior = _lr1_view(state=state)
    svc._tool_views_history_by_id["tc-1"] = [prior]
    agent = MagicMock()
    cli = MagicMock(agent=agent, _agent_running=False, session_id="sess", **cli_kw)
    svc.app = MagicMock(cli=cli, agent_running=False)
    svc.app.call_from_thread = lambda fn, *a, **k: fn(*a, **k)
    workers = []
    svc.app.run_worker = lambda fn, thread=True: workers.append(fn)
    flashes = []
    svc._retry_flash = lambda tid, text, tone="error": flashes.append(text)
    return svc, prior, agent, workers, flashes


def test_failed_tool_retry_dispatches_once_and_preserves_evidence():
    """The retry must run the tool once with original args and keep the first failure visible."""
    svc, prior, agent, workers, _ = _setup()
    svc.retry_tool_call("tc-1", view=prior)
    workers[0]()
    agent.retry_tool.assert_called_once()
    assert agent.retry_tool.call_args.args[:3] == ("terminal", {"path": "a.txt"}, "tc-1")
    assert prior.state == ToolCallState.ERROR
    assert svc._retry_inflight == set() and svc._pending_retry == {}


def test_retry_double_press_dispatches_once():
    """A double press must not run a tool with side effects twice."""
    svc, prior, agent, workers, flashes = _setup()
    svc.retry_tool_call("tc-1", view=prior)
    svc.retry_tool_call("tc-1", view=prior)
    assert len(workers) == 1
    assert flashes == ["retry already running"]


def test_retry_while_agent_running_is_refused():
    """A retry must not race a live turn."""
    svc, prior, agent, workers, flashes = _setup()
    svc.app.agent_running = True
    svc.retry_tool_call("tc-1", view=prior)
    svc.app.agent_running = False
    svc.app.cli._agent_running = True
    svc.retry_tool_call("tc-1", view=prior)
    assert workers == [] and svc._retry_inflight == set()
    assert flashes == ["Cannot retry while agent is running"] * 2


def test_retry_dispatch_failure_keeps_prior_error():
    """A failed retry must not erase the original evidence; fallback complete runs only for a live new view."""
    svc, prior, agent, workers, flashes = _setup()
    agent.retry_tool.side_effect = RuntimeError("boom")
    with patch.object(svc, "complete_tool_call") as done:
        # new view live -> fallback complete
        attempt_holder = {}
        orig = agent.retry_tool

        def _raise(name, args, tcid, attempt, **kw):
            live = _lr1_view(state=ToolCallState.STARTED)
            live.attempt = attempt
            svc._tool_views_by_id["tc-1"] = live
            attempt_holder["a"] = attempt
            raise RuntimeError("boom")

        orig.side_effect = _raise
        svc.retry_tool_call("tc-1", view=prior)
        workers[0]()
        assert done.call_count == 1
        assert done.call_args.kwargs["is_error"] is True
        assert prior.state == ToolCallState.ERROR
        assert flashes == ["Retry failed: boom"]

        # new view already in history -> no fallback complete
        done.reset_mock()
        svc._tool_views_by_id.clear()
        workers.clear()

        def _raise_hist(name, args, tcid, attempt, **kw):
            hv = _lr1_view(state=ToolCallState.ERROR)
            hv.attempt = attempt
            svc._tool_views_history_by_id["tc-1"].append(hv)
            raise RuntimeError("late")

        orig.side_effect = _raise_hist
        svc.retry_tool_call("tc-1", view=prior)
        workers[0]()
        done.assert_not_called()


def test_retry_evicted_attempt_unavailable():
    """An evicted attempt must not be retryable, or the route would act on stale evidence."""
    svc, prior, agent, workers, flashes = _setup()
    # not in history (per-ID cap eviction)
    svc._tool_views_history_by_id["tc-1"] = []
    svc.retry_tool_call("tc-1", view=prior)
    # 256-ID cap: the oldest ID is dropped at turn end
    svc._tool_views_history_by_id.clear()
    svc._tool_views_history_by_id["tc-old"] = [prior]
    for i in range(257):
        svc._tool_views_history_by_id[f"tc-{i}"] = [_lr1_view(f"tc-{i}", state=ToolCallState.DONE)]
    svc._nested_child_panels_by_tool_call_id = {}
    svc._pending_gen_by_name = {}
    svc.lc_clear_turn_state()
    svc.retry_tool_call("tc-old", view=prior)
    assert workers == []
    assert flashes == ["per-tool retry unavailable"] * 2


def test_retry_missing_agent_and_start_failure_flash_and_clean_up():
    """No agent, a dispatch error, or a start that makes no view must flash, add no panel, and leave no bookkeeping."""
    svc, prior, agent, workers, flashes = _setup()
    svc.app.cli.agent = None
    svc.retry_tool_call("tc-1", view=prior)
    assert flashes == ["agent unavailable"]

    svc.app.cli.agent = agent
    svc.app.run_worker = MagicMock(side_effect=RuntimeError("no loop"))
    svc.retry_tool_call("tc-1", view=prior)
    assert flashes[-1] == "Retry failed: no loop"
    assert svc._retry_inflight == set() and svc._pending_retry == {}

    # 7b: agent returns but the start callback made no view
    svc._retry_returned("tc-1", "att-x")
    assert flashes[-1] == "Retry failed to start"


def test_retry_token_failure_clears_inflight():
    """If token creation raises, the call ID must not stay in flight, or every later retry would flash 'retry already running'."""
    svc, prior, agent, workers, flashes = _setup()
    with patch("agent.attempt_token.new_attempt_token", side_effect=RuntimeError("no token")):
        svc.retry_tool_call("tc-1", view=prior)
    assert flashes == ["Retry failed: no token"]
    assert svc._retry_inflight == set() and svc._pending_retry == {}
    assert workers == []


def test_turn_start_waits_while_retry_inflight():
    """A turn must not start beside a retry that shares the agent; the CLI waits instead of dropping input."""
    from hermes_cli.tui.app import HermesApp

    svc = _make_service()
    flashes = []
    svc._retry_flash = lambda tid, text, tone="error": flashes.append((text, tone))
    app = SimpleNamespace(is_running=True, _svc_tools=svc)
    app.can_start_turn = lambda: HermesApp.can_start_turn(app)
    app.call_from_thread = lambda fn, *a, **k: fn(*a, **k)

    assert HermesApp.can_start_turn(app) is True
    svc._retry_inflight.add("tc-1")
    assert HermesApp.can_start_turn(app) is False

    # timeout: returns False and flashes once
    assert wait_for_retry_clear(app, timeout=0.15, poll=0.02) is False
    assert flashes == [("Retry running, wait", "info")]

    # clears mid-wait
    threading.Timer(0.1, svc._retry_inflight.clear).start()
    t0 = time.monotonic()
    assert wait_for_retry_clear(app, timeout=2.0, poll=0.02) is True
    assert time.monotonic() - t0 < 1.5

    # shutdown: returns at once
    svc._retry_inflight.add("tc-1")
    app.is_running = False
    assert wait_for_retry_clear(app, timeout=5.0, poll=0.02) is False


def test_retry_start_does_not_adopt_pending_gen_view():
    """A retry must not take over a pending GENERATED view of the same tool name."""
    svc = _make_service()
    attempt = _new_token()
    svc._pending_retry[attempt] = _lr1_view(state=ToolCallState.ERROR)
    with patch.object(svc, "_pop_pending_gen_for", return_value=None) as pop:
        _svc_start(svc, "tc-1", attempt, name="terminal")
    pop.assert_not_called()
    pop2 = patch.object(svc, "_pop_pending_gen_for", return_value=None)
    with pop2 as p:
        _svc_start(svc, "tc-2", _new_token(), name="terminal")
    p.assert_called_once()


def test_action_retry_routes_archived_error_view():
    """The r key must reach the route for an archived ERROR view with no live-map entry."""
    view = _lr1_view(state=ToolCallState.ERROR)
    ui, press = _action_retry_panel(view, live_view=None)
    press()
    ui.app._svc_tools.retry_tool_call.assert_called_once_with("tc-1", view=view)


def test_regression_l_r2_retry_does_not_mutate_prior_error():
    """The prior ERROR view must stay ERROR after the retry attempt starts and completes."""
    svc = _make_service()
    prior = _lr1_view(state=ToolCallState.ERROR)
    svc._tool_views_history_by_id["tc-1"] = [prior]
    attempt = _new_token()
    svc._pending_retry[attempt] = prior
    _svc_start(svc, "tc-1", attempt, name="terminal")
    assert prior.state == ToolCallState.ERROR
    assert svc.live_by_id("tc-1") is not prior


def test_retry_new_attempt_carries_retry_of_and_count():
    """Retry lineage must be visible: the new view points at the bound view and counts one more."""
    svc = _make_service()
    prior = _lr1_view(state=ToolCallState.ERROR)
    prior.retry_count = 2
    attempt = _new_token()
    svc._pending_retry[attempt] = prior
    _svc_start(svc, "tc-1", attempt, name="terminal")
    new = svc.live_by_id("tc-1")
    assert new.retry_of is prior and new.retry_count == 3
    assert attempt not in svc._pending_retry
