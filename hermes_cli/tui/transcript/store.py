"""Typed UI adapter. SessionDB owns every query and transaction."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from .policy import POLICY, HistoryPolicy

if TYPE_CHECKING:
    from hermes_state import SessionDB


@dataclass(frozen=True)
class SegmentCursor:
    entry_id: str
    revision: int
    position: int = 0


@dataclass(frozen=True)
class Page:
    records: tuple[dict[str, Any], ...] = ()
    cursor: Any = None
    status: str = "ok"
    has_more: bool = False
    required_bytes: int = 0


class TranscriptStore:
    def __init__(self, db: SessionDB, session_id: str,
                 policy: HistoryPolicy = POLICY) -> None:
        self.db = db
        self.session_id = session_id
        self.policy = policy

    def open_capture(self, capture_id: str) -> None:
        self.db.transcript_open(self.session_id, capture_id)

    def append_batch(self, capture_id: str, op_seq: int,
                     records: list[dict[str, Any]]) -> dict[str, Any]:
        return self.db.transcript_append(self.session_id, capture_id, op_seq,
                                         records, self.policy)

    def page_entries(self, session_id: str, cursor: int | None,
                     direction: str, entry_limit: int, byte_limit: int) -> Page:
        return Page(**self.db.transcript_page_entries(
            session_id, cursor, direction, entry_limit, byte_limit))

    def lookup_entry(self, session_id: str, entry_id: str) -> dict | None:
        return self.db.transcript_lookup(session_id, entry_id)

    def read_source(self, source_id: str, start_byte: int, byte_limit: int) -> Page:
        return Page(**self.db.transcript_read_source(
            self.session_id, source_id, start_byte, byte_limit))

    def read_segments(self, entry_id: str, revision: int,
                      cursor: SegmentCursor | None, byte_limit: int,
                      *, direction: str = "forward") -> Page:
        if cursor is not None and (cursor.entry_id, cursor.revision) != (entry_id, revision):
            return Page(cursor=cursor, status="stale-revision")
        result = self.db.transcript_read_segments(
            self.session_id, entry_id, revision,
            cursor.position if cursor is not None else None, byte_limit, direction)
        if result["cursor"] is not None:
            result["cursor"] = SegmentCursor(entry_id, revision, result["cursor"])
        return Page(**result)

    def recovery_ranges(self, entry_id: str) -> tuple[dict, ...]:
        return self.db.transcript_recovery_ranges(self.session_id, entry_id)

    def close_capture(self, capture_id: str, state: str) -> None:
        self.db.transcript_close(self.session_id, capture_id, state)
