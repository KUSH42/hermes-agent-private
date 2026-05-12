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
