"""Bounded manual history paging and passive historical views."""
from __future__ import annotations

import asyncio
from collections import deque
import logging
from pathlib import Path
from types import SimpleNamespace

from rich.syntax import Syntax
from rich.text import Text
from textual.containers import Vertical, Horizontal
from textual.widgets import Static, Button

from .policy import ENTRY_KINDS, FORMAT_VERSION
from .store import SegmentCursor

from ..services.transcript import _ArchiveTraceFilter

_log = logging.getLogger(__name__)
_log.addFilter(_ArchiveTraceFilter())


class StorageFailure(Horizontal):
    """Explicit storage recovery actions. Retry never repeats a producer."""
    DEFAULT_CSS = "StorageFailure { height: auto; }"

    def compose(self):
        from ..services.transcript import FAILURE_TEXT
        yield Static(FAILURE_TEXT, markup=False)
        yield Button("Retry", id="history-retry")
        yield Button("Stop", id="history-stop")

    async def on_button_pressed(self, event: Button.Pressed):
        event.stop()
        service = self.app._svc_transcript
        if event.button.id == "history-retry":
            event.button.disabled = True
            try:
                await service.retry()
            finally:
                event.button.disabled = False
        else:
            service.stop()


class HistoricalEntry(Vertical):
    """An isolated display value. No live service or process attaches to this view."""
    DEFAULT_CSS = "HistoricalEntry { height: auto; }"

    def __init__(self, descriptor, segments, *, unavailable=None, **kwargs):
        super().__init__(**kwargs)
        self.descriptor = descriptor
        self.segments = tuple(segments)
        self.unavailable = unavailable
        entry = descriptor["entry_id"]
        revision = descriptor["current_revision"]
        self._history_entries = {entry: revision}
        self._history_keys = {(entry, revision, s["segment_seq"]) for s in self.segments}
        self._history_partial = True
        self.view_state = SimpleNamespace(phase=None, kind=None, density=None, historical=True)

    def resolve_historical_density(self, metadata, phase, kind):
        from ..services.tools import ToolCallState
        from ..tool_payload import ResultKind
        from ..tool_category import _CATEGORY_DEFAULTS, spec_for
        # il-arc-3-exempt: passive history uses the existing density owner without live view registration
        from ..tool_panel.layout_resolver import LayoutInputs, ToolBlockLayoutResolver, THRESHOLDS, DensityTier
        phases = {state.name: state for state in ToolCallState}
        selected_phase = phases.get(phase, ToolCallState.CANCELLED)
        selected_kind = next((value for value in ResultKind if value.value == kind), None)
        category = spec_for(metadata.get("tool_name") or "historical_tool").category
        collapsed = bool(metadata.get("user_collapse_override"))
        inputs = LayoutInputs(
            phase=selected_phase, kind=selected_kind, is_error=selected_phase == ToolCallState.ERROR,
            has_focus=self.has_focus, user_scrolled_up=True, user_override=collapsed,
            user_override_tier=DensityTier.TRACE if collapsed else None,
            user_collapsed=collapsed, body_line_count=sum(s["logical_rows"] for s in self.segments),
            threshold=_CATEGORY_DEFAULTS[category].default_collapsed_lines,
            width=self.app.size.width, viewport_rows=self.app.size.height)
        resolver = ToolBlockLayoutResolver(hero_min_width=THRESHOLDS["HERO_MIN_WIDTH"])
        self.view_state.density = resolver.resolve_full(inputs).tier

    def compose(self):
        metadata = self.descriptor["metadata"]
        phase = metadata.get("phase", "")
        if not self.descriptor.get("sealed") or phase.upper() in ("STARTED", "STREAMING", "COMPLETING", "GENERATED", "PENDING"):
            phase = "interrupted"
        kind = metadata.get("projection_kind", self.descriptor["kind"])
        title = metadata.get("tool_name", metadata.get("title", kind))
        recorded_kind = metadata.get("user_kind_override") or metadata.get("kind")
        self.view_state.phase, self.view_state.kind = phase, recorded_kind
        label = f"{title} · {phase}" if phase else str(title)
        if recorded_kind:
            label += f" · {recorded_kind}"
        yield Static(label, markup=False)
        if self.descriptor["kind"] == "tool":
            self.resolve_historical_density(metadata, phase, recorded_kind)
        if self.unavailable:
            yield Static(self.unavailable, markup=False)
            return
        if self.descriptor["format_version"] > FORMAT_VERSION:
            yield Static("History unavailable · unsupported format", markup=False)
            return
        if kind == "user":
            for attachment in metadata.get("attachments", ()):
                yield Static(f"Attachment: {attachment['reference']}", markup=False)
        if kind == "media":
            reference = metadata.get("reference", "")
            yield Static(f"Media reference: {reference}", markup=False)
            if metadata.get("media_unavailable"):
                yield Static("Media unavailable", markup=False)
        for segment in self.segments:
            if segment.get("recovery"):
                yield Static("Recovered source · display incomplete", markup=False)
            continuation = segment.get("continuation", {})
            language = continuation.get("language")
            if language is not None:
                theme = self.app.get_css_variables().get("preview-syntax-theme", "monokai")
                body = Syntax(segment["text"], language or "text", theme=theme, word_wrap=True)
            else:
                body = Text(segment["text"], style="dim italic" if metadata.get("channel") == "reasoning" else None)
                for annotation in segment.get("annotations", ()):
                    role = annotation.get("role")
                    if role in ("bold", "italic", "underline", "dim", "strike"):
                        body.stylize(role, annotation["start"], annotation["end"])
                    elif role == "link" and annotation.get("link"):
                        from rich.style import Style
                        body.stylize(Style(link=annotation["link"]), annotation["start"], annotation["end"])
            yield Static(body, markup=False)


def historical_factory(descriptor, segments, *, unavailable=None):
    """Construct only passive header/body views, including bash and unfinished tools."""
    if descriptor["kind"] not in ENTRY_KINDS:
        unavailable = "History unavailable · unknown entry kind"
    return HistoricalEntry(descriptor, segments, unavailable=unavailable)


class ManualHistoryReader(Button):
    """Read preceding segments before preceding entries; keep the visible anchor."""
    DEFAULT_CSS = "ManualHistoryReader { width: auto; height: 3; }"

    def __init__(self, service, **kwargs):
        super().__init__("Load earlier output", **kwargs)
        self.service = service
        self.cursor = None
        self.entry = None
        self.entry_cursor = None
        self.exhausted = False
        self.retry_error = False
        self._seen = set()
        self._recovery_seen = set()

    def _mounted(self):
        entries, keys = {}, set()
        panel = self.parent
        for widget in panel.walk_children():
            for entry, revision in getattr(widget, "_history_entries", {}).items():
                entries[entry] = (revision, widget)
            keys.update(getattr(widget, "_history_keys", set()))
        return entries, keys

    async def on_button_pressed(self, event: Button.Pressed):
        event.stop()
        await self.load_earlier()

    async def load_earlier(self):
        if self.disabled or self.exhausted or self.service.failed or self.service._ui_pending:
            return
        self.disabled = True
        generation = self.service.generation
        original = (self.entry, self.cursor, self.entry_cursor)
        try:
            mounted, keys = self._mounted()
            if self.entry is None and mounted:
                descriptors = []
                for entry_id, (revision, widget) in mounted.items():
                    descriptor = await asyncio.to_thread(self.service.store.lookup_entry,
                                                         self.service.store.session_id, entry_id)
                    if descriptor is not None:
                        descriptors.append((descriptor, revision, widget))
                if descriptors:
                    descriptor, revision, widget = min(descriptors, key=lambda row: row[0]["entry_seq"])
                    self.entry = descriptor
                    self.entry["current_revision"] = revision
                    positions = [key[2] for key in keys if key[:2] == (descriptor["entry_id"], revision)]
                    # A captured live widget already owns all of its segments.
                    self.cursor = SegmentCursor(descriptor["entry_id"], revision, min(positions) if positions else 0)
                    self.entry_cursor = descriptor["entry_seq"]
            if self.entry is None:
                page = await asyncio.to_thread(self.service.store.page_entries,
                                               self.service.store.session_id, None, "backward", 1,
                                               self.service.store.policy.read_page_bytes)
                if not page.records:
                    self._boundary(page)
                    return
                self.entry = dict(page.records[0])
                self.entry_cursor = self.entry["entry_seq"]
            selected_revision = self.entry["current_revision"]
            entry_id = self.entry["entry_id"]
            if entry_id not in self._recovery_seen:
                recovery = await asyncio.to_thread(self.service.store.recovery_ranges, entry_id)
                if recovery:
                    await self._prepend(historical_factory(self.entry, (), unavailable=None))
                    target = next(widget for widget in self.parent.query(HistoricalEntry)
                                  if widget.descriptor["entry_id"] == entry_id)
                    await target.mount(RecoveryReader(self.service, recovery))
                self._recovery_seen.add(entry_id)
            if self.entry["kind"] == "media":
                reference = self.entry["metadata"].get("reference", "")
                self.entry["metadata"]["media_unavailable"] = not await asyncio.to_thread(Path(reference).is_file)
            if self.entry["entry_id"] in mounted:
                boundary_revision = mounted[self.entry["entry_id"]][0]
                if selected_revision != boundary_revision:
                    self.entry["current_revision"] = boundary_revision
                    self.cursor = SegmentCursor(self.entry["entry_id"], boundary_revision, 0)
                    return
            if selected_revision == 0:
                page = None
            else:
                page = await asyncio.to_thread(self.service.store.read_segments,
                                               self.entry["entry_id"], selected_revision, self.cursor,
                                               self.service.store.policy.read_page_bytes, direction="backward")
            if self.service.closed or generation != self.service.generation or not self.is_mounted:
                return
            current, current_keys = self._mounted()
            if self.entry["entry_id"] in current and current[self.entry["entry_id"]][0] != selected_revision:
                self.cursor = SegmentCursor(self.entry["entry_id"], current[self.entry["entry_id"]][0], 0)
                self.entry["current_revision"] = current[self.entry["entry_id"]][0]
                return
            if page is not None and page.records:
                segments = [s for s in reversed(page.records)
                            if (self.entry["entry_id"], selected_revision, s["segment_seq"]) not in current_keys]
                if segments:
                    await self._prepend(historical_factory(self.entry, segments))
                self.cursor = page.cursor
                if page.has_more:
                    return
            elif self.entry["kind"] == "media" and self.entry["entry_id"] not in current:
                await self._prepend(historical_factory(self.entry, ()))
            elif page is not None and page.status != "ok":
                await self._prepend(historical_factory(self.entry, (), unavailable="History unavailable"))
            # Exhaust the boundary entry before moving to its predecessor.
            page = await asyncio.to_thread(self.service.store.page_entries,
                                           self.service.store.session_id, self.entry_cursor, "backward", 1,
                                           self.service.store.policy.read_page_bytes)
            if self.service.closed or generation != self.service.generation or not self.is_mounted:
                return
            if page.records:
                self.entry = dict(page.records[0])
                self.entry_cursor = self.entry["entry_seq"]
                self.cursor = None
            else:
                self._boundary(page)
        except Exception:
            self.entry, self.cursor, self.entry_cursor = original
            self.retry_error = True
            self.label = "Retry earlier output"
            _log.exception("Archive read failed capture=%s", self.service.capture_id,
                       exc_info=_read_traceback())
        finally:
            self.disabled = self.exhausted

    def _boundary(self, page):
        if page.status == "ok" and not page.has_more:
            self.exhausted = True
            self.label = "Start of history"
        else:
            self.retry_error = True
            self.label = "History unavailable · Retry"

    async def _prepend(self, widget):
        panel = self.parent
        content = []
        for child in panel.children:
            if getattr(child, "_history_entries", {}) or any(
                    getattr(descendant, "_history_entries", {}) for descendant in child.walk_children()):
                content.append(child)
        anchor = content[0] if content else panel._live_anchor()
        visible = next((child for child in content if child.region.bottom > panel.content_region.y), anchor)
        screen_y = visible.region.y if visible is not None else None
        scroll_y = panel.scroll_y
        await panel.mount(widget, before=anchor)
        ready = asyncio.Event()
        self.app.call_after_refresh(ready.set)
        await ready.wait()
        if visible is not None and screen_y is not None and visible.is_mounted:
            panel.scroll_to(y=scroll_y + visible.region.y - screen_y, animate=False, immediate=True)


def _read_traceback():
    import sys
    kind, _error, traceback = sys.exc_info()
    return (RuntimeError, RuntimeError(kind.__name__ if kind else "Archive error"), traceback)


class RecoveryReader(Button):
    """Read each committed unprojected byte range once, with an explicit bound."""

    def __init__(self, service, ranges):
        super().__init__("Recovered source · display incomplete")
        self.service = service
        self.ranges = deque(dict(value) for value in ranges)

    async def on_button_pressed(self, event: Button.Pressed):
        event.stop()
        if self.disabled or not self.ranges:
            return
        self.disabled = True
        generation = self.service.generation
        source = self.ranges[0]
        try:
            page = await asyncio.to_thread(self.service.store.read_source, source["source_id"],
                                           source["start_byte"], min(self.service.store.policy.read_page_bytes,
                                                                    source["end_byte"] - source["start_byte"]))
            if self.service.closed or generation != self.service.generation or not self.is_mounted:
                return
            if page.status != "ok":
                self.label = "Recovered source unavailable · Retry"
                return
            for record in page.records:
                await self.parent.mount(Static(Text(record["text"])), before=self)
            source["start_byte"] = page.cursor
            if page.cursor >= source["end_byte"]:
                self.ranges.popleft()
            self.label = "Load recovered source" if self.ranges else "Recovered source · display incomplete"
        except Exception:
            _log.exception("Recovery read failed capture=%s", self.service.capture_id, exc_info=_read_traceback())
            self.label = "Recovered source unavailable · Retry"
        finally:
            self.disabled = not self.ranges
