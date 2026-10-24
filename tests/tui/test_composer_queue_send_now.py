"""Enter queues while an agent runs; Ctrl+Enter / Ctrl+S send now (interrupt + queue).

Spec: ~/.hermes/2026-10-12-composer-queue-send-now-spec.md (QSN-1, QSN-2).
"""

import queue
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.input.widget import HermesInput
from tests.tui.test_composer_assist_write_site import _make_keys_svc

_HINT = "Queued — Ctrl+Enter or Ctrl+S to send now"


def _make_dispatch_app(agent_running: bool = True):
    """Stub app for KeyDispatchService.dispatch_input_submitted (spec: shared factory)."""
    svc, app = _make_keys_svc(agent_running=agent_running)
    app._svc_transcript.permit_input.return_value = True
    app.attached_images = []
    app.cli.agent = MagicMock()
    app.cli._pending_input = queue.Queue()
    app.cli._postamble_pending = False
    app.cli._reset_turn_state = MagicMock()
    app._flash_hint = MagicMock()
    inp = app.query_one.return_value
    inp._slash_commands = ["/steer", "/queue"]
    inp._slash_subcommands = {}
    return svc, app


def _queued(app):
    return list(app.cli._pending_input.queue)


def _hint_calls(app):
    return [c for c in app._flash_hint.call_args_list if c.args and "Queued —" in str(c.args[0])]


def test_enter_while_agent_running_queues_without_interrupt():
    """Enter must not kill the running turn: users type ahead while the agent works."""
    svc, app = _make_dispatch_app()
    svc.dispatch_input_submitted(SimpleNamespace(value="hello", interrupt=False))
    assert _queued(app) == ["hello"]
    app.cli.agent.interrupt.assert_not_called()
    app._flash_hint.assert_any_call(_HINT, 2.0)


def test_submit_now_while_agent_running_interrupts_and_queues():
    """Send-now exists so the user can stop the running turn and redirect the agent."""
    svc, app = _make_dispatch_app()
    svc.dispatch_input_submitted(SimpleNamespace(value="hello", interrupt=True))
    app.cli.agent.interrupt.assert_called_once()
    assert app._interrupt_source == "resubmit"
    assert _queued(app) == ["hello"]


def test_slash_enter_while_agent_running_steer_interrupts_queue_does_not():
    """/steer keeps its old interrupt-then-queue path (user decision 2026-10-13);
    /queue must not interrupt and must not show the plain-text hint."""
    svc, app = _make_dispatch_app()
    svc.dispatch_input_submitted(SimpleNamespace(value="/steer x", interrupt=False))
    app.cli.agent.interrupt.assert_called_once()
    assert _queued(app) == ["/steer x"]

    svc, app = _make_dispatch_app()
    svc.dispatch_input_submitted(SimpleNamespace(value="/queue x", interrupt=False))
    app.cli.agent.interrupt.assert_not_called()
    assert _queued(app) == ["/queue x"]
    assert _hint_calls(app) == []


def test_submit_now_when_idle_does_not_interrupt():
    """With no agent running, send-now must behave like Enter: nothing to interrupt."""
    svc, app = _make_dispatch_app(agent_running=False)
    svc.dispatch_input_submitted(SimpleNamespace(value="hello", interrupt=True))
    assert _queued(app) == ["hello"]
    assert _hint_calls(app) == []
    app.cli.agent.interrupt.assert_not_called()
    app.cli._reset_turn_state.assert_called_once()


def _app_with_agent():
    cli = MagicMock()
    cli.agent = MagicMock()
    cli._pending_input = queue.Queue()
    return HermesApp(cli=cli), cli


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["ctrl+enter", "ctrl+s"])
async def test_send_now_keys_reach_submit_now(key):
    """The bindings must reach the action in a real app, or send-now is dead code."""
    app, cli = _app_with_agent()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        # Archive preflight fails in the test env and gates input; bypass it
        # (same pattern as test_picker_command_enter_submit.py).
        app._svc_transcript.permit_input = lambda text=None: True
        cli.agent.interrupt.reset_mock()  # app startup calls interrupt twice
        inp = app.query_one(HermesInput)
        app.agent_running = True
        await pilot.pause()
        inp.load_text("hello")
        app.set_focus(inp)
        await pilot.pause()
        await pilot.press(key)
        await pilot.pause()
        cli.agent.interrupt.assert_called()
        assert "hello" in list(cli._pending_input.queue)


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["ctrl+enter", "ctrl+s"])
async def test_send_now_keys_ignored_when_locked(key):
    """A locked composer (undo prompt, browse mode) must never send."""
    app, cli = _app_with_agent()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        # Archive preflight fails in the test env and gates input; bypass it
        # (same pattern as test_picker_command_enter_submit.py).
        app._svc_transcript.permit_input = lambda text=None: True
        cli.agent.interrupt.reset_mock()  # app startup calls interrupt twice
        inp = app.query_one(HermesInput)
        app.agent_running = True
        await pilot.pause()
        inp.load_text("hello")
        inp._set_input_locked(True)
        await pilot.pause()
        inp.action_submit_now()  # proves the `disabled` guard
        await pilot.press(key)
        await pilot.pause()
        assert cli._pending_input.empty()
        cli.agent.interrupt.assert_not_called()
