"""Tests for hermes_cli/tui/character_pacer.py.

Covers FCR-4: feed() passes through immediately when _app is None.
"""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock


class TestNoAppPassthrough:
    """FCR-4: app=None causes feed() to pass through directly, never touching _buf."""

    def _make_pacer(self, cps=60, on_reveal=None):
        from hermes_cli.tui.character_pacer import CharacterPacer
        collector = on_reveal if on_reveal is not None else []
        if isinstance(collector, list):
            received = collector

            def _on_reveal(chars):
                received.append(chars)

            pacer = CharacterPacer(cps=cps, on_reveal=_on_reveal, app=None)
            pacer._received = received
        else:
            pacer = CharacterPacer(cps=cps, on_reveal=on_reveal, app=None)
            pacer._received = None
        return pacer

    def test_feed_passes_through_when_no_app(self):
        """feed('hello') with app=None must call on_reveal immediately with 'hello'."""
        pacer = self._make_pacer(cps=60)
        pacer.feed("hello")

        assert pacer._received == ["hello"], (
            "on_reveal must be called once with the exact input"
        )
        assert len(pacer._buf) == 0, "_buf must remain empty in no-app pass-through"

    def test_buf_stays_empty_under_no_app_feed_storm(self):
        """10000 feed('x') calls with app=None: buf stays empty, on_reveal called 10000 times, warning logged once."""
        pacer = self._make_pacer(cps=60)

        for _ in range(10000):
            pacer.feed("x")

        assert len(pacer._buf) == 0, "_buf must stay empty throughout"
        assert len(pacer._received) == 10000, "on_reveal must be called for every feed"
        assert pacer._warned_no_app is True, "_warned_no_app must be set after first call"
        # Verify warning fires exactly once (not 10000 times) by checking _warned_no_app
        # was set — the flag gates the log call, so a second call doesn't re-warn.


# ---------------------------------------------------------------------------
# SEP-1: deadline accounting on the shared frame clock
# spec: specs/2026-10-16-stream-effects-pacing-spec.md
# ---------------------------------------------------------------------------

import math
import re

_SEP_SOURCE = "".join(chr(ord("a") + i % 26) for i in range(1024))
_SEP_REGULAR = [1 / 30] * 60
_SEP_JITTER = [0.020, 0.040, 0.040] * 20
_SEP_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class _SepApp:
    """Weakref-able app host that exposes a real AnimationClock."""

    def __init__(self, anim_clock):
        self._anim_clock = anim_clock


class _SepOwner:
    is_mounted = True


class _SepHarness:
    """A real AnimationClock and a CharacterPacer that share injected monotonic time."""

    def __init__(self, cps, owner=None):
        from hermes_cli.tui.animation import AnimationClock
        from hermes_cli.tui.character_pacer import CharacterPacer
        self.t = 100.0
        self.anim = AnimationClock(clock=lambda: self.t)
        self.app = _SepApp(self.anim)
        self.chunks: list[str] = []
        self.pacer = CharacterPacer(cps=cps, on_reveal=self.chunks.append,
                                    app=self.app, owner_widget=owner, clock=lambda: self.t)

    @property
    def text(self):
        return "".join(self.chunks)

    def frame(self, dt):
        self.t += dt
        before = len(self.chunks)
        self.anim.frame()
        return "".join(self.chunks[before:])

    def subscription_count(self):
        return len(self.anim._subscribers)


def _sep_due(cps, elapsed):
    """Due-deadline model: the immediate deadline plus each elapsed interval."""
    return 1 + math.floor(elapsed * cps + 1e-9)


def _sep_units(chunk):
    """Deque units in a chunk: each complete ANSI token counts as one unit."""
    return len(_SEP_ANSI.findall(chunk)) + len(_SEP_ANSI.sub("", chunk))


class TestSep1Pacing:
    @pytest.mark.parametrize("cps", [30, 60, 120])
    def test_sep_rate_matches_deadlines_on_shared_clock(self, cps):
        """At 30-Hz frames the revealed count must track the deadline model.

        The pre-fix pacer treated 30-Hz batching as a stall and revealed about
        half the configured rate (audit F4), so typewriter output lagged.
        """
        h = _SepHarness(cps)
        start = h.t
        h.pacer.feed(_SEP_SOURCE)
        assert h.subscription_count() == 1
        for dt in _SEP_REGULAR:
            h.frame(dt)
            due = min(len(_SEP_SOURCE), _sep_due(cps, h.t - start))
            assert abs(len(h.text) - due) <= 1, (cps, h.t - start, len(h.text), due)
            assert h.text == _SEP_SOURCE[:len(h.text)]
        assert len(h.text) >= 2 * cps

    @pytest.mark.parametrize("cps", [30, 60, 120])
    def test_sep_jitter_preserves_fractional_credit(self, cps):
        """Irregular 20/40/40 ms frames must keep the same long-run rate.

        Dropping fractional credit on each early or late frame would drift the
        reveal behind the source as a turn gets longer.
        """
        h = _SepHarness(cps)
        start = h.t
        h.pacer.feed(_SEP_SOURCE)
        for dt in _SEP_JITTER:
            h.frame(dt)
            due = min(len(_SEP_SOURCE), _sep_due(cps, h.t - start))
            assert abs(len(h.text) - due) <= 1, (cps, h.t - start, len(h.text), due)
        regular = _SepHarness(cps)
        regular.pacer.feed(_SEP_SOURCE)
        for dt in _SEP_REGULAR:
            regular.frame(dt)
        assert abs(len(h.text) - len(regular.text)) <= 1
        assert h.text == _SEP_SOURCE[:len(h.text)]

    def test_sep_stall_limits_batch_without_losing_text(self):
        """A one-second stall must emit exactly the clamped batch and keep every char.

        An unbounded catch-up would dump the backlog in one frame and block the
        UI; resetting to one char stalls recovery; dropping text corrupts output.
        """
        cps = 60
        h = _SepHarness(cps)
        h.pacer.feed(_SEP_SOURCE[:200])
        for dt in _SEP_REGULAR[:5]:
            h.frame(dt)
        batch = h.frame(1.0)
        horizon = max(2 / h.anim.policy.hz, 2 / cps)
        assert len(batch) == 1 + math.floor(cps * horizon + 1e-9), "batch must reach, not exceed, the clamp"
        follow = h.frame(1 / 30)
        assert len(follow) <= 1 + math.ceil(cps / 30), "excess time credit must be discarded"
        while h.pacer._buf:
            h.frame(1 / 30)
        assert h.text == _SEP_SOURCE[:200]
        assert h.subscription_count() == 0

    def test_sep_idle_restarts_without_accumulated_credit(self):
        """Text that arrives after an idle gap must start at the steady rate.

        Idle time is not owed output; counting it would burst new text.
        """
        cps = 60
        h = _SepHarness(cps)
        h.pacer.feed("abc")
        while h.pacer._buf:
            h.frame(1 / 30)
        assert h.subscription_count() == 0
        for _ in range(300):
            h.frame(1 / 30)
        start = h.t
        h.pacer.feed(_SEP_SOURCE[:100])
        h.frame(1 / 30)
        assert len(h.text) - 3 == _sep_due(cps, h.t - start)

    def test_sep_flush_and_stop_release_projection(self):
        """Flush emits once; a callback queued before flush or stop reveals nothing.

        A stale scheduled tick must not deliver text that belongs to a newer
        subscription or to an owner that has retired.
        """
        cps = 60
        h = _SepHarness(cps)
        h.pacer.feed("abcdef")
        h.frame(1 / 30)
        stale = next(iter(h.anim._subscribers.values()))[1]
        h.pacer.flush()
        assert h.text == "abcdef"
        h.pacer.flush()
        assert h.text == "abcdef", "repeated flush must emit nothing"
        assert h.subscription_count() == 0
        h.pacer.feed("xyz")
        assert h.subscription_count() == 1
        stale()
        assert h.text == "abcdef", "callback from the flushed subscription must not reveal"

        owner = _SepOwner()
        g = _SepHarness(cps, owner=owner)
        g.pacer.feed("hello")
        stale = next(iter(g.anim._subscribers.values()))[1]
        g.pacer.stop()
        owner.is_mounted = False
        stale()
        assert g.chunks == []
        assert g.subscription_count() == 0

    def test_sep_atomic_ansi_survives_bounded_batches(self):
        """ANSI tokens are single units and are never split by a bounded batch.

        A partial escape sequence would print raw control bytes in the terminal.
        """
        cps = 60
        h = _SepHarness(cps)
        h.pacer.feed("ab")
        h.pacer.feed_atomic("\x1b[31m")
        h.pacer.feed("cd")
        h.pacer.feed_atomic("\x1b[0m")
        h.pacer.feed("e" * 40)
        h.pacer.feed_atomic("\x1b[1;32m")
        h.pacer.feed("f" * 20)
        source = "ab\x1b[31mcd\x1b[0m" + "e" * 40 + "\x1b[1;32m" + "f" * 20
        h.frame(1 / 30)
        batch = h.frame(1.0)
        horizon = max(2 / h.anim.policy.hz, 2 / cps)
        assert _sep_units(batch) == 1 + math.floor(cps * horizon + 1e-9)
        while h.pacer._buf:
            h.frame(1 / 30)
        assert h.text == source
        for chunk in h.chunks:
            assert "\x1b" not in _SEP_ANSI.sub("", chunk), repr(chunk)
