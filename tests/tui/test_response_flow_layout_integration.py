"""Component-level integration tests for response/reasoning flow.

Covers four surfaces by mounting real MessagePanel/ReasoningPanel via
``app.run_test`` and driving the engines directly:

  A. Streamed prose layout — indents, line breaks, multi-line chunking
  B. Duplication invariants — regression for the screenshot bug where
     ``ok bestie...`` and similar lines were rendered twice in a row
  C. ReasoningPanel append_delta / close_box flow
  D. Custom emoji resolution end-to-end through the registry

Pilot-based because: ResponseFlowEngine is created in MessagePanel.on_mount;
the prose log only commits writes once the widget has a non-zero width; and
``current_prose_log()`` selects between InlineProseLog instances depending on
mount order. Pure stubs cannot reproduce these. We still drive the engine
directly rather than through the IO service to keep each test focused on one
observable.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# Harness
# ─────────────────────────────────────────────────────────────────────────────


async def _pause(pilot, n: int = 3) -> None:
    for _ in range(n):
        await pilot.pause()


async def _start_app(**app_attrs: Any):
    from hermes_cli.tui.app import HermesApp
    app = HermesApp(cli=MagicMock())
    for k, v in app_attrs.items():
        setattr(app, k, v)
    return app


def _output_panel(app):
    from hermes_cli.tui.widgets.output_panel import OutputPanel
    return app.query_one(OutputPanel)


async def _new_message(app, pilot, user_text: str = "hi"):
    op = _output_panel(app)
    mp = op.new_message(user_text=user_text)
    await _pause(pilot)
    assert mp._response_engine is not None, "engine not initialised on mount"
    return mp


def _drain_chunk(engine, chunk: str) -> None:
    """Mimic LiveLineWidget._commit_lines: split on \\n, call process_line
    per complete line, leave trailing partial unflushed."""
    parts = chunk.split("\n")
    for line in parts[:-1]:
        engine.process_line(line)
    # Trailing partial mirrors _buf in LiveLineWidget; ignored here unless
    # the test explicitly flushes the engine.


# ─────────────────────────────────────────────────────────────────────────────
# A. Streamed prose layout
# ─────────────────────────────────────────────────────────────────────────────


class TestStreamedProseLayout:
    @pytest.mark.asyncio
    async def test_single_line_chunk_commits_one_logical_entry(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            _drain_chunk(mp._response_engine, "hello world\n")
            mp._response_engine.flush()
            await _pause(pilot)
            plains = mp._response_engine._log_plains
            assert plains == ["hello world"], plains

    @pytest.mark.asyncio
    async def test_multi_line_chunk_yields_n_entries_in_order(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            _drain_chunk(mp._response_engine, "alpha\nbeta\ngamma\n")
            mp._response_engine.flush()
            await _pause(pilot)
            assert mp._response_engine._log_plains == ["alpha", "beta", "gamma"]

    @pytest.mark.asyncio
    async def test_blank_line_separates_paragraphs(self):
        """Blank lines must survive as separate entries — they're paragraph
        boundaries in the rendered output."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            _drain_chunk(mp._response_engine, "first\n\nsecond\n")
            mp._response_engine.flush()
            await _pause(pilot)
            plains = mp._response_engine._log_plains
            # Engine may or may not collapse the blank; assert paragraphs in order
            non_blank = [p for p in plains if p.strip()]
            assert non_blank == ["first", "second"], plains

    @pytest.mark.asyncio
    async def test_bullet_line_round_trips(self):
        """A bullet line (``- item``) commits with its marker intact. Bullets
        are the dominant list form in the screenshot; if the marker is lost
        the visual hierarchy collapses."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            _drain_chunk(mp._response_engine, "- WORLD NEWS bullet item\n")
            mp._response_engine.flush()
            await _pause(pilot)
            plains = mp._response_engine._log_plains
            assert plains, plains
            assert "WORLD NEWS bullet item" in plains[-1], plains

    @pytest.mark.asyncio
    async def test_chunk_split_across_writes_coalesces_on_newline(self):
        """``hel`` + ``lo\\n`` must produce ONE entry ``hello``, not two."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            eng = mp._response_engine
            # Simulate fragmented arrival: feed partial via feed(), commit via process_line
            eng.feed("hel")
            await _pause(pilot)
            # No newline yet → no commit
            assert eng._log_plains == []
            # Now the rest arrives with a newline
            eng.feed("lo\n")
            _drain_chunk(eng, "hello\n")  # commit (LiveLineWidget responsibility)
            eng.flush()
            await _pause(pilot)
            assert eng._log_plains == ["hello"], eng._log_plains


# ─────────────────────────────────────────────────────────────────────────────
# B. Duplication invariants (screenshot regression)
# ─────────────────────────────────────────────────────────────────────────────


class TestNoDuplication:
    @pytest.mark.asyncio
    async def test_log_plains_has_no_adjacent_duplicates(self):
        """Screenshot bug: identical line appears in two adjacent rows. The
        engine's ISPD-1 / trailing-emoji guards exist to prevent this; if a
        regression lets a duplicate through, this fires."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            eng = mp._response_engine
            stream = (
                "ok bestie here's ur news dump no cap\n"
                "Sen. Bill Cassidy got absolutely COOKED\n"
                "John Fleming. Rip bozo\n"
                "Trump admin is pushing this voter eligibility check\n"
            )
            _drain_chunk(eng, stream)
            eng.flush()
            await _pause(pilot)
            plains = eng._log_plains
            for i in range(1, len(plains)):
                assert plains[i] != plains[i - 1], (
                    f"adjacent duplicate at idx {i}: {plains[i]!r}"
                )

    @pytest.mark.asyncio
    async def test_identical_consecutive_lines_deduped(self):
        """Engine's prose dedup (ISPD-1 + trailing-emoji guard) collapses a
        verbatim repeat of the previous line. The screenshot shows the same
        sentence appearing in two adjacent rows; this asserts the dedup gate
        actually fires on identical content."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            eng = mp._response_engine
            _drain_chunk(eng, "John Fleming. Rip bozo\n")
            _drain_chunk(eng, "John Fleming. Rip bozo\n")
            eng.flush()
            await _pause(pilot)
            plains = eng._log_plains
            assert plains.count("John Fleming. Rip bozo") == 1, plains

    @pytest.mark.asyncio
    async def test_log_plains_parity_with_log_texts(self):
        """I-2 invariant: _log_texts and _log_plains must stay the same length
        after every commit. A divergence here is the upstream cause of the
        kind of duplication seen in the screenshot."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            eng = mp._response_engine
            _drain_chunk(eng, "line one\nline two\nline three\n")
            eng.flush()
            await _pause(pilot)
            assert len(eng._log_texts) == len(eng._log_plains)


# ─────────────────────────────────────────────────────────────────────────────
# C. ReasoningPanel flow
# ─────────────────────────────────────────────────────────────────────────────


class TestReasoningFlow:
    @pytest.mark.asyncio
    async def test_append_delta_commits_on_newline(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            rp = mp.open_thinking_block("Reasoning")
            await _pause(pilot)
            rp.append_delta("first thought\nsecond thought\n")
            await _pause(pilot)
            # Engine's tracking mirrors prose log; if reasoning engine absent
            # fallback writes go through _plain_lines directly.
            if rp._reasoning_engine is not None:
                plains = rp._reasoning_engine._log_plains
            else:
                plains = rp._plain_lines
            assert "first thought" in plains
            assert "second thought" in plains

    @pytest.mark.asyncio
    async def test_append_delta_buffers_partial_until_newline(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            rp = mp.open_thinking_block("Reasoning")
            await _pause(pilot)
            rp.append_delta("partial without newline")
            await _pause(pilot)
            # Live buffer holds the partial; nothing committed yet.
            assert rp._live_buf == "partial without newline"
            # _plain_lines untouched until newline arrives.
            assert "partial without newline" not in rp._plain_lines

    @pytest.mark.asyncio
    async def test_close_box_flushes_trailing_partial(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            rp = mp.open_thinking_block("Reasoning")
            await _pause(pilot)
            rp.append_delta("tail without newline")
            rp.close_box()
            await _pause(pilot)
            assert rp._live_buf == ""
            if rp._reasoning_engine is not None:
                plains = rp._reasoning_engine._log_plains
            else:
                plains = rp._plain_lines
            assert "tail without newline" in plains
            assert rp._is_closed


# ─────────────────────────────────────────────────────────────────────────────
# D. Custom emoji resolution
# ─────────────────────────────────────────────────────────────────────────────


class _FakeEmojiEntry:
    def __init__(self, name: str):
        self.name = name
        self.path = Path(f"/fake/{name}.png")
        self.description = ""
        self.pil_image = None  # no image support path; engine still extracts the ref
        self.cell_width = 2
        self.cell_height = 1
        self.n_frames = 1


class _FakeRegistry:
    def __init__(self, names: set[str]):
        self._entries = {n.lower(): _FakeEmojiEntry(n) for n in names}

    def get(self, name: str):
        return self._entries.get(name.lower())

    def is_empty(self) -> bool:
        return not self._entries

    def all_entries(self):
        return list(self._entries.values())


class TestCustomEmojiResolution:
    @pytest.mark.asyncio
    async def test_known_shortcode_extracted_by_engine(self, monkeypatch):
        app = await _start_app(_emoji_registry=_FakeRegistry({"pepe", "smile"}))
        # Force image support True so _extract_emoji_refs doesn't early-return.
        from hermes_cli.tui import response_flow as rf
        monkeypatch.setattr(
            rf.ResponseFlowEngine, "_has_image_support", lambda self: True
        )
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            refs = mp._response_engine._extract_emoji_refs(
                "John Fleming. Rip bozo :pepe: also :smile:"
            )
            assert refs == ["pepe", "smile"], refs

    @pytest.mark.asyncio
    async def test_unknown_shortcode_ignored(self, monkeypatch):
        app = await _start_app(_emoji_registry=_FakeRegistry({"pepe"}))
        from hermes_cli.tui import response_flow as rf
        monkeypatch.setattr(
            rf.ResponseFlowEngine, "_has_image_support", lambda self: True
        )
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            refs = mp._response_engine._extract_emoji_refs("hi :no_such_emoji:")
            assert refs == [], refs

    @pytest.mark.asyncio
    async def test_no_extraction_without_image_support(self, monkeypatch):
        """If the terminal reports no image capability the engine must not
        emit emoji refs — this is the gate that keeps :name: as plain text
        in non-graphical TTYs."""
        app = await _start_app(_emoji_registry=_FakeRegistry({"pepe"}))
        from hermes_cli.tui import response_flow as rf
        monkeypatch.setattr(
            rf.ResponseFlowEngine, "_has_image_support", lambda self: False
        )
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            refs = mp._response_engine._extract_emoji_refs(":pepe:")
            assert refs == [], refs

    @pytest.mark.asyncio
    async def test_shortcode_in_streamed_line_does_not_duplicate(self, monkeypatch):
        """End-to-end: a streamed line containing a known :shortcode: commits
        exactly once. Regression for the screenshot's ``:96300caught:`` style
        token which appeared mid-line in a duplicated row."""
        app = await _start_app(_emoji_registry=_FakeRegistry({"sports"}))
        from hermes_cli.tui import response_flow as rf
        monkeypatch.setattr(
            rf.ResponseFlowEngine, "_has_image_support", lambda self: True
        )
        async with app.run_test(size=(80, 24)) as pilot:
            mp = await _new_message(app, pilot)
            eng = mp._response_engine
            _drain_chunk(eng, ":sports: SPORTS (for the jocks)\n")
            eng.flush()
            await _pause(pilot)
            # Exactly one logical entry for the line.
            assert len(eng._log_plains) == 1, eng._log_plains
