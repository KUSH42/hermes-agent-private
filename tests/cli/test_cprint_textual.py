"""Keep complete assistant lines on the same Textual path as partial tokens."""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

import cli
from hermes_cli.tui.services.io import IOService


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [
    "Complete answer 😀 :tada:",
    "MEDIA: /tmp/synthetic-chart.png",
    "A reference [^1].\n[^1]: Synthetic footnote.",
    "[CITE:1 Example — https://example.invalid/reference]\n",
    "\x9b31mColored answer\x9b0m",
])
async def test_complete_lines_reach_textual_queue_without_losing_content(monkeypatch, text):
    app = SimpleNamespace(
        _event_loop=asyncio.get_running_loop(),
        _output_queue=asyncio.Queue(maxsize=8),
        _io_dropped_event=threading.Event(),
        _io_pressure_event=threading.Event(),
        _io_dropped_lock=threading.Lock(),
        _io_dropped_chunks_this_turn=0,
        status_output_dropped=False,
        status_output_pressure=False,
    )
    app.io = IOService(app)
    monkeypatch.setattr(cli, "_hermes_app", app)
    terminal_print = Mock()
    monkeypatch.setattr(cli, "_pt_print", terminal_print)

    await asyncio.to_thread(cli._cprint, text)

    expected = cli._normalize_ansi_c1(text)
    if not expected.endswith("\n"):
        expected += "\n"
    assert not app._output_queue.empty(), "Complete lines must reach the Textual consumer."
    assert app._output_queue.get_nowait() == expected
    terminal_print.assert_not_called()


@pytest.mark.asyncio
async def test_complete_reply_body_remains_visible_in_mounted_textual_message(monkeypatch):
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.widgets import LiveLineWidget, OutputPanel

    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        monkeypatch.setattr(cli, "_hermes_app", app)
        terminal_print = Mock()
        monkeypatch.setattr(cli, "_pt_print", terminal_print)
        panel = app.query_one(OutputPanel)
        live = panel.query_one(LiveLineWidget)
        live._tw_enabled = False
        live._blink_enabled = False
        app.agent_running = True
        await pilot.pause()

        await asyncio.to_thread(cli._cprint, "Answer body 😀\nSecond paragraph.\nClosing question?")
        await pilot.pause()
        app.agent_running = False
        await pilot.pause()

        message = panel.current_message
        assert message is not None
        visible = message.all_prose_text()
        assert "Answer body 😀" in visible
        assert "Second paragraph." in visible
        assert "Closing question?" in visible
        terminal_print.assert_not_called()
