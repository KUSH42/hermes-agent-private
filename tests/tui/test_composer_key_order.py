"""Fast editing must preserve key arrival order and existing key routes."""

from __future__ import annotations

import inspect
from unittest.mock import MagicMock, patch

import pytest
from textual import events
from textual.app import App

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.input import HermesInput
from hermes_cli.tui.services.keys import KeyDispatchService


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,column,keys,expected,bash,focused",
    [
        ("ab", 2, ("backspace", "x"), "ax", False, True),
        ("ab", 2, ("left", "x"), "axb", False, True),
        ("ab cd", 5, ("ctrl+w", "x"), "ab x", False, True),
        ("ab", 1, ("delete", "x"), "ax", False, True),
        ("ab", 2, ("x", "backspace"), "ab", False, True),
        ("!ls", 1, ("backspace",), "ls", True, True),
        ("ab", 2, ("backspace", "x"), "ab", False, False),
    ],
)
async def test_ko1_burst_order_matches_table(text, column, keys, expected, bash, focused):
    """Queued corrections must preserve characters and non-composer routes."""
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        inp = app.query_one(HermesInput)
        inp.load_text(text)
        inp.move_cursor((0, column))
        inp.set_class(bash, "--bash-mode")
        (inp if focused else app.query_one("#output-panel")).focus()
        await pilot.pause()
        assert inp.has_focus is focused
        for key in keys:
            app.post_message(events.Key(key, key if len(key) == 1 else None))
        await pilot.pause()
        assert inp.text == expected
        if bash:
            assert not inp.has_class("--bash-mode")


@pytest.mark.asyncio
async def test_ko1_editing_key_updates_last_keypress_time():
    """Locally consumed edits must keep activity notifications quiet."""
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        inp = app.query_one(HermesInput)
        inp.load_text("ab")
        inp.focus()
        await pilot.pause()
        app._last_keypress_time = 0.0
        event = events.Key("backspace", None)
        with patch.object(KeyDispatchService, "dispatch_key") as dispatch:
            await inp._on_key(event)
        dispatch.assert_not_called()
        assert event._stop_propagation
        assert event._no_default_action
        assert app._last_keypress_time > 0.0


@pytest.mark.asyncio
async def test_ko1_ctrl_c_still_reaches_dispatch_key():
    """The global copy and interrupt handler must still receive Ctrl+C."""
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        inp = app.query_one(HermesInput)
        inp.load_text("ab")
        inp.focus()
        inp.action_select_all()
        await pilot.pause()
        with patch.object(KeyDispatchService, "dispatch_key") as dispatch:
            app.post_message(events.Key("ctrl+c", None))
            await pilot.pause()
        assert any(call.args[-1].key == "ctrl+c" for call in dispatch.call_args_list)


@pytest.mark.asyncio
async def test_ko1_editing_key_restores_hidden_cursor():
    """An edit must show the cursor and restart its blink timer."""
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        inp = app.query_one(HermesInput)
        inp.load_text("ab")
        inp.focus()
        await pilot.pause()
        inp.cursor_blink = True
        inp._cursor_visible = False
        with patch.object(inp.blink_timer, "reset") as reset:
            await inp._on_key(events.Key("backspace", None))
        assert inp._cursor_visible
        reset.assert_called()


@pytest.mark.asyncio
async def test_ko1_delete_precedes_following_printable_key():
    """Delete and insertion can commute, so their action order must be checked."""
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        inp = app.query_one(HermesInput)
        inp.load_text("ab")
        inp.move_cursor((0, 1))
        inp.focus()
        await pilot.pause()
        calls = []
        delete = inp.action_delete_right
        insert = inp._replace_via_keyboard

        def record_delete():
            calls.append("delete")
            return delete()

        def record_insert(*args, **kwargs):
            calls.append("insert")
            return insert(*args, **kwargs)

        with patch.object(inp, "action_delete_right", record_delete), patch.object(inp, "_replace_via_keyboard", record_insert):
            app.post_message(events.Key("delete", None))
            app.post_message(events.Key("x", "x"))
            await pilot.pause()
        assert calls == ["delete", "insert"]


def test_ko1_app_check_bindings_signature():
    """Textual upgrades must expose changes to the private binding API."""
    parameters = inspect.signature(App._check_bindings).parameters
    assert list(parameters) == ["self", "key", "priority"]
    assert parameters["priority"].default is False
