"""Historical reads preserve content, order, and anchors without live side effects."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static

from hermes_cli.tui.transcript.replay import historical_factory, HistoricalEntry, ManualHistoryReader, RecoveryReader
from hermes_cli.tui.transcript.policy import POLICY, encoded_size
from tests.tui.test_transcript_capture import make_capture, entries, finish


class HistoryPanel(VerticalScroll):
    def _live_anchor(self):
        return self.query_one("#live-chrome")


class HistoryApp(App):
    def __init__(self, service, live=()):
        super().__init__()
        self.service = service
        self.live = live

    def compose(self) -> ComposeResult:
        with HistoryPanel(id="output"):
            yield ManualHistoryReader(self.service, id="history")
            yield from self.live
            yield Static("Live chrome", id="live-chrome")


@pytest.mark.asyncio
async def test_replay_cannot_execute_or_notify(tmp_path):
    db, service = make_capture(tmp_path)
    service.capture_surface("bash", "synthetic bash output", {"command": "synthetic command", "phase": "DONE"})
    row = entries(service)[0]
    segments = service.store.read_segments(row["entry_id"], row["current_revision"], None, 4096).records
    app = HistoryApp(service, [historical_factory(row, segments)])
    with patch("subprocess.Popen") as process, patch("hermes_cli.tui.services.bash_service.BashService.run") as execute:
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.query(HistoricalEntry)
            process.assert_not_called()
            execute.assert_not_called()
            service.app.cli.agent.interrupt.assert_not_called()
    finish(db, service)


@pytest.mark.asyncio
async def test_historical_outcomes_do_not_mutate_live_plan(tmp_path):
    db, service = make_capture(tmp_path)
    for phase in ("DONE", "ERROR", "CANCEL", "STARTED"):
        entry_id = service.capture_surface("tool", "synthetic result", {"phase": phase})
    rows = entries(service)
    views = [historical_factory(row, ()) for row in rows]
    app = HistoryApp(service, views)
    with patch("hermes_cli.tui.services.tools.ToolRenderingService.start_tool_call") as start:
        async with app.run_test() as pilot:
            await pilot.pause()
            for row, view in zip(rows, views):
                assert view._history_entries == {row["entry_id"]: row["current_revision"]}
                assert view.view_state.historical and view.view_state.density is not None
                assert not hasattr(view, "live_by_id")
            assert views[-1].view_state.phase == "interrupted"
            start.assert_not_called()
    finish(db, service)


@pytest.mark.asyncio
async def test_replay_preserves_semantics_across_theme_and_width(tmp_path):
    db, service = make_capture(tmp_path)
    service.begin_turn("synthetic question")
    service.write_assistant("**synthetic bold**\n\n```python\nprint(1)\n```\n")
    service.flush_assistant()
    rows = entries(service)
    code = next(row for row in rows if row["metadata"].get("projection_kind") == "code")
    segments = service.store.read_segments(code["entry_id"], code["current_revision"], None, 4096).records
    for width in (40, 120):
        app = HistoryApp(service, [historical_factory(code, segments)])
        async with app.run_test(size=(width, 24)) as pilot:
            await pilot.pause()
            view = app.query_one(HistoricalEntry)
            assert view.segments[0]["text"] == "print(1)\n"
            assert view.segments[0]["continuation"]["language"] == "python"
    finish(db, service)


@pytest.mark.asyncio
async def test_missing_content_keeps_history_position(tmp_path):
    db, service = make_capture(tmp_path)
    entry_id = service.capture_surface("media", "", {"reference": "missing-synthetic.png", "media_unavailable": True})
    row = entries(service)[0]
    unavailable = historical_factory(row, (), unavailable="History unavailable")
    future = historical_factory(dict(row, format_version=100), ())
    unknown = historical_factory(dict(row, kind="unknown-future-kind"), ())
    media = historical_factory(row, ())
    app = HistoryApp(service, [unavailable, future, unknown, media])
    async with app.run_test() as pilot:
        await pilot.pause()
        assert [view.descriptor["entry_id"] for view in app.query(HistoricalEntry)] == [entry_id] * 4
        assert any("History unavailable" in str(widget.render()) for widget in app.query(Static))
        assert any("unsupported format" in str(widget.render()) for widget in app.query(Static))
        assert any("unknown entry kind" in str(widget.render()) for widget in app.query(Static))
        assert any("Media unavailable" in str(widget.render()) for widget in app.query(Static))
    finish(db, service)


@pytest.mark.asyncio
async def test_manual_page_preserves_reading_anchor(tmp_path):
    db, service = make_capture(tmp_path)
    for index in range(4):
        service.capture_surface("prose", f"synthetic entry {index}\n" * 10)
    rows = entries(service)
    live = []
    for row in rows[2:]:
        widget = Static("synthetic live output\n" * 12)
        widget._history_entries = {row["entry_id"]: row["current_revision"]}
        live.append(widget)
    app = HistoryApp(service, live)
    async with app.run_test(size=(80, 20)) as pilot:
        await pilot.pause()
        reader = app.query_one(ManualHistoryReader)
        panel = app.query_one(HistoryPanel)
        panel.scroll_to(y=5, animate=False, immediate=True)
        await pilot.pause()
        anchor = live[0]
        original_y = anchor.region.y
        await reader.load_earlier()
        await reader.load_earlier()
        await pilot.pause()
        assert anchor.region.y == original_y
        history = list(app.query(HistoricalEntry))
        assert history and history[0].descriptor["entry_seq"] < rows[2]["entry_seq"]
        assert list(panel.children)[-1].id == "live-chrome"
        assert len(history) == 1
        reader.entry = dict(rows[2])
        reader.entry_cursor = rows[2]["entry_seq"]
        reader.cursor = None
        entered, release = __import__("threading").Event(), __import__("threading").Event()
        original_read = service.store.read_segments
        def delayed(*args, **kwargs):
            entered.set()
            release.wait(5)
            return original_read(*args, **kwargs)
        service.store.read_segments = delayed
        pending = asyncio.create_task(reader.load_earlier())
        await asyncio.to_thread(entered.wait, 2)
        service.project(rows[2]["entry_id"], "synthetic correction", replace=True, sealed=True)
        from tests.tui.test_transcript_capture import drain
        await asyncio.to_thread(drain, service)
        corrected = service._entries[rows[2]["entry_id"]]["revision"]
        live[0]._history_entries[rows[2]["entry_id"]] = corrected
        release.set()
        await pending
        assert len(list(app.query(HistoricalEntry))) == 1
        assert reader.entry["current_revision"] == corrected
        assert reader.entry_cursor == rows[2]["entry_seq"]
        service.store.read_segments = original_read
    finish(db, service)


@pytest.mark.asyncio
async def test_large_entry_replay_reads_only_requested_segments(tmp_path):
    policy = replace(POLICY, source_chunk_bytes=4096, read_page_bytes=8192)
    db, service = make_capture(tmp_path, policy)
    entry = service.capture_surface("prose", "synthetic large output " * 2000)
    rows = entries(service)
    revision = rows[0]["current_revision"]
    original = service.store.read_segments
    sizes = []
    def bounded(*args, **kwargs):
        page = original(*args, **kwargs)
        sizes.append(sum(encoded_size(segment) for segment in page.records))
        return page
    service.store.read_segments = bounded
    app = HistoryApp(service)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        reader = app.query_one(ManualHistoryReader)
        for _ in range(40):
            if reader.exhausted:
                break
            await reader.load_earlier()
        assert reader.exhausted
        keys = [key for widget in app.query(HistoricalEntry) for key in widget._history_keys]
        assert len(keys) == len(set(keys))
        assert len(keys) == service._entries[entry]["segments"]
        assert all(key[:2] == (entry, revision) for key in keys)
        assert max(sizes) <= policy.read_page_bytes
    finish(db, service)


@pytest.mark.asyncio
async def test_historical_mutation_outcomes_do_not_reclassify_or_enable_retry(tmp_path):
    """Restarted history preserves old outcomes without executing live actions."""
    import json
    from textual.widgets import Button
    db, service = make_capture(tmp_path)
    cases = [
        ({"bytes_written": 0, "lint": {"status": "error"}}, "DONE", "success"),
        ({"success": False}, "ERROR", "error"),
        ({"bytes_written": 12, "lint": {"status": "error"}}, "ERROR", "error"),
    ]
    for index, (payload, phase, outcome) in enumerate(cases):
        call_id, attempt = f'historical-{index}', f'attempt-{index}'
        service.tool_start(call_id, attempt, "write_file", {"path": "/synthetic/result.py"})
        service.tool_complete(call_id, attempt, json.dumps(payload),
                              {"phase": phase, "outcome": outcome})
    original = entries(service)
    finish(db, service)
    from hermes_state import SessionDB
    from hermes_cli.tui.services.transcript import TranscriptService
    db = SessionDB(tmp_path / "state.db")
    cli = SimpleNamespace(config={"display": {}},
                          agent=Mock(), preflight_output_history=lambda: (db, "synthetic-session"))
    service = TranscriptService(SimpleNamespace(cli=cli, _event_loop=None,
                                                _unmounting=False, _svc_bash=Mock()))
    assert service.preflight()
    try:
        rows = entries(service)
        assert [(row["entry_id"], row["current_revision"], row["metadata"])
                for row in rows] == [
                    (row["entry_id"], row["current_revision"], row["metadata"])
                    for row in original
                ]
        views = [historical_factory(
            row, service.store.read_segments(row["entry_id"], row["current_revision"], None, 4096).records,
        ) for row in rows]
        app = HistoryApp(service, views)
        with (
            patch("agent.tool_result_classification.classify_tool_failure") as classify,
            patch("hermes_cli.tui.services.tools.ToolRenderingService.start_tool_call") as start,
            patch("hermes_cli.tui.services.tools.ToolRenderingService.retry_tool_call") as retry,
            patch("hermes_cli.tui.services.plan_sync.PlanSyncBroker.on_view_state") as plan,
        ):
            async with app.run_test() as pilot:
                await pilot.pause()
                for view, (_, phase, outcome) in zip(views, cases):
                    assert view.view_state.phase == phase
                    assert view.descriptor["metadata"]["outcome"] == outcome
                    assert view.view_state.historical
                    buttons = list(view.query(Button))
                    assert len(buttons) == 1 and buttons[0].has_class("history-copy")
                classify.assert_not_called()
                start.assert_not_called()
                retry.assert_not_called()
                plan.assert_not_called()
                service.app.cli.agent.retry_tool.assert_not_called()
    finally:
        finish(db, service)


@pytest.mark.asyncio
async def test_empty_terminal_replay_matches_the_completed_display(tmp_path, monkeypatch):
    """Historical empty success must not expose the terminal JSON envelope."""
    from tests.tui.test_transcript_capture import capture_empty_terminal
    db, service = make_capture(tmp_path)
    try:
        raw, row = await capture_empty_terminal(monkeypatch, service)
        segments = service.store.read_segments(row["entry_id"], row["current_revision"], None, 4096).records
        view = historical_factory(row, segments)
        app = HistoryApp(service, [view])
        async with app.run_test() as pilot:
            await pilot.pause()
            assert view.view_state.phase == "DONE"
            assert "".join(segment["text"] for segment in view.segments) == ""
            assert all(raw not in str(widget.render()) for widget in app.query(Static))
    finally:
        finish(db, service)


def test_history_lexer_reuses_rich_lexer_without_changing_output():
    """Cold paging looked up a pygments lexer per row (THQ-D5); the cache must not change highlighting."""
    from rich.console import Console
    from rich.syntax import Syntax
    from hermes_cli.tui.transcript.replay import history_lexer

    assert history_lexer("python") is history_lexer("python")
    assert history_lexer("no-such-language") is None
    code = "def f(x):\n    return x + 1  # note\n"

    def render(lexer):
        console = Console(width=60, color_system="truecolor", force_terminal=True)
        with console.capture() as capture:
            console.print(Syntax(code, lexer, theme="monokai", word_wrap=False, padding=0))
        return capture.get()

    assert render(history_lexer("python")) == render("python")
