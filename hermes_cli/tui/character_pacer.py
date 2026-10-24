"""CharacterPacer — deadline-based typewriter pacing for code streaming reveal."""
from __future__ import annotations

import collections
import logging
import math
import time
import weakref
from typing import Callable

_log = logging.getLogger(__name__)

# Drain interval for a standalone host without an AnimationClock.
_FALLBACK_INTERVAL_S = 1 / 60
# Tolerance, in character intervals, so exact fake-clock deadlines count as due.
_DUE_EPSILON = 1e-9


class CharacterPacer:
    _frame_period: float = _FALLBACK_INTERVAL_S
    _generation: int = 0
    """Paces character reveal at a configured chars-per-second rate.

    cps=0: pass-through — every feed() returns the full input immediately.
    cps>0: buffer chars, drain on the shared frame clock using deadline-based
           emission (SEP-1). Each callback emits the deadline char plus every
           interval elapsed since it. Overdue time is clamped to a catch-up
           horizon of max(2 frame periods, 2 char intervals), so one callback
           emits at most 1 + floor(cps * horizon) units; excess time credit is
           discarded, buffered text never is.

    clock: injectable monotonic clock (default: time.monotonic) for deterministic tests.
    """

    def __init__(
        self,
        cps: int,
        on_reveal: Callable[[str], None],
        app: object | None = None,
        owner_widget: object | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if isinstance(cps, (int, float)):
            self._cps = max(0, int(cps))
        else:
            self._cps = 0
        self._on_reveal = on_reveal
        # THR2-16: store app as weakref.proxy so CharacterPacer doesn't prevent
        # owner GC. Falls back to a strong ref if app is not weakly referenceable.
        try:
            self._app = weakref.proxy(app) if app is not None else None
        except TypeError:  # il-ex-1-swallow: non-weak-referenceable (MagicMock); fallback to strong ref
            # Not all objects support weak references (e.g. MagicMock in tests)
            self._app = app
        try:
            self._owner_widget_ref = weakref.ref(owner_widget) if owner_widget is not None else None
        except TypeError:  # il-ex-1-exempt: TypeError expected for non-weakref-able objects like MagicMock; lambda closure is correct fallback
            # Not all objects support weak references (e.g. MagicMock in tests)
            self._owner_widget_ref = (lambda: owner_widget) if owner_widget is not None else None
        self._clock = clock if clock is not None else time.monotonic
        self._buf: collections.deque[str] = collections.deque()
        self._timer = None
        self._next_emit_at: float = 0.0
        self._reveal_failure_count: int = 0
        self._warned_no_app: bool = False

    def feed(self, chars: str) -> None:
        """Accept new characters. Pass-through if cps=0."""
        if not chars:
            return
        if self._app is None:
            # No app to schedule a timer against; pass through directly.
            # STR-16: single warning site — _warned_no_app gates both feed() and _start_timer()
            # Matches the cps=0 fast-path semantics: caller receives chars immediately.
            if not self._warned_no_app:
                _log.warning("CharacterPacer: no app provided — pacing disabled")
                self._warned_no_app = True
            self._safe_reveal(chars)
            return
        if self._cps == 0:
            self._safe_reveal(chars)
            return
        was_empty = not self._buf
        for ch in chars:
            self._buf.append(ch)
        if was_empty and self._timer is None:
            # Anchor deadline to now so first char emits on the very next tick.
            self._next_emit_at = self._clock()
            self._start_timer()

    def feed_atomic(self, token: str) -> None:
        """Enqueue *token* as an indivisible unit (e.g. a full ANSI escape sequence).

        Unlike feed(), which splits chars individually, feed_atomic appends the
        whole string as one deque entry so _tick never emits a partial token.
        """
        if not token:
            return
        if self._app is None:
            if not self._warned_no_app:
                _log.warning("CharacterPacer: no app provided — pacing disabled")
                self._warned_no_app = True
            self._safe_reveal(token)
            return
        if self._cps == 0:
            self._safe_reveal(token)
            return
        was_empty = not self._buf
        self._buf.append(token)
        if was_empty and self._timer is None:
            self._next_emit_at = self._clock()
            self._start_timer()

    def flush(self) -> None:
        """Drain remaining buffer immediately and stop timer."""
        self._stop_timer()
        if self._buf:
            data = "".join(self._buf)
            self._buf.clear()
            self._safe_reveal(data)

    def stop(self) -> None:
        """Stop timer without draining (used on widget unmount)."""
        self._stop_timer()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _set_app(self, app: object | None) -> None:
        """Rebind app; reset warn-once flag on transitions to/from None.

        SKN4-13: symmetric to SKN3-9 (_warned_sine_periods reset). Ensures
        that if the app transitions None → real → None, the second None
        transition re-warns instead of staying silent.
        """
        prev = self._app
        try:
            self._app = weakref.proxy(app) if app is not None else None
        except TypeError:  # il-ex-1-swallow: non-weak-referenceable (MagicMock); fallback to strong ref
            # Not all objects support weak references (e.g. MagicMock in tests)
            self._app = app
        # Reset the warning flag on either edge so the next None re-warns.
        if (prev is None) != (self._app is None):
            self._warned_no_app = False

    def _safe_reveal(self, chars: str) -> None:
        """Safely invoke _on_reveal with failure counting and eventual stop."""
        try:
            self._on_reveal(chars)
        except Exception:
            _log.exception("CharacterPacer: on_reveal raised")
            self._reveal_failure_count += 1
            if self._reveal_failure_count >= 3:
                self.stop()
        else:
            self._reveal_failure_count = 0

    def _stop_timer(self) -> None:
        # Retire the generation first so an already-queued callback reveals nothing.
        self._generation += 1
        if self._timer is not None:
            try:
                self._timer.stop()
            except (RuntimeError, AttributeError):
                _log.debug("CharacterPacer._stop_timer: timer.stop raised", exc_info=True)
            self._timer = None

    def _start_timer(self) -> None:
        try:
            app = self._app
            if app is None:
                # STR-16: re-use same _warned_no_app flag; message already logged in feed()
                if not self._warned_no_app:
                    _log.warning("CharacterPacer: no app provided — pacing disabled")
                    self._warned_no_app = True
                return
            from .animation import AnimationClock
            generation = self._generation

            def tick() -> None:
                self._tick(generation)

            clock = getattr(app, '_anim_clock', None)
            if isinstance(clock, AnimationClock):
                owner = self._owner_widget_ref() if self._owner_widget_ref is not None else None
                self._frame_period = 1 / clock.policy.hz
                self._timer = clock.subscribe(1, tick, owner=owner,
                    kind='projection', visible=lambda: bool(self._buf))
            else:
                self._frame_period = _FALLBACK_INTERVAL_S
                self._timer = app.set_interval(_FALLBACK_INTERVAL_S, tick)  # il-timer-exempt: pacer-managed; CharacterPacer.stop() stops timer via handle
        except ReferenceError:  # il-ex-1-swallow: weakref expired; owner GC'd, log+stop is correct
            # THR2-16: weakref.proxy expired — owner was GC'd; stop pacing
            _log.debug("CharacterPacer._start_timer: app weakref expired; stopping pacer")
            self._app = None
            self._warned_no_app = False  # SKN4-13: reset so next None re-warns

    def _tick(self, generation: int | None = None) -> None:
        """Timer callback — emit chars due at the configured cps rate.

        *generation* binds a scheduled callback to its subscription; a callback
        from a retired subscription returns without revealing text.
        """
        if generation is not None and generation != self._generation:
            return
        if self._owner_widget_ref is not None:
            w = self._owner_widget_ref()
            if w is None or not getattr(w, "is_mounted", True):
                self.stop()
                return
        if not self._buf:
            self._stop_timer()
            # SKN2-8: idle tick clears accumulated failure count so a quiet period after a
            # transient spike doesn't cause premature stop on the next failure.
            self._reveal_failure_count = 0
            return

        if self._cps <= 0:
            self._stop_timer()
            return

        now = self._clock()
        interval = 1.0 / self._cps

        # Not yet time to emit.
        if now < self._next_emit_at:
            # SKN2-8: not-due tick also resets the count for the same reason.
            self._reveal_failure_count = 0
            return

        # Bounded catch-up: clamp overdue time to the horizon and discard the
        # excess credit, so a stall never bursts through the backlog.
        horizon = max(2 * self._frame_period, 2 * interval)
        if now - self._next_emit_at > horizon:
            self._next_emit_at = now - horizon

        # The deadline char plus every whole interval elapsed since it is due.
        elapsed_since_deadline = now - self._next_emit_at
        chars_due = 1 + math.floor(elapsed_since_deadline / interval + _DUE_EPSILON)

        batch: list[str] = []
        for _ in range(chars_due):
            if self._buf:
                batch.append(self._buf.popleft())
            else:
                break

        if batch:
            self._safe_reveal("".join(batch))
            self._next_emit_at += len(batch) * interval

        if not self._buf:
            self._stop_timer()
