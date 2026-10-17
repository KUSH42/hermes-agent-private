"""Session boundaries must preserve archive ownership and immutable ancestry."""

import asyncio
import time

import pytest

from hermes_cli.tui.transcript.store import TranscriptStore
from tests.tui.test_transcript_store import make_store, batch
from tests.tui.test_transcript_capture import make_capture, finish


def test_compression_lineage_preserves_cutoff_revisions_without_copying_blobs(tmp_path):
    db, store = make_store(tmp_path)
    receipt = store.append_batch("synthetic-capture", 1, batch("parent"))
    db.transcript_compression_split(
        store.session_id, "synthetic-child", receipt["commit_seq"], source="cli"
    )
    store.append_batch(
        "synthetic-capture", 2, batch("change", segment="new-segment", revision=True)
    )
    store.append_batch(
        "synthetic-capture",
        3,
        batch("late", "late-entry", "late-source", "late-segment"),
    )
    child = TranscriptStore(db, "synthetic-child")
    child.open_capture("synthetic-child-capture")
    child.append_batch(
        "synthetic-child-capture",
        1,
        batch("child", "child-entry", "child-source", "child-segment"),
    )
    page = child.page_entries(
        child.session_id, None, "forward", 32, child.policy.read_page_bytes
    )
    assert [
        (row["source_session_id"], row["entry_id"], row["current_revision"])
        for row in page.records
    ] == [(store.session_id, "entry", 1), ("synthetic-child", "child-entry", 1)]
    assert child.lookup_entry(child.session_id, "entry")["current_revision"] == 1
    assert child.lookup_entry(child.session_id, "entry", revision=2) is None
    assert (
        db._conn.execute(
            "SELECT COUNT(*) FROM ui_chunks WHERE session_id=?", (child.session_id,)
        ).fetchone()[0]
        == 1
    )
    db.close()


def test_failed_compression_transaction_cannot_end_parent_or_leave_child(tmp_path):
    db, store = make_store(tmp_path)
    db._conn.execute(
        "CREATE TRIGGER synthetic_split_failure BEFORE INSERT ON ui_lineage BEGIN SELECT RAISE(ABORT,'synthetic failure'); END"
    )
    db._conn.commit()
    with pytest.raises(Exception, match="synthetic failure"):
        db.transcript_compression_split(
            store.session_id, "synthetic-child", 0, source="cli"
        )
    assert db.get_session("synthetic-child") is None
    assert db.get_session(store.session_id)["ended_at"] is None
    assert not db._conn.execute("SELECT * FROM ui_lineage").fetchall()
    db.close()


@pytest.mark.asyncio
async def test_transition_barrier_commits_queued_parent_output_without_waiting_for_turn(
    tmp_path,
):
    db, service = make_capture(tmp_path)
    service.begin_turn("synthetic question")
    service.write_assistant("synthetic queued output")
    service.app.cli.agent_running = True
    transition = await service.prepare_session_transition("compression")
    assert transition["cutoff"] == db.transcript_cutoff(service.store.session_id)
    assert transition["cutoff"] > 0
    assert service.input_gated and not service.writer.accepting
    assert service.writer.pending_bytes == 0
    service.abort_session_transition()
    assert not service.input_gated and service.writer.accepting
    service.write_assistant("synthetic after abort")
    assert service.writer.drain(time.monotonic() + 5)
    finish(db, service)


def test_branch_archive_has_independent_content_ownership(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("parent"))
    db.create_session(
        "synthetic-branch", source="cli", parent_session_id=store.session_id
    )
    branch = TranscriptStore(db, "synthetic-branch")
    assert not branch.page_entries(
        branch.session_id, None, "forward", 32, branch.policy.read_page_bytes
    ).records
    store.append_batch(
        "synthetic-capture",
        2,
        batch("late", "late-entry", "late-source", "late-segment"),
    )
    assert branch.history_extent()["entries"] == 0
    db.close()


def test_missing_and_cyclic_ancestors_cannot_masquerade_as_empty_history(tmp_path):
    db, store = make_store(tmp_path)
    db._execute_write(
        lambda conn: conn.execute(
            "INSERT INTO ui_lineage VALUES(?,?,'compression',0)",
            (store.session_id, "synthetic-missing"),
        )
    )
    page = db.transcript_lineage_page(store.session_id)
    assert page["records"][-1]["missing"] == 1
    db.ensure_session("synthetic-missing", source="cli")
    db._execute_write(
        lambda conn: conn.execute(
            "INSERT INTO ui_lineage VALUES(?,?,'compression',0)",
            ("synthetic-missing", store.session_id),
        )
    )
    assert db.transcript_lineage_page(store.session_id)["records"][-1]["cycle"] == 1
    db.close()


def test_failed_resume_preserves_current_reading_state(tmp_path,monkeypatch):
    """Same-session resume and missing sessions must resolve before admission gating."""
    import cli as cli_module
    import hermes_cli.main as cli_main
    from unittest.mock import Mock
    db,store=make_store(tmp_path)
    cli=cli_module.HermesCLI.__new__(cli_module.HermesCLI)
    cli._session_db=db
    cli.session_id=store.session_id
    prepare=Mock(side_effect=AssertionError('must not acquire gate'))
    cli._prepare_output_history_transition=prepare
    monkeypatch.setattr(cli_main,'_resolve_session_by_name_or_id',lambda target:target)
    monkeypatch.setattr(cli_module,'_cprint',lambda *args,**kwargs:None)
    cli._handle_resume_command('/resume '+store.session_id)
    cli._handle_resume_command('/resume synthetic-missing')
    prepare.assert_not_called()
    assert cli.session_id==store.session_id
    assert db.get_session(store.session_id)['ended_at'] is None
    db.close()


def test_old_session_callbacks_cannot_contaminate_new_session(tmp_path):
    """Both generation and source-session identity must reject delayed UI results."""
    from types import SimpleNamespace
    db,service=make_capture(tmp_path)
    deliveries=[]
    results=[]
    service.app._event_loop=SimpleNamespace(call_soon_threadsafe=deliveries.append)
    service._post(results.append,'synthetic old result')
    service.generation+=1
    deliveries.pop()()
    assert not results
    service._post(results.append,'synthetic same generation old session')
    original=service.store
    service.store=TranscriptStore(db,'synthetic-next')
    deliveries.pop()()
    assert not results
    service.store=original
    service.app._event_loop=None
    finish(db,service)


def test_interrupted_manifest_keeps_committed_prefix_visible(tmp_path):
    """Resume must expose an interrupted manifest instead of claiming complete history."""
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("committed prefix"))
    store.close_capture("synthetic-capture", "interrupted")
    assert db.transcript_lineage_page(store.session_id)["records"][0]["interrupted"]
    assert store.lookup_entry(store.session_id, "entry") is not None
    db.close()


def test_compression_extent_preserves_cutoff_row_geometry(tmp_path):
    """Ancestor edits after the cutoff must not change descendant spacer geometry."""
    db, store = make_store(tmp_path)
    records = batch("first\nsecond")
    records[-1]["segments"][0]["logical_rows"] = 2
    receipt = store.append_batch("synthetic-capture", 1, records)
    db.transcript_compression_split(store.session_id, "synthetic-child", receipt["commit_seq"], source="cli")
    records = batch("change", segment="new-segment", revision=True)
    records[-1]["segments"][0]["logical_rows"] = 3
    store.append_batch("synthetic-capture", 2, records)
    child = TranscriptStore(db, "synthetic-child")
    assert store.history_extent()["logical_rows"] == 3
    assert child.history_extent()["logical_rows"] == 2
    assert child.history_extent()["entries"] == 1
    db.close()


@pytest.mark.asyncio
async def test_session_transition_waits_for_healthy_receipt_to_preserve_accepted_output(
    tmp_path, monkeypatch,
):
    """A shutdown drain interval must not reject a healthy session commit."""
    from dataclasses import replace
    import threading
    from hermes_cli.tui.transcript.policy import POLICY

    db, service = make_capture(tmp_path, replace(POLICY, shutdown_drain_ms=10))
    service.policy = service.writer.policy
    from unittest.mock import Mock
    service._show_failure = Mock()
    entered = threading.Event()
    release = threading.Event()
    append = service.store.append_batch

    def delayed_append(capture_id, operation, records):
        entered.set()
        assert release.wait(5), "test must release the archive writer"
        return append(capture_id, operation, records)

    monkeypatch.setattr(service.store, "append_batch", delayed_append)
    transition = asyncio.create_task(service.prepare_session_transition("new"))
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        await asyncio.sleep(0.05)
        assert not transition.done(), "healthy pending writes must keep the barrier waiting"
        release.set()
        result = await asyncio.wait_for(transition, 5)
        assert result["cutoff"] == db.transcript_cutoff(service.store.session_id)
        assert not service.failed
        assert service.input_gated
        service.abort_session_transition()
        assert not service.input_gated
    finally:
        release.set()
        await asyncio.gather(transition, return_exceptions=True)
        finish(db, service)


@pytest.mark.asyncio
async def test_session_transition_rejects_failed_writer_to_preserve_parent_recovery(
    tmp_path, monkeypatch,
):
    """A failed commit must keep the original session gated for Retry."""
    from dataclasses import replace
    from unittest.mock import Mock
    from hermes_cli.tui.services.transcript import CaptureStopped
    from hermes_cli.tui.transcript.policy import POLICY

    db, service = make_capture(tmp_path, replace(POLICY, shutdown_drain_ms=10))
    service.policy = service.writer.policy
    service._show_failure = Mock()
    parent = service.store.session_id

    def failed_append(*args):
        raise OSError("synthetic storage failure")

    monkeypatch.setattr(service.store, "append_batch", failed_append)
    try:
        with pytest.raises(CaptureStopped, match="Session archive barrier cannot commit"):
            await asyncio.wait_for(service.prepare_session_transition("new"), 5)
        assert service.store.session_id == parent
        assert service.failed and service.input_gated
        assert service._transition is not None
        service._show_failure.assert_called_once_with()
    finally:
        finish(db, service)
