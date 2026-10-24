"""Logical source anchors survive body replacement and changed wrapping."""
from __future__ import annotations

from dataclasses import dataclass
from rich.cells import cell_len
from .policy import SOURCE_BYTE_MAP
from ..ansi import _ANSI_RE  # il-arc-3-exempt: The canonical ANSI utility owns escape matching across TUI modules.


@dataclass(frozen=True)
class LogicalAnchor:
    entry_id: str
    source_id: str | None = None
    source_byte_offset: int = 0
    segment_key: int | None = None
    visual_subrow: int = 0
    viewport_row: int = 0
    source_session_id: str | None = None


def row_offsets(text: str, width: int) -> tuple[int, ...]:
    """Map display rows to UTF-8 offsets without retaining a full source."""
    width = max(1, width)
    if text.isascii() and "\t" not in text and "\x1b" not in text:
        offsets = []
        start = 0
        for line in text.splitlines(keepends=True):
            body_length = len(line.rstrip("\n"))
            offsets.extend(range(start, start + max(1, body_length), width))
            start += len(line)
        return tuple(offsets or (0,))
    offsets = [0]
    column = offset = 0
    index = 0
    while index < len(text):
        match = _ANSI_RE.match(text, index) if text[index] == "\x1b" else None
        if match is not None:
            offset += len(match.group().encode("utf-8"))
            index = match.end()
            continue
        character = text[index]
        index += 1
        size = len(character.encode("utf-8"))
        if character == "\n":
            offset += size
            offsets.append(offset)
            column = 0
            continue
        cells = (8 - column % 8) if character == "\t" else cell_len(character)
        if column and column + cells > width:
            offsets.append(offset)
            column = 0
        column += cells
        offset += size
    if len(offsets) > 1 and offsets[-1] == offset:
        offsets.pop()
    return tuple(offsets)


def _source_runs(segment, source_id):
    """Use recorded runs only when one explicit source owns the projection."""
    sources = segment.get("source_ranges", ())
    if not sources or any(source["source_id"] != source_id for source in sources):
        return ()
    mapping = segment.get("continuation", {}).get(SOURCE_BYTE_MAP)
    if mapping is not None:
        return mapping
    if len(sources) != 1:
        return ()
    source = sources[0]
    size = len(segment["text"].encode("utf-8"))
    if source["end_byte"] - source["start_byte"] != size:
        # Older transformed projections lack enough evidence for a raw coordinate.
        return ()
    return ((0, size, source["start_byte"]),)


def source_offset_at(segment, projection_byte_offset, source_id=None):
    """Map a display byte to its raw source without guessing transformed offsets."""
    if source_id is None:
        identities = {source["source_id"] for source in segment.get("source_ranges", ())}
        if len(identities) != 1:
            return None
        source_id = identities.pop()
    runs = _source_runs(segment, source_id)
    for start, end, raw_start in runs:
        if start <= projection_byte_offset < end:
            return raw_start + projection_byte_offset - start
    if runs and projection_byte_offset == runs[-1][1]:
        start, end, raw_start = runs[-1]
        return raw_start + end - start
    return None


def projection_offset_at(segment, source_id, source_offset, *, include_end=True):
    for start, end, raw_start in _source_runs(segment, source_id):
        raw_end = raw_start + end - start
        if raw_start <= source_offset and (source_offset <= raw_end if include_end else source_offset < raw_end):
            return start + source_offset - raw_start
    return None


def segment_position(segment, source_id, source_offset, width, *, offsets=None, include_end=True):
    """Resolve raw bytes through recorded runs in the selected source only."""
    relative = projection_offset_at(segment, source_id, source_offset, include_end=include_end)
    if relative is None:
        return None
    offsets = row_offsets(segment["text"], width) if offsets is None else offsets
    return max(index for index, offset in enumerate(offsets) if offset <= relative)


def resolve_anchor(anchor, descriptor, segments, width, *, body_visible=True, row_index=None):
    """Return a body row or the same entry's header when its range is hidden."""
    if (descriptor["entry_id"] != anchor.entry_id or not body_visible
            or (anchor.source_session_id is not None
                and descriptor.get("source_session_id") != anchor.source_session_id)):
        return None, 0
    rows = 0
    nearest = None
    indexes = {}
    def offsets_for(segment):
        key = segment["segment_seq"]
        if key not in indexes:
            indexes[key] = row_index(segment, width) if row_index is not None else row_offsets(segment["text"], width)
        return indexes[key]
    for segment in segments:
        if anchor.source_id is None:
            if segment["segment_seq"] == anchor.segment_key:
                return segment["segment_seq"], rows + min(anchor.visual_subrow, len(offsets_for(segment)) - 1)
        else:
            row = segment_position(segment, anchor.source_id, anchor.source_byte_offset, width,
                                   offsets=offsets_for(segment), include_end=False)
            if row is not None:
                return segment["segment_seq"], rows + row
            for start, end, raw_start in _source_runs(segment, anchor.source_id):
                raw_end = raw_start + end - start
                offset = min(max(anchor.source_byte_offset, raw_start), raw_end)
                distance = abs(offset - anchor.source_byte_offset)
                mapped_row = segment_position(segment, anchor.source_id, offset, width, offsets=offsets_for(segment))
                if mapped_row is not None:
                    candidate = (distance, segment["segment_seq"], rows + mapped_row)
                    if nearest is None or candidate < nearest:
                        nearest = candidate
        rows += len(offsets_for(segment))
    return (nearest[1], nearest[2]) if nearest is not None else (None, 0)
