"""Share optional reveal, effect sampling, and cursor decoration (SPL-1)."""
from __future__ import annotations

from collections import deque
import logging
import weakref

from rich.text import Text

from hermes_cli.stream_effects import make_stream_effect
from .character_pacer import CharacterPacer

_log = logging.getLogger(__name__)


class StreamPresentation:
    """Coordinate finalized units; hosts own policy, capture, and reservations."""

    def __init__(self, effect_config, *, paced, cps, cursor, app, owner, clock,
                 before_reveal, on_reveal, on_failure):
        self._effect = make_stream_effect(effect_config, clock=clock)
        self._paced = paced
        self._cursor = cursor
        self._open = True
        self._closed = False
        self._pending = deque()
        self._owner = weakref.ref(owner) if owner is not None else None
        self._before_reveal = before_reveal
        self._on_reveal = on_reveal
        self._on_failure = on_failure
        self._pacer = CharacterPacer(cps if paced else 0, self._release,
                                     app=app, owner_widget=owner, clock=clock)

    def _alive(self):
        if not self._closed and self._owner is not None:
            owner = self._owner()
            if owner is None or not owner.is_mounted:
                self.close()
        return not self._closed

    @property
    def pending_count(self):
        return len(self._pending) if self._alive() else 0

    @property
    def needs_frame(self):
        return self._alive() and bool(self._pending or self._effect.needs_frame_tui()
                                     or (self._paced and self._cursor and self._open))

    @property
    def continuous(self):
        return self._effect.continuous_tui

    def feed(self, units):
        if not self._alive():
            return
        units = tuple(units)
        self._pending.extend(units)
        if not self._paced:
            self._release("".join(unit.raw for unit in self._pending))
            return
        for unit in units:
            if not self._alive():
                return
            if unit.text.plain:
                self._pacer.feed_atomic(unit.raw)
            elif self._pacer._buf:
                # Control-only ranges share their preceding reveal boundary.
                self._pacer._buf[-1] += unit.raw
            else:
                self._release(unit.raw)

    def _release(self, raw):
        if not self._alive() or not raw:
            return
        try:
            if not self._before_reveal():
                self.close()
                return
            if not self._alive():
                return
            released = []
            count = 0
            styled = Text()
            while self._pending and count < len(raw):
                unit = self._pending.popleft()
                count += len(unit.raw)
                released.append(unit)
                styled.append_text(unit.text)
            if styled:
                self._effect.register_token_tui(styled)
            self._on_reveal(tuple(released))
        except Exception as error:
            _log.exception("Stream presentation host callback failed")
            self.close()
            try:
                self._on_failure(error)
            except Exception:
                _log.exception("Stream presentation failure callback failed")
                raise

    def advance(self, now):
        return self._effect.advance_tui(now) if self._alive() else False

    def set_open(self, value):
        if self._alive():
            self._open = value

    def begin_finish(self, now):
        if self._alive() and not self._pending:
            self._effect.begin_finish_tui(now)

    def render(self, buf, accent, text):
        if not self._alive():
            return Text(buf, style=text)
        return self._effect.render_tui(buf, accent, text)

    def append_cursor(self, content):
        if self._alive() and self._paced and self._cursor and self._open:
            content = content.copy()
            content.append("▌", style="blink")
        return content

    def drop_prefix(self, count):
        if self._alive():
            self._effect.drop_prefix_tui(count)

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._open = False
        self._pacer.stop()
        self._pacer._buf.clear()
        self._pending.clear()
        self._effect.clear_tui()
