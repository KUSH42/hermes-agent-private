"""Typed UI adapter. SessionDB owns every query and transaction."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from .policy import POLICY, HistoryPolicy
from .geometry import GeometryHintKey, GeometryHints
from agent.transcript_index import ArchivePreparing, StaleArchiveRead

if TYPE_CHECKING:
    from hermes_state import SessionDB


def display_order_key(entry_seq, *, mount_sequence=None):
    """ORD: compare archive entries and mounting boundaries within a message."""
    return (entry_seq, 0, 0) if mount_sequence is None else (entry_seq, 1, mount_sequence)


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
    extent: dict | None = None
    token: tuple | None = None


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
                     direction: str, entry_limit: int, byte_limit: int, *, token=None) -> Page:
        try:
            return Page(**self.db.transcript_index_page(
                session_id, cursor, direction, entry_limit, byte_limit, token))
        except ArchivePreparing:  # il-ex-1-exempt: Expected preparation returns a typed status and retains the viewport.
            # One bounded batch can finish a new or small inherited session.
            if token is None:
                status = self.prepare()["status"]
                if status == "ready":
                    return Page(**self.db.transcript_index_page(
                        session_id, cursor, direction, entry_limit, byte_limit))
                if status == "unavailable":
                    return Page(cursor=cursor, status="unavailable")
            return Page(cursor=cursor, status="preparing")

    def prepare(self, *, rebuild=False):
        return self.db.transcript_prepare(self.session_id, self.policy, rebuild=rebuild)

    def read_token(self):
        return self.db.transcript_read_token(self.session_id)

    def mount_order_keys(self, descriptors, byte_limit, *, token=None):
        return Page(**self.db.transcript_mount_batch(
            self.session_id, descriptors, byte_limit, token))

    def navigation_page(self, session_id, cursor, direction, entry_limit, byte_limit,
                        *, selected=None):
        """Discard all candidates if any read crosses a receipt boundary."""
        token = self.read_token()
        page = self.page_entries(session_id, cursor, direction, entry_limit, byte_limit, token=token)
        records = list(page.records)
        if selected is not None:
            current = self.lookup_entry(session_id, selected['entry_id'],
                source_session_id=selected.get('source_session_id'), token=token)
            if current is None:
                raise StaleArchiveRead('Selected archive entry is unavailable')
            records = [current if (item['source_session_id'], item['entry_id'])
                == (current['source_session_id'], current['entry_id']) else item for item in records]
        resolved = self.mount_order_keys(records, byte_limit, token=token)
        extent = self.history_extent(token=token)
        return Page(resolved.records, page.cursor, page.status, page.has_more,
                    page.required_bytes, extent, token)

    def reasoning_target(self, root_id, source_session_id, reference_id, token):
        return self.db.transcript_reasoning_target(self.session_id, token, root_id,
                                                   source_session_id, reference_id, self.policy)

    def lookup_entry(self, session_id: str, entry_id: str, *, source_session_id=None,
                     revision=None, token=None) -> dict | None:
        try:
            return self.db.transcript_index_lookup(session_id, entry_id, source_session_id, revision, token)
        except ArchivePreparing:
            # Complete only one bounded batch; a larger view remains explicitly preparing.
            if token is not None or self.prepare()['status'] != 'ready':
                raise
            return self.db.transcript_index_lookup(session_id, entry_id, source_session_id, revision)

    def for_session(self, session_id):
        return TranscriptStore(self.db, session_id, self.policy)

    def read_geometry_hints(self, keys: list[GeometryHintKey], byte_limit: int) -> GeometryHints:
        return self.db.transcript_geometry_hints(keys, byte_limit, self.policy)

    def write_geometry_hints(self, changes: list[tuple[GeometryHintKey, tuple[int, int] | None]]) -> bool:
        return self.db.transcript_write_geometry_hints(changes, self.policy)

    def mount_order_key(self, descriptor):
        """Resolve one durable boundary without following anchor chains."""
        metadata = descriptor["metadata"]
        if "mount_order_after" not in metadata:
            return display_order_key(descriptor["entry_seq"])
        sequence = metadata.get("mount_order_sequence")
        if type(sequence) is not int:
            raise ValueError("Mounting boundary has no integer ordinal")
        anchor_id = metadata["mount_order_after"]
        if anchor_id is None:
            return display_order_key(0, mount_sequence=sequence)
        anchor = self.lookup_entry(self.session_id, anchor_id)
        if anchor is None or anchor.get("turn_id") != descriptor.get("turn_id"):
            raise ValueError("Mounting anchor is missing or belongs to another turn")
        return display_order_key(anchor["entry_seq"], mount_sequence=sequence)

    def descriptor_metadata_budget(self, entry_id: str, capture_id: str, turn_id=None,
                                   parent=None, kind="prose", revision=1) -> int:
        return self.db.transcript_descriptor_metadata_budget(
            self.session_id, capture_id, entry_id, turn_id, parent, kind, revision, self.policy)

    def read_source(self, source_id: str, start_byte: int, byte_limit: int) -> Page:
        return Page(**self.db.transcript_read_source(
            self.session_id, source_id, start_byte, byte_limit))

    def source_extent(self, source_id):
        return self.db.transcript_source_extent(self.session_id, source_id)

    def read_source_bounded(self, source_id: str, start_byte: int, byte_limit: int,
                            *, end_byte: int | None = None) -> Page:
        """Bound decoded source records including their serialized locators."""
        return Page(**self.db.transcript_read_source(
            self.session_id, source_id, start_byte, byte_limit,
            include_metadata=True, end_byte=end_byte))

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

    def history_extent(self, *, token=None) -> dict:
        try:
            return self.db.transcript_index_extent(self.session_id, token)
        except ArchivePreparing:
            # Keep small empty-session callers compatible without an unbounded build.
            if token is not None or self.prepare()['status'] != 'ready':
                raise
            return self.db.transcript_index_extent(self.session_id)

    def locate_segment(self, entry_id: str, revision: int, source_id: str,
                       source_offset: int) -> int | None:
        return self.db.transcript_locate_segment(self.session_id, entry_id, revision,
                                                source_id, source_offset)

    def freeze_copy_plan(self, entry_ids: tuple[str, ...] | None, max_entries: int,
                         max_bytes: int, *, code_only: bool = False, source_copy: bool = False,
                         turn_id: str | None = None, prose_only: bool = False) -> tuple[dict, ...]:
        return self.db.transcript_freeze_copy_plan(self.session_id, entry_ids,
                                                  max_entries, max_bytes, code_only, source_copy,
                                                  turn_id, prose_only)

    def close_capture(self, capture_id: str, state: str) -> None:
        self.db.transcript_close(self.session_id, capture_id, state)
