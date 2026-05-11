"""ISPD-1: intra-section prose dup — trailing-emoji-tolerant comparator.

Spec: 2026-05-11-intra-section-prose-dup-spec.md

The guard in _commit_to_log normalises trailing Unicode emoji graphemes before
comparing last-committed vs incoming prose, so that re-emissions that differ
only in a trailing emoji are collapsed to the longer of the two copies.

All tests use a minimal stub; no real Textual app required.
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import ResponseFlowEngine


class _FakeProseLog:
    """Minimal stub: records calls and exposes written lines."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def write_with_source(self, styled: Text, plain: str, *a, **kw) -> None:
        self.calls.append(("wws", plain))

    def write(self, content, *a, **kw) -> None:
        self.calls.append(("write", content))

    def clear(self) -> None:
        self.calls.append(("clear",))

    def write_inline(self, spans) -> None:
        self.calls.append(("inline", spans))


def _make_engine() -> tuple[ResponseFlowEngine, _FakeProseLog]:
    prose_log = _FakeProseLog()
    panel = MagicMock()
    panel.current_prose_log.return_value = prose_log
    panel.show_response_rule = MagicMock()
    panel.app._thread_id = threading.get_ident()
    panel.app.call_from_thread = MagicMock()
    eng = ResponseFlowEngine(panel=panel)
    eng._prose_log = prose_log
    eng._tracked_prose_log = prose_log
    return eng, prose_log


class TestISPD1TrailingEmojiTolerance:
    """Six tests for the trailing-emoji-tolerant dedup guard (ISPD-1)."""

    def test_drops_shorter_re_emission_with_trailing_emoji_on_last(self):
        """Last='… as usual 🥛', incoming='… as usual' → incoming dropped (shorter)."""
        eng, prose_log = _make_engine()
        eng._commit_to_log(Text("… as usual 🥛"), "… as usual 🥛")
        before_count = len(eng._log_plains)
        eng._commit_to_log(Text("… as usual"), "… as usual")
        # No new entry appended
        assert len(eng._log_plains) == before_count
        assert eng._log_plains[-1] == "… as usual 🥛"

    def test_replaces_when_longer_re_emission_brings_back_emoji(self):
        """Last='… as usual', incoming='… as usual 🥛' → last replaced with longer."""
        eng, prose_log = _make_engine()
        eng._commit_to_log(Text("… as usual"), "… as usual")
        before_count = len(eng._log_plains)
        eng._commit_to_log(Text("… as usual 🥛"), "… as usual 🥛")
        # Still same length — replaced, not appended
        assert len(eng._log_plains) == before_count
        assert eng._log_plains[-1] == "… as usual 🥛"

    def test_treats_different_trailing_emojis_as_equivalent(self):
        """Last='… as usual 🥛', incoming='… as usual 🌊' → incoming dropped (same normalised form)."""
        eng, prose_log = _make_engine()
        eng._commit_to_log(Text("… as usual 🥛"), "… as usual 🥛")
        before_count = len(eng._log_plains)
        eng._commit_to_log(Text("… as usual 🌊"), "… as usual 🌊")
        assert len(eng._log_plains) == before_count
        assert eng._log_plains[-1] == "… as usual 🥛"

    def test_does_not_collapse_unrelated_paragraphs(self):
        """'foo 🥛' followed by 'bar 🥛' → both committed (different normalised form)."""
        eng, prose_log = _make_engine()
        eng._commit_to_log(Text("foo 🥛"), "foo 🥛")
        count_after_first = len(eng._log_plains)
        eng._commit_to_log(Text("bar 🥛"), "bar 🥛")
        assert len(eng._log_plains) == count_after_first + 1

    def test_does_not_collapse_when_emoji_is_mid_line(self):
        """'foo 🥛 bar' vs 'foo bar' — emoji is not trailing; guard must NOT fire."""
        eng, prose_log = _make_engine()
        eng._commit_to_log(Text("foo 🥛 bar"), "foo 🥛 bar")
        count_after_first = len(eng._log_plains)
        eng._commit_to_log(Text("foo bar"), "foo bar")
        # 'foo 🥛 bar' normalised → 'foo 🥛 bar' (emoji mid-line, not stripped)
        # 'foo bar' normalised → 'foo bar'  — different → not collapsed
        assert len(eng._log_plains) == count_after_first + 1

    def test_audit_regression_iran_strait_hormuz_paragraph(self):
        """Replay the exact two lines from the 2026-05-11 screenshot audit.

        First: '… as usual 🥛'  (trailing emoji artifact)
        Second: '… as usual'    (re-emission without trailing emoji)
        Expected: second copy dropped; log stays at 1 entry.
        """
        first = "the Strait of Hormuz. Gas prices boutta go full 🌊 on us fr. … as usual 🥛"
        second = "the Strait of Hormuz. Gas prices boutta go full 🌊 on us fr. … as usual"
        eng, prose_log = _make_engine()
        eng._commit_to_log(Text(first), first)
        assert len(eng._log_plains) == 1
        eng._commit_to_log(Text(second), second)
        assert len(eng._log_plains) == 1, "second copy must be dropped as ISPD-1 dup"
        assert eng._log_plains[0] == first
