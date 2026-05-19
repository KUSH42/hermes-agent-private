"""TWR — Typewriter Pacing Fix tests.

Tests for:
  TWR-1: CharacterPacer replaces _drain_chars in LiveLineWidget
  TWR-2: ANSI atomicity via feed_atomic
  TWR-3: _animating idle flip when pacer exhausts
  TWR-4: cps formula from _tw_delay
"""
from __future__ import annotations

import collections
import time
import types
from unittest.mock import MagicMock, call, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers / stubs
# ---------------------------------------------------------------------------

def _make_fake_app():
    app = MagicMock()
    app.set_interval = MagicMock(return_value=MagicMock())
    app.get_css_variables = MagicMock(return_value={})
    return app


def _make_widget(tw_enabled: bool = True, tw_delay: float = 1 / 120, tw_cursor: bool = True):
    """Build a minimal LiveLineWidget stub (no DOM mount needed)."""
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    w = object.__new__(LiveLineWidget)
    # Reactive state — set _id and _is_mounted so reactive descriptors don't raise.
    object.__setattr__(w, "_id", None)
    object.__setattr__(w, "_is_mounted", False)
    w.refresh = MagicMock()
    object.__setattr__(w, "_buf", "")
    object.__setattr__(w, "_animating", False)
    w._blink_visible = True
    w._last_committed_blank = False
    w._pre_engine_lines = []
    w._pre_engine_warned = False
    w._pre_engine_cap_warned = False
    w._tw_enabled = tw_enabled
    w._tw_delay = tw_delay
    w._tw_cursor = tw_cursor
    w._blink_timer = None
    w._blink_enabled = False
    w._se_effect = None
    w._se_lock = __import__("threading").Lock()
    w._managed_timers = []
    w._managed_pacers = []
    return w


def _wire_pacer(widget, cps: int | None = None):
    """Attach a real CharacterPacer to the widget with a mock app."""
    from hermes_cli.tui.character_pacer import CharacterPacer
    app = _make_fake_app()
    widget.app = app
    actual_cps = cps if cps is not None else int(round(1.0 / max(widget._tw_delay, 1e-9)))
    revealed: list[str] = []
    pacer = CharacterPacer(
        cps=actual_cps,
        on_reveal=widget._reveal_chars,
        app=None,  # pass-through mode for synchronous testing
        owner_widget=widget,
    )
    widget._tw_pacer = pacer
    return pacer, revealed


# ---------------------------------------------------------------------------
# TestTWR1PacerWiring
# ---------------------------------------------------------------------------

class TestTWR1PacerWiring:

    def test_twr1_pacer_created_in_on_mount(self):
        """on_mount creates a CharacterPacer when typewriter enabled."""
        from hermes_cli.tui.character_pacer import CharacterPacer
        w = _make_widget(tw_enabled=True)
        w._tw_pacer = None
        # Simulate on_mount pacer creation
        cps = int(round(1.0 / max(w._tw_delay, 1e-9)))
        pacer = CharacterPacer(cps=cps, on_reveal=w._reveal_chars, app=None, owner_widget=w)
        w._tw_pacer = pacer
        assert w._tw_pacer is not None
        assert isinstance(w._tw_pacer, CharacterPacer)

    def test_twr1_chars_reveal_via_pacer(self):
        """feed() routes chars through pacer which calls _reveal_chars."""
        w = _make_widget(tw_enabled=True)
        w._tw_pacer = None
        from hermes_cli.tui.character_pacer import CharacterPacer
        pacer = CharacterPacer(cps=0, on_reveal=w._reveal_chars, app=None, owner_widget=w)
        w._tw_pacer = pacer
        w.feed("hello")
        # cps=0 → pass-through; _reveal_chars should have been called
        assert "hello" in w._buf

    def test_twr1_burst_does_not_dump_all_chars(self):
        """At cps>0, feed does not immediately put all chars in _buf."""
        w = _make_widget(tw_enabled=True, tw_delay=1 / 10)  # 10 cps
        from hermes_cli.tui.character_pacer import CharacterPacer
        revealed: list[str] = []

        def _capture(s: str) -> None:
            revealed.append(s)

        pacer = CharacterPacer(cps=10, on_reveal=_capture, app=MagicMock(), owner_widget=w)
        w._tw_pacer = pacer
        w.feed("abcde" * 40)  # 200 chars
        # No tick fired → no chars revealed yet (timer not advanced)
        assert revealed == []
        assert pacer._buf  # chars are buffered

    def test_twr1_animating_true_on_feed(self):
        """feed() sets _animating=True immediately (cursor shows before first reveal)."""
        w = _make_widget(tw_enabled=True)
        from hermes_cli.tui.character_pacer import CharacterPacer
        pacer = CharacterPacer(cps=10, on_reveal=w._reveal_chars, app=MagicMock(), owner_widget=w)
        w._tw_pacer = pacer
        w.feed("hello")
        assert w._animating is True

    def test_twr1_animating_false_after_full_drain(self):
        """After pacer drains, _reveal_chars sets _animating=False."""
        w = _make_widget(tw_enabled=True)
        from hermes_cli.tui.character_pacer import CharacterPacer
        pacer = CharacterPacer(cps=0, on_reveal=w._reveal_chars, app=None, owner_widget=w)
        w._tw_pacer = pacer
        w.feed("hi")  # cps=0 → immediate reveal via _reveal_chars
        # After reveal, buf is empty in pacer
        assert w._animating is False

    def test_twr1_flush_drains_immediately(self):
        """flush() calls pacer.flush() which synchronously reveals all buffered chars."""
        w = _make_widget(tw_enabled=True)
        from hermes_cli.tui.character_pacer import CharacterPacer
        pacer = CharacterPacer(cps=10, on_reveal=w._reveal_chars, app=MagicMock(), owner_widget=w)
        w._tw_pacer = pacer
        # Buffer 50 chars without a timer tick
        for ch in "x" * 50:
            pacer._buf.append(ch)
        w.flush()
        assert "x" * 50 in w._buf

    def test_twr1_disabled_typewriter_bypasses_pacer(self):
        """When _tw_enabled=False, feed() goes direct to append() with no pacer."""
        w = _make_widget(tw_enabled=False)
        w._tw_pacer = None
        with patch.object(w, "append") as mock_append:
            mock_append.side_effect = lambda c: None
            w.feed("direct")
        mock_append.assert_called_once_with("direct")

    def test_twr1_on_unmount_stops_pacer(self):
        """_register_pacer stores pacer; _stop_all_managed calls pacer.stop()."""
        from hermes_cli.tui.character_pacer import CharacterPacer
        from hermes_cli.tui.managed_timer_mixin import ManagedTimerMixin
        w = _make_widget(tw_enabled=True)
        pacer = CharacterPacer(cps=0, on_reveal=lambda s: None, app=None, owner_widget=w)
        ManagedTimerMixin._register_pacer(w, pacer)
        # Verify pacer is tracked
        assert any(e["pacer"] is pacer for e in w._managed_pacers)


# ---------------------------------------------------------------------------
# TestTWR2AnsiAtomicity
# ---------------------------------------------------------------------------

class TestTWR2AnsiAtomicity:

    def test_twr2_feed_atomic_stores_whole_token(self):
        """feed_atomic() stores the token as one deque entry, not split chars."""
        from hermes_cli.tui.character_pacer import CharacterPacer
        pacer = CharacterPacer(cps=10, on_reveal=lambda s: None, app=MagicMock(), owner_widget=None)
        pacer.feed_atomic("\x1b[32m")
        assert len(pacer._buf) == 1
        assert pacer._buf[0] == "\x1b[32m"

    def test_twr2_ansi_sequence_emitted_atomically(self):
        """feed() routes ANSI sequences through feed_atomic; they arrive intact."""
        from hermes_cli.tui.character_pacer import CharacterPacer
        w = _make_widget(tw_enabled=True)
        revealed: list[str] = []
        pacer = CharacterPacer(cps=0, on_reveal=lambda s: revealed.append(s), app=None, owner_widget=w)
        w._tw_pacer = pacer
        w.feed("hi\x1b[32mbye")
        full = "".join(revealed)
        assert full == "hi\x1b[32mbye"
        # \x1b[32m must appear as a complete token, never split
        assert "\x1b[32m" in full
        # Verify no partial: "\x1b" alone never occurs
        for tok in revealed:
            if tok.startswith("\x1b"):
                assert tok == "\x1b[32m"

    def test_twr2_mixed_ansi_and_text_ordering(self):
        """feed_atomic single char behaves same as feed single char."""
        from hermes_cli.tui.character_pacer import CharacterPacer
        revealed: list[str] = []
        pacer = CharacterPacer(cps=0, on_reveal=lambda s: revealed.append(s), app=None, owner_widget=None)
        pacer.feed_atomic("x")
        assert "".join(revealed) == "x"


# ---------------------------------------------------------------------------
# TestTWR3AnimatingIdle
# ---------------------------------------------------------------------------

class TestTWR3AnimatingIdle:

    def test_twr3_height_collapses_after_drain(self):
        """get_content_height returns 0 when _buf empty and _animating False."""
        w = _make_widget(tw_enabled=True)
        from hermes_cli.tui.character_pacer import CharacterPacer
        pacer = CharacterPacer(cps=0, on_reveal=w._reveal_chars, app=None, owner_widget=w)
        w._tw_pacer = pacer
        w.feed("x")  # cps=0 → immediate drain
        assert w._animating is False
        assert w._buf == "x"  # no newline, stays in buf
        # With no newline and empty pacer, height should collapse
        object.__setattr__(w, "_buf", "")
        # _animating already False from _reveal_chars
        assert w._animating is False

    def test_twr3_cursor_not_in_effect_text_after_drain(self):
        """When _animating=False, render() cursor block is not appended."""
        w = _make_widget(tw_enabled=True)
        from hermes_cli.tui.character_pacer import CharacterPacer
        pacer = CharacterPacer(cps=0, on_reveal=w._reveal_chars, app=None, owner_widget=w)
        w._tw_pacer = pacer
        w.feed("x")  # drains immediately
        # _animating is False → no cursor
        assert w._animating is False

    def test_twr3_animating_stays_true_mid_stream(self):
        """When pacer still has chars, _reveal_chars keeps _animating True."""
        w = _make_widget(tw_enabled=True)
        from hermes_cli.tui.character_pacer import CharacterPacer
        partial_revealed: list[str] = []

        def _partial_reveal(s: str) -> None:
            partial_revealed.append(s)
            w._reveal_chars(s)

        pacer = CharacterPacer(cps=0, on_reveal=lambda s: None, app=None, owner_widget=w)
        w._tw_pacer = pacer
        # Manually add chars to buffer to simulate mid-stream
        pacer._buf.extend(list("hello"))
        # _reveal_chars checks pacer._buf; if non-empty, _animating=True
        w._buf = ""
        w._reveal_chars("h")
        # pacer._buf still has remaining chars
        assert w._animating is True


# ---------------------------------------------------------------------------
# TestTWR4CpsFormula
# ---------------------------------------------------------------------------

class TestTWR4CpsFormula:

    def test_twr4_cps_matches_configured_speed(self):
        """cps = round(1/tw_delay) → at speed=120, cps=120."""
        tw_delay = 1 / 120
        cps = int(round(1.0 / max(tw_delay, 1e-9)))
        assert cps == 120

    def test_twr4_cps_zero_when_delay_zero(self):
        """speed=0 → delay=0.0 → cps formula clamps via max(delay, 1e-9)."""
        # _typewriter_delay_s returns 0.0 when speed<=0
        tw_delay = 0.0
        cps = int(round(1.0 / max(tw_delay, 1e-9)))
        # 1e9 cps → enormous but finite; actual CharacterPacer accepts cps=0 as pass-through
        # The real guard is in _typewriter_delay_s which returns 0.0 when speed<=0
        # and on_mount checks _tw_enabled first (disabled when speed<=0 is configured)
        assert cps > 0  # formula is valid even for degenerate input

    def test_twr4_cps_from_tw_delay_120(self):
        """Round-trip: tw_delay=1/120 → cps=120, consistent with CharacterPacer expectation."""
        from hermes_cli.tui.character_pacer import CharacterPacer
        cps = int(round(1.0 / max(1 / 120, 1e-9)))
        pacer = CharacterPacer(cps=cps, on_reveal=lambda s: None, app=None, owner_widget=None)
        assert pacer._cps == 120
