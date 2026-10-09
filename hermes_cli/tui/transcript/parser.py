"""Capture accepted parser operations with passive destinations, outside the UI."""
from __future__ import annotations

from types import SimpleNamespace

# il-arc-3-exempt: archive projections share the existing response grammar owner
from ..response_flow import ResponseFlowEngine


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
        self.engine.project(self.entry_id, line + "\n", continuation={"language": self.language})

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

    def __init__(self, service, source_id, width=100):
        self.service = service
        self.source_id = source_id
        self.offset = 0
        self.projected_offset = 0
        self.line_start = 0
        self.tail = ""
        self._last_blank = False
        self.keys = []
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

    def new_entry(self, kind):
        if not self.initial_used:
            self.initial_used = True
            entry = self.initial_entry
        else:
            entry = self.service.reserve_entry(kind, parent=self.initial_entry if self.service._entries[self.initial_entry]["metadata"].get("title") else None)
        self.service._entries[entry]["metadata"]["projection_kind"] = kind
        channel = self.service._entries[self.initial_entry]["metadata"].get("channel")
        if channel:
            self.service._entries[entry]["metadata"]["channel"] = channel
        self.service._sources[self.source_id]["entry_id"] = entry
        return entry

    def project(self, entry_id, text, **kwargs):
        # Per-segment ranges cite immutable source high-water offsets.
        return self.service.project(entry_id, text, source_id=self.source_id,
                                    start=0, end=self.offset, advance_cursor=False, **kwargs)

    def commit_paragraph(self, rich_text, plain, *, kind, **kwargs):
        previous = self._logical_index
        accepted = super().commit_paragraph(rich_text, plain, kind=kind, **kwargs)
        if accepted and self._logical_index > previous:
            entry = self.new_entry("prose")
            self.keys.append(entry)
            self.project(entry, plain, annotations=semantic_annotations(rich_text), sealed=True)
        return accepted

    def _apply_write_to_log(self, logical_index, new_text):
        super()._apply_write_to_log(logical_index, new_text)
        if 0 <= logical_index < len(self.keys):
            self.project(self.keys[logical_index], new_text.plain, replace=True,
                         annotations=semantic_annotations(new_text), sealed=True)

    def _rewrite_prose_at_index(self, idx, new_plain):
        super()._rewrite_prose_at_index(idx, new_plain)
        if 0 <= idx < len(self.keys):
            self.project(self.keys[idx], new_plain, replace=True, sealed=True)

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
        for line in lines:
            self.project(entry, line + "\n")
        self.project(entry, "", sealed=True)

    def accept(self, text):
        for part in text.splitlines(keepends=True):
            self.tail += part
            if self.tail.endswith("\n"):
                raw = self.tail[:-1]
                self.line_start = self.offset
                self.offset += len(self.tail.encode("utf-8"))
                self.tail = ""
                is_blank = not raw.strip()
                if not (is_blank and self._last_blank):
                    self.process_line(raw)
                self._last_blank = is_blank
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
        receipt = self.service._submit([dict(record="projected", source_id=self.source_id,
                                             entry_id=self.service._sources[self.source_id]["entry_id"],
                                             end_byte=self.projected_offset)], internal=self.service._draining)
        source = self.service._sources[self.source_id]
        source["projected"] = self.projected_offset
        source["projection_future"] = receipt

    def finish(self):
        self.offset += len(self.tail.encode("utf-8"))
        self._partial, self.tail = self.tail, ""
        self.flush()
        self.projected_offset = self.offset
        self._advance_projection()
        owner = self.service._sources[self.source_id]["entry_id"]
        self.project(owner, "", sealed=True)
