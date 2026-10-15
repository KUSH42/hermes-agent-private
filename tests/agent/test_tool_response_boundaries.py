"""Response retirement must end stale previews without retrying failed display delivery."""

from unittest.mock import MagicMock

import httpx
import openai
import pytest

from hermes_cli.tui.services.stream_ingress import StreamDeliveryError
from tests.agent.test_tool_blocked_callback import _make_agent
from tests.agent.test_tool_response_identity_lifecycle import _response, _call
from tests.run_agent.test_streaming import _make_stream_chunk, _make_tool_call_delta


def _tools(*names, slots=None):
    return [_make_stream_chunk(tool_calls=[
        _make_tool_call_delta(index=i if slots is None else slots[i], tc_id=f"id-{i}", name=name, arguments="{}")
        for i, name in enumerate(names)
    ], finish_reason="tool_calls")]


def _dropped():
    yield from _tools("terminal")
    raise httpx.ConnectError("synthetic dropped stream")


def scripted_agent(monkeypatch, fixture, callback=None, *, tts=False, limit=10, responses=None):
    """Run real request and execution paths with a finite synthetic provider script."""
    monkeypatch.setenv("HERMES_STREAM_RETRIES", "2")
    agent = _make_agent(tool_response_callback=callback,
                        stream_delta_callback=None if tts or fixture == 3 else lambda text: None)
    agent.api_mode = "chat_completions"
    agent.max_iterations = limit
    if tts:
        agent._stream_callback = lambda text: None
    text = [_make_stream_chunk(content="synthetic answer", finish_reason="stop")]
    scripts = {
        1: [_tools("terminal", "terminal"), text],
        2: [_tools("frobnicate_widget"), _tools("terminal"), text],
        3: [_response(calls=[_call(name="terminal")]), _response(calls=[_call()]), _response()],
        4: [openai.InternalServerError("synthetic failure", response=httpx.Response(
            500, request=httpx.Request("POST", "https://synthetic.invalid")), body=None), text],
        5: [_dropped(), _tools("terminal"), text],
        6: [text],
        7: [_tools("terminal"), [_make_stream_chunk(content="", finish_reason="stop")], text],
        8: [_tools("terminal"), text],
    }
    script = scripts[fixture] if responses is None else responses
    if fixture == 3:
        script[0].choices[0].message.tool_calls[0].function.arguments = "{bad}"
    requests = []

    def create(**kwargs):
        requests.append(agent._tool_response_id)
        assert script, "unexpected provider request after script ended"
        value = script.pop(0)
        if isinstance(value, Exception):
            raise value
        return iter(value) if isinstance(value, list) else value

    client = MagicMock()
    client.chat.completions.create.side_effect = create
    agent.client = client
    monkeypatch.setattr(agent, "_create_request_openai_client", lambda **kwargs: client)
    monkeypatch.setattr(agent, "_close_request_openai_client", lambda *args, **kwargs: None)
    monkeypatch.setattr("agent.conversation_loop.jittered_backoff", lambda *args, **kwargs: 0)
    monkeypatch.setattr("run_agent.handle_function_call", lambda *args, **kwargs: '{"output":"synthetic"}')
    agent._invoke_tool = lambda *args, **kwargs: '{"output":"synthetic"}'
    if fixture == 8:
        monkeypatch.setattr(agent, "_execute_tool_calls", MagicMock(side_effect=RuntimeError("synthetic execution failure")))
    return agent, requests


class TestResponseCloseEmission:
    def check(self, monkeypatch, fixture, outcomes, **kwargs):
        received = []
        agent, _ = scripted_agent(monkeypatch, fixture, lambda *args: received.append(args), **kwargs)
        agent.run_conversation("synthetic question",
                               stream_callback=(lambda text: None) if kwargs.get("tts") else None)
        assert received == [(f"resp-{i}", outcome) for i, outcome in enumerate(outcomes, 1)]

    def test_trb_1_executed_response_reports_executed(self, monkeypatch):
        """Execution must retire any generation the final batch did not adopt."""
        self.check(monkeypatch, 1, ["executed", "no_tools"])

    def test_regression_trb_1_rejected_batch_reports_rejected(self, monkeypatch):
        """A rejected name must retire previews before the correction request."""
        self.check(monkeypatch, 2, ["rejected", "executed", "no_tools"])

    def test_trb_1_invalid_json_batch_reports_rejected(self, monkeypatch):
        """Invalid arguments must retire previews even without streaming."""
        self.check(monkeypatch, 3, ["rejected", "executed", "no_tools"])

    def test_trb_1_request_retry_reports_abandoned_before_new_response(self, monkeypatch):
        """Attempt retries must close the previous response before opening another."""
        self.check(monkeypatch, 4, ["abandoned", "no_tools"])

    def test_trb_1_stream_helper_retry_reports_abandoned(self, monkeypatch):
        """An internal stream retry must retire previews before restarting slots."""
        self.check(monkeypatch, 5, ["abandoned", "executed", "no_tools"])

    def test_trb_1_final_text_reports_no_tools(self, monkeypatch):
        """A final text response must notify consumers without waiting for turn exit."""
        self.check(monkeypatch, 6, ["no_tools"])

    def test_trb_1_empty_response_nudge_reports_no_tools(self, monkeypatch):
        """An empty response is closed before its recovery request starts."""
        self.check(monkeypatch, 7, ["executed", "no_tools", "no_tools"])

    def test_trb_1_execution_exception_leaves_response_for_next_begin(self, monkeypatch):
        """A failed execution must use the next-begin abandonment backstop."""
        self.check(monkeypatch, 8, ["abandoned", "no_tools"])

    def test_trb_1_tts_only_configuration_receives_close(self, monkeypatch):
        """Speech-only streaming must receive close notifications without display deltas."""
        self.check(monkeypatch, 2, ["rejected", "executed", "no_tools"], tts=True)

    def test_trb_1_close_is_idempotent(self):
        """Repeated closes must never cancel the next response's generations."""
        received = []
        agent = _make_agent(tool_response_callback=lambda *args: received.append(args))
        agent._close_tool_response("rejected")
        response = agent._begin_tool_response()
        agent._close_tool_response("executed")
        agent._close_tool_response("abandoned")
        assert received == [(response, "executed")]


class TestResponseCloseFailures:
    @pytest.mark.parametrize("fixture", [4, 5])
    @pytest.mark.parametrize("reason", ["projection", "stale"])
    def test_trf_begin_close_delivery_failure_ends_turn_interrupted(self, monkeypatch, fixture, reason):
        """A failed retry-begin close must stop the turn before another provider request."""
        def fail(*args):
            raise StreamDeliveryError(reason)
        agent, requests = scripted_agent(monkeypatch, fixture, fail)
        result = agent.run_conversation("synthetic question")
        assert result["interrupted"] is True
        assert len(requests) == 1
        assert not agent._interrupt_requested

    @pytest.mark.parametrize("fixture", [1, 2, 6])
    @pytest.mark.parametrize("reason", ["projection", "stale"])
    @pytest.mark.parametrize("limit", [1, 10])
    def test_trf_close_delivery_failure_ends_turn_interrupted(self, monkeypatch, fixture, reason, limit):
        """A lost close must prevent retries and the extra budget-summary request."""
        def fail(*args):
            raise StreamDeliveryError(reason)
        agent, requests = scripted_agent(monkeypatch, fixture, fail, limit=limit)
        result = agent.run_conversation("synthetic question")
        assert result["interrupted"] is True
        assert len(requests) == 1
        assert not agent._interrupt_requested

    @pytest.mark.parametrize("reason", ["projection", "stale"])
    def test_trf_turn_exit_close_failure_does_not_interrupt_next_turn(self, monkeypatch, reason):
        """Failed turn-exit cleanup must not cancel the user's next turn."""
        def close(response, outcome):
            if outcome == "abandoned":
                raise StreamDeliveryError(reason)
        agent, requests = scripted_agent(monkeypatch, 1, close)
        original = agent._fire_tool_gen_started

        def interrupt(*args, **kwargs):
            original(*args, **kwargs)
            agent.interrupt()

        monkeypatch.setattr(agent, "_fire_tool_gen_started", interrupt)
        first = agent.run_conversation("synthetic question")
        assert first["interrupted"]
        assert not agent._interrupt_requested
        monkeypatch.setattr(agent, "_fire_tool_gen_started", original)
        before = len(requests)
        second = agent.run_conversation("synthetic next question")
        assert len(requests) > before
        assert not second["interrupted"]
