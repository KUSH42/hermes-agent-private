"""Output-history policy shared by configuration, storage, and readers."""
from __future__ import annotations

from dataclasses import dataclass, fields
import json
import logging
from typing import Iterator

FORMAT_VERSION = 1
# Local acceptance targets calibrated from the output-history B workload matrix.
# Pre-alpha regression guards, not UX goals: replace them with UX targets once the
# transcript reaches a stable state (owner: output-history B spec, resource section).
WARM_NAVIGATION_P95_MS = 350
COLD_NAVIGATION_P95_MS = 1_300
SOURCE_BYTE_MAP = "source_byte_map"
PREVIEW_CONSUMED_RANGES = "preview_consumed_ranges"
ENTRY_KINDS = frozenset(("user", "prose", "code", "table", "math", "citation", "rule",
                         "reasoning", "tool", "bash", "media", "warning", "status", "banner", "response"))


def merge_preview_ranges(ranges):
    """Union half-open raw UTF-8 intervals per source, including adjacent ranges."""
    result = []
    for value in sorted(ranges, key=lambda item: (item["source_id"], item["start_byte"], item["end_byte"])):
        if value["end_byte"] <= value["start_byte"]:
            continue
        if (result and result[-1]["source_id"] == value["source_id"]
                and result[-1]["end_byte"] >= value["start_byte"]):
            result[-1]["end_byte"] = max(result[-1]["end_byte"], value["end_byte"])
        else:
            result.append(dict(value))
    return result


@dataclass(frozen=True)
class TranscriptPolicy:
    """Resource limits from Spec B, with separately measured navigation targets."""

    page_entries: int = 32
    source_chunk_bytes: int = 65_536
    segment_rows: int = 128
    read_page_bytes: int = 262_144
    stream_ingress_events: int = 4_096
    writer_queue_bytes: int = 4_194_304
    writer_batch_bytes: int = 262_144
    descriptor_metadata_bytes: int = 16_384
    shutdown_drain_ms: int = 2_000
    writer_flush_ms: int = 50
    overscan_viewports: int = 2
    unload_viewports: int = 4
    mounted_widget_limit: int = 1_024
    resident_payload_bytes: int = 16_777_216
    specialized_payload_bytes: int = 262_144
    metadata_cache_entries: int = 512
    geometry_hint_records: int = 8192
    geometry_hint_profiles_per_entry: int = 4
    reconcile_slice_ms: int = 8
    # THQ-D6, user decision 2026-10-19: first value; it may be tightened later.
    reveal_group_ms: int = 100

    def __post_init__(self) -> None:
        if any(type(value) is not int or value <= 0 for value in vars(self).values()):
            raise ValueError("History limits must be positive")
        if self.source_chunk_bytes < 4:
            raise ValueError("Source chunks must hold a UTF-8 code point")
        if self.source_chunk_bytes > self.read_page_bytes:
            raise ValueError("Source chunks must fit a read page")
        if self.writer_batch_bytes > self.writer_queue_bytes:
            raise ValueError("Writer batches must fit the queue")
        if self.unload_viewports <= self.overscan_viewports:
            raise ValueError("Unload distance must exceed overscan")
        if self.read_page_bytes > self.resident_payload_bytes:
            raise ValueError("Read pages must fit resident capacity")
        if self.projection_workspace_bytes(1) > self.resident_payload_bytes:
            raise ValueError("Projection workspace must fit resident capacity")

    def projection_workspace_bytes(self, active_sources: int) -> int:
        if type(active_sources) is not int or active_sources < 0:
            raise ValueError("Invalid active source count")
        return (self.read_page_bytes + self.writer_batch_bytes
                + active_sources * self.descriptor_metadata_bytes) if active_sources else 0

    def validate_identities(self, session_id: str, capture_id: str, *,
                            entry_id: str, source_id: str, revision: int = 1,
                            segment_id: str | None = None, position: int = 0) -> None:
        """Preflight mandatory records using the storage owner's JSON serializer."""
        point = "\U00010000"
        reference = dict(source_id=source_id, start_byte=position, end_byte=position + 4)
        metadata = {}
        segment = dict(segment_id=segment_id or entry_id, segment_seq=position,
                       text=point, annotations=[], continuation={},
                       logical_rows=1, source_ranges=[reference])
        records = (
            dict(record="entry", entry_id=entry_id, kind="prose", turn_id=None,
                 parent_entry_id=None),
            dict(record="source", source_id=source_id, source_type="assistant",
                 display_selection="display", recovery_entry_id=entry_id),
            dict(record="chunk", source_id=source_id, text=point,
                 start_byte=position, chunk_seq=position),
            dict(record="stage_revision", entry_id=entry_id, revision=revision,
                 sealed=False, inherit=True, metadata=metadata, ranges=[reference]),
            dict(record="stage_segment", entry_id=entry_id, revision=revision,
                 segments=[segment]),
            dict(record="publish_revision", entry_id=entry_id, revision=revision,
                 truncate_segments=position, segments=[]),
            dict(record="projected", source_id=source_id, entry_id=entry_id,
                 end_byte=position + 4),
        )
        if any(operation_size(session_id, capture_id, position + 1, [record])
               > self.writer_batch_bytes for record in records):
            raise ValueError("writer_batch_bytes cannot hold mandatory archive operation")
        descriptor = dict(session_id=session_id, entry_id=entry_id, capture_id=capture_id,
                          entry_seq=position, turn_id=None, parent_entry_id=None,
                          kind="prose", current_revision=revision, format_version=FORMAT_VERSION,
                          capture_state="open", sealed=0, metadata=metadata,
                          segment_count=position, logical_rows=position)
        payload = projection_record(session_id, entry_id, revision, segment)
        if encoded_size(descriptor) > min(self.descriptor_metadata_bytes, self.read_page_bytes):
            raise ValueError("descriptor_metadata_bytes cannot hold mandatory descriptor")
        if encoded_size({key: value for key, value in payload.items() if key != "text"}) > self.descriptor_metadata_bytes:
            raise ValueError("descriptor_metadata_bytes cannot hold mandatory continuation")
        if max(encoded_size(payload), encoded_size(dict(source_id=source_id,
                start_byte=position, text=point))) > self.read_page_bytes:
            raise ValueError("read_page_bytes cannot hold mandatory archive payload")

    @classmethod
    def from_config(cls, values, *, logger=None):
        """Reject invalid configurations as a whole; never keep partial limits."""
        names = {field.name for field in fields(cls)}
        if not isinstance(values, dict):
            values = {"output_history": values}
        values = dict(values)
        removed = values.pop("mode", None)
        if removed not in (None, "windowed"):
            (logger or logging.getLogger(__name__)).warning(
                "display.output_history.mode=%r was removed; the archive display is the only mode", removed)
        invalid = set(values) - names
        try:
            if invalid:
                raise ValueError("Unknown policy keys")
            return cls(**values)
        except (TypeError, ValueError):  # il-ex-1-exempt: Invalid configuration uses complete defaults and emits one warning.
            (logger or logging.getLogger(__name__)).warning(
                "Invalid output history policy keys: %s; using defaults",
                ", ".join(sorted(invalid or values)), exc_info=True)
            return cls()

    def config_defaults(self):
        return dict(vars(self))


HistoryPolicy = TranscriptPolicy
POLICY = TranscriptPolicy()


def canonical_json(value: object) -> str:
    """Use Python JSON with sorted keys, compact separators, and finite numbers."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def encoded_size(value: object) -> int:
    return len(canonical_json(value).encode("utf-8"))


def projection_record(session_id: str, entry_id: str, revision: int,
                       segment: dict, ranges=()) -> dict:
    """Own the decoded projection record used by storage and admission limits."""
    return dict(session_id=session_id, entry_id=entry_id, revision=revision,
                segment_id=segment["segment_id"], segment_seq=segment["segment_seq"],
                text=segment["text"], annotations=segment.get("annotations", []),
                continuation=segment.get("continuation", {}),
                logical_rows=segment.get("logical_rows", segment["text"].count("\n") + 1),
                source_ranges=segment.get("source_ranges", ranges))


def canonical_json_slices(value: object, byte_limit: int) -> Iterator[str]:
    """Stream the canonical JSON form without materializing large string values."""
    if type(byte_limit) is not int or byte_limit < 4:
        raise ValueError("JSON slices must hold a UTF-8 code point")
    if isinstance(value, str):
        yield '"'
        # JSON escaping can expand a character to six bytes.
        for part in text_slices(value, max(4, byte_limit // 6)):
            yield from text_slices(canonical_json(part)[1:-1], byte_limit)
        yield '"'
    elif isinstance(value, dict):
        yield "{"
        if any(not isinstance(key, str) for key in value):
            raise TypeError("Archive semantic records require string keys")
        for index, key in enumerate(sorted(value)):
            if index:
                yield ","
            yield from canonical_json_slices(key, byte_limit)
            yield ":"
            yield from canonical_json_slices(value[key], byte_limit)
        yield "}"
    elif isinstance(value, (list, tuple)):
        yield "["
        for index, item in enumerate(value):
            if index:
                yield ","
            yield from canonical_json_slices(item, byte_limit)
        yield "]"
    else:
        yield from text_slices(canonical_json(value), byte_limit)


def encoded_size_up_to(value: object, byte_limit: int) -> int:
    """Return exact bytes up to the limit, or limit plus one for larger values."""
    if type(byte_limit) is not int or byte_limit < 0:
        raise ValueError("Invalid encoded-size limit")
    size = 0
    for part in canonical_json_slices(value, max(4, byte_limit)):
        size += len(part.encode("utf-8"))
        if size > byte_limit:
            return byte_limit + 1
    return size


def operation_size(session_id: str, capture_id: str, op_seq: int, records: list[dict]) -> int:
    """Count a complete admission envelope using the storage JSON serializer."""
    return encoded_size(dict(session_id=session_id, capture_id=capture_id,
                             op_seq=op_seq, records=records))


def text_slices(text: str, byte_limit: int) -> Iterator[str]:
    """Encode bounded character slices, then split at UTF-8 boundaries."""
    if byte_limit < 4:
        raise ValueError("Text slice limit must hold a UTF-8 code point")
    offset = 0
    while offset < len(text):
        candidate = text[offset:offset + byte_limit // 4]
        offset += len(candidate)
        yield candidate


def projection_slices(text: str, byte_limit: int, row_limit: int) -> Iterator[str]:
    """Keep both long rows and multiline semantic segments within their bounds."""
    for part in text_slices(text, byte_limit):
        lines = part.splitlines(keepends=True)
        for start in range(0, len(lines), row_limit):
            yield "".join(lines[start:start + row_limit])
