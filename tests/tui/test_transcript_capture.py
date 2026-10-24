"""Capture and pressure contracts preserve content independently of display buffers."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hermes_cli.tui.services.transcript import TranscriptService, ArchiveWriter
from hermes_cli.tui.transcript.policy import POLICY, operation_size
from hermes_cli.tui.transcript.store import TranscriptStore
from tests.tui.test_transcript_store import make_store, batch


def make_capture(tmp_path, policy=POLICY):
    db, store = make_store(tmp_path)
    store.close_capture("synthetic-capture", "complete")
    cli = SimpleNamespace(config={"display": {}},
                          agent=Mock(), preflight_output_history=lambda: (db, store.session_id))
    app = SimpleNamespace(cli=cli, _event_loop=None, _unmounting=False, _svc_bash=Mock())
    service = TranscriptService(app)
    assert service.preflight()
    if policy is not POLICY:
        service.store.policy = policy
        service.writer.policy = policy
    return db, service


def drain(service):
    assert service.writer.drain(time.monotonic() + 5)


def entries(service):
    drain(service)
    return service.store.page_entries(service.store.session_id, None, "forward", 1000,
                                      POLICY.read_page_bytes).records


def finish(db, service):
    service.writer.finish(time.monotonic() + 5)
    service.closed = True
    db.close()


@pytest.mark.parametrize("text", ["print(101)\n", "print('λ')\nprint('synthetic')\n"])
def test_small_projection_uses_one_receipt_to_avoid_redundant_commits(tmp_path, text):
    """A small revision must need one durable transaction while preserving source and segment bytes."""
    db, service = make_capture(tmp_path)
    try:
        entry = service.reserve_entry("code")
        source = service.reserve_source(entry, "assistant")
        start, end = service.append_source(source, text)
        drain(service)
        before = service.writer.operation
        receipt = service.project(entry, text, source_id=source, start=start, end=end)
        assert service.writer.operation - before == 1
        assert receipt.result(timeout=5)["revisions"]
        descriptor = service.store.lookup_entry(service.store.session_id, entry)
        page = service.store.read_segments(entry, descriptor["current_revision"], None, POLICY.read_page_bytes)
        assert "".join(segment["text"] for segment in page.records) == text
        assert page.records[0]["source_ranges"] == [dict(source_id=source, start_byte=start, end_byte=end)]
        assert service.store.read_source(source, 0, POLICY.read_page_bytes).records[0]["text"] == text
    finally:
        finish(db, service)


def test_large_projection_keeps_stages_bounded_before_publication(tmp_path, monkeypatch):
    """Multi-slice revisions must retain bounded staging and preserve every source row."""
    policy = replace(POLICY, segment_rows=1)
    db, service = make_capture(tmp_path, policy)
    try:
        text = "first\nsecond\nthird\n"
        entry = service.reserve_entry("code")
        source = service.reserve_source(entry, "assistant")
        start, end = service.append_source(source, text)
        drain(service)
        submit = service.writer.submit
        operations = []

        def checked(records, **kwargs):
            operations.append(records)
            assert operation_size(service.store.session_id, service.capture_id,
                                  service.writer.operation + 1, records) <= policy.writer_batch_bytes
            return submit(records, **kwargs)

        monkeypatch.setattr(service.writer, "submit", checked)
        receipt = service.project(entry, text, source_id=source, start=start, end=end)
        assert receipt.result(timeout=5)["revisions"]
        assert len(operations) > 1
        assert operations[0][0]["record"] == "stage_revision"
        assert operations[-1][0]["record"] == "publish_revision"
        page = service.store.read_segments(entry, 1, None, policy.read_page_bytes)
        assert [segment["text"] for segment in page.records] == text.splitlines(keepends=True)
        assert all(segment["logical_rows"] <= policy.segment_rows for segment in page.records)
    finally:
        finish(db, service)


def test_small_projection_falls_back_when_combined_metadata_exceeds_batch_capacity(tmp_path):
    """Grouping a small body must not exceed the existing full operation byte limit."""
    policy = replace(POLICY, writer_batch_bytes=16_384)
    db, service = make_capture(tmp_path, policy)
    try:
        entry = service.reserve_entry("code", metadata={"caption": "s" * 12_000})
        source = service.reserve_source(entry, "assistant")
        text = "v"
        start, end = service.append_source(source, text)
        drain(service)
        before = service.writer.operation
        receipt = service.project(entry, text, source_id=source, start=start, end=end,
                                  continuation={"synthetic": "s" * 6_000})
        assert service.writer.operation - before == 3
        assert receipt.result(timeout=5)["revisions"]
        page = service.store.read_segments(entry, 1, None, policy.read_page_bytes)
        assert "".join(segment["text"] for segment in page.records) == text
        assert not service.writer.failed
    finally:
        finish(db, service)


def test_grouped_projection_releases_the_condition_while_waiting_for_capacity(tmp_path, monkeypatch):
    """A full queue must let the writer drain while a grouped projection waits for admission."""
    db, service = make_capture(tmp_path)
    entered, release, blocked = threading.Event(), threading.Event(), threading.Event()
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        blocker = service.reserve_entry("prose")
        entry = service.reserve_entry("code")
        source = service.reserve_source(entry, "assistant")
        start, end = service.append_source(source, "v")
        drain(service)
        policy = replace(POLICY, writer_batch_bytes=4096, writer_queue_bytes=4096)
        service.store.policy = service.writer.policy = policy
        record = dict(record="revision", entry_id=blocker, revision=1,
                      sealed=True, metadata={"caption": ""})
        size = operation_size(service.store.session_id, service.capture_id,
                              service.writer.operation + 1, [record])
        record["metadata"]["caption"] = "s" * (policy.writer_queue_bytes - size)
        append, wait = service.store.append_batch, service.writer.condition.wait

        def held(*args):
            if not entered.is_set():
                entered.set()
                assert release.wait(5)
            return append(*args)

        def waiting(timeout=None):
            if threading.current_thread() is not service.writer.thread:
                blocked.set()
            return wait(timeout)

        monkeypatch.setattr(service.store, "append_batch", held)
        monkeypatch.setattr(service.writer.condition, "wait", waiting)
        first = service.writer.submit([record])
        assert entered.wait(5)
        with service.writer.condition:
            assert service.writer.pending_bytes == policy.writer_queue_bytes
        projected = executor.submit(service.project, entry, "v", source_id=source, start=start, end=end)
        assert blocked.wait(5)
        assert not projected.done()
        release.set()
        assert first.result(timeout=5)["revisions"]
        assert projected.result(timeout=5).result(timeout=5)["revisions"]
        with service.writer.condition:
            assert service.writer.pending_bytes <= policy.writer_queue_bytes
        assert service.store.read_segments(entry, 1, None, policy.read_page_bytes).records[0]["text"] == "v"
    finally:
        release.set()
        executor.shutdown(wait=True)
        finish(db, service)


def test_partial_commits_do_not_wake_drainers_without_blocked_producers(tmp_path, monkeypatch):
    """Drainers need the empty queue, so partial commits must not create repeated wakeups."""
    db, store = make_store(tmp_path)
    entered, release, waiting = threading.Event(), threading.Event(), threading.Event()
    original_append = store.append_batch

    def append(capture, operation, records):
        if operation == 1:
            entered.set()
            assert release.wait(5)
        return original_append(capture, operation, records)

    monkeypatch.setattr(store, "append_batch", append)
    writer = ArchiveWriter(store, "synthetic-capture")
    original_notify, original_wait = writer.condition.notify_all, writer.condition.wait
    notifications = []

    def notify():
        if threading.current_thread() is writer.thread:
            notifications.append(len(writer.pending))
        return original_notify()

    def wait(timeout=None):
        if threading.current_thread() is not writer.thread:
            waiting.set()
        return original_wait(timeout)

    monkeypatch.setattr(writer.condition, "notify_all", notify)
    monkeypatch.setattr(writer.condition, "wait", wait)
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        receipts = [writer.submit([dict(record="entry", entry_id=f"notify-{i}", kind="prose")])
                    for i in range(3)]
        assert entered.wait(5)
        drained = executor.submit(writer.drain, time.monotonic() + 5)
        assert waiting.wait(5)
        release.set()
        assert drained.result(timeout=5)
        assert all(receipt.result(timeout=5) for receipt in receipts)
        assert notifications == [0]
    finally:
        release.set()
        assert writer.finish(time.monotonic() + 5)
        executor.shutdown(wait=True)
        db.close()


def test_blocked_producer_gets_capacity_notification_before_queue_empties(tmp_path, monkeypatch):
    """A partial durable commit must release producer capacity while later writes remain queued."""
    db, store = make_store(tmp_path)
    first, second = threading.Event(), threading.Event()
    release_first, release_second = threading.Event(), threading.Event()
    blocked, capacity = threading.Event(), threading.Event()
    original_append = store.append_batch

    def append(capture, operation, records):
        if operation == 1:
            first.set()
            assert release_first.wait(5)
        elif operation == 2:
            second.set()
            assert release_second.wait(5)
        return original_append(capture, operation, records)

    monkeypatch.setattr(store, "append_batch", append)
    writer = ArchiveWriter(store, "synthetic-capture")
    records = [[dict(record="entry", entry_id=f"capacity-{i}", kind="prose")] for i in range(3)]
    sizes = [operation_size(store.session_id, "synthetic-capture", i + 1, row)
             for i, row in enumerate(records)]
    writer.policy = replace(writer.policy, writer_batch_bytes=max(sizes),
                            writer_queue_bytes=sum(sizes[:2]))
    original_notify, original_wait = writer.condition.notify_all, writer.condition.wait
    producer = []

    def notify():
        if threading.current_thread() is writer.thread and writer.pending and blocked.is_set():
            capacity.set()
        return original_notify()

    def wait(timeout=None):
        if threading.get_ident() in producer:
            blocked.set()
        return original_wait(timeout)

    def submit():
        producer.append(threading.get_ident())
        return writer.submit(records[2])

    monkeypatch.setattr(writer.condition, "notify_all", notify)
    monkeypatch.setattr(writer.condition, "wait", wait)
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        receipts = [writer.submit(row) for row in records[:2]]
        assert first.wait(5)
        submitted = executor.submit(submit)
        assert blocked.wait(5)
        release_first.set()
        assert capacity.wait(5)
        assert second.wait(5)
        third = submitted.result(timeout=5)
        assert not third.done()
        with writer.condition:
            assert writer.pending and writer.pending_bytes <= writer.policy.writer_queue_bytes
        release_second.set()
        assert all(receipt.result(timeout=5) for receipt in (*receipts, third))
    finally:
        release_first.set()
        release_second.set()
        assert writer.finish(time.monotonic() + 5)
        executor.shutdown(wait=True)
        db.close()


def test_display_pressure_cannot_drop_admitted_source(tmp_path):
    db, service = make_capture(tmp_path)
    service.begin_turn("synthetic question")
    for _ in range(100):
        service.write_assistant("synthetic response\n")
    service.flush_assistant()
    drain(service)
    source = next(source for source in service._sources if service._sources[source]["offset"] == 1900)
    page = service.store.read_source(source, 0, POLICY.read_page_bytes)
    assert "".join(row["text"] for row in page.records) == "synthetic response\n" * 100
    async def consume():
        text = ""
        while True:
            chunk = await service.next_display()
            if chunk is None:
                break
            text += chunk
        return text
    assert asyncio.run(consume()) == "synthetic response\n" * 100
    finish(db, service)


def test_mixed_surfaces_replay_in_original_order(tmp_path):
    db, service = make_capture(tmp_path)
    service.begin_turn("synthetic question")
    service.reasoning("open", "Synthetic reasoning")
    service.reasoning("append", "synthetic reasoning\n")
    service.reasoning("close")
    service.write_assistant("synthetic prose\n\n```python\nprint(1)\n```\n")
    service.flush_assistant()
    service.tool_start("parent", "one", "synthetic_tool", {})
    service.tool_start("child", "one", "synthetic_tool", {}, "parent")
    service.tool_complete("child", "one", "synthetic result", {"phase": "DONE"})
    media = service.capture_surface("media", "", {"reference": "missing-synthetic.png"})
    service.capture_surface("warning", "synthetic warning")
    service.turn_id = None
    service.capture_surface("bash", "synthetic bash output")
    rows = entries(service)
    assert rows[0]["kind"] == "user" and rows[1]["kind"] == "reasoning"
    child = next(row for row in rows if row["parent_entry_id"])
    assert child["parent_entry_id"] == service._tool_prior["parent"]
    assert rows[-1]["turn_id"] is None
    assert any(row["entry_id"] == media for row in rows)
    finish(db, service)


def test_parser_corrections_do_not_duplicate_history(tmp_path):
    db, service = make_capture(tmp_path)
    service.begin_turn("synthetic question")
    service.write_assistant("synthetic paragraph\nsynthetic paragraph extended\n\nHeading\n===\n")
    service.flush_assistant()
    bodies = []
    for row in entries(service):
        if row["kind"] != "user":
            page = service.store.read_segments(row["entry_id"], row["current_revision"], None, 4096)
            bodies.extend(segment["text"] for segment in page.records)
    assert bodies.count("synthetic paragraph extended") == 1
    assert "synthetic paragraph" not in bodies
    assert sum("Heading" in body for body in bodies) == 1
    finish(db, service)


def test_archive_precedes_tool_display_truncation(tmp_path):
    db, service = make_capture(tmp_path)
    service.tool_start("tool", None, "synthetic_tool", {"synthetic": "argument"})
    line = "synthetic " * 20_000
    service.tool_append("tool", None, line)
    service.tool_complete("tool", None, line, {"phase": "DONE"})
    row = entries(service)[0]
    source = row["metadata"]["result_source_id"]
    cursor, result = 0, []
    while True:
        page = service.store.read_source(source, cursor, 1024)
        result.extend(part["text"] for part in page.records)
        cursor = page.cursor
        if not page.has_more:
            break
    assert "".join(result) == line
    assert service.store.read_source(row["metadata"]["stream_source_id"], 0, 100).records
    finish(db, service)


def test_retry_identity_prevents_stale_result_replacement(tmp_path):
    from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallState
    service = ToolRenderingService.__new__(ToolRenderingService)
    archive = SimpleNamespace(enabled=True, ready=True, defer=Mock())
    service.app = SimpleNamespace(_svc_transcript=archive)
    view = SimpleNamespace(attempt="accepted", state=ToolCallState.STARTED)
    service._tool_views_by_id = {"tool": view}
    service.append_streaming_line = Mock()
    service.append_tool_output("tool", "stale", attempt="stale")
    assert not archive.defer.called and not service.append_streaming_line.called


def test_final_result_does_not_duplicate_stream_content(tmp_path):
    db, service = make_capture(tmp_path)
    service.tool_start("tool", "one", "synthetic_tool", {})
    service.tool_append("tool", "one", "synthetic result")
    service.tool_complete("tool", "one", "synthetic result", {"phase": "DONE"})
    row = entries(service)[0]
    segments = service.store.read_segments(row["entry_id"], row["current_revision"], None, 4096)
    assert [segment["text"] for segment in segments.records] == ["synthetic result"]
    service.tool_start("stream-tool", "one", "synthetic_tool", {})
    service.tool_append("stream-tool", "one", "first synthetic line")
    service.tool_append("stream-tool", "one", "second synthetic line")
    service.tool_complete("stream-tool", "one", "synthetic final envelope", {"phase": "DONE"}, use_stream=True)
    stream_row = entries(service)[1]
    page = service.store.read_segments(stream_row["entry_id"], stream_row["current_revision"], None, 4096)
    assert [segment["text"] for segment in page.records] == ["first synthetic line\n", "second synthetic line\n"]
    finish(db, service)


@pytest.mark.asyncio
async def test_writer_backpressure_keeps_input_responsive(tmp_path):
    db, store = make_store(tmp_path)
    gate = threading.Event()
    original = store.append_batch
    def stalled(*args):
        gate.wait(10)
        return original(*args)
    store.append_batch = stalled
    store.policy = replace(POLICY, writer_queue_bytes=POLICY.writer_batch_bytes)
    writer = ArchiveWriter(store, "synthetic-capture")
    futures = []
    def produce():
        for index in range(5000):
            futures.append(writer.submit([dict(record="entry", entry_id=str(index), kind="prose")]))
    task = asyncio.create_task(asyncio.to_thread(produce))
    heartbeats = 0
    for _ in range(5):
        await asyncio.sleep(0.01)
        heartbeats += 1
    assert heartbeats == 5 and writer.pending_bytes <= writer.policy.writer_queue_bytes
    assert not task.done()
    from textual.app import App
    from textual.widgets import Input
    class ResponsiveApp(App):
        def compose(self):
            yield Input(id="synthetic-input")
    app = ResponsiveApp()
    async with app.run_test() as pilot:
        await pilot.press("a", "b", "c")
        assert app.query_one(Input).value == "abc"
        assert not task.done()
    gate.set()
    await task
    writer.finish(time.monotonic() + 5)
    db.close()


def test_write_failure_never_evicts_uncommitted_content(tmp_path):
    db, service = make_capture(tmp_path)
    def fail(*args):
        raise OSError("synthetic storage failure")
    service.store.append_batch = fail
    service.capture_surface("warning", "synthetic warning")
    deadline = time.monotonic() + 2
    while not service.writer.failed and time.monotonic() < deadline:
        time.sleep(0.005)
    widget = SimpleNamespace(_history_entries={next(iter(service._entries)): 1})
    assert service.writer.failed and service.writer.pending_bytes > 0
    assert not service.unloadable(widget) and service.input_gated
    finish(db, service)


def test_retry_restores_backlog_without_duplicate_output(tmp_path):
    db, service = make_capture(tmp_path)
    original = service.store.append_batch
    failed = threading.Event()
    def fail_after_receipt(*args):
        result = original(*args)
        if not failed.is_set():
            failed.set()
            raise OSError("synthetic acknowledgement failure")
        return result
    service.store.append_batch = fail_after_receipt
    service.capture_surface("warning", "synthetic warning")
    deadline = time.monotonic() + 2
    while not service.writer.failed and time.monotonic() < deadline:
        time.sleep(0.005)
    service.writer.retry()
    rows = entries(service)
    assert len(rows) == 1
    finish(db, service)


def test_archive_failure_does_not_repeat_tool_side_effects(tmp_path):
    db, service = make_capture(tmp_path)
    service.tool_start("tool", None, "synthetic_tool", {})
    drain(service)
    executions = service.app._svc_bash
    service.writer.retry()
    drain(service)
    assert not executions.mock_calls
    service.app.cli.agent.interrupt.assert_not_called()
    finish(db, service)


def test_turn_close_waits_for_admitted_content(tmp_path):
    db, service = make_capture(tmp_path)
    service.begin_turn("synthetic question")
    service.write_assistant("synthetic tail")
    service.flush_assistant()
    rows = entries(service)
    row = rows[-1]
    assert row["sealed"]
    assert service.store.read_segments(row["entry_id"], row["current_revision"], None, 4096).records[0]["text"] == "synthetic tail"
    finish(db, service)


def test_crash_recovery_labels_incomplete_history(tmp_path):
    db, store = make_store(tmp_path)
    records = batch("synthetic prefix and tail")
    records[-1]["sealed"] = False
    records[-1]["segments"][0]["text"] = "synthetic prefix"
    records[-1]["ranges"][0]["end_byte"] = len("synthetic prefix")
    records.append(dict(record="projected", source_id="source", entry_id="entry", end_byte=len("synthetic prefix")))
    store.append_batch("synthetic-capture", 1, records)
    store.open_capture("reopened-capture")
    row = store.lookup_entry(store.session_id, "entry")
    assert row["capture_state"] == "interrupted" and not row["sealed"]
    ranges = store.recovery_ranges("entry")
    assert len(ranges) == 1 and ranges[0]["start_byte"] == len("synthetic prefix")
    assert ranges[0]["end_byte"] == len("synthetic prefix and tail")
    assert store.read_source("source", ranges[0]["start_byte"], 8).records[0]["text"] == " and tai"
    prefix = store.read_segments("entry", 1, None, 4096)
    assert prefix.records[0]["text"] == "synthetic prefix"
    db.close()


def test_context_replacement_cannot_erase_ui_history(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    db.replace_messages(store.session_id, [{"role": "user", "content": "synthetic model context"}])
    assert store.read_source("source", 0, 100).records
    assert store.lookup_entry(store.session_id, "entry")
    db.close()


def test_archive_uses_profile_database_owner(tmp_path):
    db, service = make_capture(tmp_path / "profile-one")
    other_db, other = make_capture(tmp_path / "profile-two")
    service.capture_surface("warning", "synthetic first profile")
    other.capture_surface("warning", "synthetic second profile")
    first, second = entries(service)[0], entries(other)[0]
    assert other.store.lookup_entry(other.store.session_id, first["entry_id"]) is None
    assert first["entry_id"] != second["entry_id"]
    assert db.get_session(service.store.session_id)["message_count"] == 0
    finish(db, service)
    finish(other_db, other)
    from hermes_state import SessionDB
    from cli import HermesCLI
    fresh_db = SessionDB(tmp_path / "fresh-profile" / "state.db")
    cli = SimpleNamespace(_session_db=fresh_db, session_id="fresh-synthetic-session", model="synthetic-model", agent=Mock(),
                          config={"display": {}})
    cli.preflight_output_history = lambda: HermesCLI.preflight_output_history(cli)
    app = SimpleNamespace(cli=cli, _event_loop=None, _unmounting=False)
    fresh = TranscriptService(app)
    assert fresh.input_gated and fresh_db.get_session(cli.session_id) is None
    result = []
    worker = threading.Thread(target=lambda: result.append(fresh.preflight()))
    worker.start()
    worker.join(5)
    assert result == [True] and not fresh.input_gated
    assert fresh.store.session_id == cli.session_id
    cli.agent.run_conversation.assert_not_called()
    fresh.writer.finish(time.monotonic() + 5)
    with fresh_db._lock:
        assert fresh_db._conn.execute("SELECT COUNT(*) FROM sessions WHERE id=?", (cli.session_id,)).fetchone()[0] == 1
    fresh_db.close()


@pytest.mark.asyncio
async def test_shutdown_cannot_resurrect_widgets(tmp_path):
    db, service = make_capture(tmp_path)
    service.begin_turn("synthetic question")
    service.write_assistant("synthetic unsealed tail")
    service.app._unmounting = True
    service._post(Mock())
    service.stop_admission()
    await service.finish_close()
    row = service.store.page_entries(service.store.session_id, None, "backward", 1, 4096).records[0]
    assert row["capture_state"] == "complete" and row["sealed"]
    assert service.closed
    db.close()
    slow_db, slow = make_capture(tmp_path / "deadline-profile", replace(POLICY, shutdown_drain_ms=10))
    slow.begin_turn("synthetic question")
    slow.write_assistant("synthetic interrupted tail")
    drain(slow)
    parser = slow._parsers[slow._assistant_source]
    original_finish = parser.finish
    def delayed():
        time.sleep(0.05)
        original_finish()
    parser.finish = delayed
    slow.stop_admission()
    await slow.finish_close()
    await asyncio.to_thread(slow.writer.thread.join, 1)
    row = slow.store.page_entries(slow.store.session_id, None, "backward", 1, 4096).records[0]
    assert row["capture_state"] == "interrupted"
    assert slow.store.recovery_ranges(row["entry_id"])
    await asyncio.sleep(0.06)
    slow_db.close()




def test_archive_fixture_and_error_logs_exclude_content(tmp_path, caplog):
    db, service = make_capture(tmp_path)
    def fail(*args):
        raise OSError("synthetic-content-must-not-be-logged")
    service.store.append_batch = fail
    service.capture_surface("warning", "synthetic-content-must-not-be-logged")
    deadline = time.monotonic() + 2
    while not service.writer.failed and time.monotonic() < deadline:
        time.sleep(0.005)
    assert "synthetic-content-must-not-be-logged" not in caplog.text
    assert "Traceback" in caplog.text
    finish(db, service)


@pytest.mark.asyncio
async def test_mutation_archive_records_execution_outcome_without_losing_diagnostics(tmp_path, monkeypatch):
    """New completions retain diagnostics and use execution outcomes in history."""
    import json
    import cli as cli_module
    from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallViewState, ToolCallState

    db, archive = make_capture(tmp_path)
    app = SimpleNamespace(_svc_transcript=archive, _active_streaming_blocks={})
    rendering = ToolRenderingService(app)
    rendering._plan_broker = None
    rendering.close_streaming_tool_block = Mock()
    fake_tui = SimpleNamespace(
        complete_tool_call=rendering.complete_tool_call,
        call_from_thread=lambda fn, *args, **kwargs: fn(*args, **kwargs),
    )
    monkeypatch.setattr(cli_module, "_hermes_app", fake_tui)
    cli = SimpleNamespace(
        _pending_edit_snapshots={}, _active_stream_tool_ids=set(),
        _stream_lines_emitted={}, tool_progress_mode="off",
    )
    cases = [
        ("write_file", {"bytes_written": 0, "lint": {"status": "error"}}, "DONE", "success"),
        ("patch", {"success": True, "lint": {"status": "error"},
                   "lsp_diagnostics": "ERROR"}, "DONE", "success"),
        ("write_file", {"success": False}, "ERROR", "error"),
        ("patch", {"success": False}, "ERROR", "error"),
        ("terminal", {"exit_code": 2, "output": "synthetic failure"}, "ERROR", "error"),
    ]
    expected = []
    try:
        for index, (name, payload, phase, outcome) in enumerate(cases):
            call_id, attempt = f'synthetic-{index}', f'attempt-{index}'
            args = {"path": "/synthetic/result.py"}
            view = ToolCallViewState(
                tool_call_id=call_id, gen_index=None, tool_name=name,
                label=name, args=args, state=ToolCallState.STARTED,
                block=None, panel=None, parent_tool_call_id=None,
                category="file", depth=0, start_s=0, attempt=attempt,
            )
            rendering._tool_views_by_id[call_id] = view
            archive.tool_start(call_id, attempt, name, args)
            raw = json.dumps(payload)
            cli_module.HermesCLI._on_tool_complete_body(
                cli, call_id, name, args, raw, attempt=attempt,
            )
            await archive._ui_tail
            assert view.state.name == phase
            assert rendering.history_by_id(call_id) == [view]
            expected.append((raw, attempt, phase, outcome))
        rows = entries(archive)
        assert len(rows) == len(expected)
        for row, (raw, attempt, phase, outcome) in zip(rows, expected):
            metadata = row["metadata"]
            assert (metadata["phase"], metadata["outcome"], metadata["attempt"]) == (
                phase, outcome, attempt,
            )
            source = archive.store.read_source(metadata["result_source_id"], 0, 4096)
            assert "".join(part["text"] for part in source.records) == raw
        assert rows[-1]["metadata"]["exit_code"] == 2
    finally:
        finish(db, archive)


async def capture_empty_terminal(monkeypatch, archive):
    """Exercise parser-to-archive forwarding through the real completion service."""
    import cli as cli_module
    from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallViewState, ToolCallState

    app = SimpleNamespace(_svc_transcript=archive, _active_streaming_blocks={})
    rendering = ToolRenderingService(app)
    rendering._plan_broker = None
    rendering.close_streaming_tool_block = Mock()
    view = ToolCallViewState(
        tool_call_id="synthetic-empty", gen_index=None, tool_name="terminal",
        label="terminal", args={"command": "true"}, state=ToolCallState.STARTED,
        block=None, panel=None, parent_tool_call_id=None, category="terminal",
        depth=0, start_s=0, attempt="synthetic-attempt",
    )
    rendering._tool_views_by_id[view.tool_call_id] = view
    archive.tool_start(view.tool_call_id, view.attempt, "terminal", view.args)
    capture = Mock(wraps=archive.tool_complete)
    monkeypatch.setattr(archive, "tool_complete", capture)
    fake_tui = SimpleNamespace(
        complete_tool_call=rendering.complete_tool_call,
        call_from_thread=lambda fn, *args, **kwargs: fn(*args, **kwargs),
    )
    monkeypatch.setattr(cli_module, "_hermes_app", fake_tui)
    cli = cli_module.HermesCLI.__new__(cli_module.HermesCLI)
    cli._pending_edit_snapshots = {}
    cli._active_stream_tool_ids = {view.tool_call_id}
    cli._stream_start_times = {}
    cli._stream_lines_emitted = {view.tool_call_id: 0}
    cli.tool_progress_mode = "compact"
    raw = '{"output":"","error":null,"exit_code":0}'
    cli._on_tool_complete_body(view.tool_call_id, "terminal", view.args, raw, attempt=view.attempt)
    await archive._ui_tail
    capture.assert_called_once()
    assert capture.call_args.args[2] == raw
    assert capture.call_args.args[4:6] == ([], False)
    assert view.state is ToolCallState.DONE
    return raw, entries(archive)[0]


@pytest.mark.asyncio
async def test_empty_terminal_capture_preserves_raw_source_without_display_json(tmp_path, monkeypatch):
    """Empty display must seal without losing the final result or copy owner."""
    db, archive = make_capture(tmp_path)
    try:
        raw, row = await capture_empty_terminal(monkeypatch, archive)
        assert row["sealed"] and row["metadata"]["phase"] == "DONE"
        page = archive.store.read_segments(row["entry_id"], row["current_revision"], None, 4096)
        assert "".join(segment["text"] for segment in page.records) == ""
        metadata = row["metadata"]
        assert metadata["stream_source_id"] != metadata["result_source_id"]
        source = archive.store.read_source(metadata["result_source_id"], 0, 4096)
        assert "".join(part["text"] for part in source.records).encode() == raw.encode()
        plan = archive.store.freeze_copy_plan((row["entry_id"],), 100, 4096, source_copy=True)
        assert plan[0]["sources"] == [{"source_id": metadata["stream_source_id"], "end_byte": 0,
                                      "source_type": "tool-stream", "display_selection": "stream-copy"}]
    finally:
        finish(db, archive)
