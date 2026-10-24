"""Paged archive residency with reservations and latest-request reconciliation."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import replace
import inspect
import logging
import sqlite3
import time
import weakref

from textual.widget import Widget
from textual.widgets import Button, Static
from textual.strip import Strip

from .anchor import LogicalAnchor, resolve_anchor, row_offsets, segment_position, source_offset_at
from .geometry import (GeometryProfile, GeometryHintKey, GeometrySlot,
                       GeometryBlock, GeometryTable)
from .policy import encoded_size, PREVIEW_CONSUMED_RANGES
from .resources import HISTORY_UNAVAILABLE_TEXT, ARCHIVE_PREPARING_TEXT, CapacityError, CAPACITY_TEXT
from .store import (SegmentCursor, Page, TranscriptStore, display_order_key,
                    ArchivePreparing, StaleArchiveRead)
from .copy import _worker
from .live import resolve_body

_log = logging.getLogger(__name__)
READ_DECODE_FACTOR = 3


class RangeSpacer(Static):
    """One nonfocusable aggregate placeholder for an unloaded archive range."""
    can_focus = False
    DEFAULT_CSS = "RangeSpacer { height: 1; }"

    def __init__(self, direction, **kwargs):
        super().__init__("", markup=False, **kwargs)
        self.direction = direction
        self.start = self.end = None
        self.loading = self.failed = False
        self.aggregate_height = 0

    def set_range(self, start, end, rows, *, failed=False):
        self.start, self.end = start, end
        self.aggregate_height = max(1, int(rows)) if start is not None else 0
        self.failed = failed
        self.styles.height = self.aggregate_height
        content = HISTORY_UNAVAILABLE_TEXT if failed else ""
        if self.content != content:
            self.update(content)

    def render_line(self, y):
        if y == 0 and self.failed:
            from rich.segment import Segment
            return Strip([Segment(HISTORY_UNAVAILABLE_TEXT, self.rich_style)]).adjust_cell_length(self.size.width)
        return Strip.blank(self.size.width, self.rich_style)

    async def on_click(self, event):
        event.stop()
        await self.parent.history_window.load_page(self.direction)


class LiveTail(Static):
    """Preview the stream text that has no archive entry yet. The archive owns all content."""
    DEFAULT_CSS = "LiveTail { height: auto; width: 1fr; }"


class PageControl(Button):
    """Move the loaded archive window rather than accumulating historical pages."""
    def __init__(self, controller, direction):
        super().__init__("Load earlier output" if direction == "backward" else "Load later output")
        self.controller, self.direction = controller, direction
        self.locator = None
        self._locator_reservation = None

    async def on_button_pressed(self, event):
        event.stop()
        await self.controller.load_locator_page(self.direction, self.locator)

    def set_locator(self, locator):
        """Freeze a bounded range cursor for a page-control movement."""
        frozen = self.controller.freeze_locator(locator) if locator is not None else None
        if self._locator_reservation is not None:
            self._locator_reservation.release()
        self._locator_reservation = self.controller.ledger.reserve("history-page-locator", encoded_size(frozen), metadata=1) if frozen else None
        self.locator = frozen


class _SeekPublication:
    """Retain charged viewport identities until one seek publishes or terminates."""

    def __init__(self, window, guard):
        self.window, self.guard = window, guard
        panel = window.panel
        self.generation, self.session = window.service.generation, window.service.store.session_id
        self.screen, self.navigation = panel.screen, window._navigation_id
        self.anchor, self.user_rows = window.capture_anchor(store=False), window._user_scroll_rows
        self.views = tuple(view for view in window.views.values() if view.display and window._visible(view))
        self.focus = panel.app.focused
        self.scroll_state = panel.scroll_state
        self.follow = getattr(panel, "_follow_generation", None)
        self.scroll_token = getattr(panel, "_user_scroll_token", None)
        self.saved = {name: getattr(window, name) for name in (
            "cursor", "direction", "segment_target", "selected_descriptor", "_requested_anchor",
            "_live_request", "at_live_edge")}
        self.active, self.published, self.task = True, False, None

    def current(self):
        window, panel = self.window, self.window.panel
        return (not window.closed and window._seek_publication is self
                and self.navigation == window._navigation_id
                and self.generation == window.service.generation
                and self.session == window.service.store.session_id
                and panel.is_attached and panel.history_window is window
                and panel.screen is self.screen and self.screen.is_current and self.guard())

    def valid(self):
        return self.active and self.current()


class TranscriptWindowController:
    """Keep a bounded descriptor page and independently loadable body ranges."""

    def __init__(self, panel, service):
        self.panel, self.service = panel, service
        self.policy, self.ledger = service.store.policy, service.ledger
        self.views = OrderedDict()
        self.reservations = {}
        self.cached_views = OrderedDict()
        self.cached_reservations = {}
        self.pending_retirements = []
        self._retirement_lock = asyncio.Lock()
        self._retirement_task = None
        self._preparing_entries = set()
        self.height_reservations = {}
        self.slot_table = self._slot_current = None
        self._slot_evicted = False
        self._slot_serial = self._slot_input_serial = 0
        self._slot_published_serial = 0
        self._slot_worker_task = None
        self._slot_only = False
        self._slot_owner_generation = None
        self.geometry_known = OrderedDict()
        self.geometry_queue = OrderedDict()
        self._geometry_queue_serial = 0
        self._geometry_epoch = 0
        self._geometry_writer_task = None
        self.body_hosts = {}
        self.turn_hosts = {}
        self.cold_turns = {}
        self.cold_reservations = {}
        self.local_collapse = {}
        from .regions import ReasoningRegions
        self.reasoning = ReasoningRegions(self)
        self.toggle_entry = None
        self._body_composed = set()
        self.page_entry_ids = set()
        self._page_descriptors = {}
        self.top, self.bottom = RangeSpacer("backward"), RangeSpacer("forward")
        self.earlier, self.later = PageControl(self, "backward"), PageControl(self, "forward")
        # Hidden until the first page load shows the controls that have something to load.
        self.earlier.display = self.later.display = False
        self.tail = LiveTail()
        self._tail_reservation = None
        self._tail_sources = {}
        self._tail_held = []
        self._tail_metadata = self.ledger.reserve("history-tail-coverage")
        self._order_warned = set()
        self._tail_paint_pending = False
        self.presentation = None
        self._ranged = set()
        self._end_cursor = None
        self._ranged_edges = ()
        self._refill_pending = False
        self.anchor = None
        self._requested_anchor = False
        self.request_id = 0
        self._navigation_id = 0
        self.cursor = None
        self.direction = "backward"
        self.segment_target = None
        self.selected_descriptor = None
        self._navigation_guard = None
        self.task = None
        self.pending = False
        self.closed = False
        self.authored_scroll = False
        self._user_scroll_rows = 0
        self._reading_anchor = None
        # Widgets whose geometry compensation waits for the end of the paint slice.
        self._paint_slice = None
        self._paint_slice_hold = False
        # Hidden views and their compensation that wait for the next group reveal (THQ-D6).
        self._group_views = []
        self._group_widgets, self._group_held = {}, False
        self._group_started = 0.0
        self._checkpoint_follow = None
        self._seek_publication = None
        self._live_request = False
        self.at_live_edge = True
        self._ready = False
        self._failed = False
        self._capacity_hit = False
        self._extent = None
        self._extent_reservation = None
        self._controls_reservation = None
        self._navigation_task = None
        self._scroll_direction = None
        self._shielded_cleanups = set()
        self.last_navigation_event = None

    async def start(self):
        if self._ready or self.closed:
            return
        self._controls_reservation = self.ledger.reserve("history-controls", widgets=4)
        await self.panel.mount(self.earlier, self.top, self.bottom, self.later, before=self.panel._live_anchor())
        self.panel.watch(self.panel.vertical_scrollbar, 'grabbed', self._slot_drag_changed, init=False)
        self._ready = True
        if self.task is not asyncio.current_task():
            self.schedule()

    def mount_body(self, entry_id, parent):
        """Register a live shell's body host without retaining the shell."""
        self.body_hosts[entry_id] = weakref.ref(parent)
        self._body_composed.discard(entry_id)
        self.schedule()

    def mount_turn(self, turn_id, shell):
        self.turn_hosts[turn_id] = weakref.ref(shell)
        self.schedule()

    def turn_has_views(self, turn_id):
        return any(view.descriptor.get("turn_id") == turn_id for view in self.views.values())

    def turn_host(self, turn_id):
        cold = self.cold_turns.get(turn_id)
        if cold is not None and cold.is_attached and self.turn_has_views(turn_id):
            return cold
        reference = self.turn_hosts.get(turn_id)
        live = reference() if reference is not None else None
        if live is not None and live.is_attached:
            return live
        return cold if cold is not None and cold.is_attached else None

    def body_has_composed(self, entry_id):
        return entry_id in self._body_composed

    def entry_key(self, descriptor):
        """Keep inherited reasoning views distinct from equal owned entry IDs."""
        source = descriptor.get('source_session_id', self.service.store.session_id)
        entry = descriptor['entry_id']
        if (descriptor['metadata'].get('channel') == 'reasoning'
                and source != self.service.store.session_id):
            return (source, entry)
        return entry

    def _anchor_view(self, anchor):
        if anchor is None:
            return None
        if anchor.source_session_id is not None:
            return next((view for view in self.views.values()
                if view.descriptor['entry_id'] == anchor.entry_id
                and view.descriptor.get('source_session_id') == anchor.source_session_id), None)
        return self.views.get(anchor.entry_id)

    def host_for(self, descriptor, *, reasoning=True):
        """Own archive placement through turn, region, and composed-body identities."""
        entry_id, metadata = descriptor["entry_id"], descriptor["metadata"]
        turn_id = descriptor.get("turn_id")
        cold = self.cold_turns.get(turn_id)
        cold_owner = (descriptor["kind"] != "user" and cold is not None
                      and cold.is_attached and self.turn_has_views(turn_id))
        if not cold_owner:
            reference = self.body_hosts.get(entry_id)
            shell = reference() if reference is not None else None
            if shell is not None and shell.is_attached:
                body = resolve_body(shell)
                if body is not None and body.is_attached:
                    self._body_composed.add(entry_id)
                    return body, False
                if not self.body_has_composed(entry_id):
                    return None, False
        region = descriptor.get("parent_entry_id")
        if (reasoning and not isinstance(self.service.store, TranscriptStore)
                and region in self.page_entry_ids and metadata.get("channel") == "reasoning"):
            parent = self.views.get(region)
            if parent is not None and parent.is_attached and (not cold_owner or cold in parent.ancestors):
                return parent, False
            return None, False
        if cold_owner:
            return cold, True
        if turn_id is not None and descriptor["kind"] != "user":
            return self.turn_host(turn_id), True
        return self.panel, True

    def _renderer_owned(self, descriptor, parent):
        reference = self.body_hosts.get(descriptor["entry_id"])
        shell = reference() if reference is not None else None
        return (parent is not None and shell is not None and parent is resolve_body(shell)
                and parent.is_attached and getattr(parent, "_history_renderer_owned", False))

    def _wait_for_body(self, descriptor):
        reference = self.body_hosts.get(descriptor["entry_id"])
        shell = reference() if reference is not None else None
        if shell is not None and shell.is_attached and not self.body_has_composed(descriptor["entry_id"]):
            shell.call_after_refresh(self.schedule)

    def _entry_order(self, child):
        from ..tool_panel import ToolPanel
        from ..sub_agent_panel import SubAgentPanel
        if isinstance(child, (ToolPanel, SubAgentPanel)) and hasattr(child, "_mount_order_after"):
            cached = getattr(child, "_mount_order_key", None)
            if cached is not None:
                return cached
            anchor = child._mount_order_after
            descriptor = self._page_descriptors.get(anchor)
            if anchor is not None and descriptor is None:
                return None
            child._mount_order_key = display_order_key(
                descriptor["entry_seq"] if descriptor else 0, mount_sequence=child._mount_order_sequence)
            return child._mount_order_key
        value = getattr(child, "descriptor", None)
        if value:
            return value.get("_mount_order_key", display_order_key(value["entry_seq"]))
        keys = [descriptor["entry_seq"]
                for entry in getattr(child, "_history_entries", {})
                if (descriptor := self._page_descriptors.get(entry)) is not None
                and (getattr(child, "_history_turn_id", None) is None or descriptor["kind"] != "user")]
        return display_order_key(min(keys)) if keys else None

    def _order_label(self, panel):
        entry = next(iter(getattr(panel, "_history_entries", {})), None)
        return f"entry={entry}" if entry is not None else f"anchor={getattr(panel, '_mount_order_after', None)}"

    def _warn_fixed_out_of_order(self, fixed):
        for left, right in zip(fixed, fixed[1:]):
            pair = (id(left), id(right))
            if self._entry_order(left) > self._entry_order(right) and pair not in self._order_warned:
                self._order_warned.add(pair)
                _log.warning("live tool panels out of admission order: %s before %s",
                             self._order_label(left), self._order_label(right))

    def _order_children(self, parent):
        """Restore entry order after live mounts acquire their page identities."""
        from .replay import HistoricalEntry, HistoricalSegment, ReasoningRegion
        from ..tool_panel import ToolPanel
        from ..sub_agent_panel import SubAgentPanel

        fixed_types = (ToolPanel, SubAgentPanel)
        ordered = sorted(((key, child) for child in parent.children
                          if (key := self._entry_order(child)) is not None), key=lambda item: item[0])
        fixed = [child for child in parent.children
                 if isinstance(child, fixed_types) and self._entry_order(child) is not None]
        movable = [(key, child) for key, child in ordered if not isinstance(child, fixed_types)]
        self._warn_fixed_out_of_order(fixed)
        desired, index = [], 0
        for panel in fixed:
            panel_key = self._entry_order(panel)
            while index < len(movable) and movable[index][0] < panel_key:
                desired.append(movable[index][1])
                index += 1
            desired.append(panel)
        desired.extend(child for _, child in movable[index:])
        following = None
        for child in reversed(desired):
            if not isinstance(child, fixed_types):
                keyed = [node for node in parent.children if node in desired]
                position = keyed.index(child)
                if following is None:
                    if position != len(keyed) - 1:
                        parent.move_child(child, after=keyed[-1])
                elif position + 1 >= len(keyed) or keyed[position + 1] is not following:
                    parent.move_child(child, before=following)
            following = child

        def prose(view):
            if not isinstance(view, HistoricalEntry) or view.unavailable or view.collapsed:
                return False
            descriptor = view.descriptor
            metadata = descriptor['metadata']
            continued = (view.header and metadata.get('channel') == 'reasoning'
                         and descriptor['kind'] != 'reasoning')
            return (not continued and metadata.get('projection_kind', descriptor['kind']) == 'prose'
                    and any(segment['text'].strip() for segment in view.segments))

        previous = None
        for child in parent.children:
            if isinstance(child, HistoricalEntry):
                child.remove_class('history-paragraph-gap')
            if not child.display or not child.is_attached:
                continue
            if prose(child) and not (isinstance(parent, HistoricalEntry) and parent.collapsed):
                descriptor = child.descriptor
                predecessor = previous if prose(previous) else None
                same_parent = (predecessor is not None
                               and predecessor.descriptor.get('parent_entry_id') == descriptor.get('parent_entry_id'))
                if (predecessor is not None and isinstance(parent, ReasoningRegion)
                        and predecessor.descriptor['kind'] == 'reasoning'
                        and descriptor.get('parent_entry_id') == predecessor.descriptor['entry_id']):
                    same_parent = True
                if (isinstance(previous, HistoricalSegment) and prose(parent)
                        and parent.descriptor['kind'] == 'reasoning'
                        and descriptor.get('parent_entry_id') == parent.descriptor['entry_id']
                        and previous._history_segment['text'].strip()
                        and previous._history_segment is next(
                            segment for segment in reversed(parent.segments) if segment['text'].strip())):
                    predecessor, same_parent = parent, True
                if (same_parent and predecessor.descriptor.get('turn_id') == descriptor.get('turn_id')
                        and predecessor.descriptor['metadata'].get('channel') == descriptor['metadata'].get('channel')):
                    child.add_class('history-paragraph-gap')
            previous = child

    async def _mount_ordered(self, parent, view, descriptor):
        with parent.app._context():
            sequence = descriptor["entry_seq"]
            old = self.views.get(self.entry_key(descriptor))
            if old is not None and old.parent is parent:
                await parent.mount(view, before=old)
                return
            if parent is self.panel:
                later = next((current for current in self.views.values()
                              if current.descriptor["entry_seq"] > sequence and current.is_attached), None)
                if later is not None:
                    while later.parent is not self.panel and later.parent is not None:
                        later = later.parent
                    await parent.mount(view, before=later)
                else:
                    earlier = next((current for current in reversed(self.views.values())
                                    if current.descriptor["entry_seq"] < sequence and current.is_attached), None)
                    if earlier is not None:
                        while earlier.parent is not self.panel and earlier.parent is not None:
                            earlier = earlier.parent
                        await parent.mount(view, after=earlier)
                    else:
                        await parent.mount(view, before=self.bottom)
                return
            key = descriptor.get("_mount_order_key", display_order_key(sequence))
            keyed = [(self._entry_order(child), child) for child in parent.children
                     if self._entry_order(child) is not None]
            later = [(order, child) for order, child in keyed if order > key]
            if later:
                await parent.mount(view, before=min(later, key=lambda item: item[0])[1])
            elif keyed:
                # Stable max chooses the last DOM sibling when predecessor keys tie.
                predecessor = max(enumerate(keyed), key=lambda item: (item[1][0], item[0]))[1][1]
                await parent.mount(view, after=predecessor)
            else:
                await parent.mount(view, before=self.tail if self.tail.parent is parent
                                   else getattr(parent, "_response_block", None))
            show = getattr(parent, "show_response_rule", None)
            if show is not None and not parent._response_rule.has_class("visible"):
                show()

    async def _prepare_turn(self, descriptor, valid):
        turn = descriptor.get("turn_id")
        if turn is None or descriptor["kind"] == "user" or self.turn_host(turn) is not None:
            return
        from .replay import HistoricalTurn
        while True:
            try:
                charge = self.ledger.reserve("history-turn:" + turn, widgets=2)
                break
            except CapacityError:
                if not await self._release_optional():
                    raise
                if not valid():
                    return
                if self.turn_host(turn) is not None:
                    return
        shell = HistoricalTurn(turn)
        removing = False

        async def detach():
            await self._remove(shell)
            charge.release()
        try:
            await self._mount_ordered(self.panel, shell, descriptor)
            if not valid():
                removing = True
                await self._shield(detach())
                return
            self.cold_turns[turn] = shell
            self.cold_reservations[turn] = charge
        except BaseException:
            # A started shielded removal owns the shell and its charge.
            if not removing:
                if shell.is_attached:
                    await self._shield(detach())
                else:
                    charge.release()
            raise

    async def _clean_cold_turns(self):
        await self.reasoning.clean_empty()
        for turn, shell in tuple(self.cold_turns.items()):
            if self._retained(shell):
                continue
            if (any(shell in view.ancestors for view in self.views.values())
                    or any(shell in region.ancestors for region in self.reasoning.regions.values())):
                continue
            self.cold_turns.pop(turn, None)
            charge = self.cold_reservations.pop(turn, None)

            async def detach(shell=shell, charge=charge):
                # The turn and its charge are popped, so no later call can release the charge.
                try:
                    with self._geometry_update(shell):
                        shell.display = False
                    await self._remove(shell)
                finally:
                    if charge is not None:
                        charge.release()
            await self._shield(detach())

    def _shield(self, cleanup):
        """Finish one removal and its cleanup when the awaiting task is canceled.

        A cancel that reaches a Textual remove ends the app (EAF-1 Step 3).
        """
        task = asyncio.ensure_future(cleanup)
        self._shielded_cleanups.add(task)
        task.add_done_callback(self._shielded_done)
        return asyncio.shield(task)

    def _shielded_done(self, task):
        self._shielded_cleanups.discard(task)
        if not task.cancelled():
            # _remove logged the failure; a canceled caller cannot receive it.
            task.exception()

    async def _remove(self, widget):
        try:
            await widget.remove()
        except Exception:
            from ..services.transcript import _redacted_traceback
            # il-ex-1-exempt: The redacted exception tuple retains the full traceback.
            _log.error("History widget removal failed", exc_info=_redacted_traceback())
            raise

    def set_live_tail(self, sources):
        """Accept the unprojected text of each open top-level stream source."""
        if self.closed:
            return
        for source_id, (channel, offset, text, receipt, is_open, gap, order_gap) in sources.items():
            previous = self._tail_sources.get(source_id)
            if previous is not None and offset > previous[1]:
                # The archive took this prefix. Hold it until a pass paints its entry.
                taken = previous[2].encode("utf-8")[:offset - previous[1]].decode("utf-8", "ignore")
                blank = previous[3]
                raw_start = previous[1]
                for raw_line in taken.splitlines(keepends=True):
                    raw_end = raw_start + len(raw_line.encode("utf-8"))
                    line = raw_line.rstrip("\r\n")
                    if line.strip():
                        chunk = [channel, ("\n" if blank else "") + line, receipt, False,
                                 previous[4], source_id, raw_start, raw_end, []]
                        self._tail_metadata.resize(self._tail_metadata.payload_bytes + encoded_size(chunk[4:]))
                        self._tail_held.append(chunk)
                    blank = not line.strip()
                    raw_start = raw_end
            if is_open:
                self._tail_sources[source_id] = (channel, offset, text, gap, order_gap)
            else:
                self._tail_sources.pop(source_id, None)
        presentation = self._presentation()
        if presentation is not None:
            presentation.observe(sources)
        if not self._tail_paint_pending:
            # A fast stream sends many updates for each refresh. Paint the newest text once.
            # The frame clock's projection budget belongs to archive views, so the paint stays out of it.
            self._tail_paint_pending = True
            self.panel.call_after_refresh(self._paint_tail)

    def _presentation(self):
        """Return the archive presentation for the current turn identity, if configured."""
        presentation = self.presentation
        if presentation is not None and presentation.valid():
            return presentation if presentation.enabled else None
        if presentation is not None:
            presentation.close()
            self.presentation = None
        if self.closed or getattr(self.service, "turn_id", None) is None:
            return None
        from .presentation import ArchivePresentation
        self.presentation = presentation = ArchivePresentation(self)
        return presentation if presentation.enabled else None

    def _effect_colors(self):
        accent_hex, text_hex = "#00d7ff", "#ffffff"  # il-hex-1-exempt: LiveLine's fallback defaults; CSS vars override
        try:
            css_vars = self.panel.app.get_css_variables()
        except Exception:
            _log.debug("Stream preview keeps fallback effect colors", exc_info=True)
            return accent_hex, text_hex
        accent, text = css_vars.get("accent", ""), css_vars.get("text", "")
        if accent.startswith("#") and len(accent) in (4, 7, 9):
            accent_hex = accent
        if text.startswith("#") and len(text) in (4, 7, 9):
            text_hex = text
        return accent_hex, text_hex

    def _paint_tail(self):
        from rich.text import Text
        self._tail_paint_pending = False
        if self.closed:
            return
        tail = self.tail
        presentation = self.presentation
        if presentation is not None and not presentation.valid():
            presentation = None
        # Revealing sources paint their paced preview; promoted sources keep the plain path.
        paced = {key for key, source in presentation.sources.items()
                 if not source.promoted} if presentation is not None else set()
        previews = presentation.previews(*self._effect_colors()) if paced else []
        held = [chunk for chunk in self._tail_held if chunk[5] not in paced]
        live = [value for key, value in self._tail_sources.items() if key not in paced]
        gaps = [chunk[4] for chunk in held if chunk[1].strip()] + [gap for gap, _content in previews]
        if not gaps:
            gaps = [chunk[4] for chunk in live if chunk[2].strip()]
        order_gap = min(gaps) if gaps else None
        chunks = [(chunk[0], chunk[1]) for chunk in held if chunk[4] == order_gap]
        chunks += [(channel, ("\n" if gap else "") + text)
                   for channel, _offset, text, gap, current_gap in live if current_gap == order_gap]
        # The archive puts a blank row between paragraphs. Keep one, so the text does not move when its entry mounts.
        chunks = [(channel, ("\n" if text.startswith("\n") else "") + text.strip("\n"))
                  for channel, text in chunks if text.strip()]
        chunks += [("assistant", content) for gap, content in previews if gap == order_gap]
        if not chunks:
            if not self._tail_sources and not self._tail_held and tail.is_attached:
                tail.remove()
                if self._tail_reservation is not None:
                    self._tail_reservation.release()
                    self._tail_reservation = None
            tail.display = False
            return
        host = self.turn_host(self.service.turn_id)
        block = getattr(host, "_response_block", None)
        from ..tool_panel import ToolPanel
        from ..sub_agent_panel import SubAgentPanel
        target = next((child for child in host.children
                       if isinstance(child, (ToolPanel, SubAgentPanel))
                       and getattr(child, "_mount_order_gap", -1) > order_gap), block) if host is not None else block
        if not tail.is_attached:
            if block is None or not block.is_attached:
                # The live turn shell composes later. The next update or pass mounts the preview.
                return
            try:
                self._tail_reservation = self._tail_reservation or self.ledger.reserve("history-live-tail", widgets=1)
            except CapacityError:
                _log.debug("Stream preview skipped at widget capacity", exc_info=True)
                return
            host.mount(tail, before=target)
            show = getattr(host, "show_response_rule", None)
            if show is not None and not host._response_rule.has_class("visible"):
                show()
        elif target is not None and target.is_attached and tail.parent is host:
            children = list(host.children)
            if children.index(tail) + 1 != children.index(target):
                host.move_child(tail, before=target)
        content = Text()
        for index, (channel, text) in enumerate(chunks):
            if isinstance(text, Text):
                content.append_text(Text("\n" if index else "") + text)
                continue
            content.append(("\n" if index else "") + text, style="dim italic" if channel == "reasoning" else "")
        tail.set_class(all(channel == "reasoning" for channel, _text in chunks), "-reasoning")
        tail.update(content)
        tail.display = True
        self.panel.scroll_end_if_pinned(animate=False)

    def _release_painted_tail_for_view(self, view):
        """Release only complete raw lines covered by rendered segments."""
        if view.collapsed or view.unavailable or not view.is_attached or not view.display:
            return
        if any(not ancestor.display or getattr(ancestor, 'collapsed', False) for ancestor in view.ancestors):
            return
        from .policy import merge_preview_ranges
        from .replay import HistoricalSegment
        rendered = {id(node._history_segment) for node in view.children
                    if isinstance(node, HistoricalSegment) and node.is_attached and node.display}
        ranges = [value for segment in view.segments if id(segment) in rendered
                  for value in segment.get("continuation", {}).get(PREVIEW_CONSUMED_RANGES, ())]
        if self.presentation is not None and self.presentation.valid():
            from .presentation import view_ranges
            self.presentation.painted(view_ranges(
                [segment for segment in view.segments if id(segment) in rendered]))
        for chunk in tuple(self._tail_held):
            coverage = merge_preview_ranges(chunk[8] + [value for value in ranges
                if value['source_id'] == chunk[5] and value['start_byte'] < chunk[7] and value['end_byte'] > chunk[6]])
            old_size = encoded_size(chunk[4:])
            new_size = encoded_size(chunk[4:8] + [coverage])
            self._tail_metadata.resize(self._tail_metadata.payload_bytes + new_size - old_size)
            chunk[8] = coverage
            if chunk[3] and any(value['start_byte'] <= chunk[6] and value['end_byte'] >= chunk[7] for value in coverage):
                self._tail_metadata.resize(self._tail_metadata.payload_bytes - new_size)
                self._tail_held.remove(chunk)
        self._paint_tail()

    def schedule(self):
        if self.closed:
            return
        self._slot_only = False
        self.pending = True
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._run())
            self.task.add_done_callback(self._slot_after_reconcile)

    async def _run(self):
        try:
            while self.pending and not self.closed:
                slot_only = self._slot_only
                self._slot_only = False
                self.pending = False
                if not self._ready:
                    await self.start()
                started = time.monotonic()
                if self._shielded_cleanups:
                    # A disposal from a canceled pass must end before this pass reads the tree.
                    await asyncio.gather(*self._shielded_cleanups, return_exceptions=True)
                if slot_only:
                    await self._reconcile_slot_inputs()
                else:
                    await self.reconcile()
                from ..perf import record_frame_metric
                record_frame_metric('reconciliation_ms', (time.monotonic() - started) * 1000)
        except asyncio.CancelledError:
            raise
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self._capacity()
        except Exception:
            from ..services.transcript import _redacted_traceback
            # il-ex-1-exempt: The redacted exception tuple retains the full traceback.
            _log.error("History window reconciliation failed", exc_info=_redacted_traceback())
            self._failed = True
            self.top.update(HISTORY_UNAVAILABLE_TEXT)

    async def _read(self, call, *args, metadata=0):
        """Cancellation holds capacity until the thread releases its result."""
        limit = min(self.policy.read_page_bytes, max(0, self.ledger.available_bytes - self.policy.descriptor_metadata_bytes) // READ_DECODE_FACTOR)
        while limit < self.policy.descriptor_metadata_bytes and await self._release_optional():
            limit = min(self.policy.read_page_bytes, max(0, self.ledger.available_bytes - self.policy.descriptor_metadata_bytes) // READ_DECODE_FACTOR)
        if limit < self.policy.descriptor_metadata_bytes:
            raise CapacityError(CAPACITY_TEXT)
        reservation = self.ledger.reserve("history-read", limit * READ_DECODE_FACTOR, metadata=metadata)
        worker = asyncio.create_task(asyncio.to_thread(call, *args, limit))
        try:
            result = await asyncio.shield(worker)
            retained = sum(encoded_size(record) for record in result.records) * READ_DECODE_FACTOR
            reservation.resize(min(reservation.payload_bytes, retained))
            return result, reservation
        except asyncio.CancelledError:
            # A thread cannot be canceled. Keep the charge until its result dies.
            try:
                while not worker.done():
                    try:
                        await asyncio.shield(worker)
                    except asyncio.CancelledError:
                        _log.debug("History fallback preserves the current view", exc_info=True)
                        # Repeated direction reversals still wait for the thread.
                        continue
                result = worker.result()
                del result
            except Exception:
                _log.exception("Canceled history read failed")
            reservation.release()
            raise
        except Exception:
            reservation.release()
            raise

    def _scroll_drift(self):
        """Rows the panel scrolled after the last paint. Widget regions do not include them yet."""
        controls = (self.top, self.bottom, self.earlier, self.later)
        for child in self.panel.children:
            # Only rows in the scroll flow qualify. A docked child such as the scroll badge does not move.
            if not (child in controls or getattr(child, "_history_entries", None) or getattr(child, "descriptor", None)):
                continue
            if child.display and child.region.height:
                painted = child.virtual_region.y - (child.region.y - self.panel.content_region.y)
                return round(self.panel.scroll_y - painted)
        return 0

    def capture_anchor(self, *, store=True):
        if store and getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned":
            return self.anchor
        # A wheel burst moves the scroll offset several times between paints.
        top = self.panel.content_region.y + self._scroll_drift()
        for view in self.views.values():
            if not view.is_mounted or view.region.bottom <= top:
                continue
            source_session = (view.descriptor.get('source_session_id')
                if isinstance(self.entry_key(view.descriptor), tuple) else None)
            for widget in view.children:
                segment = getattr(widget, "_history_segment", None)
                if segment is None or widget.region.bottom <= top:
                    continue
                subrow = max(0, top - widget.region.y)
                offsets = widget._rows(max(1, widget.size.width)) if hasattr(widget, "_rows") else row_offsets(segment["text"], max(1, widget.size.width))
                ranges = segment.get("source_ranges", ())
                source = ranges[0] if ranges else None
                projection_offset = offsets[min(subrow, len(offsets) - 1)]
                raw_offset = source_offset_at(segment, projection_offset, source["source_id"]) if source else None
                if source is not None and raw_offset is None:
                    anchor = LogicalAnchor(view.descriptor["entry_id"], viewport_row=max(0, view.region.y - top),
                                           source_session_id=source_session)
                else:
                    anchor = LogicalAnchor(
                        view.descriptor["entry_id"], source["source_id"] if source else None,
                        raw_offset if source else 0,
                        segment["segment_seq"], subrow, max(0, widget.region.y - top), source_session)
                if store:
                    self.anchor = anchor
                return anchor
            anchor = LogicalAnchor(view.descriptor["entry_id"], viewport_row=max(0, view.region.y - top),
                                   source_session_id=source_session)
            if store:
                self.anchor = anchor
            return anchor
        return self.anchor

    @contextmanager
    def _geometry_update(self, *widgets):
        """Measure and compensate archive geometry before the next paint."""
        panel = self.panel
        generation = (panel._follow_generation
                      if getattr(panel.scroll_state, "value", panel.scroll_state) == "pinned" else None)
        with panel.app.batch_update():
            try:
                yield
            finally:
                deferred = self._paint_slice is not None
                if deferred:
                    # The slice end compensates once for every widget of the slice.
                    self._paint_slice.update(dict.fromkeys(widgets))
                record = self._reading_anchor
                if record is not None:
                    anchor, valid, user_rows = record
                if (not deferred and not self.closed and panel.is_attached and panel.history_window is self
                        and (record is None or valid())):
                    pinned = getattr(panel.scroll_state, "value", panel.scroll_state) == "pinned"
                    reading = (record is not None and anchor is not None
                               and self._anchor_view(anchor) is not None)
                    if pinned or reading or (record is not None and anchor is None):
                        # Textual clears ancestor arrangement caches on idle unless requested here.
                        for widget in widgets:
                            widget.refresh(layout=True)
                            widget._check_refresh()
                        self._serve_pending_layouts(panel)
                        panel.screen._refresh_layout()
                        self._serve_pending_layouts(panel)
                        panel._check_refresh()
                        if pinned:
                            follow = self._checkpoint_follow if record is not None else generation
                            if follow is not None:
                                panel._follow_pinned(follow, animate=False)
                        else:
                            self._restore_anchor_position(anchor, request_valid=valid, user_rows=user_rows)
                        panel.screen._refresh_layout(scroll=True)
                        self._settle_layout_requests(panel.screen)

    @staticmethod
    def _settle_layout_requests(screen):
        """Drop the layout requests that the explicit layout just served (THQ-D9).

        Textual's update timer otherwise repeats the full layout. Screen messages run in order, so
        the callback sees only the requests posted before the explicit layout; later ones stay.
        """
        def settle():
            if screen._layout_widgets:
                screen._layout_widgets.clear()
                screen._layout_required = False
        screen._layout_required = bool(screen._layout_widgets)
        screen.call_later(settle)

    @staticmethod
    def _serve_pending_layouts(root):
        """Serve pending child layouts before an explicit layout (THQ-D10).

        Textual clears ancestor arrangement caches on the child's next idle, after the explicit
        layout. A removed paragraph-gap margin then keeps its old row in that layout.
        """
        for widget in root.walk_children(Widget):
            if widget._layout_required:
                widget._check_refresh()

    def _drop_hidden_layout_requests(self, staged=()):
        """Hidden group views move no row until the reveal, and the reveal lays them out (THQ-D9)."""
        if not self.panel.is_attached:
            return
        screen = self.panel.screen
        requests = screen._layout_widgets
        hidden = {id(view) for view in (*self._group_views, *staged) if not view.display}
        leaves = [widget for widgets in requests.values() for widget in widgets if widget not in requests]
        if not leaves:
            return
        for widget in leaves:
            if not any(id(node) in hidden for node in (widget, *widget.ancestors)):
                return
        requests.clear()
        screen._layout_required = False

    def _begin_paint_slice(self):
        """Hold paints and geometry compensation for one reconcile slice."""
        self.panel.app._begin_batch()
        self._paint_slice, self._paint_slice_hold = {}, False

    def _publication_current(self):
        panel = self.panel
        record = self._reading_anchor
        return (not self.closed and panel.is_attached and panel.history_window is self
                and panel.screen.is_current and (record is None or record[1]()))

    def _paint_pending(self):
        """Service only dirty paint; Textual retains every unserved geometry request."""
        if not self._publication_current() or self.panel.app._batch_count:
            return
        screen = self.panel.screen
        if (screen._layout_required or screen._layout_widgets or screen._scroll_required
                or screen._recompose_required):
            return
        if screen._dirty_widgets or screen._repaint_required:
            screen._on_timer_update()

    async def _paint_checkpoint(self):
        """Compensate pending geometry, service paint, then admit queued updates."""
        if not self._publication_current():
            return False
        screen = self.panel.screen
        if not self.panel.app._batch_count and not screen._recompose_required:
            if screen._layout_required or screen._layout_widgets or screen._scroll_required:
                with self._geometry_update(self.panel):
                    pass
            self._paint_pending()
        await asyncio.sleep(0)
        return self._publication_current()

    async def _end_paint_slice(self, hold, *, group=False, publish=True):
        """Release one owned slice and paint only compensated geometry (TPC-1)."""
        slice_open = self._paint_slice is not None
        widgets = {**self._group_widgets, **(self._paint_slice or {})}
        held = self._group_held or self._paint_slice_hold
        self._paint_slice, self._paint_slice_hold = None, False
        hidden = set(self._group_views)
        hidden_only = all(widget in hidden for widget in widgets)
        reveal = (not group or not hidden_only
                  or (time.monotonic() - self._group_started) * 1000 >= self.policy.reveal_group_ms)
        self._group_widgets, self._group_held = widgets, held
        if hidden_only:
            # Hidden descendants cannot change the displayed viewport before reveal.
            self._drop_hidden_layout_requests()
        try:
            if not publish or not self._publication_current():
                return False
            if not hidden_only:
                # A visible mutation cannot cross a yield until its compensation finishes.
                views, self._group_views = self._group_views, []
                self._group_widgets, self._group_held = {}, False
                with self._geometry_update(*widgets, *views):
                    for view in views:
                        if view.is_attached:
                            view.display = True
                            self._release_painted_tail_for_view(view)
        finally:
            if slice_open:
                self.panel.app._end_batch()
        if not publish or not self._publication_current():
            return False
        if not await self._paint_checkpoint():
            return False
        if hidden_only and reveal:
            views, self._group_views = self._group_views, []
            self._group_widgets, self._group_held = {}, False
            if widgets or views:
                with self._geometry_update(*widgets, *views):
                    for view in views:
                        if view.is_attached:
                            view.display = True
                            self._release_painted_tail_for_view(view)
            elif held:
                await hold()
            return await self._paint_checkpoint()
        return True


    def _contains_source_anchor(self, view, anchor):
        """Use the source-map owner to distinguish content from endpoint fallbacks."""
        return (anchor is not None and anchor.source_id is not None and not view.collapsed
                and view.descriptor["entry_id"] == anchor.entry_id
                and (anchor.source_session_id is None
                     or view.descriptor.get('source_session_id') == anchor.source_session_id)
                and any(segment_position(segment, anchor.source_id, anchor.source_byte_offset,
                                         max(1, self.panel.content_size.width), include_end=False) is not None
                        for segment in view.segments))

    def _restore_anchor_position(self, anchor, *, request_valid=None, user_rows=None):
        """Resolve the source row using the current layout and admitted user movement."""
        if self.closed or (request_valid is not None and not request_valid()):
            return
        previous_authored_scroll = self.authored_scroll
        self.authored_scroll = True
        try:
            if getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned":
                if self.at_live_edge and self._reading_anchor is None:
                    self.panel.scroll_end_if_pinned(animate=False)
                return
            if anchor is None:
                return
            view = self._anchor_view(anchor)
            if view is None:
                return
            body_width = next((max(1, child.size.width) for child in view.children
                               if hasattr(child, "_history_segment")), max(1, self.panel.content_size.width))
            bodies = {child._history_segment["segment_seq"]: child for child in view.children
                      if hasattr(child, "_history_segment")}
            def offsets_for(segment, width):
                body = bodies.get(segment["segment_seq"])
                return body._rows(width) if body is not None and hasattr(body, "_rows") else row_offsets(segment["text"], width)
            key, row = resolve_anchor(anchor, view.descriptor, view.segments,
                                      body_width,
                                      body_visible=not view.collapsed, row_index=offsets_for)
            target_widget = view
            position = view.virtual_region.y
            if key is not None:
                previous_rows = 0
                for segment in view.segments:
                    if segment["segment_seq"] == key:
                        break
                    previous_rows += len(offsets_for(segment, body_width))
                body = next((child for child in view.children
                             if getattr(child, "_history_segment", {}).get("segment_seq") == key), None)
                if body is not None:
                    target_widget = body
                    position = body.virtual_region.y + max(0, row - previous_rows)
            parent = target_widget.parent
            while parent is not None and parent is not self.panel:
                position += parent.virtual_region.y + parent.styles.border.spacing.top + parent.styles.padding.top - parent.scroll_y
                parent = parent.parent
            y = position - anchor.viewport_row
            if user_rows is not None:
                # Keep the rows the user scrolled after the capture of this anchor.
                y += self._user_scroll_rows - user_rows
            self.panel.scroll_to(y=max(0, min(self.panel.max_scroll_y, y)), animate=False, immediate=True)
        finally:
            self.authored_scroll = previous_authored_scroll

    async def restore_anchor(self, anchor, *, request_valid=None, user_rows=None, paint=True, follow=None):
        """Follow the supplied pinned generation before restoring the reading anchor."""
        if self.closed or (request_valid is not None and not request_valid()):
            return
        with self.panel.app.batch_update():
            self._serve_pending_layouts(self.panel)
            self.panel.screen._refresh_layout()
            # Full layout can request descendant or panel layout in either scroll state.
            self._serve_pending_layouts(self.panel)
            self.panel._check_refresh()
            if follow is not None:
                self.panel._follow_pinned(follow, animate=False)
            self._restore_anchor_position(anchor, request_valid=request_valid, user_rows=user_rows)
            self.panel.screen._refresh_layout(scroll=True)
            self._settle_layout_requests(self.panel.screen)
        if not paint or (request_valid is not None and not request_valid()):
            return
        # The explicit layout scheduled one compositor paint. Wait for it; a second layout repaints the screen again (THQ-D10).
        painted = asyncio.Event()
        self.panel.call_after_refresh(painted.set)
        await painted.wait()

    async def _dispose(self, view, reservations):
        for child in (view, *tuple(view.walk_children())):
            # Textual caches StylesCache instances globally; clear their row payloads.
            child._styles_cache.clear()

        async def detach():
            await self._remove(view)
            # Reservations stay charged until the subtree detaches.
            for reservation in reservations:
                reservation.release()
            view.segments = ()
            view.descriptor = {}
        await self._shield(detach())

    async def retire_pending(self):
        """Keep saved identities and charges until each old subtree detaches."""
        async with self._retirement_lock:
            await self._retire_pending_locked()

    async def _retire_pending_locked(self):
        for region in tuple(self.pending_retirements):
            for item in tuple(region):
                view, charges = item
                try:
                    await self._dispose(view, charges)
                except asyncio.CancelledError:
                    # The shielded disposal finishes this item. A later pass must not dispose it again.
                    region.remove(item)
                    if not region:
                        self.pending_retirements.remove(region)
                    raise
                except Exception:
                    from ..services.transcript import _redacted_traceback
                    # il-ex-1-exempt: The redacted exception tuple retains the full traceback.
                    _log.error("History retirement cleanup incomplete", exc_info=_redacted_traceback())
                    break
                region.remove(item)
            if not region:
                self.pending_retirements.remove(region)

    def _pop_cached_view(self):
        """Evict overscan before the least recently requested body."""
        key = min(self.cached_views, key=lambda key: getattr(
            self.cached_views[key], "_history_navigation_id", 0))
        return key, self.cached_views.pop(key)

    async def _drop(self, entry_id, *, cache=False):
        if entry_id not in self.views:
            return True
        if self._retained(self.views[entry_id]) or self._pinned(self.views[entry_id]):
            return False
        region = self.views[entry_id]
        owned = [key for key, view in self.views.items() if region in view.ancestors]
        if any(self._pinned(self.views[key]) for key in owned):
            return False
        with self._geometry_update(region):
            region.display = False
        for key in owned:
            await self._drop(key)
        view = self.views.pop(entry_id)
        self.reasoning.forget(entry_id, view)
        reservations = self.reservations.pop(entry_id)
        if cache and view.parent is self.panel:
            key = (entry_id, view.descriptor["current_revision"],
                   view.segments[0]["segment_seq"] if view.segments else 0)
            if key in self.cached_views:
                await self._dispose(self.cached_views.pop(key), self.cached_reservations.pop(key))
            view.display = False
            self.cached_views[key] = view
            self.cached_reservations[key] = reservations
            while len(self.cached_views) > self.policy.page_entries:
                expired, cached = self._pop_cached_view()
                await self._dispose(cached, self.cached_reservations.pop(expired))
        else:
            await self._dispose(view, reservations)
        await self._clean_cold_turns()
        return True

    def _retained(self, widget):
        publication = self._seek_publication
        return (publication is not None and not publication.published
                and any(widget is view or widget in view.ancestors for view in publication.views))

    def _pinned(self, view):
        if self.reasoning.pinned(view):
            return True
        # A click focuses the reasoning toggle. That focus must not block the rebuild it requests.
        if self.toggle_entry is not None and view.descriptor["entry_id"] == self.toggle_entry:
            return False
        pin = getattr(self.service, "pinned", None)
        if pin is not None:
            return pin(view)
        return view.has_focus or view.has_focus_within

    def _capacity(self):
        self._capacity_hit = True
        show = getattr(self.service, "show_capacity", None)
        if show is not None:
            show()
        else:
            self.top.update(CAPACITY_TEXT)

    def _page_limit(self):
        # One index page must hold the overscan rows. An entry has one row or more.
        rows = max(1, self.panel.size.height) * (1 + 2 * self.policy.overscan_viewports)
        # Retain the existing four-share headroom for descriptors, bodies, cached views,
        # cold turns, and bounded reads. Slot geometry charges payload rather than metadata.
        return min(max(self.policy.page_entries, rows + 1), max(1, self.policy.metadata_cache_entries // 4))

    def _follows_reader(self):
        """No explicit navigation holds the index page."""
        return self.cursor is None and self.direction == "backward"

    def _reader_page(self, anchor):
        """Choose the index page: the live tail for a pinned panel, else the rows around the reader.

        The third value is the entry sequence of the reader, or None for a page that has no reader.
        """
        pinned = getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned"
        if pinned and self.at_live_edge and not self._requested_anchor and self.segment_target is None:
            # A pinned panel follows new output. An old explicit page would hide it.
            self.cursor, self.direction = None, "backward"
        view = self._anchor_view(anchor)
        if pinned or view is None or self._live_request or not self._follows_reader():
            return self.cursor, self.direction, None
        # The newest page slides away from a reader. Keep the overscan rows above the anchor instead.
        rows = max(1, self.panel.size.height) * self.policy.overscan_viewports
        reader = sequence = view.descriptor["entry_seq"]
        reached = entries = 0
        for candidate in reversed(self.views.values()):
            if candidate.descriptor["entry_seq"] >= reader or not candidate.is_attached:
                continue
            distance = view.region.y - candidate.region.y
            # The entries above the anchor must leave most of the page for the rows below it.
            if distance > rows or entries >= self._page_limit() // 3:
                reached = rows
                break
            reached, entries, sequence = max(reached, distance), entries + 1, candidate.descriptor["entry_seq"]
        average = self._average_rows()
        return max(0, sequence - 1 - max(0, rows - reached) // average), "forward", reader

    def _shell_bound(self, view):
        """An attached live user shell shows only its archive body. Keep that body mounted."""
        if view.descriptor.get("kind") != "user":
            return False
        reference = self.body_hosts.get(view.descriptor["entry_id"])
        shell = reference() if reference is not None else None
        return shell is not None and shell.is_attached and view.parent is resolve_body(shell)

    async def prepare_archive(self, valid=lambda: True):
        """Keep the mounted region while worker-owned batches prepare one session."""
        store = self.service.store
        if not isinstance(store, TranscriptStore):
            return True
        while valid():
            try:
                await _worker(store.read_token)
                return True
            except ArchivePreparing:  # il-ex-1-exempt: Expected preparation retains the viewport while bounded batches run.
                # Preparation is a recoverable state, with no partial page publication.
                self.top.update(ARCHIVE_PREPARING_TEXT)
            charge = self.ledger.reserve("history-preparation", self.policy.read_page_bytes * 3)
            try:
                result = await _worker(store.prepare)
            finally:
                charge.release()
            if not valid():
                return False
            if result['status'] == 'unavailable':
                self._failed = True
                self.top.update(HISTORY_UNAVAILABLE_TEXT)
                return False
            await asyncio.sleep(0)
        return False

    async def reconcile(self):
        await self.retire_pending()
        self._preparing_entries.clear()
        code_choice_pending = any(entry in self.views and
            self.views[entry].descriptor["metadata"].get("projection_kind", self.views[entry].descriptor["kind"]) == "code"
            for entry in self.local_collapse)
        if ((code_choice_pending or self.reasoning.pending_override()) and (getattr(self.service, "_ui_pending", 0)
                                     or getattr(self.service, "failed", False))):
            return  # Retain the body and focus until the override commits or rolls back.
        focus_entry = focus_class = None
        focused = self.panel.app.focused
        if focused is not None:
            for candidate in ("history-code-toggle", "history-copy"):
                if focused.has_class(candidate):
                    owner = focused.parent
                    while owner is not None and not hasattr(owner, "descriptor"):
                        owner = owner.parent
                    if owner is not None:
                        focus_entry, focus_class = self.entry_key(owner.descriptor), candidate
                    break
        self._capacity_hit = False
        generation, request, navigation_id = self.service.generation, self.request_id, self._navigation_id
        session_id = self.service.store.session_id
        screen = self.panel.screen
        request_valid = self._navigation_guard
        valid = lambda: (not self.closed and generation == self.service.generation
                         and session_id == self.service.store.session_id and request == self.request_id
                         and navigation_id == self._navigation_id
                         and self.panel.is_attached and self.panel.history_window is self
                         and self.panel.screen is screen and screen.is_current
                         and (not request_valid or request_valid()))
        geometry_profile = GeometryProfile.from_panel(self.panel)
        geometry_epoch = self._geometry_epoch
        geometry_table = None
        self._checkpoint_follow = (getattr(self.panel, "_follow_generation", None)
                                   if getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned" else None)
        anchor = self.anchor if self._requested_anchor else self.capture_anchor()
        if not self._requested_anchor and getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned":
            # A pinned panel has no reading position. An old anchor must not return after an unpin.
            anchor = None
        user_rows = self._user_scroll_rows
        publication = self._seek_publication
        preparing_target = self._requested_anchor and publication is not None and not publication.published
        if preparing_target:
            anchor, user_rows = publication.anchor, publication.user_rows
        for chunk in self._tail_held:
            # A durable projection is readable by this pass.
            chunk[3] = chunk[2] is None or chunk[2].done()
        entries_limit = self._page_limit()
        page_cursor, page_direction, reader = self._reader_page(anchor)
        reader_page = reader is not None

        async def hold(changed=None):
            # A pass mounts one view for each frame. Keep the reader's rows in place while it runs;
            # the final restore alone leaves the content displaced for the length of the pass.
            record = self._reading_anchor
            held_anchor, held_valid, held_rows = record if record is not None else (anchor, valid, user_rows)
            held = self._anchor_view(held_anchor)
            if held is None or getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned":
                return
            if changed is not None and changed.descriptor["entry_seq"] > held.descriptor["entry_seq"]:
                # A change below the anchor does not move it.
                return
            if self._paint_slice is not None:
                self._paint_slice_hold = True
                return
            await self.restore_anchor(held_anchor, request_valid=held_valid,
                                      user_rows=held_rows, paint=False)
        self._reading_anchor = (anchor, valid, user_rows)
        descriptors_charge = None
        try:
            store = self.service.store
            indexed = isinstance(store, TranscriptStore)
            if indexed:
                if not await self.prepare_archive(valid):
                    return
                try:
                    def navigation(limit):
                        return store.navigation_page(session_id, page_cursor, page_direction,
                                                     entries_limit, limit, selected=self.selected_descriptor)
                    page, descriptors_charge = await self._read(navigation, metadata=entries_limit)
                except (ArchivePreparing, StaleArchiveRead):  # il-ex-1-exempt: Stale candidates are discarded before mounting and retried by the owner.
                    # A receipt invalidates the entire candidate page before any mount changes.
                    self.pending = True
                    return
            else:
                page, descriptors_charge = await self._read(
                    store.page_entries, session_id, page_cursor,
                    page_direction, entries_limit, metadata=entries_limit)
            if not valid():
                return
            if page.status != "ok":
                self._failed = True
                self.top.update(ARCHIVE_PREPARING_TEXT if page.status == "preparing" else HISTORY_UNAVAILABLE_TEXT)
                return
            descriptors = sorted(page.records, key=lambda value: value["entry_seq"])
            selected = self.selected_descriptor
            if selected is not None:
                if not indexed:
                    descriptors = [selected if item['entry_id'] == selected['entry_id'] else item for item in descriptors]
                if self._requested_anchor:
                    descriptors = [item for item in descriptors if self.entry_key(item) == self.entry_key(selected)]
            if not indexed:
                for descriptor in descriptors:
                    descriptor["_mount_order_key"] = TranscriptStore.mount_order_key(store, descriptor)
            self._page_descriptors = {self.entry_key(item): item for item in descriptors}
            self.page_entry_ids = set(self._page_descriptors)
            for item in descriptors:
                entry = item["entry_id"]
                if (item.get("capture_id") == getattr(self.service, "capture_id", None)
                        and entry in self.local_collapse
                        and bool(item["metadata"].get("user_collapse_override")) == self.local_collapse[entry]):
                    self.local_collapse.pop(entry)
            if hasattr(self.service.store, "history_extent"):
                if self._extent_reservation is None:
                    self._extent_reservation = self.ledger.reserve("history-extent", self.policy.descriptor_metadata_bytes, metadata=1)
                self._extent = page.extent if indexed else await asyncio.to_thread(store.history_extent)
            if indexed:
                self._sync_slot_table(page.token, geometry_profile, descriptors)
                geometry_table = self._slot_current
            # A live shell can disappear while a projection waits for a frame.
            # Detached bodies must reload even when their revision is unchanged.
            for entry_id in tuple(self.views):
                if entry_id in self.views and not self.views[entry_id].is_attached:
                    await self._drop(entry_id)
            await self.prune_offscreen()
            keep = {self.entry_key(value) for value in descriptors}
            # Release old bodies before allocating replacements. Spacers retain identity.
            started = time.monotonic()
            for entry_id in tuple(self.views):
                if (entry_id in self.views and entry_id not in keep and not self._visible(self.views[entry_id])
                        and not self._shell_bound(self.views[entry_id])):
                    await self._drop(entry_id, cache=True)
                    if (time.monotonic() - started) * 1000 >= self.policy.reconcile_slice_ms:
                        await asyncio.sleep(0)
                        started = time.monotonic()
            await hold()
            needed_rows = max(1, self.panel.size.height) * (1 + 2 * self.policy.overscan_viewports)
            # The row budget keeps the rows at the start of this order.
            newest_first = page_direction != "forward" or (
                page_cursor is not None and page_cursor == self._end_cursor and not page.has_more and not reader_page
                and not self._requested_anchor)
            ordered = sorted(descriptors, key=lambda item: item["_mount_order_key"], reverse=newest_first)
            # Prepare in-page reasoning roots before their children in either direction.
            roots = [item for item in ordered if item["kind"] == "reasoning"]
            ordered = roots + [item for item in ordered if item["kind"] != "reasoning"]
            if indexed and not await self.reasoning.reconcile(descriptors, page.token, valid,
                    backward=newest_first, row_budget=needed_rows):
                return
            if indexed and (not valid() or not await self._paint_checkpoint()):
                return
            # Views mounted in this pass have no layout yet; the region pass owns their row estimate.
            retained_rows = self.reasoning.rows if indexed else 0
            budget_dropped = indexed and self.reasoning.budget_dropped
            over_budget = set()
            self._failed = False
            from .replay import is_empty_prose
            # One view costs more than a slice; per-view layouts and paints scale with the screen size.
            self._begin_paint_slice()
            for descriptor in ordered:
                entry_id, revision = descriptor["entry_id"], descriptor["current_revision"]
                if indexed and self.entry_key(descriptor) in self.reasoning.entry_ids:
                    continue
                if not valid():
                    return
                if self._paint_slice is None:
                    self._begin_paint_slice()
                if is_empty_prose(descriptor):
                    await self._drop(entry_id)
                    continue
                if not revision and descriptor.get("capture_id") == getattr(self.service, "capture_id", None):
                    # The live capture reserves an entry before its first revision publishes.
                    # That publish schedules the next reconcile; a read now reports a false failure.
                    continue
                region = descriptor.get("parent_entry_id")
                parent_descriptor = self._page_descriptors.get(region)
                if (descriptor["metadata"].get("channel") == "reasoning" and parent_descriptor is not None
                        and self.local_collapse.get(region, bool(parent_descriptor["metadata"].get("user_collapse_override")))):
                    await self._drop(entry_id)
                    for key, cached in tuple(self.cached_views.items()):
                        if key[0] == entry_id:
                            self.cached_views.pop(key)
                            await self._dispose(cached, self.cached_reservations.pop(key))
                    continue
                try:
                    await self._prepare_turn(descriptor, valid)
                except CapacityError:
                    _log.debug("Cold turn admission preserves visible views", exc_info=True)
                    self._capacity()
                    break
                if not valid():
                    return
                host, header = self.host_for(descriptor)
                if host is None:
                    self._wait_for_body(descriptor)
                    continue
                if self._renderer_owned(descriptor, host):
                    await self._drop(entry_id)
                    retained_rows += max(1, host.size.height)
                    continue
                if reader is not None and descriptor["entry_seq"] >= reader:
                    # The rows above the reader must not use the budget of the viewport and the rows below it.
                    retained_rows = min(retained_rows, max(1, self.panel.size.height) * self.policy.overscan_viewports)
                    reader = None
                if retained_rows >= needed_rows:
                    budget_dropped = True
                    over_budget.add(entry_id)
                    # An estimate of unmounted rows chose the page start. It must not drop a row on screen.
                    if (entry_id in self.views and not self._shell_bound(self.views[entry_id])
                            and not (not newest_first and self._visible(self.views[entry_id]))):
                        await self._drop(entry_id)
                    continue
                old = self.views.get(entry_id)
                self._preparing_entries = {key for key, candidate in self.views.items()
                                           if candidate is old or old in candidate.ancestors}
                if old is not None and self._pinned(old) and (
                        old.descriptor["current_revision"] != revision
                        or old.descriptor["metadata"] != descriptor["metadata"]
                        or self.segment_target is not None):
                    self._capacity()
                    retained_rows += max(1, old.size.height)
                    continue
                collapsed = self.local_collapse.get(entry_id, bool(descriptor["metadata"].get("user_collapse_override")))
                if collapsed:
                    for key, cached in tuple(self.cached_views.items()):
                        if key[0] == entry_id:
                            self.cached_views.pop(key)
                            await self._dispose(cached, self.cached_reservations.pop(key))
                if old is not None and old.descriptor["current_revision"] == revision and old.descriptor["metadata"] == descriptor["metadata"] and self.segment_target is None and not self._live_request and old.parent is host and old.header == header and old.collapsed == collapsed and not old.unavailable:
                    old.descriptor["_mount_order_key"] = descriptor["_mount_order_key"]
                    self._release_painted_tail_for_view(old)
                    retained_rows += sum(value["logical_rows"] for value in old.segments) + 1
                    continue
                target = self.segment_target
                cursor = SegmentCursor(entry_id, revision, target[1]) if target and target[0] == entry_id else None
                direction = (target[2] if len(target) > 2 else "forward") if cursor else page_direction
                body_store = self.service.store
                if descriptor.get('source_session_id') and descriptor['source_session_id'] != body_store.session_id and hasattr(body_store, 'for_session'):
                    body_store = body_store.for_session(descriptor['source_session_id'])
                if (target is None and not self._requested_anchor and not self._live_request and old is not None
                        and self._contains_source_anchor(old, anchor)):
                    def locate_reader(limit):
                        position = body_store.locate_segment(entry_id, revision,
                            anchor.source_id, anchor.source_byte_offset)
                        return Page(({"segment_seq": position},))
                    location, location_charge = await self._read(locate_reader, metadata=1)
                    try:
                        if not valid():
                            return
                        position = location.records[0]["segment_seq"]
                    finally:
                        location_charge.release()
                    if position is None:
                        self._failed = True
                        self.top.update(HISTORY_UNAVAILABLE_TEXT)
                        retained_rows += max(1, old.size.height)
                        continue
                    cursor = SegmentCursor(entry_id, revision, position)
                    direction = "forward"
                cache_key = (entry_id, revision, cursor.position if cursor else 0)
                cached = self.cached_views.pop(cache_key, None) if direction == "forward" else None
                if cached is not None and (cached.descriptor["metadata"] != descriptor["metadata"] or cached.collapsed != collapsed or cached.header != header or cached.unavailable):
                    await self._dispose(cached, self.cached_reservations.pop(cache_key))
                    cached = None
                if cached is not None:
                    if old is not None:
                        presentation = self._presentation()
                        if presentation is not None and not presentation.eligible(descriptor, cached.segments):
                            self.cached_views[cache_key] = cached
                            continue
                        cached.descriptor["_mount_order_key"] = descriptor["_mount_order_key"]
                        owned = self.cached_reservations.pop(cache_key)
                        view = await self._admit_view(descriptor, cached.segments, None,
                            collapsed, None, valid, prepared=(cached, owned))
                        if view is not None:
                            retained_rows += sum(value["logical_rows"] for value in view.segments) + 1
                            await hold(view)
                        continue
                if cached is not None:
                    await self._prepare_turn(descriptor, valid)
                    host, header = self.host_for(descriptor)
                    if not valid() or host is None or self._renderer_owned(descriptor, host):
                        await self._dispose(cached, self.cached_reservations.pop(cache_key))
                        continue
                    if cached.parent is not host:
                        await self._dispose(cached, self.cached_reservations.pop(cache_key))
                        cached = None
                    else:
                        if not await self._prepare_target_publication(cached, valid):
                            self.cached_views[cache_key] = cached
                            continue
                        self._commit_target_publication(valid)
                        with self._geometry_update(cached):
                            cached.display = True
                            cached.descriptor["_mount_order_key"] = descriptor["_mount_order_key"]
                            self.views[entry_id] = cached
                            self.reservations[entry_id] = self.cached_reservations.pop(cache_key)
                            self.views = OrderedDict(sorted(self.views.items(), key=lambda item: item[1].descriptor["entry_seq"]))
                            self._release_painted_tail_for_view(cached)
                        retained_rows += sum(value["logical_rows"] for value in cached.segments) + 1
                        if self._seek_publication is not None and self._seek_publication.published:
                            await self._paint_checkpoint()
                        continue
                try:
                    # The adapter's direction is keyword-only.
                    def read_body(limit):
                        return body_store.read_segments(entry_id, revision, cursor, limit, direction=direction)
                    if collapsed:
                        body_page = Page()
                        body_charge = self.ledger.reserve("history-collapsed-body", 0)
                    else:
                        body_page, body_charge = await self._read(read_body, metadata=1)
                except CapacityError:
                    _log.debug("History fallback preserves the current view", exc_info=True)
                    self._capacity()
                    break
                try:
                    if not valid():
                        return
                    if body_page.status != "ok":
                        self._failed = True
                        self.top.update(HISTORY_UNAVAILABLE_TEXT)
                        if preparing_target:
                            return
                        if old is not None:
                            retained_rows += max(1, old.size.height)
                            continue
                    unavailable = HISTORY_UNAVAILABLE_TEXT if body_page.status != "ok" else None
                    segments = sorted(body_page.records, key=lambda value: value["segment_seq"])
                    # Read pages are bounded; optional overscan never consumes the visible budget.
                    selected = []
                    rows = 0
                    for segment in segments if direction == "forward" else reversed(segments):
                        selected.append(segment)
                        rows += max(1, segment["logical_rows"],
                                    (len(segment["text"]) + max(1, self.panel.content_size.width) - 1) // max(1, self.panel.content_size.width))
                        if rows + retained_rows >= needed_rows:
                            break
                    segments = sorted(selected, key=lambda value: value["segment_seq"])
                    presentation = self._presentation()
                    if presentation is not None and not presentation.eligible(descriptor, segments):
                        # SEA-1: keep the last eligible revision; the preview shows the revealed rest.
                        if old is not None:
                            self._release_painted_tail_for_view(old)
                            retained_rows += sum(value["logical_rows"] for value in old.segments) + 1
                        continue
                    view = await self._admit_view(descriptor, segments, body_charge, collapsed, unavailable, valid)
                    body_charge = None
                    if view is None:
                        continue
                    self.views[entry_id] = view
                    self.views = OrderedDict(sorted(self.views.items(), key=lambda item: item[1].descriptor["entry_seq"]))
                    await hold(view)
                    retained_rows += rows + 1
                finally:
                    if body_charge is not None:
                        body_charge.release()
                if (time.monotonic() - started) * 1000 >= self.policy.reconcile_slice_ms:
                    await self._end_paint_slice(hold, group=True)
                    if not valid():
                        return
                    self._begin_paint_slice()
                    started = time.monotonic()
            await self._end_paint_slice(hold)
            if not valid():
                return
            if any(not region.is_attached for region in self.reasoning.regions.values()):
                # A shell detached after the region pass published. The next pass drops the
                # detached views and restages their runs under the turn's current owner.
                self.pending = True
            if preparing_target:
                if not publication.published:
                    return
                anchor, user_rows = self.anchor, None
            if any(entry_id in self.views for entry_id in keep):
                for entry_id in tuple(self.views):
                    # A dropped reasoning root already removed the views it owns.
                    if entry_id in self.views and entry_id not in keep and not self._shell_bound(self.views[entry_id]):
                        await self._drop(entry_id, cache=True)
            self.segment_target = None
            # A shell-bound user body can stay outside the retained rows. The ranges describe those rows.
            self._ranged = {entry_id for entry_id in self.views if entry_id in keep and entry_id not in over_budget}
            await self._clean_cold_turns()
            for turn, shell in tuple(self.cold_turns.items()):
                if not valid():
                    return
                if self._retained(shell):
                    continue
                value = next((item["metadata"]["response_header"] for item in descriptors
                              if item.get("turn_id") == turn and "response_header" in item["metadata"]), None)
                try:
                    await shell.set_header(value)
                except Exception:
                    _log.exception("Cold turn header update failed")
            if not valid() or not await self._paint_checkpoint():
                return
            # Finish all yielding cleanup before changing the final geometry (THQ-D14).
            pinned = getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned"
            follow_generation = self._checkpoint_follow if pinned and not self._requested_anchor else None
            paged = [view for entry_id, view in self.views.items() if entry_id in self._ranged] or list(self.views.values())
            for view in self.views.values():
                self._release_painted_tail_for_view(view)
            if (anchor is None and self._slot_current is not None
                    and (self.slot_table is not self._slot_current or self._slot_current.pending)
                    and getattr(self.panel.scroll_state, 'value', self.panel.scroll_state) != 'pinned'):
                # A user can unpin while this pass waits. Capture before changing estimates.
                anchor, user_rows = self.capture_anchor(store=False), self._user_scroll_rows
                self._reading_anchor = (anchor, valid, user_rows)
            self._apply_slot_inputs()
            if paged:
                first, last = paged[0], paged[-1]
                first_seq = self._extent["first_seq"] if self._extent else 1
                last_seq = self._extent["last_seq"] if self._extent else last.descriptor["entry_seq"]
                self.top.set_range(first_seq if first.descriptor["entry_seq"] > first_seq else None, first.descriptor["entry_seq"] - 1,
                                   self._slot_range_rows(first_seq, first.descriptor["entry_seq"] - 1), failed=self._failed)
                # A page that ends at the newest entry has no later page. A later entry there has no
                # published revision yet.
                live_window = ((page_cursor is None and page_direction == "backward")
                               or (page_direction == "forward" and not page.has_more
                                   and (newest_first or not budget_dropped)))
                self.bottom.set_range(last.descriptor["entry_seq"] + 1 if last.descriptor["entry_seq"] < last_seq and not live_window else None,
                                      last_seq, self._slot_range_rows(last.descriptor["entry_seq"] + 1, last_seq))
                self.earlier.disabled = (first.descriptor["entry_seq"] <= first_seq
                                         and (not first.segments or first.segments[0]["segment_seq"] == 0))
                self.later.disabled = ((live_window or last.descriptor["entry_seq"] >= last_seq)
                                       and (not last.segments or last.segments[-1]["segment_seq"] + 1
                                            >= last.descriptor.get("segment_count", len(last.segments))))
                self.at_live_edge = self.later.disabled
                # A disabled page control has nothing to load; hide it instead of showing a dead button.
                self.earlier.display = not self.earlier.disabled
                self.later.display = not self.later.disabled
            # Live shells mount before the live anchor after the controls start.
            # Keep the trailing range and its control below those messages.
            for parent in {view.parent for view in self.views.values() if view.is_attached}:
                self._order_children(parent)
            self.panel.move_child(self.bottom, before=self.panel._live_anchor())
            self.panel.move_child(self.later, before=self.panel._live_anchor())
            toggled, self.toggle_entry = self.views.get(self.toggle_entry), None
            focused = self.panel.app.focused
            if toggled is not None and (focused is None or focused is toggled or (
                    (focused.has_class("history-reasoning-toggle") or focused.has_class("history-code-toggle"))
                    and not toggled.has_focus_within)):
                # The rebuild replaced the focused toggle. Keep keyboard focus on its replacement.
                for button in toggled.query(".history-reasoning-toggle, .history-code-toggle"):
                    button.focus(scroll_visible=False)
            if focus_entry in self.views:
                for button in self.views[focus_entry].query("." + focus_class):
                    button.focus(scroll_visible=False)
            for widget in (self.top, self.bottom, self.earlier, self.later, self.panel):
                # Clear ancestor arrangement caches before the explicit layout.
                widget.refresh(layout=True)
                widget._check_refresh()
            await self.restore_anchor(anchor, request_valid=valid,
                                      user_rows=None if self._requested_anchor else user_rows,
                                      follow=follow_generation if valid() else None)
            if not valid():
                return
            self._measure_geometry(geometry_profile,
                                   lambda: valid() and geometry_epoch == self._geometry_epoch)
            if (geometry_table is not None and geometry_epoch == self._geometry_epoch
                    and self._slot_valid(geometry_table)):
                self._slot_published_serial = geometry_table.serial
            self._start_slot_worker()
            if self._requested_anchor:
                # A seek mounts its target alone. Fill the rest of its index page around the anchor.
                self.schedule()
            self._requested_anchor = False
            self._live_request = False
            edges = tuple(view.descriptor["entry_seq"] for view in (paged[0], paged[-1])) if paged else ()
            if reader_page and edges != self._ranged_edges:
                # The pass moved the mounted rows. The viewport can still be near an unloaded range.
                # A pass that moved nothing cannot load more, so it must not start another one.
                self._refill_soon(after_pass=True)
            self._ranged_edges = edges
            clear = getattr(self.service, "clear_capacity", None)
            if clear is not None and not self._failed and not self._capacity_hit and self.views:
                with self._geometry_update(self.panel):
                    clear()
        finally:
            try:
                # A return or failure inside the loop must not leave the screen batched.
                await self._end_paint_slice(hold, publish=False)
                hidden, self._group_views = self._group_views, []
                self._group_widgets, self._group_held = {}, False
                for view in hidden:
                    entry_id = view.descriptor.get("entry_id")
                    if self.views.get(entry_id) is view:
                        await self._drop(entry_id)
            finally:
                self._preparing_entries.clear()
                if descriptors_charge is not None:
                    descriptors_charge.release()
                keep = self.page_entry_ids
                self.local_collapse = {key: value for key, value in self.local_collapse.items()
                    if key in keep or key in self.reasoning.local_choices
                    or (isinstance(key, tuple) and self.reasoning.pending_override())}
                try:
                    await self._clean_cold_turns()
                finally:
                    self._reading_anchor = None

    def _average_rows(self):
        return max(1, self._extent['logical_rows'] // max(1, self._extent['entries'])) if self._extent else 1

    def _slot_valid(self, table):
        return (not self.closed and table is self._slot_current
                and self._slot_owner_generation == self.service.generation
                and table.session_id == self.service.store.session_id
                and table.profile_key == GeometryProfile.from_panel(self.panel).key)

    def _drop_slot_inputs(self, table):
        for serial in table.pending:
            self.height_reservations.pop(('input', table.serial, serial)).release()
        table.pending.clear()

    def _release_slot_blocks(self, table):
        for index in table.blocks:
            charge = self.height_reservations.pop(('block', table.serial, index), None)
            if charge is not None:
                charge.release()

    def _sync_slot_table(self, token, profile, descriptors):
        """Invalidate at the trigger; the old applied table survives until pass end."""
        table = self._slot_current
        end = self._extent['last_seq'] or 0
        if (table is None or self._slot_owner_generation != self.service.generation
                or (table.session_id, table.generation, table.profile_key)
                != (token[0], token[1], profile.key)):
            if table is not None:
                self._drop_slot_inputs(table)
            self._slot_serial += 1
            table = GeometryTable(token[0], token[1], profile.key, self._slot_serial,
                                  self.policy.page_entries, end, self._average_rows(), token)
            self._slot_current = table
            self._slot_owner_generation = self.service.generation
        elif table.token != token or table.end != end:
            table.token = token
            first = max(1, end - self.policy.page_entries + 1)
            for index in range(table.block_index(first), table.block_index(max(1, end)) + 1):
                self._queue_slot_input(table, index, 'extent', end)
        for descriptor in descriptors:
            # TG-1 gives unpublished entries no hint key; keep their sampled average.
            if descriptor['current_revision'] == 0:
                continue
            index = table.block_index(descriptor['entry_seq'])
            block = table.blocks.get(index)
            if block is None or block.state in ('unprepared', 'refused'):
                continue
            key = GeometryHintKey.from_descriptor(descriptor, profile.key,
                self.local_collapse.get(self.entry_key(descriptor),
                    bool(descriptor['metadata'].get('user_collapse_override'))))
            previous = next((slot for slot in block.slots if slot.sequence == descriptor['entry_seq']), None)
            # Earlier revision changes retain their estimate until the generation changes.
            pending = table.latest_input(index, 'collapse', descriptor['entry_seq'])
            collapsed = pending[1].collapsed if pending is not None else previous.key.collapsed if previous is not None else key.collapsed
            if previous is not None and collapsed != key.collapsed:
                self._queue_slot_input(table, index, 'collapse', (previous.sequence, key))
            if descriptor['kind'] == 'reasoning':
                self.geometry_root_changed(self.reasoning.choice_key(descriptor),
                                           self.reasoning.effective(descriptor))

    def _queue_slot_input(self, table, index, kind, value):
        if not self._slot_valid(table):
            return False
        identity = value[0] if kind in ('measurement', 'collapse', 'root') else None
        if table.latest_input(index, kind, identity) == value:
            return True
        payload = value.payload if kind == 'block' else value
        if kind in ('measurement', 'collapse'):
            payload = (value[0], value[1].values, *value[2:])
        try:
            charge = self.ledger.reserve('history-geometry-input', encoded_size((index, kind, payload)), metadata=0)
        except CapacityError:
            _log.debug('Geometry input refused at resident capacity', exc_info=True)
            if kind == 'root' and index in table.blocks:
                block = table.blocks[index]
                if block.state != 'refused':
                    table.blocks[index] = replace(block, state='stale')
            return False
        self._slot_input_serial += 1
        serial = self._slot_input_serial
        table.pending[serial] = (index, kind, value)
        self.height_reservations[('input', table.serial, serial)] = charge
        low, high = index * table.page_entries + 1, (index + 1) * table.page_entries
        if kind in ('measurement', 'collapse'):
            low = high = value[0]
        if kind == 'root':
            block = table.latest_input(index, 'block') or table.blocks.get(index, GeometryBlock())
            sequences = [slot.sequence for slot in block.slots if slot.root == value[0]]
        else:
            sequences = range(low, high + 1)
        if any(spacer.start is not None and any(spacer.start <= sequence <= spacer.end for sequence in sequences)
               for spacer in (self.top, self.bottom)):
            self._schedule_slot_pass()
        return True

    def geometry_root_changed(self, root, collapsed):
        """Queue collapse values; spacer geometry changes only at pass end."""
        table = self._slot_current
        if table is None:
            return
        blocks = dict(table.blocks)
        blocks.update({index: value for index, kind, value in table.pending.values() if kind == 'block'})
        for index, block in blocks.items():
            pending = table.latest_input(index, 'root', root)
            if (block.state not in ('unprepared', 'refused') and root in block.roots
                    and (pending is not None and pending[1] != collapsed or pending is None
                         and any(slot.root == root and slot.root_collapsed != collapsed for slot in block.slots))):
                self._queue_slot_input(table, index, 'root', (root, collapsed))

    def _apply_slot_inputs(self):
        table = self._slot_current
        if table is None or not self._slot_valid(table):
            return
        self._slot_evicted = False
        if self.slot_table is not table:
            if self.slot_table is not None:
                self._release_slot_blocks(self.slot_table)
            self.slot_table = table
        if self.panel.vertical_scrollbar.grabbed is not None:
            return
        if not table.pending:
            return
        table.average_rows = self._average_rows()
        for serial, (index, kind, value) in tuple(table.pending.items()):
            old = table.blocks.get(index, GeometryBlock())
            block = old
            if kind == 'block':
                block = value
            elif kind == 'extent':
                table.end = max(table.end, value)
                block = replace(old, state='stale' if old.state in ('prepared', 'stale', 'held') else old.state)
            elif kind == 'root':
                root, collapsed = value
                block = replace(old, slots=tuple(replace(slot, root_collapsed=collapsed)
                    if slot.root == root else slot for slot in old.slots))
            elif kind == 'collapse':
                sequence, key = value
                block = replace(old, state='stale', slots=tuple(replace(slot, key=key, hint=None)
                    if slot.sequence == sequence else slot for slot in old.slots))
            elif kind == 'measurement':
                sequence, key, pair = value
                block = replace(old, slots=tuple(replace(slot, hint=pair)
                    if slot.sequence == sequence and slot.key == key else slot for slot in old.slots))
            charge_key = ('block', table.serial, index)
            try:
                charge = self.ledger.reserve('history-geometry-block', encoded_size(block.payload), metadata=0)
            except CapacityError:
                _log.debug('Geometry block retains its charged values at resident capacity', exc_info=True)
                table.blocks[index] = replace(old, state='held')
            else:
                previous = self.height_reservations.pop(charge_key, None)
                self.height_reservations[charge_key] = charge
                table.blocks[index] = block
                if previous is not None:
                    previous.release()
            finally:
                table.pending.pop(serial)
                self.height_reservations.pop(('input', table.serial, serial)).release()

    def _slot_drag_changed(self, old, new):
        if old is not None and new is None and self._ready:
            self._schedule_slot_pass()

    def _schedule_slot_pass(self):
        slot_only = not self.pending or self._slot_only
        self.schedule()
        self._slot_only = slot_only

    def _clear_slot_tables(self, *, rebuild=False):
        previous = self._slot_current
        for table in (self._slot_current, self.slot_table):
            if table is not None:
                self._drop_slot_inputs(table)
                self._release_slot_blocks(table)
        self._slot_current = self.slot_table = None
        if rebuild and previous is not None:
            self._sync_slot_table(previous.token, GeometryProfile.from_panel(self.panel), [])
            self.slot_table = self._slot_current
            self._slot_evicted = True

    def _slot_range_rows(self, start, end):
        if self.slot_table is not None:
            return self.slot_table.range_rows(start, end)
        return max(0, end - start + 1) * self._average_rows()

    async def _reconcile_slot_inputs(self):
        """Correct the applied spacers without reading or advancing the selected page."""
        table = self._slot_current
        if (table is None or not self._slot_valid(table) or not self.panel.is_attached
                or self.panel.vertical_scrollbar.grabbed is not None):
            return
        panel, profile = self.panel, GeometryProfile.from_panel(self.panel)
        generation, request = self.service.generation, self.request_id
        navigation, screen = self._navigation_id, panel.screen
        valid = lambda: (self._slot_valid(table) and generation == self.service.generation
            and request == self.request_id and navigation == self._navigation_id
            and panel.is_attached and panel.history_window is self and panel.screen is screen
            and screen.is_current and (not self._navigation_guard or self._navigation_guard()))
        anchor, user_rows = self.capture_anchor(store=False), self._user_scroll_rows
        follow = (getattr(panel, '_follow_generation', None)
                  if getattr(panel.scroll_state, 'value', panel.scroll_state) == 'pinned' else None)
        self._reading_anchor = (anchor, valid, user_rows)
        try:
            before = (self.top.aggregate_height, self.bottom.aggregate_height)
            self._apply_slot_inputs()
            for spacer in (self.top, self.bottom):
                spacer.set_range(spacer.start, spacer.end,
                                 self._slot_range_rows(spacer.start, spacer.end), failed=spacer.failed)
            if before != (self.top.aggregate_height, self.bottom.aggregate_height):
                for widget in (self.top, self.bottom, panel):
                    widget.refresh(layout=True)
                    widget._check_refresh()
                await self.restore_anchor(anchor, request_valid=valid, user_rows=user_rows, follow=follow)
            if valid():
                self._measure_geometry(profile, valid)
                self._start_slot_worker()
        finally:
            self._reading_anchor = None

    def _start_slot_worker(self):
        if (not self.closed and self._ready and self.views and self._slot_current is self.slot_table
                and self.slot_table is not None
                and self._slot_published_serial == self.slot_table.serial
                and (self.task is None or self.task.done())
                and (self._slot_worker_task is None or self._slot_worker_task.done())):
            self._slot_worker_task = asyncio.create_task(self._prepare_slot_blocks(self.slot_table))

    def _slot_after_reconcile(self, task):
        if task is self.task and not task.cancelled() and task.exception() is None:
            self._start_slot_worker()

    async def _slot_read(self, call, limit):
        """Optional reads never evict a visible owner to obtain capacity."""
        charge = self.ledger.reserve('history-geometry-read', limit * READ_DECODE_FACTOR, metadata=0)
        try:
            return await _worker(call)
        finally:
            charge.release()

    async def _prepare_slot_blocks(self, table):
        store = self.service.store
        try:
            while self._slot_valid(table):
                end = self._extent['last_seq'] or 0
                edges = (self.top.end or 1, self.bottom.start or end)
                index = table.pick(edges, end)
                if index is None:
                    return
                try:
                    block = await self._prepare_slot_block(table, index, store)
                    if block is None or not self._slot_valid(table):
                        return
                    if not self._queue_slot_input(table, index, 'block', block):
                        self._refuse_slot_block(table, index)
                        return
                except (ArchivePreparing, StaleArchiveRead):  # il-ex-1-exempt: Optional preparation retries at the next pass end.
                    # A receipt or unavailable archive restarts optional work at the next pass end.
                    return
                except CapacityError:
                    _log.debug('Optional geometry preparation reached capacity', exc_info=True)
                    self._refuse_slot_block(table, index)
                    return
                except sqlite3.DatabaseError:
                    _log.warning('Optional geometry preparation database failure', exc_info=True)
                    self._refuse_slot_block(table, index)
                    return
                await asyncio.sleep(0)
        except asyncio.CancelledError:
            raise
        except Exception:
            _log.exception('Optional geometry preparation failed')
        finally:
            if self._slot_worker_task is asyncio.current_task():
                self._slot_worker_task = None
            if table is not self._slot_current:
                self._start_slot_worker()

    def _refuse_slot_block(self, table, index):
        """Stop retries now; retain applied geometry until a charged input can change it."""
        table.refused.add(index)
        old = table.blocks.get(index)
        if old is None:
            # Unprepared and refused blocks have the same applied average estimate.
            table.blocks[index] = GeometryBlock(state='refused')
        else:
            self._queue_slot_input(table, index, 'block', replace(old, state='refused'))

    async def _prepare_slot_block(self, table, index, store):
        token, descriptors = table.token, []
        cursor = index * table.page_entries
        end = min(cursor + table.page_entries, self._extent['last_seq'] or 0)
        while cursor < end:
            def read():
                current = store.read_token()
                if current != token:
                    raise StaleArchiveRead('Geometry descriptor token changed')
                return store.page_entries(table.session_id, cursor, 'forward',
                    end - cursor, self.policy.read_page_bytes, token=current)
            page = await self._slot_read(read, self.policy.read_page_bytes)
            if not self._slot_valid(table) or table.token != token:
                return None
            if page.status != 'ok' or not page.records or page.cursor <= cursor:
                return None
            # Slots without a published hint key keep the table's average (TG-2).
            descriptors.extend(item for item in page.records if item['current_revision'] != 0)
            cursor = page.cursor
        keys = [GeometryHintKey.from_descriptor(item, table.profile_key,
                    self.local_collapse.get(self.entry_key(item),
                        bool(item['metadata'].get('user_collapse_override')))) for item in descriptors]
        result = await self._slot_read(lambda: store.read_geometry_hints(keys, self.policy.read_page_bytes),
                                       self.policy.read_page_bytes)
        if not self._slot_valid(table) or table.token != token:
            return None
        self._record_geometry_hints(result)
        hints = {hint.key: (hint.rows, hint.logical_rows) for hint in result.hints}
        roots, slots = {}, []
        for item, key in zip(descriptors, keys):
            root_key = None
            if item['metadata'].get('channel') == 'reasoning':
                root_id = item['entry_id'] if item['kind'] == 'reasoning' else item.get('parent_entry_id')
                if root_id is not None:
                    identity = (item['source_session_id'], root_id)
                    if identity not in roots:
                        root = await self._slot_read(lambda: store.lookup_entry(table.session_id,
                            root_id, source_session_id=identity[0], token=token), self.policy.descriptor_metadata_bytes)
                        if not self._slot_valid(table) or table.token != token:
                            return None
                        roots[identity] = root
                    root = roots[identity]
                    if self.reasoning.valid_root(root, item):
                        root_key = identity
            collapsed = root_key is not None and self.reasoning.effective(roots[root_key])
            slots.append(GeometrySlot(item['entry_seq'], key, item['logical_rows'],
                                      root_key, collapsed, hints.get(key)))
        return GeometryBlock(tuple(slots), 'prepared')

    def _measure_geometry(self, profile, valid):
        """Read final layout; optional slot inputs wait for a later pass end."""
        if not valid() or self.closed or GeometryProfile.from_panel(self.panel) != profile:
            return
        for view in self.views.values():
            selected = self._page_descriptors.get(self.entry_key(view.descriptor))
            if (not view.is_attached or not view.display or selected is None
                    or selected['current_revision'] == 0
                    or view.descriptor['current_revision'] != selected['current_revision']
                    or any(not ancestor.display or getattr(ancestor, 'collapsed', False)
                           for ancestor in view.ancestors)):
                continue
            key = GeometryHintKey.from_descriptor(selected, profile.key, view.collapsed)
            if GeometryHintKey.from_descriptor(view.descriptor, profile.key, view.collapsed) != key:
                continue
            pair = (view.size.height, sum(segment['logical_rows'] for segment in view.segments))
            self._queue_geometry_hint(key, pair)
            table = self._slot_current
            if table is not None:
                index = table.block_index(selected['entry_seq'])
                block = table.blocks.get(index)
                if block is not None and block.state in ('prepared', 'stale', 'held'):
                    slot = next((slot for slot in block.slots if slot.sequence == selected['entry_seq']), None)
                    pending = table.latest_input(index, 'measurement', selected['entry_seq'])
                    previous = pending[2] if pending is not None else slot.hint if slot is not None else None
                    if slot is not None and slot.key == key and previous != pair:
                        self._queue_slot_input(table, index, 'measurement', (slot.sequence, key, pair))

    def _forget_geometry_known(self, key):
        self.geometry_known.pop(key, None)
        charge = self.height_reservations.pop(('known', key), None)
        if charge is not None:
            charge.release()

    def _remember_geometry(self, key, pair):
        if self.geometry_known.get(key) == pair:
            self.geometry_known.move_to_end(key)
            return
        try:
            charge = self.ledger.reserve('history-geometry-known', encoded_size((key.values, pair)), metadata=0)
        except CapacityError:
            _log.debug('Geometry known value refused at resident capacity', exc_info=True)
            self._forget_geometry_known(key)
            return
        self._forget_geometry_known(key)
        while len(self.geometry_known) >= self.policy.metadata_cache_entries:
            self._forget_geometry_known(next(iter(self.geometry_known)))
        self.geometry_known[key] = pair
        self.height_reservations[('known', key)] = charge

    def _record_geometry_hints(self, result):
        """Record an accepted read; callers own read identity and lifecycle checks."""
        for hint in result.hints:
            self._remember_geometry(hint.key, (hint.rows, hint.logical_rows))
        for key in result.corrupt:
            self._forget_geometry_known(key)
            self._queue_geometry_hint(key, None)

    def _queue_geometry_hint(self, key, pair):
        if self.closed:
            return False
        queued = self.geometry_queue.get(key)
        known = self.geometry_known.get(key)
        if known is not None:
            self.geometry_known.move_to_end(key)
        if pair is not None and (known == pair
                                or queued is not None and queued[1] == pair):
            return False
        self._geometry_queue_serial += 1
        serial = self._geometry_queue_serial
        try:
            charge = self.ledger.reserve('history-geometry-hint', encoded_size((key.values, pair)), metadata=0)
        except CapacityError:
            # Reserve before replacing: a refusal must preserve the previous queued entry.
            _log.debug('Geometry queue entry refused at resident capacity', exc_info=True)
            return False
        previous = self.geometry_queue.pop(key, None)
        if previous is not None:
            self.height_reservations.pop(('hint', previous[0])).release()
        if len(self.geometry_queue) >= self.policy.metadata_cache_entries:
            _expired, (old_serial, _pair) = self.geometry_queue.popitem(last=False)
            self.height_reservations.pop(('hint', old_serial)).release()
        self.geometry_queue[key] = (serial, pair)
        self.height_reservations[('hint', serial)] = charge
        self._start_geometry_writer()
        return True

    def _start_geometry_writer(self):
        if self._geometry_writer_task is None or self._geometry_writer_task.done():
            self._geometry_writer_task = asyncio.create_task(self._write_geometry_hints())

    async def _write_geometry_hints(self):
        try:
            while self.geometry_queue and not self.closed:
                epoch = self._geometry_epoch
                changes, charges = [], []
                for _index in range(min(len(self.geometry_queue), self.policy.page_entries)):
                    key, (serial, pair) = self.geometry_queue.popitem(last=False)
                    changes.append((key, pair))
                    charges.append(self.height_reservations.pop(('hint', serial)).transfer('history-geometry-write'))
                try:
                    saved = await _worker(self.service.store.write_geometry_hints, changes)
                    if saved and not self.closed and epoch == self._geometry_epoch:
                        for key, pair in changes:
                            if pair is None:
                                self._forget_geometry_known(key)
                            else:
                                self._remember_geometry(key, pair)
                except Exception:
                    _log.exception('Geometry write worker failed')
                finally:
                    for charge in charges:
                        charge.release()
        finally:
            if self._geometry_writer_task is asyncio.current_task():
                self._geometry_writer_task = None

    def _clear_geometry_hints(self):
        """Invalidate late results while dequeued writes retain their own charges."""
        self._geometry_epoch += 1
        for key in tuple(self.geometry_known):
            self._forget_geometry_known(key)
        for serial, _pair in self.geometry_queue.values():
            self.height_reservations.pop(('hint', serial)).release()
        self.geometry_queue.clear()

    async def release_optional_capacity(self):
        """Release one optional range while preserving visible and interaction pins."""
        return await self._release_optional()

    async def _prepare_target_publication(self, candidate, valid):
        """Validate a requested source before ending old-viewport retention."""
        publication = self._seek_publication
        if publication is None or publication.published:
            return valid()
        if not self._requested_anchor:
            return False
        if (not publication.valid() or candidate.descriptor["entry_id"] != self.anchor.entry_id
                or (self.anchor.source_session_id is not None
                    and candidate.descriptor.get('source_session_id') != self.anchor.source_session_id)):
            return False
        # resolve_anchor owns the entry-header fallback when the body is collapsed.
        source_ready = (candidate.collapsed or self.anchor.source_id is None
                        or self._contains_source_anchor(candidate, self.anchor))
        if not source_ready and self.segment_target is not None:
            # locate_segment owns the nearest surviving row for removed source grammar.
            source_ready = any(segment["segment_seq"] == self.segment_target[1]
                and any(reference["source_id"] == self.anchor.source_id
                        for reference in segment.get("source_ranges", ())) for segment in candidate.segments)
        if candidate.unavailable or not source_ready:
            self._failed = True
            self.top.update(HISTORY_UNAVAILABLE_TEXT)
            return False
        self._drop_hidden_layout_requests((candidate,))
        async def hold():
            record = self._reading_anchor
            if record is not None:
                await self.restore_anchor(record[0], request_valid=record[1], user_rows=record[2], paint=False)
        await self._end_paint_slice(hold, group=True)
        if not valid() or not publication.valid():
            return False
        def current(limit):
            store = self.service.store
            session = candidate.descriptor.get("source_session_id", store.session_id)
            if isinstance(store, TranscriptStore):
                return Page((store.lookup_entry(store.session_id, candidate.descriptor['entry_id'],
                                                source_session_id=session),))
            return Page((store.lookup_entry(session, candidate.descriptor["entry_id"]),))
        page, charge = await self._read(current, metadata=1)
        try:
            latest = page.records[0]
            if latest is None or latest["current_revision"] != candidate.descriptor["current_revision"]:
                return False
        finally:
            charge.release()
        presentation = self._presentation()
        return (valid() and publication.valid() and candidate.is_attached
                and (presentation is None or presentation.eligible(candidate.descriptor, candidate.segments)))

    def _commit_target_publication(self, valid):
        publication = self._seek_publication
        if publication is not None and not publication.published and self._requested_anchor:
            publication.published = True
            # The destination now owns compensation, including yielding old-view cleanup.
            self._reading_anchor = (self.anchor, valid, None)

    async def _admit_view(self, descriptor, segments, body_charge, collapsed, unavailable, valid, *, prepared=None):
        """Prepare a charged candidate while the current region remains active."""
        from .replay import historical_factory, projected_widget_count
        entry_id = descriptor["entry_id"]
        view, (charge, retained) = prepared if prepared is not None else (None, (None, None))
        try:
            await self._prepare_turn(descriptor, valid)
            if not valid():
                return None
            host, header = self.host_for(descriptor)
            if host is None or self._renderer_owned(descriptor, host):
                self._wait_for_body(descriptor)
                return None
            if prepared is not None:
                if view.parent is not host or view.header != header:
                    return None
                view.stage()
                return await self._replace_region(self.views[entry_id], view, (charge, retained), host, header, valid)
            while True:
                count = projected_widget_count(descriptor, segments, header=header,
                                               collapsed=collapsed, unavailable=unavailable, controller=self)
                try:
                    charge = self.ledger.reserve("history-widgets:" + entry_id,
                                                 encoded_size(descriptor), widgets=count)
                    break
                except CapacityError:
                    if not await self._release_optional(exclude=entry_id):
                        raise
                    if not valid() or self.host_for(descriptor) != (host, header):
                        return None
            retained = body_charge.transfer("history-body:" + entry_id)
            old = self.views.get(entry_id)
            def factory():
                return historical_factory(descriptor, segments, header=header, collapsed=collapsed,
                                          unavailable=unavailable, controller=self,
                                          staged=old is not None or self._requested_anchor)
            clock = getattr(getattr(self.service, "app", None), "_anim_clock", None)
            view = factory() if clock is None else await clock.apply_projection(factory, valid=valid)
            if view is None or not valid():
                return None
            if old is not None:
                return await self._replace_region(old, view, (charge, retained), host, header, valid)
            await self._prepare_turn(descriptor, valid)
            if not valid():
                return None
            host, current_header = self.host_for(descriptor)
            if host is None or self._renderer_owned(descriptor, host):
                self._wait_for_body(descriptor)
                return None
            if current_header != header:
                charge.release()
                header = current_header
                charge = self.ledger.reserve("history-widgets:" + entry_id, encoded_size(descriptor),
                    widgets=projected_widget_count(descriptor, segments, header=header,
                        collapsed=collapsed, unavailable=unavailable, controller=self))
                view = factory()
            view.display = False
            await self._mount_ordered(host, view, descriptor)
            if not valid():
                return None
            if not await self._prepare_target_publication(view, valid):
                return None
            if not valid() or self.host_for(descriptor) != (host, header) or self._renderer_owned(descriptor, host):
                return None
            self._commit_target_publication(valid)
            with self._geometry_update(view):
                view.activate()
                self.reservations[entry_id] = (charge, retained)
                self.views[entry_id] = view
                if self._paint_slice is None:
                    view.display = True
                    self._release_painted_tail_for_view(view)
                else:
                    if not self._group_views:
                        self._group_started = time.monotonic()
                    # The slice end reveals the group with one geometry pass (THQ-D6).
                    self._group_views.append(view)
            if self._seek_publication is not None and self._seek_publication.published:
                await self._paint_checkpoint()
            return view
        except asyncio.CancelledError:
            raise
        except CapacityError:
            _log.debug("History replacement admission preserves visible views", exc_info=True)
            self._capacity()
            return None
        except Exception:
            from ..services.transcript import _redacted_traceback
            # il-ex-1-exempt: The redacted exception tuple retains the full traceback.
            _log.error("History candidate preparation failed", exc_info=_redacted_traceback())
            self._failed = True
            self.top.update(HISTORY_UNAVAILABLE_TEXT)
            return None
        finally:
            if view is None or self.views.get(entry_id) is not view:
                charges = tuple(value for value in (charge, retained) if value is not None)
                if view is not None:
                    self.pending_retirements.append([(view, charges)])
                    await self.retire_pending()
                else:
                    for value in charges:
                        value.release()
                if retained is None and body_charge is not None:
                    body_charge.release()

    async def _replace_region(self, old, candidate, charges, host, header, valid):
        """Mount hidden archive values, commit once, then retire saved old identities."""
        from .replay import historical_factory, projected_widget_count
        from ..tool_panel import ToolPanel
        from ..sub_agent_panel import SubAgentPanel
        descriptor = candidate.descriptor
        entry_id = descriptor["entry_id"]
        navigation = self._navigation_id
        previous = [(key, view, self.reservations[key]) for key, view in self.views.items()
                    if view is old or old in view.ancestors]
        if self._pinned(old) or any(isinstance(node, (ToolPanel, SubAgentPanel)) for node in old.walk_children()):
            self._capacity()
            return None
        prepared = [(entry_id, candidate, charges)]
        parents = {old: candidate}
        committed = False
        candidate.display = False
        try:
            if not candidate.is_attached:
                await self._mount_ordered(host, candidate, descriptor)
            if not candidate.collapsed:
                for key, view, _old_charges in previous:
                    if view is old:
                        continue
                    body_charge = self.ledger.reserve("history-body:" + key,
                        sum(encoded_size(segment) for segment in view.segments) * 3, metadata=1)
                    try:
                        widget_charge = self.ledger.reserve("history-widgets:" + key,
                            encoded_size(view.descriptor), widgets=projected_widget_count(
                                view.descriptor, view.segments, header=view.header,
                                collapsed=view.collapsed, unavailable=view.unavailable, controller=self))
                    except BaseException:
                        body_charge.release()
                        raise
                    try:
                        child = historical_factory(dict(view.descriptor), view.segments, header=view.header,
                            collapsed=view.collapsed, unavailable=view.unavailable, controller=self, staged=True)
                    except BaseException:
                        widget_charge.release()
                        body_charge.release()
                        raise
                    prepared.append((key, child, (widget_charge, body_charge)))
                    parents[view] = child
                    await self._mount_ordered(parents[view.parent], child, child.descriptor)
            for key, view, _charges in prepared:
                def read_current(limit):
                    store = self.service.store
                    session = view.descriptor.get("source_session_id", store.session_id)
                    return Page((store.lookup_entry(session, key),))
                current, check_charge = await self._read(read_current, metadata=1)
                try:
                    latest = current.records[0]
                    if latest is None or latest["current_revision"] != view.descriptor["current_revision"]:
                        self.pending = True
                        return None
                finally:
                    check_charge.release()
            record = self._reading_anchor
            if record is not None and record[1]() and not self._requested_anchor and not self._live_request and self.segment_target is None:
                reading = record[0]
                if self._contains_source_anchor(old, reading) and not self._contains_source_anchor(candidate, reading):
                    self._failed = True
                    self.top.update(HISTORY_UNAVAILABLE_TEXT)
                    return None
            presentation = self._presentation()
            if (not valid() or navigation != self._navigation_id or not host.is_attached
                    or self.views.get(entry_id) is not old or self.host_for(descriptor) != (host, header)
                    or self._renderer_owned(descriptor, host) or self._pinned(old)
                    or any(not view.is_attached for _key, view, _charge in prepared)
                    or any(presentation is not None and not presentation.eligible(view.descriptor, view.segments)
                           for _key, view, _charge in prepared)):
                return None
            if not await self._prepare_target_publication(candidate, valid):
                return None
            if (not valid() or self.views.get(entry_id) is not old or self._pinned(old)
                    or self.host_for(descriptor) != (host, header) or self._renderer_owned(descriptor, host)
                    or any(not view.is_attached for _key, view, _charge in prepared)):
                return None
            self._commit_target_publication(valid)
            # No await is permitted between publishing ownership and recording retirement.
            with self._geometry_update(old, candidate):
                for key, _view, _charges in previous:
                    self.views.pop(key)
                    self.reservations.pop(key)
                for key, view, owned in prepared:
                    view.activate()
                    self.views[key] = view
                    self.reservations[key] = owned
                candidate.display = True
                old.display = False
                self.views = OrderedDict(sorted(self.views.items(), key=lambda item: item[1].descriptor["entry_seq"]))
                cache_key = (entry_id, old.descriptor["current_revision"],
                             old.segments[0]["segment_seq"] if old.segments else 0)
                if (len(previous) == 1 and old.parent is self.panel and not candidate.collapsed
                        and old.descriptor["current_revision"] == descriptor["current_revision"]
                        and cache_key not in self.cached_views):
                    self.cached_views[cache_key] = old
                    self.cached_reservations[cache_key] = previous[0][2]
                else:
                    self.pending_retirements.append([(view, owned) for _key, view, owned in reversed(previous)])
                committed = True
                for _key, view, _owned in prepared:
                    self._release_painted_tail_for_view(view)
            if self._seek_publication is not None and self._seek_publication.published:
                await self._paint_checkpoint()
            while len(self.cached_views) > self.policy.page_entries:
                key, expired = self._pop_cached_view()
                self.pending_retirements.append([(expired, self.cached_reservations.pop(key))])
            await self.retire_pending()
            return candidate
        finally:
            if not committed:
                children = [(view, owned) for _key, view, owned in reversed(prepared[1:])]
                if children:
                    self.pending_retirements.append(children)
                    await self.retire_pending()

    async def _release_optional(self, exclude=None):
        """Shrink optional overscan before rejecting mandatory visible content."""
        eligible_cache = [(key, view) for key, view in self.cached_views.items()
                          if not self._retained(view) and not self._pinned(view)]
        if eligible_cache:
            anchor_view = self._anchor_view(self.anchor)
            if anchor_view is None:
                anchor_view = next(iter(self.views.values()), None)
            sequence = anchor_view.descriptor["entry_seq"] if anchor_view is not None else 0
            segment = self.anchor.segment_key or 0 if self.anchor is not None else 0
            key, view = min(eligible_cache, key=lambda item: (
                -abs(item[1].descriptor["entry_seq"] - sequence),
                -abs(item[0][2] - segment), item[1].descriptor["entry_seq"]))
            self.cached_views.pop(key)
            await self._dispose(view, self.cached_reservations.pop(key))
            return True
        midpoint = (self.panel.content_region.y + self.panel.content_region.bottom) / 2
        candidates = [view for entry_id, view in self.views.items()
                      if entry_id != exclude and entry_id not in self._preparing_entries
                      and not self._visible(view) and not self._retained(view) and not self._pinned(view)]
        if not candidates:
            return False
        view = min(candidates, key=lambda candidate: (-abs(candidate.region.y - midpoint), candidate.descriptor["entry_seq"]))
        await self._drop(self.entry_key(view.descriptor))
        return True

    def _visible(self, view):
        return (view.region.bottom > self.panel.content_region.y
                and view.region.y < self.panel.content_region.bottom)

    async def evict_caches(self):
        """Release resident target pages for a cold bounded-read measurement."""
        self._clear_geometry_hints()
        self._clear_slot_tables(rebuild=True)
        for key, view in tuple(self.cached_views.items()):
            await self._dispose(view, self.cached_reservations.pop(key))
        self.cached_views.clear()
        for entry_id in tuple(self.views):
            await self._drop(entry_id)
        for charge in self.height_reservations.values():
            charge.release()
        self.height_reservations.clear()

    async def prune_offscreen(self):
        """Detach acknowledged archived shells without touching live producers."""
        detach = getattr(self.service, "detach_view", None)
        if detach is None:
            return
        top, bottom = self.panel.content_region.y, self.panel.content_region.bottom
        distance = self.panel.size.height * self.policy.unload_viewports
        for child in tuple(self.panel.children):
            if self._retained(child):
                continue
            if child in self.views.values() or not getattr(child, "_history_entries", {}):
                continue
            if child.region.bottom >= top - distance and child.region.y <= bottom + distance:
                continue
            if not self.service.unloadable(child):
                continue
            # Release nested archive views before their live shell unmounts.
            # Otherwise views retains detached children as later mount anchors.
            owned = [entry_id for entry_id, view in self.views.items()
                     if child in view.ancestors]
            if any(self._pinned(self.views[entry_id]) for entry_id in owned):
                continue
            for entry_id in owned:
                await self._drop(entry_id)
            with self._geometry_update(child):
                child.display = False
            for entry_id in tuple(child._history_entries):
                result = detach(entry_id)
                if inspect.isawaitable(result):
                    await result
            turn = getattr(child, "_history_turn_id", None)
            if not child.is_attached:
                self.turn_hosts.pop(turn, None)
            await asyncio.sleep(0)

    def _begin_navigation(self, request_valid=None):
        """Order navigation before asynchronous archive lookups can finish."""
        self._navigation_id += 1
        navigation_id, generation = self._navigation_id, self.service.generation
        return lambda: (not self.closed and navigation_id == self._navigation_id
                        and generation == self.service.generation
                        and (request_valid is None or request_valid()))

    async def load_page(self, direction):
        valid = self._begin_navigation()
        self.capture_anchor()
        self._end_cursor = None
        if getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned":
            self.panel.scroll_state = type(self.panel.scroll_state)("anchored")
        if self.views:
            boundary = next(iter(self.views.values())) if direction == "backward" else next(reversed(self.views.values()))
            segments = boundary.segments
            if segments:
                position = min(s["segment_seq"] for s in segments) if direction == "backward" else max(s["segment_seq"] for s in segments) + 1
                if direction == "forward" or position > 0:
                    self.cursor = boundary.descriptor["entry_seq"] - 1
                    self.direction = "forward"
                    self.selected_descriptor = boundary.descriptor
                    self.segment_target = (boundary.descriptor["entry_id"], position, direction)
                else:
                    self.cursor = boundary.descriptor["entry_seq"]
                    self.direction = direction
            else:
                self.cursor = boundary.descriptor["entry_seq"]
                self.direction = direction
            if direction == "forward" and self._extent:
                # A short last page would replace the rows above the boundary with the placeholder.
                # The row budget retains about as many entries as the current page holds.
                clamp = max(0, self._extent["last_seq"] - min(self._page_limit(), len(self.views)))
                if clamp < self.cursor:
                    # This page ends at the newest entry. Its row budget must keep that end.
                    self.cursor = self._end_cursor = clamp
        else:
            self.cursor, self.direction = None, direction
        self.at_live_edge = False
        await self._replace_request(valid)

    async def return_to_live_edge(self):
        """Load the latest archive window for explicit follow resume."""
        valid = self._begin_navigation()
        self.cursor, self.direction = None, "backward"
        self.segment_target = None
        self.anchor = None
        self._requested_anchor = False
        # The reader asked for the newest page. Do not keep the page around the old position.
        self._live_request = True
        await self._replace_request(valid)

    async def load_segment_page(self, entry_id, position, direction):
        """Move one entry's bounded body page without replacing its live shell."""
        valid = self._begin_navigation()
        descriptor = self.views[entry_id].descriptor
        self.selected_descriptor = descriptor
        self.cursor, self.direction = descriptor["entry_seq"] - 1, "forward"
        self.segment_target = (descriptor['entry_id'], position, direction)
        await self._replace_request(valid)

    async def _replace_request(self, request_valid=None, *, publication=None):
        self.request_id += 1
        if self.task is not None and not self.task.done() and self.task is not asyncio.current_task():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                _log.debug("History fallback preserves the current view", exc_info=True)
                # Obsolete result was released by the worker acknowledgment path.
                pass
        if request_valid is not None and not request_valid():
            return
        self._navigation_guard = request_valid
        self.schedule()
        if publication is not None:
            publication.task = self.task
        if self.task is not asyncio.current_task():
            try:
                await asyncio.shield(self.task)
            except asyncio.CancelledError:
                if self.closed or asyncio.current_task().cancelling():
                    raise
                # A newer navigation request owns the replacement window.
                return

    def freeze_locator(self, locator):
        """Retain only bounded identities and immutable range endpoints."""
        frozen = {key: locator[key] for key in ("entry_id", "revision", "source_id", "source_offset", "segment", "source_session_id") if key in locator}
        if encoded_size(frozen) > self.policy.descriptor_metadata_bytes:
            raise CapacityError(CAPACITY_TEXT)
        return frozen

    async def load_locator_page(self, direction, locator=None):
        """Receive manual page events with a frozen archive range cursor."""
        self.last_navigation_event = ("page", direction)
        if locator is None:
            return await self.load_page(direction)
        frozen = self.freeze_locator(locator)
        charge = self.ledger.reserve("history-page-event", encoded_size(frozen), metadata=1)
        try:
            return await self.seek(frozen["entry_id"], revision=frozen.get("revision"),
                                   source_id=frozen.get("source_id"), byte_offset=frozen.get("source_offset", 0),
                                   source_session_id=frozen.get("source_session_id"), segment_key=frozen.get("segment"))
        finally:
            charge.release()

    async def scroll_to_locator(self, locator):
        """Resolve a user scrollbar range cursor through the bounded source loader."""
        self.last_navigation_event = ("scroll", None)
        frozen = self.freeze_locator(locator)
        charge = self.ledger.reserve("history-scroll-event", encoded_size(frozen), metadata=1)
        try:
            loaded = await self.seek(frozen["entry_id"], revision=frozen.get("revision"),
                                     source_id=frozen.get("source_id"), byte_offset=frozen.get("source_offset", 0),
                                   source_session_id=frozen.get("source_session_id"), segment_key=frozen.get("segment"))
            self.panel.scroll_state = type(self.panel.scroll_state)("anchored")
            return loaded
        finally:
            charge.release()

    async def seek(self, entry_id, revision=None, source_id=None, byte_offset=0, *,
                   source_session_id=None, segment_key=None, request_valid=None):
        explicit = request_valid is not None
        guard = self._begin_navigation(request_valid)
        publication = _SeekPublication(self, guard)
        self._seek_publication = publication
        try:
            return await self._seek(entry_id, revision, source_id, byte_offset,
                source_session_id=source_session_id, segment_key=segment_key,
                request_valid=publication.valid, publication=publication, explicit=explicit)
        except asyncio.CancelledError:
            raise
        except CapacityError:
            _log.debug("Seek admission preserves the viewport", exc_info=True)
            self._capacity()
            return False
        except Exception:
            from ..services.transcript import _redacted_traceback
            # il-ex-1-exempt: The redacted exception tuple retains the full traceback.
            _log.error("History seek failed", exc_info=_redacted_traceback())
            self._failed = True
            return False
        finally:
            if not publication.published:
                # Invalidate synchronously before shielded reconcile can resume.
                publication.active = False
            cleanup = asyncio.create_task(self._finish_seek(publication))
            cancelled = False
            while not cleanup.done():
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    # Repeated cancellation must wait for charged candidate cleanup.
                    _log.debug("Seek cancellation waits for retirement", exc_info=True)
                    cancelled = True
            cleanup.result()
            if cancelled:
                raise asyncio.CancelledError

    async def _finish_seek(self, publication):
        """Terminate shielded request work before restoring or releasing retention."""
        try:
            if publication.published:
                return
            publication.active = False
            task = publication.task
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    # The obsolete pass has acknowledged its shielded cleanup.
                    _log.debug("Failed seek task retired", exc_info=True)
            if self._shielded_cleanups:
                await asyncio.gather(*self._shielded_cleanups)
            await self.retire_pending()
            if not publication.current():
                return
            for name, value in publication.saved.items():
                setattr(self, name, value)
            self.anchor = publication.anchor
            self.pending = self._refill_pending = False
            self._navigation_guard = None
            panel = self.panel
            unchanged = (self._user_scroll_rows == publication.user_rows
                         and getattr(panel, "_follow_generation", None) == publication.follow
                         and getattr(panel, "_user_scroll_token", None) is publication.scroll_token)
            if unchanged:
                panel.scroll_state = publication.scroll_state
            await self.restore_anchor(publication.anchor, request_valid=publication.current,
                user_rows=publication.user_rows, paint=False,
                follow=publication.follow if unchanged else None)
            if (publication.current() and panel.app.focused is publication.focus
                    and publication.focus is not None and publication.focus.is_attached):
                publication.focus.focus(scroll_visible=False)
        finally:
            if self._seek_publication is publication:
                self._seek_publication = None

    async def _seek(self, entry_id, revision=None, source_id=None, byte_offset=0, *,
                   source_session_id=None, segment_key=None, request_valid=None,
                   publication=None, explicit=False):
        generation = self.service.generation
        if explicit:
            self._scroll_request = None
            if self._navigation_task is not None and self._navigation_task is not asyncio.current_task() and not self._navigation_task.done():
                self._navigation_task.cancel()
                try:
                    await self._navigation_task
                except asyncio.CancelledError:
                    # An explicit reveal supersedes automatic spacer navigation.
                    _log.debug('Automatic history navigation canceled',exc_info=True)
        if not await self.prepare_archive(lambda: (not self.closed and generation == self.service.generation
                                                  and (request_valid is None or request_valid()))):
            return False
        lookup_charge = self.ledger.reserve("history-locator", self.policy.descriptor_metadata_bytes, metadata=1)
        try:
            if source_session_id is not None or revision is not None:
                latest = await _worker(self.service.store.lookup_entry, self.service.store.session_id,
                                                entry_id, source_session_id=source_session_id, revision=revision)
            else:
                latest = await _worker(self.service.store.lookup_entry, self.service.store.session_id, entry_id)
        finally:
            lookup_charge.release()
        if latest is None or self.closed or generation != self.service.generation or (request_valid and not request_valid()):
            return False
        revision = latest["current_revision"] if revision is None else revision
        self.selected_descriptor = latest
        view_key = self.entry_key(latest)
        anchor_session = latest.get('source_session_id') if isinstance(view_key, tuple) else None
        store = self.service.store
        if latest.get('source_session_id') != store.session_id and hasattr(store, 'for_session'):
            store = store.for_session(latest['source_session_id'])
        nearest_segment = None
        nearest_resolved = False
        for key, cached in tuple(self.cached_views.items()):
            if key[0] != entry_id or (revision is not None and key[1] != revision):
                continue
            host, header = self.host_for(latest)
            collapsed = self.local_collapse.get(entry_id, bool(latest["metadata"].get("user_collapse_override")))
            if (cached.descriptor["metadata"] != latest["metadata"] or collapsed != cached.collapsed
                    or cached.parent is not host or cached.header != header or collapsed or cached.unavailable):
                self.cached_views.pop(key)
                await self._dispose(cached, self.cached_reservations.pop(key))
                continue
            current = self.views.get(entry_id)
            if current is not None and self._pinned(current):
                self._capacity()
                return False
            if source_id is not None and not any(
                    reference["source_id"] == source_id
                    and reference["start_byte"] <= byte_offset < reference["end_byte"]
                    for segment in cached.segments for reference in segment.get("source_ranges", ())):
                if not nearest_resolved:
                    charge = self.ledger.reserve("history-locator", self.policy.descriptor_metadata_bytes, metadata=1)
                    try:
                        nearest_segment = await _worker(store.locate_segment,
                            entry_id, revision, source_id, byte_offset)
                        nearest_resolved = True
                    finally:
                        charge.release()
                    if not request_valid():
                        return False
                if (self.cached_views.get(key) is not cached or nearest_segment is None
                        or not any(segment["segment_seq"] == nearest_segment for segment in cached.segments)):
                    continue
            # Cached pages keep their original charges and immutable revision.
            self.request_id += 1
            if self.task is not None and not self.task.done():
                self.task.cancel()
                try:
                    await self.task
                except asyncio.CancelledError:
                    _log.debug("History fallback preserves the current view", exc_info=True)
                    # The obsolete reader releases its reservation before returning.
                    pass
            if not request_valid():
                return False
            self.cached_views.pop(key)
            charges = self.cached_reservations.pop(key)
            # Cached reveal keeps its existing transaction and introduces no checkpoint.
            publication.published = True
            for current in tuple(self.views):
                await self._drop(current, cache=True)
            cached.display = True
            self.views[entry_id] = cached
            self.reservations[entry_id] = charges
            self.cursor, self.direction = cached.descriptor["entry_seq"] - 1, "forward"
            self.segment_target = None
            self.at_live_edge = False
            sequence = cached.descriptor["entry_seq"]
            extent = self._extent or dict(first_seq=sequence, last_seq=sequence, entries=1, logical_rows=1)
            average = max(1, extent["logical_rows"] // max(1, extent["entries"]))
            self.top.set_range(extent["first_seq"] if sequence > extent["first_seq"] else None,
                               sequence - 1, (sequence - extent["first_seq"]) * average)
            self.bottom.set_range(sequence + 1 if sequence < extent["last_seq"] else None,
                                  extent["last_seq"], (extent["last_seq"] - sequence) * average)
            self.anchor = LogicalAnchor(entry_id, source_id, byte_offset, key[2] if source_id else segment_key,
                                        source_session_id=anchor_session)
            self.panel.scroll_state = type(self.panel.scroll_state)("jumped")
            self._order_children(cached.parent)
            await self.restore_anchor(self.anchor, request_valid=request_valid)
            if request_valid():
                cached._history_navigation_id = self._navigation_id
            return request_valid()
        charge = self.ledger.reserve("history-locator", self.policy.descriptor_metadata_bytes, metadata=1)
        try:
            descriptor = latest
            if descriptor is None or self.closed or generation != self.service.generation:
                return False
            revision = descriptor["current_revision"] if revision is None else revision
            position = segment_key if segment_key is not None else 0
            if source_id is not None:
                position = nearest_segment if nearest_resolved else await _worker(
                    store.locate_segment, entry_id, revision, source_id, byte_offset)
                if position is None:
                    return False
            if self.closed or generation != self.service.generation or (request_valid and not request_valid()):
                return False
            self.anchor = LogicalAnchor(entry_id, source_id, byte_offset, position if source_id else segment_key,
                                        source_session_id=anchor_session)
            self._requested_anchor = True
            self.panel.scroll_state = type(self.panel.scroll_state)("jumped")
            self.cursor, self.direction = descriptor["entry_seq"] - 1, "forward"
            self.segment_target = (entry_id, position)
        finally:
            charge.release()
        try:
            await self._replace_request(request_valid, publication=publication)
            loaded = request_valid() and publication.published and view_key in self.views
            if loaded:
                self.views[view_key]._history_navigation_id = self._navigation_id
            return loaded
        finally:
            if self._navigation_guard is request_valid and request_valid():
                self._navigation_guard = None

    def scroll_changed(self, old_y, new_y):
        if self.closed or self.authored_scroll:
            return
        self._user_scroll_rows += new_y - old_y
        if self._follows_reader():
            # The page follows the reader. Regions are stale until the next refresh, so decide there.
            self._refill_soon()
            return
        if self.views and self.top.start is not None and new_y < old_y and self.top.region.bottom >= self.panel.content_region.y:
            self._queue_scroll(self._spacer_target(self.top, "backward"))
        elif self.views and self.bottom.start is not None and new_y > old_y and self.bottom.region.y <= self.panel.content_region.bottom and not self.at_live_edge:
            self._queue_scroll(self._spacer_target(self.bottom, "forward"))

    def _refill_soon(self, after_pass=False):
        if not self._refill_pending and not self.closed:
            self._refill_pending = True
            self.panel.call_after_refresh(self._refill_near_edge, after_pass)

    def _refill_near_edge(self, after_pass=False):
        """Load the next rows before a reader reaches the end of the mounted rows."""
        self._refill_pending = False
        pinned = getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned"
        if self.closed or pinned or not self._follows_reader() or not self.views:
            return
        if after_pass and (self._failed or self._capacity_hit):
            # A pass that could not load must not start the next one. A user scroll still can.
            return
        top, bottom = self.panel.content_region.y, self.panel.content_region.bottom
        margin = max(1, self.panel.size.height)
        paged = [view for entry_id, view in self.views.items() if entry_id in self._ranged] or list(self.views.values())
        for spacer, direction, near, depth in (
                (self.top, "backward", paged[0].region.y > top - margin, self.top.region.bottom - top),
                (self.bottom, "forward", paged[-1].region.bottom < bottom + margin, bottom - self.bottom.region.y)):
            if spacer.start is None or not near:
                continue
            if depth > margin:
                # The viewport is far inside the unloaded range. Seek to the matching entry.
                self._queue_scroll(self._spacer_target(spacer, direction))
            elif self.task is None or self.task.done():
                self.schedule()
            else:
                # The running pass captured an older position. Check again after it.
                self.pending = True
            return

    def _spacer_target(self, spacer, direction):
        if spacer.start is None or spacer.end is None or spacer.aggregate_height < 1:
            return direction
        distance = self.panel.content_region.y - spacer.region.y
        if distance <= 0 or distance >= spacer.aggregate_height:
            return direction
        if self.slot_table is not None and not self._slot_evicted:
            return ('sequence', self.slot_table.sequence_at(spacer.start, spacer.end, distance))
        ratio = distance / spacer.aggregate_height
        sequence = spacer.start + int(ratio * (spacer.end - spacer.start))
        return ("sequence", sequence)

    async def seek_sequence(self, sequence):
        valid = self._begin_navigation()
        page, charge = await self._read(self.service.store.page_entries,
            self.service.store.session_id, max(0, sequence - 1), "forward", 1, metadata=1)
        try:
            entry_id = page.records[0]["entry_id"] if page.records else None
        finally:
            charge.release()
        return await self.seek(entry_id) if entry_id and valid() else False

    def _queue_scroll(self, direction):
        self._scroll_direction = direction
        if self._navigation_task is None or self._navigation_task.done():
            self._navigation_task = asyncio.create_task(self._scroll_navigation())

    async def _scroll_navigation(self):
        try:
            while self._scroll_direction is not None and not self.closed:
                direction, self._scroll_direction = self._scroll_direction, None
                if getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned":
                    # User movement leaves the pane unpinned when it queues. A rejoin replaced it (EAF-1 Step 2).
                    continue
                if isinstance(direction, tuple):
                    await self.seek_sequence(direction[1])
                else:
                    await self.load_page(direction)
        except asyncio.CancelledError:
            raise
        except Exception:
            _log.exception("History scroll navigation failed")
            self.top.update(HISTORY_UNAVAILABLE_TEXT)

    def close(self):
        self.closed = True
        self._clear_geometry_hints()
        self._clear_slot_tables()
        self.reasoning.close()
        if self.pending_retirements and (self._retirement_task is None or self._retirement_task.done()):
            self._retirement_task = asyncio.create_task(self.retire_pending())
        if self.presentation is not None:
            self.presentation.close()
            self.presentation = None
        self.selected_descriptor = None
        self._navigation_guard = None
        if self._navigation_task is not None:
            self._navigation_task.cancel()
        if self.task is not None:
            self.task.cancel()
        for reservations in self.reservations.values():
            for reservation in reservations:
                reservation.release()
        self.reservations.clear()
        for reservations in self.cached_reservations.values():
            for reservation in reservations:
                reservation.release()
        self.cached_reservations.clear()
        for view in (*self.views.values(), *self.cached_views.values()):
            for child in (view, *tuple(view.walk_children())):
                child._styles_cache.clear()
                release_rows = getattr(child, "release_history_rows", None)
                if release_rows is not None:
                    release_rows()
        self.views.clear()
        self.cached_views.clear()
        self._tail_sources.clear()
        self._tail_held.clear()
        self._tail_metadata.release()
        if self.tail.is_attached:
            self.tail.remove()
        if self._tail_reservation is not None:
            self._tail_reservation.release()
            self._tail_reservation = None
        self.body_hosts.clear()
        self.turn_hosts.clear()
        self.local_collapse.clear()
        self._body_composed.clear()
        self.page_entry_ids.clear()
        self._page_descriptors.clear()
        for shell in self.cold_turns.values():
            shell.remove()
        self.cold_turns.clear()
        for charge in self.cold_reservations.values():
            charge.release()
        self.cold_reservations.clear()
        for charge in self.height_reservations.values():
            charge.release()
        self.height_reservations.clear()
        for control in (self.earlier, self.later):
            if control._locator_reservation is not None:
                control._locator_reservation.release()
                control.locator = None
        if self._controls_reservation is not None:
            self._controls_reservation.release()
        if self._extent_reservation is not None:
            self._extent_reservation.release()
