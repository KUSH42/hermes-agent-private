"""Output-history policy shared by configuration, storage, and readers."""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Iterator

DEFAULT_MODE = "legacy"
MODES = frozenset((DEFAULT_MODE, "paged", "windowed"))
FORMAT_VERSION = 1
ENTRY_KINDS = frozenset(("user", "prose", "code", "table", "math", "citation", "rule",
                         "reasoning", "tool", "bash", "media", "warning", "status", "banner", "response"))


@dataclass(frozen=True)
class HistoryPolicy:
    """Proposed limits from output-history Spec B; performance is unmeasured."""

    page_entries: int = 32
    source_chunk_bytes: int = 65_536
    segment_rows: int = 128
    read_page_bytes: int = 262_144
    writer_queue_bytes: int = 4_194_304
    writer_batch_bytes: int = 262_144
    descriptor_metadata_bytes: int = 16_384
    shutdown_drain_ms: int = 2_000

    def __post_init__(self) -> None:
        if any(value <= 0 for value in vars(self).values()):
            raise ValueError("History limits must be positive")
        if self.source_chunk_bytes < 4:
            raise ValueError("Source chunks must hold a UTF-8 code point")
        if self.source_chunk_bytes > self.read_page_bytes:
            raise ValueError("Source chunks must fit a read page")
        if self.writer_batch_bytes > self.writer_queue_bytes:
            raise ValueError("Writer batches must fit the queue")


POLICY = HistoryPolicy()


def canonical_json(value: object) -> str:
    """Use Python JSON with sorted keys, compact separators, and finite numbers."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def encoded_size(value: object) -> int:
    return len(canonical_json(value).encode("utf-8"))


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
