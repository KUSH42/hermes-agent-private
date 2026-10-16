"""Optional archive reveal; durable capture and parsed revisions remain independent.

The window controller owns this state (SEA-1). Tail snapshots from
``TranscriptService._publish_tail`` are the watermarks: the projected offset
plus the unprojected text give the accepted end, and the projection receipt
covers every chunk before that offset. Snapshot text is only a hint. Bytes a
parser commit removed before delivery come from a bounded store read.
"""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
import logging
import time

from rich.text import Text

from ..animation import FRAME_POLICY
from ..services.motion import Channel, Tier
from .policy import PREVIEW_CONSUMED_RANGES
from .resources import CapacityError, utf8_size

_log = logging.getLogger(__name__)

# Decoded text, style spans, and raw-byte mappings per retained source byte.
# StreamPresentationInput charges the same factor for its own pending bytes.
_RETAINED_FACTOR = 8


@dataclass
class _Source:
    source_id: str
    order_gap: int
    input: object = None
    charge: object = None
    effect: object = None
    pacer: object = None
    paced: bool = False
    cursor: bool = False
    loaded: int = 0
    revealed: int = 0
    end: int = 0
    hint: tuple = (0, "")
    receipt: object = None
    reading: bool = False
    waiting: bool = False
    pending: deque = field(default_factory=deque)
    visible: deque = field(default_factory=deque)
    covered: int = 0
    line_text: bool = False
    blank: bool = False
    closed: bool = False
    promoted: bool = False


def view_ranges(segments):
    """Return the raw source ranges a revision consumes or shows."""
    return [value for segment in segments
            for value in (*segment.get("continuation", {}).get(PREVIEW_CONSUMED_RANGES, ()),
                          *segment.get("source_ranges", ()))]


class ArchivePresentation:
    """Own reveal watermarks, optional queues, and one CURSOR policy registration."""

    def __init__(self, controller):
        from ..widgets._stream_effect import _stream_effect_cfg
        from ..widgets.utils import _typewriter_enabled
        self.controller = controller
        self.service = controller.service
        self.sources = {}
        # Greatest end byte each gated revision waits for; reveal past it wakes reconcile.
        self.waits = {}
        self.registered = False
        self.subscription = None
        self.identity = self._identity()
        self.closed = False
        self.clock = time.monotonic
        # SEC scope: the archive builds its effect from its own config read.
        self.config = _stream_effect_cfg()
        self.paced = _typewriter_enabled()
        self.enabled = bool(self.paced or self.config["stream_effect"] != "none")
        self.loop = asyncio.get_running_loop()

    def _identity(self):
        store = self.service.store
        return (self.service.generation, store.session_id if store is not None else None,
                self.service.capture_id, self.service.turn_id)

    def valid(self):
        return not self.closed and not self.controller.closed and self.identity == self._identity()

    @property
    def active(self):
        return any(not source.promoted for source in self.sources.values())

    def _app(self):
        return self.controller.panel.app

    def _allowed(self):
        """Policy, visibility, and live-edge checks; any failure promotes plain text."""
        panel = self.controller.panel
        app = self._app()
        if getattr(app, "_reduced_motion", False) or not panel.display or not panel.is_attached:
            return False
        if getattr(panel, "_user_scrolled_up", False):
            return False
        motion = getattr(app, "motion", None)
        return self.registered or motion is None or motion.should_animate(Channel.CURSOR, Tier.EXPRESSIVE)

    def _register(self):
        if self.registered:
            return
        motion = getattr(self._app(), "motion", None)
        if motion is not None:
            motion.register(Channel.CURSOR)
        self.registered = True

    def _release_group(self):
        if self.subscription is not None:
            self.subscription.stop()
            self.subscription = None
        if self.registered:
            self.registered = False
            motion = getattr(self._app(), "motion", None)
            if motion is not None:
                motion.unregister(Channel.CURSOR)

    def _busy(self, source):
        return (not source.promoted and (source.pending or source.pacer._buf
                or source.effect.needs_frame_tui() or (source.cursor and not source.closed)))

    def _sync(self):
        """Keep one registration and one frame subscription while any activity remains."""
        if not any(self._busy(source) for source in self.sources.values()):
            self._release_group()
            return
        self._register()
        if self.subscription is None:
            clock = getattr(self._app(), "_anim_clock", None)
            if clock is not None:
                # A projection subscription runs under reduced motion, so a policy
                # change reaches tick() and promotes. Decoration would stop first.
                self.subscription = clock.subscribe(1, self.tick, owner=self.controller.panel,
                    interval=1 / FRAME_POLICY.hz, kind="projection", visible=lambda: not self.closed)

    def _new_source(self, source_id, order_gap):
        from hermes_cli.stream_effects import make_stream_effect
        from ..ansi import StreamPresentationInput
        from ..character_pacer import CharacterPacer
        from ..widgets.utils import _typewriter_cursor_enabled, _typewriter_delay_s
        source = _Source(source_id, order_gap)
        source.charge = self.controller.ledger.reserve("archive-presentation", metadata=1)
        try:
            source.input = StreamPresentationInput(self.controller.ledger)
            source.effect = make_stream_effect(self.config, clock=self.clock)
            source.paced = self.paced
            source.cursor = self.paced and _typewriter_cursor_enabled()
            delay = _typewriter_delay_s()
            source.pacer = CharacterPacer(int(round(1 / delay)) if delay > 0 else 0,
                lambda text: self._reveal(source, text), app=self._app(),
                owner_widget=self.controller.panel, clock=self.clock)
        except BaseException:
            if source.input is not None:
                source.input.close()
            source.charge.release()
            raise
        return source

    def observe(self, snapshots):
        """Accept assistant watermarks from one coalesced tail delivery."""
        if not self.enabled or not self.valid():
            return
        for source_id, (channel, offset, text, receipt, is_open, _gap, order_gap) in snapshots.items():
            if channel != "assistant":
                continue
            source = self.sources.get(source_id)
            if source is None:
                try:
                    source = self._new_source(source_id, order_gap)
                except CapacityError:
                    # A promoted record keeps entries eligible; the bounded projection paints.
                    _log.debug("Archive presentation has no optional capacity", exc_info=True)
                    source = _Source(source_id, order_gap, promoted=True)
                self.sources[source_id] = source
            end = offset + utf8_size(text) if is_open else offset
            source.end = max(source.end, end)
            source.hint = (offset, text)
            source.receipt = receipt
            source.order_gap = order_gap
            if source.promoted:
                source.revealed = source.loaded = source.end
            elif not is_open:
                # Flush or completion shows accepted text without pacing delay.
                source.closed = True
                self.promote(source_id)
            else:
                self._load(source)
        self._prune()

    def _prune(self):
        """Retire closed promoted records once the service stops displaying their source."""
        displayed = set(self.service._display_sources)
        for source_id in [key for key, source in self.sources.items()
                          if source.promoted and source.closed and key not in displayed]:
            del self.sources[source_id]

    def _load(self, source):
        if source.promoted or source.reading or not self.valid():
            return
        offset, text = source.hint
        if source.loaded < offset:
            receipt = source.receipt
            if receipt is None or not receipt.done():
                if receipt is not None and not source.waiting:
                    source.waiting = True
                    identity = self.identity
                    def done(_receipt, source=source):
                        # The writer thread completes the receipt; retry on the UI loop.
                        self.loop.call_soon_threadsafe(self._retry, source, identity)
                    receipt.add_done_callback(done)
                return
            if receipt.exception() is not None:
                # The storage-failure path owns recovery; missing bytes stay unacknowledged.
                return
            source.reading = True
            asyncio.ensure_future(self._read(source, source.loaded, offset))
            return
        raw = text.encode("utf-8")[source.loaded - offset:source.end - offset].decode("utf-8")
        if raw:
            self._feed(source, raw)

    def _retry(self, source, identity):
        source.waiting = False
        if identity == self.identity and self.sources.get(source.source_id) is source:
            self._load(source)

    async def _read(self, source, start, end):
        try:
            store = self.service.store
            page, charge = await self.controller._read(
                lambda limit: store.read_source_bounded(source.source_id, start, limit, end_byte=end))
        except CapacityError:
            source.reading = False
            _log.debug("Archive presentation promotes at read capacity", exc_info=True)
            self.promote(source.source_id)
            return
        except Exception:
            source.reading = False
            # Retain the last painted view; the next watermark retries the read.
            _log.exception("Archive presentation read failed source=%s", source.source_id)
            return
        try:
            source.reading = False
            if (not self.valid() or self.sources.get(source.source_id) is not source
                    or source.promoted or source.loaded != start or page.status not in (None, "ok")):
                return
            raw = "".join(record["text"] for record in page.records)
            if raw:
                self._feed(source, raw)
        finally:
            charge.release()
        if raw:
            self._load(source)

    def _feed(self, source, raw):
        source.loaded += utf8_size(raw)
        try:
            source.charge.resize(source.charge.payload_bytes + utf8_size(raw) * _RETAINED_FACTOR)
            units = source.input.feed(raw)
        except CapacityError:
            _log.debug("Archive presentation promotes at capacity", exc_info=True)
            self.promote(source.source_id)
            return
        source.pending.extend(units)
        if not self._allowed() or len(source.pending) > self._burst():
            self.promote(source.source_id)
            return
        self._register()
        if source.paced:
            for unit in units:
                if unit.text.plain:
                    source.pacer.feed_atomic(unit.raw)
                elif source.pacer._buf:
                    # A control-only range advances with its preceding revealed boundary.
                    source.pacer._buf[-1] += unit.raw
                else:
                    self._reveal(source, unit.raw)
        else:
            self._reveal(source, "".join(unit.raw for unit in units))
        self._sync()

    @staticmethod
    def _burst():
        from ..widgets.utils import _typewriter_burst_threshold
        return _typewriter_burst_threshold()

    def _reveal(self, source, text):
        if not self.valid() or source.promoted:
            return
        if not self._allowed():
            self.promote(source.source_id)
            return
        count = 0
        batch = Text()
        while source.pending and count < len(text):
            unit = source.pending.popleft()
            count += len(unit.raw)
            source.revealed = unit.end_byte
            source.visible.append(unit)
            batch.append_text(unit.text)
        if batch:
            source.effect.register_token_tui(batch)
        if source.revealed >= self.waits.get(source.source_id, source.revealed + 1):
            del self.waits[source.source_id]
            self.controller.schedule()
        self.controller._paint_tail()
        self._sync()

    def promote(self, source_id=None):
        """Advance reveal without reading a second source copy; bounded views paint it."""
        changed = False
        for key, source in self.sources.items():
            if (source_id is not None and key != source_id) or source.promoted:
                continue
            changed = True
            source.promoted = True
            source.revealed = source.loaded = max(source.loaded, source.end)
            source.pending.clear()
            source.visible.clear()
            source.pacer.stop()
            source.pacer._buf.clear()
            source.effect.clear_tui()
            source.input.close()
            source.charge.release()
        if not any(self._busy(source) for source in self.sources.values()):
            self._release_group()
        if changed and not self.controller.closed:
            if self.waits:
                self.waits.clear()
                self.controller.schedule()
            self.controller._paint_tail()

    def eligible(self, descriptor, segments):
        """Return whether reveal covers every source range of a proposed revision."""
        if not self.enabled or not self.valid() or descriptor.get("capture_id") != self.service.capture_id:
            return True
        ready = True
        current_turn = descriptor.get("turn_id") == self.identity[3]
        for value in view_ranges(segments):
            source_id = value["source_id"]
            source = self.sources.get(source_id)
            if source is None:
                # Reconcile can run before the first tail delivery of a current-turn source.
                waiting = current_turn and source_id in self.service._display_sources
            else:
                waiting = not source.promoted and value["end_byte"] > source.revealed
            if waiting:
                self.waits[source_id] = max(self.waits.get(source_id, 0), value["end_byte"])
                ready = False
        return ready

    def painted(self, ranges):
        """Drop preview units that a painted eligible revision now shows."""
        for source in self.sources.values():
            if source.promoted:
                continue
            ends = [value["end_byte"] for value in ranges if value["source_id"] == source.source_id]
            if not ends or max(ends) <= source.covered:
                continue
            # The archive commits in source order, so a painted end covers its prefix.
            source.covered = min(max(ends), source.revealed)
            dropped = freed = 0
            while source.visible and source.visible[0].end_byte <= source.covered:
                unit = source.visible.popleft()
                dropped += len(unit.text)
                freed += utf8_size(unit.raw) * _RETAINED_FACTOR
                if unit.raw.endswith("\n"):
                    source.blank = not source.line_text
                    source.line_text = False
                elif unit.text.plain.strip():
                    source.line_text = True
            source.effect.drop_prefix_tui(dropped)
            source.charge.resize(max(0, source.charge.payload_bytes - freed))
        self._sync()

    def previews(self, accent_hex, text_hex):
        """Return ``(order_gap, Text)`` for each source still revealing text."""
        chunks = []
        for source in self.sources.values():
            if source.promoted or not source.visible:
                continue
            plain = source.effect._source.plain
            content = source.effect.render_tui(plain, accent_hex, text_hex)
            stripped = plain.lstrip("\n")
            lead = len(plain) - len(stripped)
            content = content[lead:lead + len(stripped.rstrip("\n"))]
            if not content.plain.strip():
                continue
            if (lead or (source.blank and not source.line_text)) and source.covered:
                content = Text("\n") + content
            if source.cursor and not source.closed:
                content.append("▌", style="blink")
            chunks.append((source.order_gap, content))
        return chunks

    def tick(self):
        if not self.valid():
            self.close()
            return False
        if not self._allowed():
            self.promote()
            return False
        changed = False
        now = self.clock()
        for source in self.sources.values():
            if not source.promoted:
                changed |= source.effect.advance_tui(now)
        if changed:
            self.controller._paint_tail()
        self._sync()
        return changed

    def close(self):
        if self.closed:
            return
        self.promote()
        self.closed = True
        self.sources.clear()
        self._release_group()
