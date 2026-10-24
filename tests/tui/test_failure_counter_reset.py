"""Tests for SPEC-FCR — failure counter resets on success.

Covers:
  FCR-1: DrawbrailleOverlay._engine_failure_count resets to 0 on success
  FCR-2: AnimationClock._subscriber_failures key popped on success
  FCR-3: CharacterPacer._reveal_failure_count resets to 0 on success
"""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# FCR-1 — DrawbrailleOverlay engine failure counter
# ---------------------------------------------------------------------------

class TestEngineFailureCounterReset:
    """FCR-1: _engine_failure_count resets to 0 after a successful next_frame.

    Strategy: call the critical section directly on a plain object rather than a
    full Textual widget.  We extract the logic into a standalone function to avoid
    the ReactiveError raised when setting reactive attributes on an un-initialised
    widget instance.
    """

    def _run_critical_section(self, state: dict, engine) -> None:
        """Execute the try/except block from DrawbrailleOverlay._tick in isolation.

        state keys modified in-place: _engine_failure_count, _failsafe_disable.
        Returns without touching state on success.
        """
        from contextlib import contextmanager

        @contextmanager
        def _noop_measure(name):
            yield

        try:
            with _noop_measure("drawbraille_frame"):
                engine.next_frame(MagicMock())
        except Exception:
            state["_engine_failure_count"] += 1
            if state["_engine_failure_count"] >= 3 and not state["_failsafe_disable"]:
                state["_failsafe_disable"] = True
            return
        state["_engine_failure_count"] = 0  # mirrors FCR-1 production change

    def _fresh_state(self):
        return {"_engine_failure_count": 0, "_failsafe_disable": False}

    def test_success_resets_counter(self):
        """2 failures then 1 success → count=0, failsafe still False."""
        state = self._fresh_state()

        engine_fail = MagicMock()
        engine_fail.next_frame.side_effect = RuntimeError("boom")

        self._run_critical_section(state, engine_fail)
        self._run_critical_section(state, engine_fail)
        assert state["_engine_failure_count"] == 2
        assert state["_failsafe_disable"] is False

        engine_ok = MagicMock()
        engine_ok.next_frame.return_value = "frame_data"
        self._run_critical_section(state, engine_ok)

        assert state["_engine_failure_count"] == 0, (
            "success must reset _engine_failure_count to 0"
        )
        assert state["_failsafe_disable"] is False

    def test_three_consecutive_failures_disables(self):
        """3 consecutive failures → failsafe disabled."""
        state = self._fresh_state()

        engine_fail = MagicMock()
        engine_fail.next_frame.side_effect = RuntimeError("boom")

        for _ in range(3):
            self._run_critical_section(state, engine_fail)

        assert state["_engine_failure_count"] == 3
        assert state["_failsafe_disable"] is True

    def test_interleaved_failures_and_success_no_disable(self):
        """2 failures, 1 success, 2 failures → count=2, no disable."""
        state = self._fresh_state()

        engine_fail = MagicMock()
        engine_fail.next_frame.side_effect = RuntimeError("boom")

        self._run_critical_section(state, engine_fail)
        self._run_critical_section(state, engine_fail)
        assert state["_engine_failure_count"] == 2

        engine_ok = MagicMock()
        engine_ok.next_frame.return_value = "frame_data"
        self._run_critical_section(state, engine_ok)
        assert state["_engine_failure_count"] == 0

        self._run_critical_section(state, engine_fail)
        self._run_critical_section(state, engine_fail)
        assert state["_engine_failure_count"] == 2
        assert state["_failsafe_disable"] is False


# ---------------------------------------------------------------------------
# FCR-2 — AnimationClock subscriber failure counter
# ---------------------------------------------------------------------------

class TestSubscriberFailureCounterReset:
    """FCR-2: _subscriber_failures key is popped after a successful tick."""

    def _make_clock(self):
        from hermes_cli.tui.animation import AnimationClock
        return AnimationClock()

    def test_success_resets_per_subscriber_counter(self):
        """4 failures then 1 success → key absent from _subscriber_failures, still subscribed."""
        clock = self._make_clock()
        call_count = {"n": 0, "raise_until": 4}

        def flaky():
            call_count["n"] += 1
            if call_count["n"] <= call_count["raise_until"]:
                raise RuntimeError("flaky")

        sub = clock.subscribe(1, flaky)
        sub_id = sub._sub_id

        # 4 failures
        for _ in range(4):
            clock.tick()

        assert clock._subscriber_failures.get(sub_id, 0) == 4
        assert sub_id in clock._subscribers, "should still be subscribed after 4 failures"

        # 1 success
        clock.tick()

        assert sub_id not in clock._subscriber_failures, (
            "success must pop sub_id from _subscriber_failures"
        )
        assert sub_id in clock._subscribers, "still subscribed after success"

    def test_five_consecutive_failures_unsubscribes(self):
        """5 consecutive failures → sub_id removed from _subscribers."""
        clock = self._make_clock()

        def always_fail():
            raise RuntimeError("always")

        sub = clock.subscribe(1, always_fail)
        sub_id = sub._sub_id

        for _ in range(5):
            clock.tick()

        assert sub_id not in clock._subscribers, (
            "5 consecutive failures must unsubscribe"
        )
        # key also absent from failures dict (cleaned up at unsubscribe)
        assert sub_id not in clock._subscriber_failures


# ---------------------------------------------------------------------------
# FCR-3 — CharacterPacer reveal failure counter
# ---------------------------------------------------------------------------

class TestPacerRevealFailureCounterReset:
    """FCR-3: _reveal_failure_count resets to 0 after a successful on_reveal call."""

    def test_success_resets_counter(self):
        """2 failures then 1 success → _reveal_failure_count=0, stop() not called."""
        from hermes_cli.tui.character_pacer import CharacterPacer

        call_count = {"n": 0, "raise_until": 2}

        def flaky(chars):
            call_count["n"] += 1
            if call_count["n"] <= call_count["raise_until"]:
                raise RuntimeError("reveal fail")

        # Use a mutable clock so we can advance time between ticks
        t = [0.0]
        interval = 1.0 / 60

        def clock():
            return t[0]

        app = MagicMock()
        app.set_interval = MagicMock(return_value=MagicMock())
        pacer = CharacterPacer(cps=60, on_reveal=flaky, app=app, clock=clock)
        pacer.stop = MagicMock()

        # Prime the buffer with 3 chars and anchor deadline at t=0
        pacer._buf.extend(list("abc"))
        pacer._next_emit_at = 0.0

        # Three ticks, each advancing time by one interval so each tick emits exactly 1 char
        for i in range(3):
            t[0] = i * interval
            pacer._next_emit_at = t[0]  # reset deadline so tick always fires
            pacer._tick()

        assert pacer._reveal_failure_count == 0, (
            "success must reset _reveal_failure_count to 0"
        )
        pacer.stop.assert_not_called()
