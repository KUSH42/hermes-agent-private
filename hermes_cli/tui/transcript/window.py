"""Paged archive residency with reservations and latest-request reconciliation."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import inspect
import logging
import time
import weakref

from textual.widgets import Button, Static
from textual.strip import Strip

from .anchor import LogicalAnchor, resolve_anchor, row_offsets, source_offset_at
from .policy import encoded_size
from .resources import HISTORY_UNAVAILABLE_TEXT, CapacityError, CAPACITY_TEXT
from .store import SegmentCursor, Page
from .copy import _worker
from .live import resolve_body

_log = logging.getLogger(__name__)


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
        self.update(HISTORY_UNAVAILABLE_TEXT if failed else "")

    def render_line(self, y):
        if y == 0 and self.failed:
            from rich.segment import Segment
            return Strip([Segment(HISTORY_UNAVAILABLE_TEXT, self.rich_style)]).adjust_cell_length(self.size.width)
        return Strip.blank(self.size.width, self.rich_style)

    async def on_click(self, event):
        event.stop()
        await self.parent.history_window.load_page(self.direction)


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


class TranscriptWindowController:
    """Keep a bounded descriptor page and independently loadable body ranges."""

    def __init__(self, panel, service):
        self.panel, self.service = panel, service
        self.policy, self.ledger = service.store.policy, service.ledger
        self.views = OrderedDict()
        self.reservations = {}
        self.cached_views = OrderedDict()
        self.cached_reservations = {}
        self.height_pages = OrderedDict()
        self.height_reservations = {}
        self.body_hosts = {}
        self.turn_hosts = {}
        self.cold_turns = {}
        self.cold_reservations = {}
        self.local_collapse = {}
        self.toggle_entry = None
        self._body_composed = set()
        self.page_entry_ids = set()
        self._page_descriptors = {}
        self.top, self.bottom = RangeSpacer("backward"), RangeSpacer("forward")
        self.earlier, self.later = PageControl(self, "backward"), PageControl(self, "forward")
        # Hidden until the first page load shows the controls that have something to load.
        self.earlier.display = self.later.display = False
        self.anchor = None
        self._requested_anchor = False
        self.request_id = 0
        self.cursor = None
        self.direction = "backward"
        self.segment_target = None
        self.selected_descriptor = None
        self._navigation_guard = None
        self.task = None
        self.pending = False
        self.closed = False
        self.authored_scroll = False
        self.at_live_edge = True
        self._ready = False
        self._failed = False
        self._capacity_hit = False
        self._extent = None
        self._extent_reservation = None
        self._controls_reservation = None
        self._navigation_task = None
        self._scroll_direction = None
        self.last_navigation_event = None

    async def start(self):
        if self._ready or self.closed:
            return
        self._controls_reservation = self.ledger.reserve("history-controls", widgets=4)
        await self.panel.mount(self.earlier, self.top, self.bottom, self.later, before=self.panel._live_anchor())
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

    def host_for(self, descriptor):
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
        if region in self.page_entry_ids and metadata.get("channel") == "reasoning":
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
        value = getattr(child, "descriptor", None)
        if value:
            return value.get("entry_seq")
        keys = [self._page_descriptors[entry]["entry_seq"]
                for entry in getattr(child, "_history_entries", {}) if entry in self._page_descriptors]
        return min(keys) if keys else None

    def _order_children(self, parent):
        """Restore entry order after live mounts acquire their page identities."""
        from .replay import HistoricalEntry, HistoricalSegment

        ordered = sorted(((key, child) for child in parent.children
                          if (key := self._entry_order(child)) is not None), key=lambda item: item[0])
        before = ordered[-1][1] if ordered else None
        for _, child in reversed(ordered[:-1]):
            children = list(parent.children)
            if children.index(child) > children.index(before):
                parent.move_child(child, before=before)
            before = child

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
        sequence = descriptor["entry_seq"]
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
        for child in parent.children:
            key = self._entry_order(child)
            if key is not None and key > sequence:
                await parent.mount(view, before=child)
                break
        else:
            await parent.mount(view, before=getattr(parent, "_response_block", None))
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
        try:
            await self._mount_ordered(self.panel, shell, descriptor)
            if not valid():
                await shell.remove()
                charge.release()
                return
            self.cold_turns[turn] = shell
            self.cold_reservations[turn] = charge
        except BaseException:
            if shell.is_attached:
                await shell.remove()
            charge.release()
            raise

    async def _clean_cold_turns(self):
        for turn, shell in tuple(self.cold_turns.items()):
            if any(shell in view.ancestors for view in self.views.values()):
                continue
            self.cold_turns.pop(turn, None)
            charge = self.cold_reservations.pop(turn, None)
            try:
                await shell.remove()
            finally:
                if charge is not None:
                    charge.release()

    def schedule(self):
        if self.closed:
            return
        self.pending = True
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._run())

    async def _run(self):
        try:
            while self.pending and not self.closed:
                self.pending = False
                if not self._ready:
                    await self.start()
                started = time.monotonic()
                await self.reconcile()
                from ..perf import record_frame_metric
                record_frame_metric('reconciliation_ms', (time.monotonic() - started) * 1000)
        except asyncio.CancelledError:
            raise
        except CapacityError:
            _log.debug("History fallback preserves the current view", exc_info=True)
            self._capacity()
        except Exception:
            _log.exception("History window reconciliation failed")
            self._failed = True
            self.top.update(HISTORY_UNAVAILABLE_TEXT)

    async def _read(self, call, *args, metadata=0):
        """Cancellation holds capacity until the thread releases its result."""
        limit = min(self.policy.read_page_bytes, max(0, self.ledger.available_bytes - self.policy.descriptor_metadata_bytes) // 3)
        while limit < self.policy.descriptor_metadata_bytes and await self._release_optional():
            limit = min(self.policy.read_page_bytes, max(0, self.ledger.available_bytes - self.policy.descriptor_metadata_bytes) // 3)
        if limit < self.policy.descriptor_metadata_bytes:
            raise CapacityError(CAPACITY_TEXT)
        reservation = self.ledger.reserve("history-read", limit * 3, metadata=metadata)
        worker = asyncio.create_task(asyncio.to_thread(call, *args, limit))
        try:
            result = await asyncio.shield(worker)
            retained = sum(encoded_size(record) for record in result.records) * 3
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

    def capture_anchor(self):
        if getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned":
            return self.anchor
        top = self.panel.content_region.y
        width = max(1, self.panel.content_size.width)
        for view in self.views.values():
            if not view.is_mounted or view.region.bottom <= top:
                continue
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
                    self.anchor = LogicalAnchor(view.descriptor["entry_id"], viewport_row=max(0, view.region.y - top))
                else:
                    self.anchor = LogicalAnchor(
                        view.descriptor["entry_id"], source["source_id"] if source else None,
                        raw_offset if source else 0,
                        segment["segment_seq"], subrow, max(0, widget.region.y - top))
                return self.anchor
            self.anchor = LogicalAnchor(view.descriptor["entry_id"], viewport_row=max(0, view.region.y - top))
            return self.anchor
        return self.anchor

    async def restore_anchor(self, anchor, *, mounted_cache=False, request_valid=None):
        if self.closed:
            return
        if mounted_cache:
            # A cached tree needs layout, but does not need an intermediate paint.
            self.panel.screen._refresh_layout()
        else:
            ready = asyncio.Event()
            self.panel.call_after_refresh(ready.set)
            await ready.wait()
        if request_valid is not None and not request_valid():
            return
        previous_authored_scroll = self.authored_scroll
        self.authored_scroll = True
        try:
            if getattr(self.panel.scroll_state, "value", self.panel.scroll_state) == "pinned":
                if self.at_live_edge:
                    self.panel.scroll_end_if_pinned(animate=False)
                return
            if anchor is None:
                return
            view = self.views.get(anchor.entry_id)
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
            self.panel.scroll_to(y=max(0, min(self.panel.max_scroll_y, y)), animate=False, immediate=True)
            painted = asyncio.Event()
            self.panel.call_after_refresh(painted.set)
            self.panel.refresh(layout=True)
            await painted.wait()
        finally:
            self.authored_scroll = previous_authored_scroll

    async def _dispose(self, view, reservations):
        for child in (view, *tuple(view.walk_children())):
            # Textual caches StylesCache instances globally; clear their row payloads.
            child._styles_cache.clear()
        await view.remove()
        for reservation in reservations:
            reservation.release()
        view.segments = ()
        view.descriptor = {}

    async def _drop(self, entry_id, *, cache=False):
        if entry_id not in self.views:
            return True
        if self._pinned(self.views[entry_id]):
            return False
        region = self.views[entry_id]
        owned = [key for key, view in self.views.items() if region in view.ancestors]
        if any(self._pinned(self.views[key]) for key in owned):
            return False
        for key in owned:
            await self._drop(key)
        view = self.views.pop(entry_id)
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
                expired, cached = self.cached_views.popitem(last=False)
                await self._dispose(cached, self.cached_reservations.pop(expired))
        else:
            await self._dispose(view, reservations)
        await self._clean_cold_turns()
        return True

    def _pinned(self, view):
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
        return min(self.policy.page_entries, max(1, self.policy.metadata_cache_entries // 3))

    async def reconcile(self):
        self._capacity_hit = False
        generation, request = self.service.generation, self.request_id
        session_id = self.service.store.session_id
        request_valid = self._navigation_guard
        valid = lambda: (not self.closed and generation == self.service.generation
                         and session_id == self.service.store.session_id and request == self.request_id
                         and (not request_valid or request_valid()))
        anchor = self.anchor if self._requested_anchor else self.capture_anchor()
        entries_limit = self._page_limit()
        page, descriptors_charge = await self._read(
            self.service.store.page_entries, self.service.store.session_id, self.cursor,
            self.direction, entries_limit, metadata=entries_limit)
        try:
            self.authored_scroll = True
            if self.closed or generation != self.service.generation or request != self.request_id or (request_valid and not request_valid()):
                return
            if page.status != "ok":
                self._failed = True
                self.top.update(HISTORY_UNAVAILABLE_TEXT)
                return
            descriptors = sorted(page.records, key=lambda value: value["entry_seq"])
            selected = self.selected_descriptor
            if selected is not None:
                descriptors = [selected if item['entry_id'] == selected['entry_id'] else item for item in descriptors]
                if self._requested_anchor:
                    descriptors = [selected]
            self._page_descriptors = {item["entry_id"]: item for item in descriptors}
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
                self._extent = await asyncio.to_thread(self.service.store.history_extent)
            # A live shell can disappear while a projection waits for a frame.
            # Detached bodies must reload even when their revision is unchanged.
            for entry_id in tuple(self.views):
                if entry_id in self.views and not self.views[entry_id].is_attached:
                    await self._drop(entry_id)
            await self.prune_offscreen()
            keep = {value["entry_id"] for value in descriptors}
            # Release old bodies before allocating replacements. Spacers retain identity.
            started = time.monotonic()
            for entry_id in tuple(self.views):
                if entry_id in self.views and entry_id not in keep and not self._visible(self.views[entry_id]):
                    await self._drop(entry_id, cache=True)
                    if (time.monotonic() - started) * 1000 >= self.policy.reconcile_slice_ms:
                        await asyncio.sleep(0)
                        started = time.monotonic()
            needed_rows = max(1, self.panel.size.height) * (1 + 2 * self.policy.overscan_viewports)
            ordered = descriptors if self.direction == "forward" else list(reversed(descriptors))
            # Prepare in-page reasoning roots before their children in either direction.
            roots = [item for item in ordered if item["kind"] == "reasoning"]
            ordered = roots + [item for item in ordered if item["kind"] != "reasoning"]
            retained_rows = 0
            self._failed = False
            from .replay import is_empty_prose
            for descriptor in ordered:
                entry_id, revision = descriptor["entry_id"], descriptor["current_revision"]
                if not valid():
                    return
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
                if retained_rows >= needed_rows:
                    if entry_id in self.views:
                        await self._drop(entry_id)
                    continue
                old = self.views.get(entry_id)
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
                if old is not None and old.descriptor["current_revision"] == revision and old.descriptor["metadata"] == descriptor["metadata"] and self.segment_target is None and old.parent is host and old.header == header and old.collapsed == collapsed and not old.unavailable:
                    retained_rows += sum(value["logical_rows"] for value in old.segments) + 1
                    continue
                target = self.segment_target
                cursor = SegmentCursor(entry_id, revision, target[1]) if target and target[0] == entry_id else None
                direction = (target[2] if len(target) > 2 else "forward") if cursor else self.direction
                cache_key = (entry_id, revision, cursor.position if cursor else 0)
                cached = self.cached_views.pop(cache_key, None) if direction == "forward" else None
                if cached is not None and (cached.descriptor["metadata"] != descriptor["metadata"] or cached.collapsed != collapsed or cached.header != header or cached.unavailable):
                    await self._dispose(cached, self.cached_reservations.pop(cache_key))
                    cached = None
                if cached is not None:
                    if old is not None and not await self._drop(entry_id, cache=True):
                        self.cached_views[cache_key] = cached
                        self._capacity()
                        continue
                    await self._prepare_turn(descriptor, valid)
                    host, header = self.host_for(descriptor)
                    if not valid() or host is None or self._renderer_owned(descriptor, host):
                        await self._dispose(cached, self.cached_reservations.pop(cache_key))
                        continue
                    if cached.parent is not host:
                        await self._dispose(cached, self.cached_reservations.pop(cache_key))
                        cached = None
                    else:
                        cached.display = True
                        self.views[entry_id] = cached
                        self.reservations[entry_id] = self.cached_reservations.pop(cache_key)
                        self.views = OrderedDict(sorted(self.views.items(), key=lambda item: item[1].descriptor["entry_seq"]))
                        retained_rows += sum(value["logical_rows"] for value in cached.segments) + 1
                        continue
                try:
                    # The adapter's direction is keyword-only.
                    def read_body(limit):
                        store = self.service.store
                        if descriptor.get('source_session_id') and descriptor['source_session_id'] != store.session_id and hasattr(store, 'for_session'):
                            store = store.for_session(descriptor['source_session_id'])
                        return store.read_segments(entry_id, revision, cursor, limit, direction=direction)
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
                    if self.closed or generation != self.service.generation or request != self.request_id or (request_valid and not request_valid()):
                        return
                    if body_page.status != "ok":
                        self._failed = True
                        self.top.update(HISTORY_UNAVAILABLE_TEXT)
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
                    view = await self._admit_view(descriptor, segments, body_charge, collapsed, unavailable, valid)
                    body_charge = None
                    if view is None:
                        continue
                    self.views[entry_id] = view
                    self.views = OrderedDict(sorted(self.views.items(), key=lambda item: item[1].descriptor["entry_seq"]))
                    retained_rows += rows + 1
                    key = (entry_id, revision, self.panel.size.width,
                           getattr(self.panel.app, "theme", None), collapsed,
                           str(view.view_state.density))
                    if key not in self.height_reservations:
                        while len(self.height_pages) >= entries_limit:
                            expired, _value = self.height_pages.popitem(last=False)
                            self.height_reservations.pop(expired).release()
                        self.height_reservations[key] = self.ledger.reserve("history-height", encoded_size(key) + 32, metadata=1)
                    self.height_pages[key] = (max(1, rows), descriptor["entry_seq"])
                finally:
                    if body_charge is not None:
                        body_charge.release()
                if (time.monotonic() - started) * 1000 >= self.policy.reconcile_slice_ms:
                    await asyncio.sleep(0)
                    started = time.monotonic()
            if any(entry_id in self.views for entry_id in keep):
                for entry_id in tuple(self.views):
                    if entry_id not in keep:
                        await self._drop(entry_id, cache=True)
            self.segment_target = None
            if self.views:
                first, last = next(iter(self.views.values())), next(reversed(self.views.values()))
                first_seq = self._extent["first_seq"] if self._extent else 1
                last_seq = self._extent["last_seq"] if self._extent else last.descriptor["entry_seq"]
                average_rows = max(1, self._extent["logical_rows"] // max(1, self._extent["entries"])) if self._extent else 1
                self.top.set_range(first_seq if first.descriptor["entry_seq"] > first_seq else None, first.descriptor["entry_seq"] - 1,
                                   max(0, first.descriptor["entry_seq"] - first_seq) * average_rows, failed=self._failed)
                tail_more = self.direction == "forward" and page.has_more
                self.at_live_edge = self.cursor is None and self.direction == "backward"
                self.bottom.set_range(last.descriptor["entry_seq"] + 1 if last.descriptor["entry_seq"] < last_seq else None,
                                      last_seq, max(0, last_seq - last.descriptor["entry_seq"]) * average_rows)
                self.earlier.disabled = (first.descriptor["entry_seq"] <= first_seq
                                         and (not first.segments or first.segments[0]["segment_seq"] == 0))
                self.later.disabled = (last.descriptor["entry_seq"] >= last_seq
                                       and (not last.segments or last.segments[-1]["segment_seq"] + 1
                                            >= last.descriptor.get("segment_count", len(last.segments))))
                self.at_live_edge = self.later.disabled
                # A disabled page control has nothing to load; hide it instead of showing a dead button.
                self.earlier.display = not self.earlier.disabled
                self.later.display = not self.later.disabled
            for turn, shell in tuple(self.cold_turns.items()):
                value = next((item["metadata"]["response_header"] for item in descriptors
                              if item.get("turn_id") == turn and "response_header" in item["metadata"]), None)
                try:
                    await shell.set_header(value)
                except Exception:
                    _log.exception("Cold turn header update failed")
            # Live shells mount before the live anchor after the controls start.
            # Keep the trailing range and its control below those messages.
            for parent in {view.parent for view in self.views.values() if view.is_attached}:
                self._order_children(parent)
            self.panel.move_child(self.bottom, before=self.panel._live_anchor())
            self.panel.move_child(self.later, before=self.panel._live_anchor())
            toggled, self.toggle_entry = self.views.get(self.toggle_entry), None
            focused = self.panel.app.focused
            if toggled is not None and (focused is None or (
                    focused.has_class("history-reasoning-toggle") and focused.parent is not toggled)):
                # The rebuild replaced the focused toggle. Keep keyboard focus on its replacement.
                for button in toggled.query(".history-reasoning-toggle"):
                    button.focus(scroll_visible=False)
            await self.restore_anchor(anchor,request_valid=request_valid)
            if self._requested_anchor:
                # A seek mounts its target alone. Fill the rest of its index page around the anchor.
                self.schedule()
            self._requested_anchor = False
            clear = getattr(self.service, "clear_capacity", None)
            if clear is not None and not self._failed and not self._capacity_hit and self.views:
                clear()
        finally:
            self.authored_scroll = False
            descriptors_charge.release()
            keep = self.page_entry_ids
            self.local_collapse = {key: value for key, value in self.local_collapse.items() if key in keep}
            await self._clean_cold_turns()

    async def release_optional_capacity(self):
        """Release one optional range while preserving visible and interaction pins."""
        return await self._release_optional()

    async def _admit_view(self, descriptor, segments, body_charge, collapsed, unavailable, valid):
        """Recheck ownership across admission yields and release unmounted charges."""
        from .replay import historical_factory, projected_widget_count
        entry_id = descriptor["entry_id"]
        charge = retained = view = None
        mounted = False
        try:
            await self._prepare_turn(descriptor, valid)
            if not valid():
                return None
            host, header = self.host_for(descriptor)
            if host is None or self._renderer_owned(descriptor, host):
                self._wait_for_body(descriptor)
                return None
            while True:
                count = projected_widget_count(descriptor, segments, header=header,
                                               collapsed=collapsed, unavailable=unavailable)
                try:
                    charge = self.ledger.reserve("history-widgets:" + entry_id,
                                                 encoded_size(descriptor), widgets=count)
                    break
                except CapacityError:
                    if not await self._release_optional(exclude=entry_id):
                        raise
                    await self._prepare_turn(descriptor, valid)
                    if not valid():
                        return None
                    host, header = self.host_for(descriptor)
                    if host is None or self._renderer_owned(descriptor, host):
                        self._wait_for_body(descriptor)
                        return None
            retained = body_charge.transfer("history-body:" + entry_id)
            def factory():
                return historical_factory(descriptor, segments, header=header, collapsed=collapsed,
                                          unavailable=unavailable, controller=self)
            clock = getattr(getattr(self.service, "app", None), "_anim_clock", None)
            view = factory() if clock is None else await clock.apply_projection(factory, valid=valid)
            if view is None or not valid():
                return None
            if entry_id in self.views and not await self._drop(entry_id, cache=not collapsed):
                self._capacity()
                return None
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
                                                   collapsed=collapsed, unavailable=unavailable))
                view = factory()
            await self._mount_ordered(host, view, descriptor)
            if not valid():
                await view.remove()
                return None
            self.reservations[entry_id] = (charge, retained)
            mounted = True
            return view
        except CapacityError:
            _log.debug("History replacement admission preserves visible views", exc_info=True)
            self._capacity()
            return None
        finally:
            if not mounted:
                if view is not None and view.is_attached:
                    await view.remove()
                if charge is not None:
                    charge.release()
                if retained is not None:
                    retained.release()
                else:
                    body_charge.release()

    async def _release_optional(self, exclude=None):
        """Shrink optional overscan before rejecting mandatory visible content."""
        eligible_cache = [(key, view) for key, view in self.cached_views.items() if not self._pinned(view)]
        if eligible_cache:
            anchor_view = self.views.get(self.anchor.entry_id) if self.anchor is not None else None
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
                      if entry_id != exclude and not self._visible(view) and not self._pinned(view)]
        if not candidates:
            return False
        view = min(candidates, key=lambda candidate: (-abs(candidate.region.y - midpoint), candidate.descriptor["entry_seq"]))
        await self._drop(view.descriptor["entry_id"])
        return True

    def _visible(self, view):
        return (view.region.bottom > self.panel.content_region.y
                and view.region.y < self.panel.content_region.bottom)

    async def evict_caches(self):
        """Release resident target pages for a cold bounded-read measurement."""
        for key, view in tuple(self.cached_views.items()):
            await self._dispose(view, self.cached_reservations.pop(key))
        self.cached_views.clear()
        for entry_id in tuple(self.views):
            await self._drop(entry_id)
        for charge in self.height_reservations.values():
            charge.release()
        self.height_reservations.clear()
        self.height_pages.clear()

    async def prune_offscreen(self):
        """Detach acknowledged archived shells without touching live producers."""
        detach = getattr(self.service, "detach_view", None)
        if detach is None:
            return
        top, bottom = self.panel.content_region.y, self.panel.content_region.bottom
        distance = self.panel.size.height * self.policy.unload_viewports
        for child in tuple(self.panel.children):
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
            for entry_id in tuple(child._history_entries):
                result = detach(entry_id)
                if inspect.isawaitable(result):
                    await result
            turn = getattr(child, "_history_turn_id", None)
            if not child.is_attached:
                self.turn_hosts.pop(turn, None)
            await asyncio.sleep(0)

    async def load_page(self, direction):
        self.capture_anchor()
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
                    self.segment_target = (boundary.descriptor["entry_id"], position, direction)
                else:
                    self.cursor = boundary.descriptor["entry_seq"]
                    self.direction = direction
            else:
                self.cursor = boundary.descriptor["entry_seq"]
                self.direction = direction
            if direction == "forward" and self._extent:
                # A short last page would replace the rows above the boundary with the placeholder.
                self.cursor = max(0, min(self.cursor, self._extent["last_seq"] - self._page_limit()))
        else:
            self.cursor, self.direction = None, direction
        self.at_live_edge = False
        await self._replace_request()

    async def return_to_live_edge(self):
        """Load the latest archive window for explicit follow resume."""
        self.cursor, self.direction = None, "backward"
        self.segment_target = None
        self.anchor = None
        self._requested_anchor = False
        await self._replace_request()

    async def load_segment_page(self, entry_id, position, direction):
        """Move one entry's bounded body page without replacing its live shell."""
        descriptor = self.views[entry_id].descriptor
        self.cursor, self.direction = descriptor["entry_seq"] - 1, "forward"
        self.segment_target = (entry_id, position, direction)
        await self._replace_request()

    async def _replace_request(self):
        self.request_id += 1
        if self.task is not None and not self.task.done() and self.task is not asyncio.current_task():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                _log.debug("History fallback preserves the current view", exc_info=True)
                # Obsolete result was released by the worker acknowledgment path.
                pass
        self.schedule()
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
        generation = self.service.generation
        if request_valid is not None:
            self._scroll_request = None
            if self._navigation_task is not None and self._navigation_task is not asyncio.current_task() and not self._navigation_task.done():
                self._navigation_task.cancel()
                try:
                    await self._navigation_task
                except asyncio.CancelledError:
                    # An explicit reveal supersedes automatic spacer navigation.
                    _log.debug('Automatic history navigation canceled',exc_info=True)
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
                    if self.closed or generation != self.service.generation:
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
            if self.closed or generation != self.service.generation:
                return False
            self.cached_views.pop(key)
            charges = self.cached_reservations.pop(key)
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
            self.anchor = LogicalAnchor(entry_id, source_id, byte_offset, key[2] if source_id else segment_key)
            self.panel.scroll_state = type(self.panel.scroll_state)("jumped")
            self._order_children(cached.parent)
            await self.restore_anchor(self.anchor, mounted_cache=True,request_valid=request_valid)
            return True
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
            self.anchor = LogicalAnchor(entry_id, source_id, byte_offset, position if source_id else segment_key)
            self._requested_anchor = True
            self.panel.scroll_state = type(self.panel.scroll_state)("jumped")
            self.cursor, self.direction = descriptor["entry_seq"] - 1, "forward"
            self.segment_target = (entry_id, position)
        finally:
            charge.release()
        self._navigation_guard = request_valid
        try:
            await self._replace_request()
            return entry_id in self.views
        finally:
            if self._navigation_guard is request_valid:
                self._navigation_guard = None

    def scroll_changed(self, old_y, new_y):
        if self.closed or self.authored_scroll or self.policy.mode != "windowed":
            return
        if self.views and self.top.start is not None and new_y < old_y and self.top.region.bottom >= self.panel.content_region.y:
            self._queue_scroll(self._spacer_target(self.top, "backward"))
        elif self.views and self.bottom.start is not None and new_y > old_y and self.bottom.region.y <= self.panel.content_region.bottom and not self.at_live_edge:
            self._queue_scroll(self._spacer_target(self.bottom, "forward"))

    def _spacer_target(self, spacer, direction):
        if spacer.start is None or spacer.end is None or spacer.aggregate_height < 1:
            return direction
        distance = self.panel.content_region.y - spacer.region.y
        if distance <= 0 or distance >= spacer.aggregate_height:
            return direction
        ratio = distance / spacer.aggregate_height
        sequence = spacer.start + int(ratio * (spacer.end - spacer.start))
        return ("sequence", sequence)

    async def seek_sequence(self, sequence):
        page, charge = await self._read(self.service.store.page_entries,
            self.service.store.session_id, max(0, sequence - 1), "forward", 1, metadata=1)
        try:
            entry_id = page.records[0]["entry_id"] if page.records else None
        finally:
            charge.release()
        return await self.seek(entry_id) if entry_id else False

    def _queue_scroll(self, direction):
        self._scroll_direction = direction
        if self._navigation_task is None or self._navigation_task.done():
            self._navigation_task = asyncio.create_task(self._scroll_navigation())

    async def _scroll_navigation(self):
        try:
            while self._scroll_direction is not None and not self.closed:
                direction, self._scroll_direction = self._scroll_direction, None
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
        self.height_pages.clear()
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
