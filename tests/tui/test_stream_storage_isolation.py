"""Accepted reader content stays with its capture across pressure and transitions."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hermes_cli.tui.services.stream_ingress import StreamIngress
from hermes_cli.tui.transcript.policy import POLICY
from tests.tui.test_transcript_capture import make_capture, drain, finish as finish_capture
from tests.tui.test_stream_ingress import HeldLoop, callback, wait_worker


def archive(tmp_path, policy=POLICY):
    db, history = make_capture(tmp_path)
    history.begin_turn('synthetic question')
    drain(history)
    history.policy = policy
    history.store.policy = history.writer.policy = history.ledger.policy = policy
    app = history.app
    app._svc_transcript = history
    app._event_loop = HeldLoop()
    app._output_queue = asyncio.Queue(maxsize=4096)
    app._output_panel = SimpleNamespace(history_window=None, current_message=None, children=[], query=lambda _: [])
    app._svc_tools = SimpleNamespace(_tool_views_by_id={})
    app._svc_browse = Mock()
    app.screen_stack = []
    history._show_failure = Mock()
    history.show_capacity = Mock()
    ingress = app._stream_ingress = StreamIngress(app)
    return db, history, ingress


def cleanup(db, history, ingress):
    ingress.close(time.monotonic() + 3)
    finish_capture(db, history)


def start(ingress, attempt='one', name='synthetic-tool', arguments=None, seen=None):
    return ingress.deliver(callback('start_tool_call', seen if seen is not None else []),
        'call', name, arguments or {}, None, attempt=attempt)


def complete(ingress, attempt='one', text='synthetic result', seen=None, **kwargs):
    return ingress.deliver(callback('complete_tool_call', seen if seen is not None else []),
        'call', 'synthetic-tool', {}, text, attempt=attempt,
        is_error=kwargs.pop('is_error', False), summary=kwargs.pop('summary', None), **kwargs)


def test_closed_turn_keeps_admitted_tool_completion_visible(tmp_path):
    """A fast reader must not retire queued tool completion before the UI sees it."""
    db, history, ingress = archive(tmp_path)
    seen = []
    start(ingress, seen=seen)
    complete(ingress, seen=seen)
    old_identity = ingress.event('turn-end')
    ingress.submit_required(old_identity)
    wait_worker(ingress)
    assert history.turn_id is None
    app = history.app
    app._event_loop.run()
    assert len(seen) == 2
    assert not ingress.submit(old_identity).accepted
    cleanup(db, history, ingress)


def test_admission_identity_survives_delayed_ui_start(tmp_path):
    """Valid capture must not depend on mounted views, and stale retries must not contaminate it."""
    db, history, ingress = archive(tmp_path)
    seen = []
    start(ingress, 'old', seen=seen)
    ingress.deliver(callback('append_tool_output', seen), 'call', 'old output', attempt='old')
    complete(ingress, 'old', text='old result', seen=seen)
    start(ingress, 'new', seen=seen)
    ingress.deliver(callback('append_tool_output', seen), 'call', 'rejected stale', attempt='old')
    complete(ingress, 'old', text='rejected stale result', seen=seen)
    ingress.deliver(callback('append_tool_output', seen), 'call', 'new output', attempt='new')
    complete(ingress, 'new', seen=seen)
    wait_worker(ingress)
    drain(history)
    assert seen == []
    sources = [history.store.read_source(source, 0, POLICY.read_page_bytes).records for source in history._sources]
    text = ''.join(row['text'] for rows in sources for row in rows)
    assert 'old output' in text and 'new output' in text
    assert 'rejected stale' not in text
    tools = [entry for entry in history.store.page_entries(history.store.session_id, None, 'forward', 32, POLICY.read_page_bytes).records if entry['kind'] == 'tool']
    assert [entry['metadata']['attempt'] for entry in tools] == ['old', 'new']
    assert tools[1]['metadata']['retry_of_entry_id'] == tools[0]['entry_id']
    cleanup(db, history, ingress)


def test_archive_stall_cannot_hold_reader(tmp_path, monkeypatch):
    """Archive backpressure must not make provider reads time out."""
    db, history, ingress = archive(tmp_path)
    release = threading.Event()
    entered = threading.Event()
    original = history.store.append_batch
    def blocked(*args):
        entered.set()
        assert release.wait(3)
        return original(*args)
    monkeypatch.setattr(history.store, 'append_batch', blocked)
    accepted = [ingress.submit_required(ingress.event('assistant', ('synthetic output\n',))) for _ in range(698)]
    assert entered.wait(2)
    assert all(result.accepted for result in accepted)
    assert not release.is_set()
    assert history.writer.thread.is_alive()
    release.set()
    wait_worker(ingress)
    drain(history)
    source = history._assistant_source
    assert history._sources[source]['offset'] == len('synthetic output\n') * 698
    cleanup(db, history, ingress)


def test_handoff_saturation_cannot_block_source_creation(tmp_path):
    """Accepted payloads must leave enough workspace for their own transfer."""
    policy = replace(POLICY, resident_payload_bytes=POLICY.projection_workspace_bytes(1) + POLICY.read_page_bytes,
                     writer_queue_bytes=POLICY.writer_batch_bytes)
    db, history, ingress = archive(tmp_path, policy)
    result = ingress.submit(ingress.event('assistant', ('synthetic' * 20_000,)))
    if result.accepted:
        wait_worker(ingress)
        assert history._assistant_source is not None
    else:
        assert ingress.failure[1] == 'capacity'
        assert history.app.cli.agent.interrupt.called
    assert history.ledger.payload_bytes <= policy.resident_payload_bytes
    cleanup(db, history, ingress)


def test_required_overflow_marks_capture_incomplete(tmp_path, monkeypatch):
    """Capacity loss must interrupt the response instead of reporting complete capture."""
    db, history, ingress = archive(tmp_path, replace(POLICY, stream_ingress_events=1))
    release = threading.Event()
    entered = threading.Event()
    original = ingress._capture
    def blocked(event, item=None):
        entered.set()
        assert release.wait(3)
        return original(event, item)
    monkeypatch.setattr(ingress, '_capture', blocked)
    assert ingress.submit(ingress.event('assistant', ('synthetic accepted',))).accepted
    assert entered.wait(2)
    rejected = ingress.submit(ingress.event('assistant', ('synthetic rejected',)))
    assert not rejected.accepted
    assert history._capture_gap and history.app.cli.agent.interrupt.called
    release.set()
    wait_worker(ingress)
    drain(history)
    cleanup(db, history, ingress)


def test_writer_failure_visible_after_ui_stall(tmp_path, monkeypatch):
    """Storage failure must interrupt reads before the UI can display the failure."""
    db, history, ingress = archive(tmp_path)
    def fail(*args):
        raise OSError('synthetic storage failure')
    monkeypatch.setattr(history.store, 'append_batch', fail)
    ingress.submit_required(ingress.event('assistant', ('synthetic retained',)))
    until = time.monotonic() + 2
    while ingress.failure is None and time.monotonic() < until:
        threading.Event().wait(0.005)
    assert ingress.failure is not None
    assert history.app.cli.agent.interrupt.called
    assert not history._show_failure.called
    history.app._event_loop.run()
    assert history._show_failure.called
    cleanup(db, history, ingress)


def test_retry_cannot_erase_capture_gap(tmp_path, monkeypatch):
    """Storage retry must not invent rejected bytes or reopen the interrupted response."""
    db, history, ingress = archive(tmp_path, replace(POLICY, stream_ingress_events=1))
    release = threading.Event()
    entered = threading.Event()
    original = ingress._capture
    def block(event, item=None):
        entered.set()
        assert release.wait(3)
        return original(event, item)
    monkeypatch.setattr(ingress, '_capture', block)
    ingress.submit_required(ingress.event('assistant', ('synthetic prefix',)))
    assert entered.wait(2)
    rejected = ingress.submit(ingress.event('assistant', ('synthetic gap',)))
    assert rejected.sequence == 2 and not rejected.accepted
    release.set()
    wait_worker(ingress)
    drain(history)
    history.writer.retry()
    drain(history)
    assert history._capture_gap
    assert ingress.failure == (2, 'capacity')
    assert not ingress.submit(ingress.event('assistant', ('synthetic invented continuation',))).accepted
    source = history._assistant_source
    page = history.store.read_source(source, 0, POLICY.read_page_bytes)
    assert ''.join(row['text'] for row in page.records) == 'synthetic prefix'
    cleanup(db, history, ingress)


def test_close_deadline_keeps_incomplete_capture_visible(tmp_path, monkeypatch):
    """Shutdown must report incomplete capture when the accepted prefix cannot drain."""
    db, history, ingress = archive(tmp_path)
    release = threading.Event()
    entered = threading.Event()
    original = ingress._capture
    def block(event, item=None):
        entered.set()
        assert release.wait(3)
        return original(event, item)
    monkeypatch.setattr(ingress, '_capture', block)
    ingress.submit_required(ingress.event('assistant', ('synthetic accepted',)))
    assert entered.wait(2)
    assert not ingress.close(time.monotonic() + 0.01)
    assert history._capture_gap
    release.set()
    ingress.thread.join(2)
    assert not ingress.thread.is_alive()
    finish_capture(db, history)


def test_queued_terminal_completion_preserves_parser_selection(tmp_path):
    """Queued completion must preserve raw evidence and the empty versus streamed source gates."""
    db, history, ingress = archive(tmp_path)
    seen = []
    start(ingress, 'empty')
    complete(ingress, 'empty', text='{"output":"","exit_code":0}', result_lines=[], seen=seen)
    start(ingress, 'malformed')
    complete(ingress, 'malformed', text='{"output":42}', result_lines=None, seen=seen)
    start(ingress, 'live')
    ingress.deliver(callback('append_tool_output', []), 'call', 'synthetic live', attempt='live')
    complete(ingress, 'live', text='{"output":"synthetic blob"}', result_lines=None, seen=seen)
    wait_worker(ingress)
    drain(history)
    rows = [row for row in history.store.page_entries(history.store.session_id, None, 'forward', 32, POLICY.read_page_bytes).records if row['kind'] == 'tool']
    empty, malformed, live = rows
    assert empty['sealed']
    assert history._sources[empty['metadata']['stream_source_id']]['selection'] == 'stream-copy'
    assert history._sources[malformed['metadata']['result_source_id']]['selection'] == 'display'
    assert history._sources[live['metadata']['result_source_id']]['selection'] == 'nondisplay'
    assert live['metadata']['final_display_source_id'] == live['metadata']['stream_source_id']
    assert history.store.read_source(empty['metadata']['result_source_id'], 0, POLICY.read_page_bytes).records[0]['text'] == '{"output":"","exit_code":0}'
    assert seen == []
    cleanup(db, history, ingress)


def test_queued_completion_preserves_resolved_outcome(tmp_path, monkeypatch):
    """Ingress must transport the execution outcome without reclassifying envelope content."""
    db, history, ingress = archive(tmp_path)
    monkeypatch.setattr('agent.tool_result_classification.classify_tool_failure', Mock(side_effect=AssertionError('ingress classification')))
    start(ingress, 'error')
    complete(ingress, 'error', text='{"success":true}', is_error=True)
    start(ingress, 'success')
    complete(ingress, 'success', text='{"error":"synthetic envelope"}', is_error=False)
    wait_worker(ingress)
    drain(history)
    rows = [row for row in history.store.page_entries(history.store.session_id, None, 'forward', 32, POLICY.read_page_bytes).records if row['kind'] == 'tool']
    assert [(row['metadata']['phase'], row['metadata']['outcome']) for row in rows] == [('ERROR', 'error'), ('DONE', 'success')]
    cleanup(db, history, ingress)


@pytest.mark.asyncio
async def test_session_preflight_includes_accepted_ingress_prefix(tmp_path, monkeypatch):
    """Session mutation must follow the old prefix and its committed projection barrier."""
    db, history, ingress = archive(tmp_path)
    entered, release = threading.Event(), threading.Event()
    original = ingress._capture
    def blocked(event, item=None):
        entered.set()
        assert release.wait(3)
        return original(event, item)
    monkeypatch.setattr(ingress, '_capture', blocked)
    ingress.submit_required(ingress.event('assistant', ('synthetic parent prefix',)))
    assert entered.wait(2)
    transition = asyncio.create_task(history.prepare_session_transition('compression'))
    await asyncio.sleep(0.01)
    assert not transition.done()
    assert ingress.transition_token is not None
    release.set()
    result = await transition
    assert result['ingress_cutoff'] == 1
    assert result['cutoff'] == db.transcript_cutoff(history.store.session_id)
    assert history.writer.pending_bytes == 0
    history.abort_session_transition()
    cleanup(db, history, ingress)


def test_transition_gate_cannot_block_or_retag_reader_submission(tmp_path):
    """Transition rejection must remain immediate and preserve parent ownership."""
    db, history, ingress = archive(tmp_path)
    parent = ingress.event('assistant', ('synthetic parent',))
    ingress.submit_required(parent)
    cutoff = ingress.gate('synthetic-transition')
    result = ingress.submit(parent)
    assert not result.accepted and result.transition_token == 'synthetic-transition'
    assert ingress.sequence == cutoff
    wait_worker(ingress)
    assert history.store.session_id == parent.session_id
    ingress.reopen('different-token')
    assert ingress.transition_token == 'synthetic-transition'
    ingress.reopen('synthetic-transition')
    assert ingress.submit(parent).accepted
    wait_worker(ingress)
    cleanup(db, history, ingress)


@pytest.mark.asyncio
async def test_same_session_resume_preserves_pending_delivery(tmp_path):
    """Resuming the current session must preserve queued work and its generation."""
    db, history, ingress = archive(tmp_path)
    values = []
    ingress.deliver(callback('open_tool_generation', values), 0, 'synthetic-tool')
    wait_worker(ingress)
    generation, capture = history.generation, history.capture_id
    token = 'synthetic-transition'
    history._transition = dict(token=token)
    ingress.gate(token)
    await history.complete_session_transition(history.store.session_id, 'resume', token)
    assert history.generation == generation and history.capture_id == capture
    assert ingress.retained == 1 and ingress.transition_token is None
    history.app._event_loop.run()
    assert len(values) == 1
    cleanup(db, history, ingress)


@pytest.mark.asyncio
async def test_failed_child_binding_cannot_reopen_parent_ingress(tmp_path, monkeypatch):
    """A committed child must stay gated after binding failure and duplicate success."""
    from hermes_cli.tui.transcript.store import TranscriptStore
    db, history, ingress = archive(tmp_path)
    transition = await history.prepare_session_transition('compression')
    db.ensure_session('synthetic-child', source='cli')
    def fail(*args):
        raise OSError('synthetic child binding failure')
    monkeypatch.setattr(TranscriptStore, 'open_capture', fail)
    generation = history.generation
    with pytest.raises(OSError):
        await history.complete_session_transition('synthetic-child', 'compression', transition['token'], transition['parent_id'])
    assert history.generation == generation + 1
    assert history.store.session_id == 'synthetic-child'
    assert ingress.transition_token == transition['token']
    await history.complete_session_transition('synthetic-child', 'compression', transition['token'], transition['parent_id'])
    assert history.generation == generation + 1
    assert not ingress.submit(ingress.event('assistant', ('synthetic late parent',))).accepted
    ingress.close(time.monotonic() + 3)
    db.close()


def test_copy_snapshot_excludes_pending_ingress_and_stale_callbacks(tmp_path, monkeypatch):
    """Copy cutoffs must exclude later receipts and replacement-session callbacks."""
    db, history, ingress = archive(tmp_path)
    start(ingress)
    ingress.deliver(callback('append_tool_output', []), 'call', 'synthetic committed\n', attempt='one')
    wait_worker(ingress)
    drain(history)
    entry = history._tool_entries[('call', 'one')]
    frozen = history.store.freeze_copy_plan((entry,), 32, POLICY.read_page_bytes, source_copy=True)
    entered, release = threading.Event(), threading.Event()
    original = ingress._capture
    def blocked(event, item=None):
        entered.set()
        assert release.wait(3)
        return original(event, item)
    monkeypatch.setattr(ingress, '_capture', blocked)
    ingress.deliver(callback('append_tool_output', []), 'call', 'synthetic later\n', attempt='one')
    assert entered.wait(2)
    assert history.store.freeze_copy_plan((entry,), 32, POLICY.read_page_bytes, source_copy=True) == frozen
    release.set()
    wait_worker(ingress)
    drain(history)
    assert history.store.freeze_copy_plan((entry,), 32, POLICY.read_page_bytes, source_copy=True) != frozen
    assert 'synthetic later' not in str(frozen)
    values = []
    ingress.deliver(callback('open_tool_generation', values), 0, 'synthetic-tool')
    wait_worker(ingress)
    history.generation += 1
    history.app._event_loop.run()
    assert values == [] and ingress.retained == 0
    cleanup(db, history, ingress)
