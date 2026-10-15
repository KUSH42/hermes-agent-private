"""TRL acceptance: request attempts and retired stream workers keep separate identities."""

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import openai
import pytest

from run_agent import AIAgent
from tests.agent.test_tool_blocked_callback import _make_agent
from tests.run_agent.test_streaming import _make_stream_chunk, _make_tool_call_delta


def _response(*, calls=None, choices=None):
    if choices is None:
        choices = [SimpleNamespace(
            message=SimpleNamespace(content=None if calls else "synthetic answer", tool_calls=calls),
            finish_reason="tool_calls" if calls else "stop",
        )]
    return SimpleNamespace(choices=choices, usage=None, model="synthetic-model")


def _call(call_id="id-a", name="terminal"):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(
        name=name, arguments='{"command":"printf synthetic"}'))


def _chunk(*, two=False):
    return _make_stream_chunk(tool_calls=[
        _make_tool_call_delta(index=i, tc_id=f"id-{suffix}", name="terminal", arguments="{}")
        for i, suffix in enumerate(("a", "b") if two else ("a",))
    ], finish_reason="tool_calls")


class _RecordingLock:
    """Expose a competing acquire without sleeps or an assumed thread schedule."""

    def __init__(self, lock):
        self.lock = lock
        self.blocked = threading.Event()

    def __enter__(self):
        if not self.lock.acquire(blocking=False):
            self.blocked.set()
            self.lock.acquire()
        return self

    def __exit__(self, *args):
        self.lock.release()


def _assert_delivery_serializes_retirement(agent, deliver, *, begin_later):
    """Pause an admitted callback and observe retirement's actual lock contention."""
    r1 = agent._begin_tool_response()
    entered, release, closed = threading.Event(), threading.Event(), threading.Event()
    order, errors = [], []
    original_close = agent._close_tool_response_locked
    lock = _RecordingLock(agent._tool_response_lock)
    agent._tool_response_lock = lock

    def callback(*args, identity=None):
        if not entered.is_set():
            entered.set()
            assert release.wait(5), "test did not release admitted delivery"
        order.append("callback return")

    def close(outcome):
        if agent._tool_response_open:
            order.append("R1 close")
            closed.set()
        original_close(outcome)

    def run(function):
        try:
            function()
        except BaseException as error:
            # The test thread asserts worker failures after joining both threads.
            errors.append(error)

    agent._close_tool_response_locked = close
    if begin_later:
        agent.tool_gen_callback = callback
    else:
        agent.tool_gen_args_delta_callback = callback
    worker = threading.Thread(target=lambda: run(lambda: deliver(r1)), daemon=True)
    end = threading.Thread(target=lambda: run(agent._end_tool_turn), daemon=True)
    worker.start()
    try:
        assert entered.wait(5)
        end.start()
        # A broken implementation completes close; a correct one reports contention.
        assert lock.blocked.wait(1) or closed.is_set()
    finally:
        release.set()
        worker.join(5)
        if end.ident is not None:
            end.join(5)
    assert not worker.is_alive() and not end.is_alive()
    assert not errors
    assert lock.blocked.is_set(), "retirement did not wait for admitted delivery"
    assert order == ["callback return", "R1 close"]
    if begin_later:
        r2 = agent._begin_tool_response()
        assert r2 != r1
        order.append("R2 begin")
        deliver(r2)
        assert order == ["callback return", "R1 close", "R2 begin", "callback return"]
    before = order.copy()
    deliver(r1)
    assert order == before


class TestResponseIdentity:
    @pytest.mark.parametrize("exit_path", ["retry_interrupt", "normal", "exception"])
    def test_tgi_2_turn_exit_closes_open_response_on_every_exit(self, monkeypatch, exit_path):
        """Every turn exit must prevent an old worker from reopening its response."""
        agent = _make_agent()
        agent._disable_streaming = True
        agent._begin_tool_response()
        with pytest.raises(ValueError):
            agent._close_tool_response("unknown")
        assert agent._tool_response_open
        if exit_path == "retry_interrupt":
            agent.client.chat.completions.create.return_value = _response(choices=[])

            def interrupt_on_backoff(*args, **kwargs):
                agent.interrupt()
                return 1.0

            monkeypatch.setattr("agent.conversation_loop.jittered_backoff", interrupt_on_backoff)
        elif exit_path == "exception":
            agent.client.chat.completions.create.return_value = _response(calls=[_call(name="synthetic_unknown")])
            monkeypatch.setattr(agent, "_build_assistant_message", MagicMock(side_effect=KeyboardInterrupt))
        else:
            agent.client.chat.completions.create.return_value = _response()
        if exit_path == "exception":
            with pytest.raises(KeyboardInterrupt):
                agent.run_conversation("synthetic question")
        else:
            agent.run_conversation("synthetic question")
        assert not agent._tool_response_open
        assert agent._tool_response_barrier
        with pytest.raises(InterruptedError):
            agent._begin_tool_response(from_worker=True)

    def test_tgi_2_response_id_unique_across_turns(self):
        """A new turn must clear the old barrier without reusing a response ID."""
        agent = _make_agent()
        agent._disable_streaming = True
        records = []

        def create(**kwargs):
            records.append((agent._tool_response_id, agent._tool_response_barrier))
            return _response()

        agent.client.chat.completions.create.side_effect = create
        for _ in range(2):
            agent.run_conversation("synthetic question")
            assert agent._tool_response_barrier and not agent._tool_response_open
        assert records == [("resp-1", False), ("resp-2", False)]

    def test_tgi_2_each_request_attempt_gets_new_response_id(self, monkeypatch):
        """Provider retries must not reuse a response ID or mislabel tool starts."""
        received, records = [], []

        def start(call_id, name, args, *, identity=None):
            received.append(identity)

        agent = _make_agent(tool_start_callback=start, stream_delta_callback=lambda text: None)
        agent.api_mode = "chat_completions"
        requests = [
            openai.InternalServerError("synthetic failure", response=httpx.Response(
                500, request=httpx.Request("POST", "https://synthetic.invalid")), body=None),
            [_chunk()],
            [_make_stream_chunk(content="synthetic answer", finish_reason="stop")],
        ]

        def create(**kwargs):
            records.append(agent._tool_response_id)
            value = requests.pop(0)
            if isinstance(value, Exception):
                raise value
            return iter(value)

        client = MagicMock()
        client.chat.completions.create.side_effect = create
        monkeypatch.setattr(agent, "_create_request_openai_client", lambda **kwargs: client)
        monkeypatch.setattr(agent, "_close_request_openai_client", lambda *args, **kwargs: None)
        monkeypatch.setattr("agent.conversation_loop.jittered_backoff", lambda *args, **kwargs: 0)
        monkeypatch.setattr("run_agent.handle_function_call", lambda *args, **kwargs: '{"output":"synthetic"}')
        agent.run_conversation("synthetic question")
        assert len(records) == 3 and len(set(records)) == 3
        assert len(received) == 1 and received[0].response_id == records[1]
        assert received[0].call_id == "id-a"

    def test_tgi_2_stream_helper_retry_gets_new_response_id(self, monkeypatch):
        """A helper retry restarts generation slots and must allocate a new response ID."""
        received = []
        agent = _make_agent(tool_gen_callback=lambda i, n, *, identity=None: received.append(identity))
        r1 = agent._begin_tool_response()
        monkeypatch.setenv("HERMES_STREAM_RETRIES", "2")

        def failed_stream():
            yield _chunk()
            raise httpx.ConnectError("synthetic dropped stream")

        client = MagicMock()
        client.chat.completions.create.side_effect = [failed_stream(), iter([_chunk()])]
        monkeypatch.setattr(agent, "_create_request_openai_client", lambda **kwargs: client)
        monkeypatch.setattr(agent, "_close_request_openai_client", lambda *args, **kwargs: None)
        agent._interruptible_streaming_api_call({})
        assert len(received) == 2
        assert received[0].response_id == r1
        assert received[1].response_id != r1
        assert received[1].response_id == agent._tool_response_id
        assert client.chat.completions.create.call_count == 2

        # Each rejection must preserve the new response, including after a new turn clears the bar.
        r2 = agent._tool_response_id
        for action in (agent._bar_tool_workers, agent._end_tool_turn, agent._begin_tool_response):
            action()
            current = (agent._tool_response_id, agent._tool_response_open, agent._tool_response_barrier)
            agent.clear_interrupt()
            with pytest.raises(InterruptedError, match="tool response retired"):
                agent._begin_tool_response(from_worker=True, expected_id=r1)
            assert (agent._tool_response_id, agent._tool_response_open, agent._tool_response_barrier) == current
        assert r2 != agent._tool_response_id

        # A failure at retry begin must reach the joining thread before another provider request.
        agent._begin_tool_response()
        client.chat.completions.create.side_effect = [failed_stream()]
        before = client.chat.completions.create.call_count
        real_begin = agent._begin_tool_response

        def reject_worker(**kwargs):
            if kwargs.get("from_worker"):
                agent._bar_tool_workers()
            return real_begin(**kwargs)

        monkeypatch.setattr(agent, "_begin_tool_response", reject_worker)
        with pytest.raises(InterruptedError, match="tool response begin failed") as caught:
            agent._interruptible_streaming_api_call({})
        assert isinstance(caught.value.__cause__, InterruptedError)
        assert client.chat.completions.create.call_count == before + 1

    def test_tgi_2_agent_without_requests_has_no_response_id(self):
        """A direct-helper fixture must remain valid without inventing a response identity."""
        from tests.agent.test_tool_call_identity import _run_stream
        assert _make_agent()._tool_response_id is None
        agent = AIAgent.__new__(AIAgent)
        received = []
        agent.tool_gen_callback = lambda i, n, *, identity="not supplied": received.append(identity)
        agent.tool_gen_args_delta_callback = None
        agent._interrupt_requested = False
        agent.quiet_mode = True
        agent.verbose_logging = False
        agent.log_prefix = ""
        agent.stream_delta_callback = None
        agent.reasoning_callback = None
        agent._stream_callback = None
        agent.provider = "openrouter"
        agent.model = "synthetic-model"
        agent.base_url = "https://synthetic.invalid/v1"
        agent._touch_activity = lambda *args, **kwargs: None
        assert agent._tool_response_id is None and agent._tool_response_lock is None
        with patch.object(agent, "_close_request_openai_client"):
            _run_stream(agent)
        assert received == ["not supplied", "not supplied"]
        assert agent._tool_response_id is None

    def test_tgi_2_generation_delivery_serializes_retirement(self):
        """A retired response cannot deliver after the next turn resets consumer state."""
        agent = _make_agent()
        _assert_delivery_serializes_retirement(
            agent, lambda r: agent._fire_tool_gen_started(0, "terminal", call_id="id-a", response_id=r),
            begin_later=True,
        )
