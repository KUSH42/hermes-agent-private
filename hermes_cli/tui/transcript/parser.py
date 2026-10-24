"""Capture accepted parser operations with passive destinations, outside the UI."""
from __future__ import annotations

from types import SimpleNamespace

# il-arc-3-exempt: archive projections share the existing response grammar owner
from ..response_flow import ResponseFlowEngine, _NUMBERED_LINE_RE
from .policy import SOURCE_BYTE_MAP, encoded_size, encoded_size_up_to, projection_record
from ..ansi import _ANSI_RE  # il-arc-3-exempt: The canonical ANSI utility owns escape matching.
from .resources import PAGED_CAPTION

PLAIN_FLUSH_BYTES = 256  # Fallback text projects at a newline or at this size.


def semantic_annotations(text):
    """Persist semantic Rich attributes and links; theme colors remain display-owned."""
    result = []
    for span in getattr(text, "spans", ()):
        style = span.style
        if isinstance(style, str):
            role = style if style in ("bold", "italic", "underline", "dim", "strike") else "plain"
            result.append({"start": span.start, "end": span.end, "role": role})
        else:
            for role in ("bold", "italic", "underline", "dim", "strike"):
                if getattr(style, role, False):
                    result.append({"start": span.start, "end": span.end, "role": role})
            if getattr(style, "link", None):
                result.append({"start": span.start, "end": span.end, "role": "link", "link": style.link})
    return result


def map_projection_to_source(text, raw, source_start, metadata_limit, *, search_start=None):
    """Map bounded visible text to raw UTF-8 bytes with monotonic matching.

    Each run contains projection start, projection end, and absolute raw start.
    Bytes are linear within a run. ANSI escapes consume only raw source bytes.
    """
    raw_index = projected_byte = 0
    source_byte = source_start
    search_start = source_start if search_start is None else search_start
    runs = []
    used = encoded_size({SOURCE_BYTE_MAP: []})
    for character in text:
        found = False
        scan_start = (raw_index, source_byte)
        while raw_index < len(raw):
            escape = _ANSI_RE.match(raw, raw_index) if raw[raw_index] == "\x1b" else None
            if escape is not None:
                source_byte += len(escape.group().encode("utf-8"))
                raw_index = escape.end()
                continue
            candidate = raw[raw_index]
            width = len(candidate.encode("utf-8"))
            raw_index += 1
            if source_byte >= search_start and candidate == character:
                found = True
                break
            source_byte += width
        width = len(character.encode("utf-8"))
        if not found:
            # The renderer inserted this glyph (for example "•" for "- ").
            # Leave a gap in the map instead of discarding all formatting.
            raw_index, source_byte = scan_start
            projected_byte += width
            continue
        if runs and runs[-1][1] == projected_byte and runs[-1][2] + runs[-1][1] - runs[-1][0] == source_byte:
            previous_size = encoded_size(runs[-1])
            runs[-1][1] += width
            used += encoded_size(runs[-1]) - previous_size
        else:
            run = [projected_byte, projected_byte + width, source_byte]
            used += encoded_size(run) + bool(runs)
            runs.append(run)
        if used > metadata_limit:
            return None
        projected_byte += width
        source_byte += width
    return runs


class _PassiveLog:
    def __init__(self, width):
        self.size = self.scrollable_content_region = SimpleNamespace(width=width)
        self._inline_lines = {}
        self._inline_emit_seen = set()
        self._response_engine = None

    def write_with_source(self, text, plain):
        return True

    def write_inline(self, spans):
        return True

    def clear(self):
        return None

    def set_streaming(self, value):
        return None


class _PassiveCode:
    is_mounted = True

    def __init__(self, engine, language):
        self.engine = engine
        self.language = language
        self.entry_id = engine.new_entry("code")
        self._code_lines = []

    def append_line(self, line):
        self.engine.project(self.entry_id, line + "\n", start=self.engine.line_start,
                            end=self.engine.offset, continuation={"language": self.language})

    def feed_partial(self, fragment):
        # Typewriter previews are transient; complete lines and flush own content.
        return None

    def clear_partial(self):
        return None

    def complete(self, *args, **kwargs):
        self.engine.project(self.entry_id, "", sealed=True)

    flush = complete

    def add_class(self, *args):
        return None


class ArchiveParser(ResponseFlowEngine):
    """Use the live grammar without live widgets, callbacks, timers, or producers."""

    def __init__(self, service, source_id, width=100, *, reasoning=False):
        self.service = service
        self.reasoning = reasoning
        self.source_id = source_id
        self.offset = 0
        self.projected_offset = 0
        self.line_start = 0
        self.tail = ""
        self._last_blank = False
        self._blank_before_line = False
        self.keys = []
        self.policy = service.store.policy
        self._plain_fallback = None
        self._plain_buf = ""
        self._pending_source = ""
        self._map_cursor = 0
        self._preview_consumed_offset = 0
        self._numbered_raw_start = None
        self._numbered_raw_end = None
        self._numbered_project_end = None
        self.initial_entry = service._sources[source_id]["entry_id"]
        self.initial_used = False
        log = _PassiveLog(width)
        panel = SimpleNamespace(response_log=log, app=None, is_mounted=True,
                                _mount_nonprose_block=self.capture_nonprose,
                                call_after_refresh=lambda fn, *args: fn(*args))
        super().__init__(panel=panel)
        self._first_fence_in_turn = False
        self._math_renderer_mode = "unicode"
        self._emoji_images_enabled = False
        self._inline_media_callback = lambda path: self.capture_media("image", path)
        self._mount_media_callback = self.capture_media

    def process_line(self, raw):
        """Reasoning commits each line at once, as ReasoningFlowEngine.process_line does."""
        super().process_line(raw)
        if self.reasoning:
            self._flush_block_buf()

    def _style_prose_line(self, line):
        # Both markdown switches apply to archive projections, as they do to the live engine.
        from hermes_cli.tui import response_flow
        if not response_flow.MARKDOWN_ENABLED:
            return line
        if getattr(getattr(self.service, "app", None), "_markdown_enabled", True) is False:
            return line
        return super()._style_prose_line(line)

    def new_entry(self, kind):
        if not self.initial_used:
            self.initial_used = True
            entry = self.initial_entry
        else:
            initial = self.service._entries[self.initial_entry]
            metadata = initial["metadata"]
            entry_kind = "status" if initial["kind"] == "status" else kind
            entry = self.service.reserve_entry(entry_kind, parent=self.initial_entry
                if metadata.get("channel") == "reasoning" or metadata.get("title") else None)
        self.service._entries[entry]["metadata"]["projection_kind"] = kind
        channel = self.service._entries[self.initial_entry]["metadata"].get("channel")
        if channel:
            self.service._entries[entry]["metadata"]["channel"] = channel
        self.service._sources[self.source_id]["entry_id"] = entry
        return entry

    def project(self, entry_id, text, **kwargs):
        start = kwargs.pop("start", self.projected_offset)
        end = kwargs.pop("end", self._numbered_project_end if self._numbered_project_end is not None else self.offset)
        buffer = self._block_buf
        consumed_end = end
        if (buffer._pending or buffer._emit_next) and self.line_start > self.projected_offset:
            consumed_end = min(consumed_end, self.line_start)
        if kwargs.pop("map_source", False) and text:
            # Only the bounded unprojected lexical region participates in alignment.
            mapping = map_projection_to_source(
                text, self._pending_source, self.projected_offset,
                self.policy.descriptor_metadata_bytes,
                search_start=self.projected_offset if kwargs.get("replace") else self._map_cursor)
            continuation = dict(kwargs.get("continuation") or {})
            if mapping is not None:
                continuation[SOURCE_BYTE_MAP] = mapping
                segment = dict(segment_id=self.source_id, segment_seq=self.service._entries[entry_id]["segments"],
                               text="", continuation=continuation, annotations=kwargs.get("annotations", []),
                               logical_rows=1, source_ranges=[dict(source_id=self.source_id, start_byte=start, end_byte=end)])
                metadata = projection_record(self.service.store.session_id, entry_id,
                                             self.service._entries[entry_id]["revision"] + 1, segment)
                metadata.pop("text")
                if encoded_size_up_to(metadata, self.policy.descriptor_metadata_bytes) > self.policy.descriptor_metadata_bytes:
                    mapping = None
            if mapping:
                start, end = mapping[0][2], mapping[-1][2] + mapping[-1][1] - mapping[-1][0]
                self._map_cursor = max(self._map_cursor, end)
                kwargs["continuation"] = continuation
            elif mapping is not None:
                # Every visible character was inserted by the renderer: no source map, keep formatting.
                kwargs["continuation"] = continuation
            else:
                buffer = self._block_buf
                if (buffer._pending or buffer._emit_next) and self.line_start > self.projected_offset:
                    end = min(end, self.line_start)
                start = self.projected_offset if kwargs.get("replace") else max(self.projected_offset, self._map_cursor)
                start = min(start, end)
                raw_bytes = self._pending_source.encode("utf-8")
                text = raw_bytes[start - self.projected_offset:end - self.projected_offset].decode("utf-8")
                kwargs["annotations"] = []
                kwargs["continuation"] = {"formatting_fallback": "plain-text"}
                self.service._entries[entry_id]["metadata"].update(
                    formatting_fallback="plain-text", caption=PAGED_CAPTION)
                self._map_cursor = max(self._map_cursor, end)
        consumed = ([dict(source_id=self.source_id, start_byte=self._preview_consumed_offset, end_byte=consumed_end)]
                    if consumed_end > self._preview_consumed_offset else [])
        receipt = self.service.project(entry_id, text, source_id=self.source_id,
                                      start=start, end=end, advance_cursor=False,
                                      preview_consumed_ranges=consumed, **kwargs)
        self._preview_consumed_offset = max(self._preview_consumed_offset, consumed_end)
        return receipt

    def commit_paragraph(self, rich_text, plain, *, kind, **kwargs):
        previous = self._logical_index
        accepted = super().commit_paragraph(rich_text, plain, kind=kind, **kwargs)
        if accepted and self._logical_index > previous:
            entry = self.new_entry("prose") if plain.strip() else None
            self.keys.append(entry)
            if entry is not None:
                self.project(entry, plain, annotations=semantic_annotations(rich_text), sealed=True, map_source=True)
        return accepted

    def _apply_write_to_log(self, logical_index, new_text):
        super()._apply_write_to_log(logical_index, new_text)
        if 0 <= logical_index < len(self.keys) and self.keys[logical_index] is not None:
            self.project(self.keys[logical_index], new_text.plain, replace=True,
                         annotations=semantic_annotations(new_text), sealed=True, map_source=True)

    def _rewrite_prose_at_index(self, idx, new_plain):
        super()._rewrite_prose_at_index(idx, new_plain)
        if 0 <= idx < len(self.keys) and self.keys[idx] is not None:
            self.project(self.keys[idx], new_plain, replace=True, sealed=True, map_source=True)

    def _reset_log_state(self):
        super()._reset_log_state()
        self.keys.clear()

    def _open_code_block(self, lang):
        block = _PassiveCode(self, lang)
        self._active_block = block
        return block

    def capture_media(self, kind, reference):
        entry = self.new_entry("media")
        self.service._entries[entry]["metadata"].update(media_kind=kind, reference=reference)
        self.project(entry, "", sealed=True)

    def capture_nonprose(self, block):
        # InlineCodeFence is a data-only constructor. No mount hook runs here.
        lines = getattr(block, "_lines", ())
        entry = self.new_entry("code")
        self.project(entry, "".join(line + "\n" for line in lines), sealed=True,
                     map_source=True, end=self._numbered_raw_end)

    def _commit_prose_line(self, inline_ansi, plain):
        if _NUMBERED_LINE_RE.match(plain):
            mapping = map_projection_to_source(plain, self._pending_source, self.projected_offset,
                self.policy.descriptor_metadata_bytes, search_start=self._map_cursor)
            if not mapping:
                # Keep raw numbered lines when their mapping exceeds the lexical bound.
                self._enter_plain_fallback()
                return
            if mapping:
                raw_start = mapping[0][2]
                raw_end = mapping[-1][2] + mapping[-1][1] - mapping[-1][0]
                raw = self._pending_source.encode("utf-8")
                newline = raw.find(b"\n", raw_end - self.projected_offset)
                if newline >= 0:
                    raw_end = self.projected_offset + newline + 1
                if self._numbered_raw_start is None:
                    self._numbered_raw_start = raw_start
                self._numbered_raw_end = raw_end
        super()._commit_prose_line(inline_ansi, plain)

    def _flush_code_fence_buffer(self):
        if not self._code_fence_buffer:
            return
        self._numbered_project_end = self._numbered_raw_end
        try:
            super()._flush_code_fence_buffer()
        finally:
            self._numbered_project_end = None
        self._numbered_raw_start = self._numbered_raw_end = None

    def accept(self, text):
        # Borrow input only for this call. Lexical buffers occupy one bounded slot.
        limit = max(4, self.policy.descriptor_metadata_bytes // 16)
        position = 0
        while position < len(text):
            bound = self.policy.source_chunk_bytes if self._plain_fallback is not None else limit
            chunk = text[position:position + max(1, bound // 4)]
            position += len(chunk)
            for part in chunk.splitlines(keepends=True):
                if self._plain_fallback is not None:
                    self._buffer_plain(part)
                    continue
                self.tail += part
                self._pending_source += part
                if self._continuation_size() >= self.policy.descriptor_metadata_bytes // 2:
                    self._enter_plain_fallback()
                    continue
                if self.tail.endswith("\n"):
                    raw = self.tail[:-1]
                    self.line_start = self.offset
                    self.offset += len(self.tail.encode("utf-8"))
                    self.tail = ""
                    is_blank = not raw.strip()
                    if not (is_blank and self._last_blank):
                        self.process_line(raw)
                    self._blank_before_line = self._last_blank
                    self._last_blank = is_blank
                    self._advance_projection()
                    self._trim_replay()

    def unprojected_follows_blank(self):
        """Return True when a blank source line ends right before the unprojected text."""
        if self.projected_offset == self.offset:
            return self._last_blank
        return self.projected_offset == self.line_start and self._blank_before_line

    def _continuation_size(self):
        """Count the retained grammar state before another bounded slice enters."""
        buffer = self._block_buf
        strings = [self.tail, self._pending_source, buffer._pending or "",
                   buffer._emit_next or "", self._prev_raw or "",
                   self._guard_last_plain or "", self._scp2_passthrough_norm or ""]
        strings.extend(buffer._table_buf)
        strings.extend(self._code_fence_buffer)
        strings.extend(self._math_lines)
        strings.extend(self._cite_partial_buf or ())
        strings.extend(self._log_plains)
        strings.extend(self._dup_body_ring)
        # Rich replay text retains another copy of each prose row.
        strings.extend(text.plain for text in self._log_texts)
        return sum(len(value.encode("utf-8")) for value in strings) + encoded_size(
            dict(citations=self._cite_entries, footnotes=self._footnote_defs,
                 media=tuple(self._emitted_media_urls)))

    def _trim_replay(self):
        # Archive rows replace the engine's full replay arrays. Keep a correction
        # tail for the existing cumulative-prefix and immediate rewrite grammar.
        keep = min(2, self.policy.segment_rows)
        drop = max(0, len(self._log_plains) - keep)
        if not drop:
            return
        del self._log_plains[:drop]
        del self._log_texts[:drop]
        del self.keys[:drop]
        self._logical_index -= drop
        self._hr_logical_indices = {index - drop for index in self._hr_logical_indices if index >= drop}
        self._footnote_divider_indices = {index - drop for index in self._footnote_divider_indices if index >= drop}
        if self._last_prose_idx is not None:
            self._last_prose_idx = self._last_prose_idx - drop if self._last_prose_idx >= drop else None

    def _enter_plain_fallback(self):
        """Archive pending raw bytes when formatting state exceeds its slot."""
        pending = self._pending_source
        start = self.projected_offset
        # Existing committed projections stay immutable. Uncommitted grammar
        # bytes become explicit plain text rather than silently truncated output.
        kind = "code" if self._active_block is not None else "prose"
        self._plain_fallback = self.new_entry(kind)
        self.service._entries[self._plain_fallback]["metadata"].update(
            formatting_fallback="plain-text", caption=PAGED_CAPTION)
        self._reset_log_state()
        self._block_buf._pending = self._block_buf._emit_next = None
        self._block_buf._table_buf.clear()
        self._code_fence_buffer.clear()
        self._numbered_raw_start = self._numbered_raw_end = None
        self._math_lines.clear()
        self._cite_entries.clear()
        self._cite_order.clear()
        self._cite_partial_buf = None
        self._footnote_defs.clear()
        self._dup_body_ring.clear()
        self._emitted_media_urls.clear()
        self._pending_heading = None
        self._active_block = None
        self._prev_raw = ""  # ResponseFlowEngine reads it as str once formatting resumes.
        self._guard_last_plain = self._scp2_passthrough_norm = None
        self._state = "NORMAL"
        self.tail = self._pending_source = ""
        self.offset = start
        self._project_plain(pending)

    def _buffer_plain(self, text):
        """Join fallback pieces so one stream token does not become one segment."""
        self._plain_buf += text
        if self._plain_buf.endswith("\n"):
            self._flush_plain()
            self._leave_plain_fallback()
        elif len(self._plain_buf.encode("utf-8")) >= PLAIN_FLUSH_BYTES:
            self._flush_plain()

    def _leave_plain_fallback(self):
        """End a prose fallback at its line end so later lines keep their formatting."""
        entry = self._plain_fallback
        if self.service._entries[entry]["metadata"].get("projection_kind") != "prose":
            return  # A code fence lost its opening line; the rest stays plain.
        self.project(entry, "", sealed=True)
        self._advance_projection()
        self._plain_fallback = None

    def _flush_plain(self):
        text, self._plain_buf = self._plain_buf, ""
        if text:
            self._project_plain(text)

    def _project_plain(self, text):
        start = self.offset
        self.offset += len(text.encode("utf-8"))
        self.project(self._plain_fallback, text, start=start, end=self.offset,
                     continuation={"formatting_fallback": "plain-text"})
        self._advance_projection()

    def _advance_projection(self):
        buffer = self._block_buf
        pending = any((buffer._pending, buffer._emit_next, buffer._table_buf,
                       self._pending_heading, self._math_lines,
                       self._code_fence_buffer, self._cite_partial_buf))
        if not pending:
            self.projected_offset = self.offset
        elif not buffer._table_buf and not self._math_lines and not self._cite_partial_buf:
            # The current pending line follows the projections just accepted by the grammar.
            self.projected_offset = max(self.projected_offset, self.line_start)
        if self._numbered_raw_start is not None:
            self.projected_offset = min(self.projected_offset, self._numbered_raw_start)
        receipt = self.service._submit([dict(record="projected", source_id=self.source_id,
                                             entry_id=self.service._sources[self.source_id]["entry_id"],
                                             end_byte=self.projected_offset)], internal=self.service._draining)
        source = self.service._sources[self.source_id]
        source["projected"] = self.projected_offset
        source["projection_future"] = receipt
        self._map_cursor = max(self._map_cursor, self.projected_offset)
        pending_bytes = self.offset + len(self.tail.encode("utf-8")) - self.projected_offset
        if pending_bytes == 0:
            self._pending_source = ""
        elif pending_bytes < len(self._pending_source.encode("utf-8")):
            self._pending_source = self._pending_source.encode("utf-8")[-pending_bytes:].decode("utf-8")

    def finish(self):
        if self._plain_fallback is not None:
            self._flush_plain()
            self.project(self._plain_fallback, "", sealed=True)
            self._advance_projection()
            return
        self.line_start = self.offset
        self.offset += len(self.tail.encode("utf-8"))
        self._partial, self.tail = self.tail, ""
        self.flush()
        self.projected_offset = self.offset
        self._advance_projection()
        owner = self.service._sources[self.source_id]["entry_id"]
        self.project(owner, "", sealed=True)
