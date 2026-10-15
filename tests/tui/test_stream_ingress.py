"""Reader isolation preserves required content and execution arguments under stalls."""
from __future__ import annotations

from dataclasses import replace
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hermes_cli.tui.services.stream_ingress import StreamIngress, StreamDeliveryError, DRAIN_EVENTS
from hermes_cli.tui.services.transcript import TranscriptService, producer_call_from_thread
from hermes_cli.tui.transcript.policy import POLICY


class HeldLoop:
    def __init__(self):
        self.callbacks = []
        self.wakes = 0

    def call_soon_threadsafe(self, fn, *args):
        self.callbacks.append((fn, args))
        if getattr(fn, '__name__', '') == 'drain_ui':
            self.wakes += 1

    def run(self):
        while self.callbacks:
            fn, args = self.callbacks.pop(0)
            fn(*args)


def make_live(policy=POLICY):
    loop = HeldLoop()
    app = SimpleNamespace(cli=SimpleNamespace(config={'display': {'output_history': {
        **policy.config_defaults()}}}, session_id='synthetic-session', agent=Mock()),
        _event_loop=loop, _unmounting=False)
    history = app._svc_transcript = TranscriptService(app)
    history.enabled, history.ready = False, True
    ingress = app._stream_ingress = StreamIngress(app)
    return app, history, ingress


def wait_worker(ingress):
    assert ingress.drain(time.monotonic() + 3)


def finish(ingress):
    assert ingress.close(time.monotonic() + 3)


def callback(name, values):
    def apply(*args, **kw):
        values.append((name, args, kw))
    apply.__name__ = name
    return apply


def test_ui_stall_cannot_hold_reader():
    """Provider reads must continue while display callbacks cannot run."""
    app, history, ingress = make_live()
    seen = []
    cb = callback('append_reasoning', seen)
    for _ in range(698):
        assert ingress.deliver(cb, 'synthetic chunk').accepted
    wait_worker(ingress)
    assert seen == []
    assert ingress.retained == 698
    assert app._event_loop.wakes == 1
    app._event_loop.run()
    assert len(seen) == 698
    assert history.ledger.payload_bytes == 0
    finish(ingress)


def test_complete_arguments_survive_preview_loss():
    """Execution must use provider arguments even when visual previews are omitted."""
    app, history, ingress = make_live(replace(POLICY, specialized_payload_bytes=16))
    seen = []
    ingress.deliver(callback('open_tool_generation', seen), 0, 'synthetic-tool')
    result = ingress.deliver(callback('append_generation_args_delta', seen), 0, 'synthetic-tool', '{"text":', '{"text":')
    assert not result.accepted
    arguments = {'text': 'synthetic complete argument', 'raw': '{ "text": "synthetic complete argument" }'}
    ingress.deliver(callback('start_tool_call', seen), 'call', 'synthetic-tool', arguments, 0, attempt='one')
    wait_worker(ingress)
    app._event_loop.run()
    start = next(row for row in seen if row[0] == 'start_tool_call')
    assert start[1][2] == arguments
    assert start[1][2]['raw'] == arguments['raw']
    finish(ingress)


def test_concurrent_submission_preserves_sequence():
    """Capture must preserve the insertion order across concurrent producers."""
    app, history, ingress = make_live()
    sequences = []
    lock = threading.Lock()
    def produce():
        for _ in range(100):
            result = ingress.deliver(callback('mark_response_stream_started', []))
            with lock:
                sequences.append(result.sequence)
    producers = [threading.Thread(target=produce) for _ in range(2)]
    for producer in producers:
        producer.start()
    for producer in producers:
        producer.join(3)
        assert not producer.is_alive()
    wait_worker(ingress)
    assert sorted(sequences) == list(range(1, 201))
    assert [item.event.sequence for item in ingress.projection] == list(range(1, 201))
    finish(ingress)


def test_mutable_arguments_cannot_change_admitted_event():
    """Later producer changes must not alter captured execution evidence."""
    app, history, ingress = make_live()
    values = []
    arguments = {'nested': {'text': 'synthetic original'}}
    ingress.deliver(callback('start_tool_call', values), 'call', 'synthetic-tool', arguments, None, attempt='one')
    arguments['nested']['text'] = 'synthetic changed'
    wait_worker(ingress)
    app._event_loop.run()
    assert values[0][1][2]['nested']['text'] == 'synthetic original'
    finish(ingress)


def test_all_stream_callbacks_avoid_ui_waits(monkeypatch):
    """Every reader callback must remain independent of the UI thread."""
    app, history, ingress = make_live()
    from textual.app import App
    monkeypatch.setattr(App, 'call_from_thread', Mock(side_effect=AssertionError('UI wait')))
    history.wait_ui = Mock(side_effect=AssertionError('archive UI wait'))
    seen = []
    for name, args in (
        ('mark_response_stream_started', ()), ('mark_response_stream_delta', ('synthetic',)),
        ('open_reasoning', ('Reasoning',)), ('append_reasoning', ('synthetic',)), ('close_reasoning', ()),
        ('open_tool_generation', (0, 'synthetic-tool')),
        ('append_generation_args_delta', (0, 'synthetic-tool', '{}', '{}')),
        ('start_tool_call', ('call', 'synthetic-tool', {}, 0)),
        ('append_tool_output', ('call', 'synthetic')),
        ('complete_tool_call', ('call', 'synthetic-tool', {}, 'synthetic result')),
        ('pause_response_stream', ()),
    ):
        kwargs = {'is_error': False, 'summary': None} if name == 'complete_tool_call' else {}
        producer_call_from_thread(app, callback(name, seen), *args, **kwargs)
    wait_worker(ingress)
    assert seen == []
    finish(ingress)


def test_preview_pressure_cannot_corrupt_execution():
    """Optional visual work must not change the executed arguments."""
    app, history, ingress = make_live(replace(POLICY, specialized_payload_bytes=256))
    seen = []
    preview = callback('append_generation_args_delta', seen)
    omitted = False
    for _ in range(32):
        result = ingress.deliver(preview, 0, 'synthetic-tool', 'x' * 16, 'x' * 16)
        omitted |= not result.accepted
    assert omitted
    arguments = {'text': 'synthetic provider argument'}
    executed = dict(arguments)
    ingress.deliver(callback('start_tool_call', seen), 'call', 'synthetic-tool', arguments, 0, attempt='one')
    wait_worker(ingress)
    app._event_loop.run()
    assert executed == arguments == next(row[1][2] for row in seen if row[0] == 'start_tool_call')
    finish(ingress)


def test_oversized_event_fails_without_waiting():
    """A payload that cannot fit must fail explicitly rather than block the reader."""
    app, history, ingress = make_live(replace(POLICY, writer_queue_bytes=POLICY.writer_batch_bytes))
    result = ingress.submit(ingress.event('append_reasoning', ('x' * POLICY.writer_batch_bytes,)))
    assert not result.accepted and ingress.failure == (1, 'capacity')
    assert app.cli.agent.interrupt.called
    assert history._capture_gap
    assert ingress.retained == 0
    finish(ingress)


def test_rejected_payload_is_sized_before_copying_producer_values():
    """Oversized dataclass payloads must not allocate detached copies before reservation."""
    from dataclasses import dataclass
    from hermes_cli.tui.transcript.policy import encoded_size_up_to

    class ProducerText(str):
        def __deepcopy__(self, memo):
            raise AssertionError('Rejected producer text must not be copied')

    @dataclass
    class Envelope:
        text: str

    envelope = Envelope(ProducerText('synthetic' * POLICY.writer_batch_bytes))
    app, history, ingress = make_live()
    assert not ingress.submit(ingress.event('append_reasoning', (envelope,))).accepted
    assert app.cli.agent.interrupt.called and history._capture_gap
    small = ({'escaped': '\n☃', 'values': [None, True, 17]}, {})
    assert ingress._size(small, 4096) == encoded_size_up_to(small, 4096) * 4
    finish(ingress)


def test_disabled_capture_keeps_required_content_order():
    """Legacy mode must preserve required text through bounded live delivery."""
    app, history, ingress = make_live()
    seen = []
    for index in range(20):
        ingress.deliver(callback('append_reasoning', seen), str(index))
    wait_worker(ingress)
    assert ingress.payload_bytes == history.ledger.payload_bytes > 0
    app._event_loop.run()
    assert [row[1][0] for row in seen] == [str(index) for index in range(20)]
    assert history.ledger.payload_bytes == 0
    finish(ingress)


def test_adjacent_preview_join_preserves_unicode():
    """Preview batching must preserve the argument parser input and UTF-8 count."""
    app, history, ingress = make_live()
    seen = []
    cb = callback('append_generation_args_delta', seen)
    for delta, accumulated in (('{"text":"', '{"text":"'), ('é', '{"text":"é'), ('🧪"}', '{"text":"é🧪"}')):
        ingress.deliver(cb, 0, 'synthetic-tool', delta, accumulated)
    wait_worker(ingress)
    app._event_loop.run()
    assert ''.join(row[1][2] for row in seen) == '{"text":"é🧪"}'
    assert seen[-1][1][3] == len('{"text":"é🧪"}'.encode())
    finish(ingress)


def test_lifecycle_barrier_prevents_cross_start_merge():
    """Final arguments must remain the lifecycle boundary for earlier previews."""
    app, history, ingress = make_live()
    seen = []
    ingress.deliver(callback('append_generation_args_delta', seen), 0, 'synthetic-tool', '{', '{')
    ingress.deliver(callback('start_tool_call', seen), 'call', 'synthetic-tool', {'text': 'synthetic'}, 0)
    ingress.deliver(callback('append_generation_args_delta', seen), 0, 'synthetic-tool', '}', '{}')
    wait_worker(ingress)
    app._event_loop.run()
    assert [row[0] for row in seen][-1] == 'start_tool_call'
    assert seen[-1][1][2] == {'text': 'synthetic'}
    finish(ingress)


def test_parallel_calls_never_share_preview_bytes():
    """Sibling calls with the same name must keep separate parser input."""
    app, history, ingress = make_live()
    seen = []
    cb = callback('append_generation_args_delta', seen)
    ingress.deliver(cb, 0, 'synthetic-tool', 'A', 'A')
    ingress.deliver(cb, 1, 'synthetic-tool', 'B', 'B')
    wait_worker(ingress)
    app._event_loop.run()
    assert [(row[1][0], row[1][2]) for row in seen] == [(0, 'A'), (1, 'B')]
    finish(ingress)


def test_one_wake_bounds_ui_message_growth():
    """A stalled event loop must not accumulate one UI message per provider chunk."""
    app, history, ingress = make_live()
    cb = callback('append_generation_args_delta', [])
    for _ in range(10_000):
        ingress.deliver(cb, 0, 'synthetic-tool', 'x', 'x')
    wait_worker(ingress)
    assert app._event_loop.wakes == 1
    assert ingress.retained <= 2
    finish(ingress)


def test_drain_yields_before_input_starves(monkeypatch):
    """Projection must yield so keyboard input can continue under stream pressure."""
    app, history, ingress = make_live()
    seen = []
    cb = callback('mark_response_stream_started', seen)
    for _ in range(DRAIN_EVENTS + 10):
        ingress.deliver(cb)
    wait_worker(ingress)
    ingress.drain_ui()
    assert 0 < len(seen) <= DRAIN_EVENTS
    seen.clear()
    from itertools import chain, repeat
    # Age instrumentation also samples time; retain the elapsed deadline value.
    clock = chain((0.0, 0.0), repeat(0.005))
    monkeypatch.setattr('hermes_cli.tui.services.stream_ingress.time.monotonic', lambda: next(clock))
    ingress.drain_ui()
    assert len(seen) == 1
    monkeypatch.undo()
    finish(ingress)


def test_retry_rejects_old_attempt_events():
    """An old completion must not finish the replacement call."""
    app, history, ingress = make_live()
    seen = []
    start = callback('start_tool_call', seen)
    end = callback('complete_tool_call', seen)
    ingress.deliver(start, 'call', 'synthetic-tool', {}, None, attempt='old')
    ingress.deliver(start, 'call', 'synthetic-tool', {}, None, attempt='new')
    ingress.deliver(end, 'call', 'synthetic-tool', {}, 'old', is_error=False, summary=None, attempt='old')
    ingress.deliver(end, 'call', 'synthetic-tool', {}, 'new', is_error=False, summary=None, attempt='new')
    wait_worker(ingress)
    app._event_loop.run()
    assert [row[2]['attempt'] for row in seen] == ['old', 'new', 'new']
    finish(ingress)


def test_callback_failure_cannot_report_success(caplog):
    """Required delivery failure must interrupt the response and retain a traceback."""
    from run_agent import AIAgent
    from unittest.mock import MagicMock
    agent = MagicMock()
    agent.reasoning_callback = Mock(side_effect=StreamDeliveryError('capacity'))
    agent._stream_callback_failed = lambda error: AIAgent._stream_callback_failed(agent, error)
    with pytest.raises(StreamDeliveryError):
        AIAgent._fire_reasoning_delta(agent, 'synthetic private text')
    assert agent.interrupt.called
    assert 'Stream callback failed' in caplog.text
    assert 'synthetic private text' not in caplog.text
    assert any(record.exc_info is not None for record in caplog.records)


def test_live_output_keeps_its_charge_until_the_consumer_finishes():
    """Queue transfer must not make retained live bytes disappear from the ledger."""
    import asyncio
    from hermes_cli.tui.services.io import IOService
    app, history, ingress = make_live()
    app._output_queue = asyncio.Queue(maxsize=1)
    app.io = IOService(app)
    app.io.write_output('synthetic first')
    app.io.write_output('synthetic second')
    wait_worker(ingress)
    ingress.drain_ui()
    assert ingress.retained == 2 and history.ledger.payload_bytes > 0
    first = app._output_queue.get_nowait()
    assert first.text == 'synthetic first'
    first.release()
    ingress.drain_ui()
    second = app._output_queue.get_nowait()
    assert second.text == 'synthetic second'
    second.release()
    assert ingress.retained == history.ledger.payload_bytes == 0
    finish(ingress)


def test_pipe_pressure_waits_without_marking_network_capture_lost():
    """Local terminal reads preserve backpressure while required reader overflow stays explicit."""
    app, history, ingress = make_live(replace(POLICY, stream_ingress_events=1))
    seen = []
    cb = callback('append_reasoning', seen)
    ingress.deliver(cb, 'synthetic first')
    wait_worker(ingress)
    accepted = []
    producer = threading.Thread(target=lambda: accepted.append(ingress.submit_pipe(
        ingress.event('append_reasoning', ('synthetic second',), callback=cb))))
    producer.start()
    threading.Event().wait(0.02)
    assert producer.is_alive() and ingress.failure is None
    app._event_loop.run()
    producer.join(2)
    assert not producer.is_alive() and accepted[0].accepted
    wait_worker(ingress)
    app._event_loop.run()
    assert [row[1][0] for row in seen] == ['synthetic first', 'synthetic second']
    assert not history._capture_gap
    finish(ingress)


@pytest.mark.asyncio
async def test_textual_projection_preserves_tool_arguments_without_duplicate_capture(monkeypatch):
    """The production bridge creates and completes the intended view on the event loop."""
    import asyncio
    from hermes_cli.tui.app import HermesApp
    app = HermesApp(cli=None)
    app._svc_transcript.enabled = False
    app._svc_transcript.ready = True
    async with app.run_test(size=(100, 35)) as pilot:
        ingress = app._stream_ingress
        def deliver():
            app.call_from_thread(app.open_tool_generation, 0, 'terminal')
            app.call_from_thread(app.append_generation_args_delta, 0, 'terminal', '{"command":"echo synthetic"}', '{"command":"echo synthetic"}')
            app.call_from_thread(app.start_tool_call, 'synthetic-call', 'terminal', {'command': 'echo synthetic'}, 0, attempt='one')
            app.call_from_thread(app.complete_tool_call, 'synthetic-call', 'terminal', {'command': 'echo synthetic'}, '{"output":"","exit_code":0}',
                                 is_error=False, summary=None, result_lines=[], attempt='one')
        await asyncio.to_thread(deliver)
        await asyncio.to_thread(wait_worker, ingress)
        async def wait_for_required_completion():
            while not app._svc_tools.history_by_id('synthetic-call') and ingress.failure is None:
                await asyncio.sleep(0.01)
        # Frame B bounds launches; required mount work can span several frames.
        await asyncio.wait_for(wait_for_required_completion(), timeout=3)
        assert ingress.failure is None, (ingress.failure, ingress.retained)
        view = app._svc_tools.history_by_id('synthetic-call')[-1]
        assert view.args == {'command': 'echo synthetic'}
        assert view.state.name == 'DONE'
        assert ingress.failure is None


@pytest.mark.asyncio
async def test_legacy_transition_drains_live_delivery_before_session_mutation():
    """Storage-disabled sessions must not move accepted text into the child session."""
    import asyncio
    app, history, ingress = make_live()
    seen = []
    ingress.deliver(callback('append_reasoning', seen), 'synthetic parent content')
    wait_worker(ingress)
    transition = asyncio.create_task(history.prepare_session_transition('branch'))
    await asyncio.sleep(0.02)
    assert not transition.done()
    assert ingress.transition_token is not None
    app._event_loop.run()
    record = await transition
    assert len(seen) == 1
    app.cli.session_id = 'synthetic-child'
    await history.complete_session_transition('synthetic-child', 'branch', record['token'], record['parent_id'])
    assert history.generation == 1 and ingress.transition_token is None
    assert not ingress.projection
    finish(ingress)


def test_bound_reader_cannot_retag_late_content_for_the_child_capture():
    """An old reader must stop without capturing content or interrupting its replacement."""
    app, history, ingress = make_live()
    ingress.bind_turn()
    old = ingress.event('append_reasoning', ('synthetic old',))
    token = 'synthetic-transition'
    ingress.gate(token)
    history.generation += 1
    history.capture_id = 'synthetic-child-capture'
    app.cli.session_id = 'synthetic-child'
    ingress.rebind(token)
    late = ingress.event('append_reasoning', ('synthetic late',))
    assert late.session_id == old.session_id and late.capture_generation == old.capture_generation
    with pytest.raises(StreamDeliveryError, match='stale'):
        ingress.submit_required(late)
    assert not app.cli.agent.interrupt.called
    ingress.bind_turn()
    child = ingress.event('append_reasoning', ('synthetic child',), callback=callback('append_reasoning', []))
    assert ingress.submit_required(child).accepted
    wait_worker(ingress)
    app._event_loop.run()
    finish(ingress)
