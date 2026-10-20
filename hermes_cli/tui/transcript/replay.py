"""Bounded manual history paging and passive historical views."""
from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

from .resources import HISTORY_UNAVAILABLE_TEXT

import asyncio
from collections import deque, OrderedDict
from contextlib import nullcontext
from functools import lru_cache
import logging
from pathlib import Path
from types import SimpleNamespace

from rich.syntax import Syntax
from rich.text import Text
from textual.containers import Vertical, Horizontal
from textual.widgets import Static, Button
from textual.widget import Widget
from textual.strip import Strip

from .anchor import row_offsets

from .policy import ENTRY_KINDS, FORMAT_VERSION
from .store import SegmentCursor

from ..constants import ICON_COPY, GLYPH_COLLAPSE, GLYPH_EXPAND, accessibility_mode
from ..services.transcript import _ArchiveTraceFilter

_log = logging.getLogger(__name__)
_log.addFilter(_ArchiveTraceFilter())


@lru_cache(maxsize=64)
def history_lexer(language: str):
    """Return Rich's lexer for ``language`` once; a lookup per row dominated cold paging (THQ-D5)."""
    # Rich's lexer property owns the pygments options; None means an unknown name.
    return Syntax("", language).lexer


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


class BodyRangeSpacer(Static):
    """A single unloaded body range preserves estimated geometry."""
    can_focus = False

    def __init__(self, controller, entry_id, position, direction, rows):
        super().__init__("", markup=False)
        self.controller, self.entry_id = controller, entry_id
        self.position, self.direction = position, direction
        self.styles.height = max(1, rows)

    def render_line(self, y):
        return Strip.blank(self.size.width, self.rich_style)

    async def on_click(self, event):
        event.stop()
        await self.controller.load_segment_page(self.entry_id, self.position, self.direction)


class HistoricalSegment(Widget):
    """Render only requested visual rows from one bounded projection segment."""
    DEFAULT_CSS = "HistoricalSegment { height: auto; width: 1fr; }"

    def __init__(self, segment, metadata, controller=None):
        super().__init__()
        self._history_segment = segment
        self._metadata = metadata
        self._encoded = segment["text"].encode("utf-8")
        self._row_width = 0
        self._offsets = ()
        self._controller = controller
        self._line_cache = OrderedDict()
        self._line_charge = None
        self._line_bytes = 0

    # il-super-chain-1-exempt: Widget has no parent unmount hook to chain.
    # il-super-chain-1-exempt: Textual base has no unmount hook; this hook releases archive resources.
    def on_unmount(self):
        if self._controller is not None:
            capture = getattr(self._controller.service,'capture_history_selection',None)
            if capture is not None:
                capture()
            self.screen.selections.pop(self,None)
        self.release_history_rows()

    def selection_byte(self,offset,*,end=False):
        """Translate a visual cell position using the existing wrap-byte index."""
        if offset is None:
            return len(self._encoded) if end else 0
        from rich.cells import get_character_cell_size
        rows = self._rows(max(1,self.size.width))
        row = max(0,min(offset.y,len(rows)-1))
        start = rows[row]
        stop = rows[row+1] if row+1<len(rows) else len(self._encoded)
        cells,position = 0,start
        for character in self._encoded[start:stop].decode('utf-8'):
            width = get_character_cell_size(character)
            if cells+width>offset.x:
                break
            cells+=width
            position+=len(character.encode('utf-8'))
        return position

    def selection_locator(self,offset,*,end=False):
        from .anchor import source_offset_at
        from .navigation import ArchiveLocator
        segment = self._history_segment
        references = segment.get('source_ranges',())
        if not references:
            return None
        source_id = references[0]['source_id']
        position = source_offset_at(segment,self.selection_byte(offset,end=end),source_id)
        if position is None:
            return None
        return ArchiveLocator(segment['session_id'],segment['entry_id'],source_id,position,
                              segment['segment_seq'],segment['revision'])

    def get_selection(self,selection):
        start = self.selection_byte(selection.start)
        end = self.selection_byte(selection.end,end=True)
        return self._encoded[start:end].decode('utf-8'),'\n'

    def release_history_rows(self):
        self._line_cache.clear()
        if self._line_charge is not None:
            self._line_charge.release()
            self._line_charge = None
        self._line_bytes = 0

    def _rows(self, width):
        width = max(1, width)
        if width != self._row_width:
            self._offsets = row_offsets(self._history_segment["text"], width)
            self._row_width = width
        return self._offsets

    def get_content_height(self, container, viewport, width):
        return len(self._rows(width))

    def get_content_width(self, container, viewport):
        return container.width

    def render_line(self, y):
        width = max(1, self.size.width)
        key = (width, self.app.theme, self.rich_style, y)
        if key in self._line_cache:
            self._line_cache.move_to_end(key)
            return self._line_cache[key][0]
        offsets = self._rows(width)
        if y < 0 or y >= len(offsets):
            return Strip.blank(width, self.rich_style)
        start = offsets[y]
        end = offsets[y + 1] if y + 1 < len(offsets) else len(self._encoded)
        text = self._encoded[start:end].decode("utf-8").rstrip("\n").expandtabs(8)
        web_tool = self._metadata.get("tool_name") in WEB_TOOL_NAMES
        language = self._history_segment.get("continuation", {}).get("language")
        if web_tool:
            from ..web_result_model import literal_web_text
            body = Text(literal_web_text(text))
        elif language is not None:
            theme = self.app.get_css_variables().get("preview-syntax-theme", "monokai")
            name = language or "text"
            body = Syntax(text, history_lexer(name) or name, theme=theme, word_wrap=False, padding=0)
        else:
            if b"\x1b" in self._encoded:
                from rich.ansi import AnsiDecoder
                decoder = AnsiDecoder()
                charge = self._controller.ledger.reserve("history-ansi-prefix", start * 3) if self._controller is not None else None
                try:
                    # The prefix belongs to this bounded segment, not the complete source.
                    for _line in decoder.decode(self._encoded[:start].decode("utf-8")):
                        pass  # Only the decoder's bounded style state enters the requested row.
                    _line = None
                    body = decoder.decode_line(text)
                finally:
                    if charge is not None:
                        charge.release()
            else:
                body = Text(text)
            if self._metadata.get("channel") == "reasoning":
                body.stylize("dim italic")
            # Annotation positions use characters; calculate only the visible row prefix.
            if self._history_segment.get("annotations"):
                character_start = len(self._encoded[:start].decode("utf-8"))
                character_end = character_start + len(text)
                for annotation in self._history_segment["annotations"]:
                    left = max(0, annotation["start"] - character_start)
                    right = min(len(text), annotation["end"] - character_start)
                    if right <= left or annotation["start"] >= character_end:
                        continue
                    role = annotation.get("role")
                    if role in ("bold", "italic", "underline", "dim", "strike"):
                        body.stylize(role, left, right)
                    elif role == "link" and annotation.get("link"):
                        from rich.style import Style
                        body.stylize(Style(link=annotation["link"]), left, right)
        rendered = self.app.console.render(body, self.app.console.options.update(width=width, height=1))
        segments = [segment for segment in rendered if segment.text != "\n"]
        strip = Strip(segments).apply_style(self.rich_style).adjust_cell_length(width, self.rich_style)
        if self._controller is not None:
            from .resources import CapacityError, utf8_size
            count = max(1, self._controller.panel.size.height * 2)
            while len(self._line_cache) >= count:
                _expired, (_strip, size) = self._line_cache.popitem(last=False)
                self._line_bytes -= size
            size = utf8_size(strip.text)
            try:
                if self._line_charge is None:
                    self._line_charge = self._controller.ledger.reserve("history-painted-rows", 0)
                self._line_charge.resize(self._line_bytes + size)
            except CapacityError:
                _log.debug("History fallback preserves the current view", exc_info=True)
                # The current row can paint without retaining another cached copy.
                if self._line_charge is not None:
                    self._line_charge.resize(self._line_bytes)
            else:
                self._line_cache[key] = strip, size
                self._line_bytes += size
        return strip


REASONING_CONTINUED = "Reasoning (continued)"


def is_empty_prose(descriptor):
    """Exclude legacy blank paragraphs without excluding segment-free media."""
    return (descriptor["kind"] == "prose" and descriptor.get("sealed")
            and descriptor.get("segment_count") == 0
            and descriptor["metadata"].get("projection_kind", "prose") == "prose")


class HistoricalTurn(Vertical):
    """A passive shell for the loaded entries of one archived turn."""
    DEFAULT_CSS = "HistoricalTurn { height: auto; }"
    can_focus = False

    def __init__(self, turn_id):
        super().__init__()
        self.turn_id = self._history_turn_id = turn_id
        self._header = None
        self._rule = None

    async def set_header(self, value):
        if value == self._header:
            return
        from datetime import datetime
        from ..widgets.renderers import TitledRule
        if self._rule is not None:
            await self._rule.remove()
            self._rule = None
        self._header = None
        if value is None:
            return
        rule = None
        try:
            rule = TitledRule(title=value["title"], created_at=datetime.fromisoformat(value["created_at"]).astimezone())
            rule.title_text = value["title"]
            rule.set_response_metrics(tok_s=value["tok_s"], elapsed_s=value["elapsed_s"], streaming=False)
            await self.mount(rule, before=self.children[0] if self.children else None)
            self._rule, self._header = rule, dict(value)
        except BaseException:
            if rule is not None and rule.is_attached:
                await rule.remove()
            raise


def code_can_toggle(descriptor, controller, unavailable=None):
    """Only sealed multi-line code owned by this viewing session is editable."""
    if controller is None or isinstance(controller, bool):
        return False
    return (not unavailable and descriptor["format_version"] <= FORMAT_VERSION
            and descriptor.get("sealed")
            and descriptor["metadata"].get("projection_kind", descriptor["kind"]) == "code"
            and descriptor.get("source_session_id") == controller.service.store.session_id
            and descriptor.get("logical_rows", 0) > 1)


class HistoryControls(Horizontal):
    """Share compact control geometry across entry and region owners."""
    DEFAULT_CSS = """
    HistoryControls { height: 1; width: 1fr; }
    HistoryControls > Button { height: 1; border: none; width: auto; min-width: 0; padding: 0 1; }
    HistoryControls > Static { height: 1; width: 1fr; min-width: 0; }
    """


def history_controls(title, *, copy_class="history-copy", copy_tooltip="Copy output",
                     toggle_class=None, collapsed=False, disabled=False, classes=""):
    """Keep passive actions at their complete widths beside an ellipsized title."""
    children = [Static(Text(str(title), overflow="ellipsis", no_wrap=True)),
                Button(Text("[Copy]" if accessibility_mode() else ICON_COPY),
                       classes=copy_class, tooltip=copy_tooltip, disabled=disabled)]
    if toggle_class:
        action = "Expand" if collapsed else "Collapse"
        children.append(Button(Text(f"[{action}]" if accessibility_mode() else
            GLYPH_EXPAND if collapsed else GLYPH_COLLAPSE), classes=toggle_class, tooltip=action))
    return HistoryControls(*children, classes="history-entry-controls " + classes)


def projected_widget_count(descriptor, segments, *, header=True, controller=True, collapsed=None,
                           unavailable=None, previous_fallback=False, reasoning_region=False):
    """Own the exact passive subtree count used before any history mount."""
    if reasoning_region:
        return 4 + int(bool(header))
    metadata = descriptor["metadata"]
    kind = metadata.get("projection_kind", descriptor["kind"])
    if kind == "code":
        count = 4 + int(code_can_toggle(descriptor, controller, unavailable))
        count += int(header and metadata.get("channel") == "reasoning")
    else:
        if descriptor["kind"] == "tool":
            count = 4
        elif header and descriptor["kind"] == "reasoning":
            count = 5
        else:
            count = 1 + int(header and (kind != "prose" or metadata.get("channel") == "reasoning"))
    if unavailable:
        return count + 1
    if descriptor["format_version"] > FORMAT_VERSION:
        return count + 1
    if kind == "user":
        count += len(metadata.get("attachments", ()))
    if kind == "media":
        count += 1 + int(bool(metadata.get("media_unavailable")))
    count += int(bool(metadata.get("paged_output")))
    if bool(metadata.get("user_collapse_override")) if collapsed is None else collapsed:
        return count
    if controller and segments:
        count += int(segments[0]["segment_seq"] > 0)
        count += int(segments[-1]["segment_seq"] + 1 < descriptor.get("segment_count", len(segments)))
    for segment in segments:
        count += 1 + int(bool(segment.get("recovery")))
        fallback = bool(segment.get("continuation", {}).get("formatting_fallback"))
        count += int(fallback and not previous_fallback)
        previous_fallback = fallback
    return count


class HistoricalEntry(Vertical):
    """An isolated display value. No live service or process attaches to this view."""
    DEFAULT_CSS = """
    HistoricalEntry { height: auto; }
    HistoricalEntry.history-paragraph-gap { margin-top: 1; }
    HistoricalEntry > .history-reasoning-toggle { height: 1; border: none; width: auto; min-width: 0; }
    HistoricalEntry > .history-code-controls { height: 1; width: 1fr; }
    .history-entry-controls { height: 1; width: 1fr; }
    .history-entry-controls > Button { height: 1; border: none; width: auto; min-width: 0; padding: 0 1; }
    .history-entry-controls > Static { height: 1; width: 1fr; }
    HistoricalEntry.--copy-flash { outline: tall $accent; }
    """
    can_focus = True
    BINDINGS = [('j','next_tool','Next tool'),('k','previous_tool','Previous tool'),
                ('d','detail','Details'),('r','retry_attempt','Retry')]

    def flash_copy(self):
        """Show copy confirmation; a detached entry has nothing to flash."""
        if not self.is_attached:
            return
        self.add_class("--copy-flash")
        self.set_timer(1.5, lambda: self.remove_class("--copy-flash"))  # il-timer-exempt: one-shot lambda; remove_class idempotent

    def action_next_tool(self):
        self.app._svc_browse.focus_tool_panel(1)

    def action_previous_tool(self):
        self.app._svc_browse.focus_tool_panel(-1)

    def action_detail(self):
        from .navigation import ArchiveLocator
        self.app._svc_context.open_history_detail(ArchiveLocator(self.descriptor['session_id'],
            self.descriptor['entry_id'],revision=self.descriptor['current_revision']))

    def action_retry_attempt(self):
        if self.runtime_retry_view is not None:
            self.app._svc_tools.retry_tool_call(self.runtime_retry_view.tool_call_id,self.runtime_retry_view)

    def check_action(self,action,parameters):
        if action=='retry_attempt':
            return self.runtime_retry_view is not None
        return True

    def __init__(self, descriptor, segments, *, unavailable=None, header=True, controller=None, collapsed=None,
                 staged=False, previous_fallback=False, **kwargs):
        super().__init__(**kwargs)
        self.descriptor = descriptor
        self.segments = tuple(segments)
        self.unavailable = unavailable
        self.header = header
        self.controller = controller
        self.staged = staged
        self.previous_fallback = previous_fallback
        self._staged_retry_button = None
        self.collapsed = bool(descriptor["metadata"].get("user_collapse_override")) if collapsed is None else collapsed
        entry = descriptor["entry_id"]
        revision = descriptor["current_revision"]
        self._history_entries = {entry: revision}
        self._history_keys = {(entry, revision, s["segment_seq"]) for s in self.segments}
        self._history_partial = True
        self.view_state = SimpleNamespace(phase=None, kind=None, density=None, historical=True)
        self.runtime_retry_view = None
        self._runtime_retry_charge = None
        if header and descriptor["kind"] == "reasoning":
            self.add_class("history-reasoning")
        if header and descriptor["kind"] == "user":
            self.add_class("history-user")

    # il-super-chain-1-exempt: Textual base has no mount hook; this hook owns archive resources.
    async def on_mount(self):
        tools = getattr(self.app,'_svc_tools',None)  # il-gal-exempt: Headless replay hosts omit runtime tool controls.
        if tools is None or self.controller is None:
            return
        service = self.controller.service
        if self.descriptor['kind']!='tool' or self.descriptor['capture_id']!=getattr(service,'capture_id',None):
            return
        try:
            self._runtime_retry_charge = service.ledger.reserve('archive-retry-attempt',
                service.policy.descriptor_metadata_bytes,widgets=1,metadata=1)
            if self.staged:
                self._staged_retry_button = Button('Retry', classes='history-retry-attempt')
                self._staged_retry_button.display = False
                await self.mount(self._staged_retry_button, before=self.children[0])
                return
            self.runtime_retry_view = tools.restore_archived_attempt(self.descriptor,self)
            if self.runtime_retry_view is None:
                self._runtime_retry_charge.release()
                self._runtime_retry_charge = None
                return
            await self.mount(Button('Retry',classes='history-retry-attempt'),before=self.children[0])
        except CapacityError:
            _log.debug('Archived attempt retry capacity unavailable',exc_info=True)
            if self._runtime_retry_charge is not None:
                self._runtime_retry_charge.release()
                self._runtime_retry_charge = None

    def activate(self):
        """Publish staged runtime ownership in the controller's synchronous commit."""
        if not self.staged:
            return
        if self._staged_retry_button is not None:
            self.runtime_retry_view = self.app._svc_tools.restore_archived_attempt(self.descriptor, self)
            self._staged_retry_button.display = self.runtime_retry_view is not None
        self.staged = False

    def stage(self):
        """Keep cached controls passive until their region commits again."""
        self.staged = True
        if self.runtime_retry_view is not None:
            self.app._svc_tools.release_history_views((self,))
            self.runtime_retry_view = None
            self._staged_retry_button = next(iter(self.query('.history-retry-attempt')), None)

    # il-super-chain-1-exempt: Textual base has no unmount hook; this hook releases archive resources.
    def on_unmount(self):
        if self.runtime_retry_view is not None:
            self.app._svc_tools.release_history_views((self,))
            self.runtime_retry_view = None
        if self._runtime_retry_charge is not None:
            self._runtime_retry_charge.release()
            self._runtime_retry_charge = None

    def set_code_collapsed(self, collapsed):
        """Change presentation immediately while keeping the control row mounted."""
        geometry = (self.controller._geometry_update(self, *self.children)
                    if self.controller is not None and self.is_attached else nullcontext())
        with geometry:
            self.collapsed = collapsed
            for child in self.children:
                if not child.has_class("history-code-controls"):
                    child.display = not collapsed
            for button in self.query(".history-code-toggle"):
                action = "Expand" if collapsed else "Collapse"
                button.label = Text(f"[{action}]" if accessibility_mode()
                                    else GLYPH_EXPAND if collapsed else GLYPH_COLLAPSE)
                button.tooltip = action

    async def on_button_pressed(self, event):
        if 'history-code-toggle' in event.button.classes:
            event.stop()
            if self.descriptor['kind'] == 'reasoning' and not self.header:
                region = next(parent for parent in self.ancestors if isinstance(parent, ReasoningRegion))
                region.query_one('.history-reasoning-toggle', Button).focus(scroll_visible=False)
                self.controller.reasoning.toggle(region)
                return
            self.set_code_collapsed(not self.collapsed)
            entry_id = self.descriptor["entry_id"]
            self.controller.local_collapse[entry_id] = self.collapsed
            self.controller.toggle_entry = entry_id
            service = self.controller.service
            service.defer(service.update_overrides, entry_id, None, self.collapsed)
            return
        if 'history-reasoning-toggle' in event.button.classes:
            event.stop()
            collapsed = not self.collapsed
            for child in self.children:
                if not child.has_class('history-entry-controls'):
                    child.display = not collapsed
            action = 'Expand' if collapsed else 'Collapse'
            event.button.label = Text(f'[{action}]' if accessibility_mode() else
                                      GLYPH_EXPAND if collapsed else GLYPH_COLLAPSE)
            event.button.tooltip = action
            if self.controller is not None:
                self.controller.local_collapse[self.descriptor['entry_id']] = collapsed
                self.controller.toggle_entry = self.descriptor['entry_id']
                service = self.controller.service
                service.defer(service.update_overrides, self.descriptor['entry_id'], None, collapsed)
                self.controller.schedule()
            else:
                self.collapsed = collapsed
            return
        if 'history-retry-attempt' in event.button.classes:
            event.stop()
            if self.runtime_retry_view is not None:
                self.app._svc_tools.retry_tool_call(self.runtime_retry_view.tool_call_id,self.runtime_retry_view)
            return
        if "history-copy" not in event.button.classes:
            return
        event.stop()
        from .copy import archive_copy
        kind = self.descriptor["metadata"].get("projection_kind", self.descriptor["kind"])
        archive_copy(self.app, self, code_only=kind == "code")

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
        collapsed = self.collapsed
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
        title = metadata.get("tool_name", metadata.get("title", "Reasoning" if metadata.get("channel") == "reasoning" else kind))
        recorded_kind = metadata.get("user_kind_override") or metadata.get("kind")
        self.view_state.phase, self.view_state.kind = phase, recorded_kind
        label = f"{title} · {phase}" if phase else str(title)
        if recorded_kind:
            label += f" · {recorded_kind}"
        if kind == "code":
            if self.header and metadata.get("channel") == "reasoning":
                yield Static(REASONING_CONTINUED, markup=False)
            yield history_controls(title, copy_tooltip="Copy code", classes="history-code-controls",
                toggle_class="history-code-toggle" if code_can_toggle(self.descriptor, self.controller, self.unavailable) else None,
                collapsed=self.collapsed)
        elif self.header and self.descriptor["kind"] == "reasoning":
            yield history_controls(title, toggle_class="history-reasoning-toggle", collapsed=self.collapsed,
                                   disabled=True, copy_tooltip="Reasoning source unavailable")
        elif self.header and metadata.get("channel") == "reasoning":
            yield Static(REASONING_CONTINUED, markup=False)
        elif self.header and self.descriptor["kind"] == "user":
            yield Static("●", markup=False, classes="history-user-bullet")  # il-glyph-exempt: archive user entry keeps the bullet of the live user message
        elif self.descriptor["kind"] == "tool":
            yield history_controls(label)
        elif self.header and kind != "prose":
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
        if metadata.get("paged_output"):
            from .resources import PAGED_CAPTION
            yield Static(PAGED_CAPTION, markup=False)
        if self.collapsed:
            return
        count = self.descriptor.get("segment_count", len(self.segments))
        total_rows = self.descriptor.get("logical_rows", sum(s["logical_rows"] for s in self.segments))
        average = max(1, total_rows // max(1, count))
        if self.controller is not None and self.segments and self.segments[0]["segment_seq"] > 0:
            position = self.segments[0]["segment_seq"]
            yield BodyRangeSpacer(self.controller, self.controller.entry_key(self.descriptor), position, "backward", position * average)
        previous_fallback = self.previous_fallback
        for segment in self.segments:
            fallback = bool(segment.get("continuation", {}).get("formatting_fallback"))
            if fallback and not previous_fallback:
                yield Static("Formatting fallback · plain text", markup=False)
            previous_fallback = fallback
            if segment.get("recovery"):
                yield Static("Recovered source · display incomplete", markup=False)
            yield HistoricalSegment(segment, metadata, controller=self.controller)
        if self.controller is not None and self.segments and self.segments[-1]["segment_seq"] + 1 < count:
            position = self.segments[-1]["segment_seq"] + 1
            yield BodyRangeSpacer(self.controller, self.controller.entry_key(self.descriptor), position, "forward", (count - position) * average)


def historical_factory(descriptor, segments, *, unavailable=None, header=True, controller=None, collapsed=None,
                       staged=False, previous_fallback=False):
    """Construct only passive header/body views, including bash and unfinished tools."""
    if descriptor["kind"] not in ENTRY_KINDS:
        unavailable = "History unavailable · unknown entry kind"
    return HistoricalEntry(descriptor, segments, unavailable=unavailable, header=header, controller=controller,
                           collapsed=collapsed, staged=staged, previous_fallback=previous_fallback)


class ReasoningRegion(Vertical):
    """One passive page-local run; source ownership stays with its selected root."""
    DEFAULT_CSS = """
    ReasoningRegion { height: auto; padding: 0 1; border-left: vkey $accent 60%; }
    ReasoningRegion.--copy-flash { outline: tall $accent; }
    """
    flash_copy = HistoricalEntry.flash_copy

    def __init__(self, controller, key, descriptor, root, title, collapsed, copy_target):
        super().__init__(classes="history-reasoning")
        self.controller, self.key = controller, key
        self.descriptor, self.root = descriptor, root
        self.title, self.collapsed, self.copy_target = title, collapsed, copy_target
        self.segments = ()
        self.entries = {}
        self.owned = []
        self.signature = None
        self.budget_dropped = False
        self.generation = controller.service.generation

    def compose(self):
        owned = self.root is not None and self.root['source_session_id'] == self.controller.service.store.session_id
        yield history_controls(self.title, copy_class="history-reasoning-copy",
            copy_tooltip="Copy complete reasoning", toggle_class="history-reasoning-toggle" if owned else None,
            collapsed=self.collapsed, disabled=self.copy_target is None)

    def set_collapsed(self, collapsed):
        with self.controller._geometry_update(self, *self.children):
            self.collapsed = collapsed
            for child in self.children:
                if not child.has_class('history-entry-controls'):
                    child.display = not collapsed
            for button in self.query('.history-reasoning-toggle'):
                action = 'Expand' if collapsed else 'Collapse'
                button.label = Text(f'[{action}]' if accessibility_mode() else
                                    GLYPH_EXPAND if collapsed else GLYPH_COLLAPSE)
                button.tooltip = action

    async def on_button_pressed(self, event):
        if (self.controller.closed or self.generation != self.controller.service.generation
                or self.controller.reasoning.regions.get(self.key) is not self):
            return
        if event.button.parent.parent is not self:
            return
        if event.button.has_class('history-reasoning-toggle'):
            event.stop()
            self.controller.reasoning.toggle(self)
        elif event.button.has_class('history-reasoning-copy'):
            event.stop()
            from .copy import archive_copy
            if self.copy_target is not None:
                archive_copy(self.app, self, reasoning_source=self.copy_target)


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
        controller = getattr(self.parent, "history_window", None)
        if controller is not None:
            await controller.load_page("backward")
            return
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
            self.label = HISTORY_UNAVAILABLE_TEXT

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
