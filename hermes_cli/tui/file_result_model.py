"""Interpret file-tool envelopes owned by tools/file_tools.py and tools/file_operations.py."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from hermes_cli.tui.guardrail_signal import _GUARDRAIL_SUFFIX_RE

_log = logging.getLogger(__name__)

SEARCH_FILES_TOOL = "search_files"
TRUNC_HINT_RE = re.compile(
    r"\[Hint:\s*Results truncated\.\s*Use offset=(\d+)\s*to see more[^\]]*\]",
)
TRUNC_TRAILER_RE = re.compile(r"\n\n" + TRUNC_HINT_RE.pattern + r"\s*\Z")


def strip_truncation_hint(text: str) -> tuple[str, int | None]:
    """Preserve the legacy hint removal used by non-file result parsers."""
    match = TRUNC_HINT_RE.search(text)
    if not match:
        return text, None
    return TRUNC_HINT_RE.sub("", text).rstrip(), int(match.group(1))


def read_file_content(output_raw: str) -> str | None:
    """Return string content from a read envelope, or decline an unknown shape."""
    try:
        data = json.loads(output_raw)
    except ValueError:
        _log.debug("read_file result is not JSON", exc_info=True)
        return None
    if isinstance(data, dict) and isinstance(data.get("content"), str):
        return data["content"]
    return None


@dataclass(frozen=True)
class SearchFilesResult:
    mode: str
    total_count: int
    envelope_text: str
    files: tuple[str, ...] = ()
    counts: tuple[tuple[str, int], ...] = ()
    next_offset: int | None = None
    row_count: int = 0


def interpret_search_files_result(output_raw: str) -> SearchFilesResult | None:
    """Recognize content, files, count, and empty file-search results."""
    envelope_text = _GUARDRAIL_SUFFIX_RE.sub("", output_raw)
    trailer = TRUNC_TRAILER_RE.search(envelope_text)
    next_offset = None
    if trailer is not None:
        next_offset = int(trailer.group(1))
        envelope_text = envelope_text[: trailer.start()]
    try:
        data = json.loads(envelope_text)
    except ValueError:
        _log.debug("search_files result is not JSON", exc_info=True)
        return None
    if not isinstance(data, dict) or "error" in data:
        return None
    total_count = data.get("total_count")
    if type(total_count) is not int or total_count < 0:
        return None
    matches = data.get("matches", [])
    files = data.get("files", [])
    counts = data.get("counts", {})
    if not isinstance(matches, list):
        return None
    if not isinstance(files, list) or not all(isinstance(path, str) for path in files):
        return None
    if not isinstance(counts, dict) or not all(
        isinstance(path, str) and type(count) is int for path, count in counts.items()
    ):
        return None
    counts = {path: count for path, count in counts.items() if count != 0}
    present = [
        (mode, rows)
        for mode, rows in (
            ("content", matches),
            ("files", files),
            ("count", counts),
        )
        if rows
    ]
    if len(present) > 1 or (not present and total_count > 0):
        return None
    mode, rows = present[0] if present else ("empty", ())
    return SearchFilesResult(
        mode=mode,
        total_count=total_count,
        envelope_text=envelope_text,
        files=tuple(files),
        counts=tuple(counts.items()),
        next_offset=next_offset,
        row_count=len(rows),
    )
