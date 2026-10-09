"""Durable archive intent: exact source ownership, immutable revisions, bounded reads."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import uuid

import pytest

from hermes_state import SessionDB
from hermes_cli.tui.transcript.policy import POLICY, encoded_size
from hermes_cli.tui.transcript.store import TranscriptStore, SegmentCursor


def make_store(tmp_path, session="synthetic-session"):
    db = SessionDB(Path(tmp_path) / "state.db")
    db.ensure_session(session, source="cli")
    store = TranscriptStore(db, session)
    store.open_capture("synthetic-capture")
    return db, store


def batch(text="synthetic output", entry="entry", source="source", segment="segment", revision=False):
    records = [] if revision else [
        dict(record="entry", entry_id=entry, kind="prose"),
        dict(record="source", source_id=source, source_type="assistant", recovery_entry_id=entry),
        dict(record="chunk", source_id=source, chunk_seq=0, start_byte=0, text=text),
    ]
    records.append(dict(record="revision", entry_id=entry, sealed=True,
                        metadata={"title": "Synthetic output"},
                        ranges=[dict(source_id=source, start_byte=0, end_byte=len(text.encode()))],
                        segments=[dict(segment_id=segment, segment_seq=0, text=text,
                                       continuation={"language": "text"}, annotations=[])]))
    return records


def test_batch_commit_preserves_content_and_order(tmp_path):
    db, store = make_store(tmp_path)
    for operation in range(1, 5):
        store.append_batch("synthetic-capture", operation,
                           batch(f"synthetic-{operation}", str(operation), f"source-{operation}", str(uuid.uuid4())))
    db.close()
    db = SessionDB(tmp_path / "state.db")
    store = TranscriptStore(db, "synthetic-session")
    page = store.page_entries(store.session_id, None, "forward", 4, POLICY.read_page_bytes)
    assert [row["entry_id"] for row in page.records] == ["1", "2", "3", "4"]
    assert store.read_source("source-1", 0, 100).records[0]["text"] == "synthetic-1"
    assert store.read_segments("1", 1, None, 1000).records[0]["text"] == "synthetic-1"
    db.close()


def test_retry_cannot_duplicate_or_replace_archived_output(tmp_path):
    db, store = make_store(tmp_path)
    records = batch()
    receipt = store.append_batch("synthetic-capture", 1, records)
    assert store.append_batch("synthetic-capture", 1, records) == receipt
    with pytest.raises(sqlite3.IntegrityError):
        store.append_batch("synthetic-capture", 1, batch("different synthetic output"))
    assert len(store.page_entries(store.session_id, None, "forward", 10, 4096).records) == 1
    db.close()


def test_archive_reads_stay_bounded_for_long_sessions(tmp_path):
    db, store = make_store(tmp_path)
    for i in range(100):
        store.append_batch("synthetic-capture", i + 1, batch("synthetic " * 20, str(i), f"s{i}", f"p{i}"))
    descriptor = store.lookup_entry(store.session_id, "0")
    size = encoded_size(descriptor)
    for limit in (size - 1, size, size + 1):
        page = store.page_entries(store.session_id, None, "forward", 2, limit)
        assert sum(encoded_size(row) for row in page.records) <= limit
        assert len(page.records) == (0 if limit < size else 1)
        if not page.records:
            assert (page.status, page.required_bytes, page.cursor) == ("insufficient-limit", size, None)
    segment = store.read_segments("0", 1, None, 4096).records[0]
    page = store.read_segments("0", 1, None, encoded_size(segment) - 1)
    assert page.status == "insufficient-limit" and page.cursor is None
    for bad in (0, -1):
        with pytest.raises(ValueError):
            store.read_source("s0", 0, bad)
        with pytest.raises(ValueError):
            store.read_segments("0", 1, None, bad)
    db.close()


def test_atomic_revision_prevents_mixed_replay(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    store.append_batch("synthetic-capture", 2, batch(segment="replacement", revision=True))
    old = store.read_segments("entry", 1, None, 4096)
    new = store.read_segments("entry", 2, None, 4096)
    assert old.records[0]["segment_id"] == "segment"
    assert new.records[0]["segment_id"] == "replacement"
    assert store.read_segments("entry", 2, old.cursor, 4096).status == "stale-revision"
    assert store.read_segments("entry", 99, None, 4096).status == "unavailable"
    invalid = batch(segment="failed", revision=True)
    invalid[0]["ranges"][0]["source_id"] = "missing"
    with pytest.raises(sqlite3.IntegrityError):
        store.append_batch("synthetic-capture", 3, invalid)
    assert store.lookup_entry(store.session_id, "entry")["current_revision"] == 2
    stage = [dict(record="stage_revision", entry_id="entry", revision=3, inherit=True, sealed=True,
                  metadata={}, ranges=[dict(source_id="source", start_byte=0, end_byte=len("synthetic output"))])]
    store.append_batch("synthetic-capture", 3, stage)
    assert store.lookup_entry(store.session_id, "entry")["current_revision"] == 2
    assert store.read_segments("entry", 3, None, 4096).status == "unavailable"
    store.append_batch("synthetic-capture", 4, [dict(record="publish_revision", entry_id="entry", revision=3)])
    assert store.lookup_entry(store.session_id, "entry")["current_revision"] == 3
    db.close()


def test_utf8_cursors_preserve_non_ascii_content(tmp_path):
    db, store = make_store(tmp_path)
    text = "😀é漢字"
    records = batch(text)
    records[2:3] = [dict(record="chunk", source_id="source", chunk_seq=0, start_byte=0, text="😀"),
                     dict(record="chunk", source_id="source", chunk_seq=1, start_byte=4, text="é漢"),
                     dict(record="chunk", source_id="source", chunk_seq=2, start_byte=9, text="字")]
    store.append_batch("synthetic-capture", 1, records)
    for limit in (1, 2, 3):
        page = store.read_source("source", 0, limit)
        assert page.status == "insufficient-limit" and page.cursor == 0 and not page.records
    assert store.read_source("source", 0, 4).records[0]["text"] == "😀"
    for start in (1, 2, 3, 5, 7):
        with pytest.raises(ValueError):
            store.read_source("source", start, 10)
    cursor, parts = 0, []
    while cursor < len(text.encode()):
        page = store.read_source("source", cursor, 4)
        parts.extend(row["text"] for row in page.records)
        cursor = page.cursor
    assert "".join(parts) == text
    db.close()


def test_session_cleanup_preserves_other_archives(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    db.ensure_session("other-synthetic-session", source="cli")
    other = TranscriptStore(db, "other-synthetic-session")
    other.open_capture("other-capture")
    other.append_batch("other-capture", 1, batch())
    assert db.delete_session(store.session_id)
    assert other.read_source("source", 0, 100).records
    assert not store.read_source("source", 0, 100).records
    db.end_session(other.session_id, "synthetic end")
    with db._lock:
        db._conn.execute("UPDATE sessions SET started_at=0 WHERE id=?", (other.session_id,))
    assert db.prune_sessions(older_than_days=1) == 1
    assert other.lookup_entry(other.session_id, "entry") is None
    db.close()
