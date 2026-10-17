"""Confirm destructive commands before conversation state can be lost."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from textual.css.query import NoMatches

from hermes_cli.tui.overlays import InterruptKind, InterruptOverlay
from hermes_cli.tui.overlays._adapters import make_slash_confirm_payload, SLASH_CONFIRM_TIMEOUT_S
from hermes_cli.tui.overlays.interrupt import InterruptPayload, _MAX_QUEUE_DEPTH
from hermes_cli.tui.services.commands import CommandsService


class TestSlashConfirmOverlay:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("action", ["defaults", "enter", "escape", "keys", "timeout"])
    async def test_safe_selection_and_resolution(self, action):
        """Mounted key routing and timeout must preserve the cancel default."""
        from tests.tui.test_slash_command_overlays import _make_app
        app = _make_app()
        resolved = []
        async with app.run_test(size=(100, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)
            payload = make_slash_confirm_payload("clear", "detail", resolved.append)
            ov.present(payload)
            assert ov.has_class("--urgency-danger")
            await pilot.pause()
            assert ov.current_kind == InterruptKind.SLASH_CONFIRM
            assert payload.choices[payload.selected].id == "cancel"
            assert payload.countdown_s == SLASH_CONFIRM_TIMEOUT_S
            if action == "defaults":
                return
            if action == "keys":
                for name in ("question", "choices", "detail"):
                    assert ov.query_one(f"#slash-confirm-{name}")
                assert ov.query_one("#interrupt-countdown").display
                await pilot.press("up")
                assert payload.selected == 1
                assert "Always Approve ←" in str(ov.query_one("#slash-confirm-choices").render())
                await pilot.press("down")
                assert payload.selected == 2
                assert "Cancel ←" in str(ov.query_one("#slash-confirm-choices").render())
                return
            if action == "timeout":
                payload.deadline = 0.01
                ov._tick_countdown()
                expected = ""
            else:
                await pilot.press(action)
                expected = "cancel" if action == "enter" else "__cancel__"
            assert resolved == [expected]
            assert ov.current_kind is None


class TestDestructiveSlashGate:
    @pytest.fixture
    def gate(self):
        app = MagicMock()
        app._clear_animation_in_progress = False
        app.query.return_value = [object()]
        ov = SimpleNamespace(current_kind=None, _queue=[], present=MagicMock())
        app.query_one.return_value = ov
        svc = CommandsService(app)
        app._svc_commands = svc
        svc.handle_clear_tui = MagicMock(return_value=None)
        with patch("cli.load_cli_config", return_value={}) as load, patch("cli.save_config_value", return_value=True) as save:
            yield app, svc, ov, load, save

    @pytest.mark.parametrize("text", ["/clear", "/new", "/new Refactor auth", "/reset", "/Reset Refactor auth"])
    @pytest.mark.parametrize("choice", ["once", "cancel", "", "__cancel__", "always"])
    def test_confirmation_controls_destruction_and_preserves_original_text(self, gate, text, choice):
        """Only approval can start a worker or queue the original title text."""
        app, svc, ov, load, save = gate
        assert svc.handle_tui_command(text) is True
        app.run_worker.assert_not_called()
        app.cli._pending_input.put.assert_not_called()
        payload = ov.present.call_args.args[0]
        assert payload.kind == InterruptKind.SLASH_CONFIRM
        assert ov.present.call_args.kwargs == {"replace": False}
        payload.on_resolve(choice)
        approved = choice in ("once", "always")
        if text == "/clear":
            assert app.run_worker.call_count == int(approved)
        elif approved:
            app.cli._pending_input.put.assert_called_once_with(text)
        else:
            app.cli._pending_input.put.assert_not_called()
        if not approved:
            app._flash_hint.assert_called_with(f"/{text.split()[0][1:].lower()} cancelled", 2.0)
        if choice == "always":
            save.assert_called_once_with("approvals.destructive_slash_confirm", False)

    @pytest.mark.parametrize("text", ["/clear", "/new", "/new Refactor auth"])
    @pytest.mark.parametrize("reason", ["disabled", "empty", "missing"])
    def test_bypass_runs_command_without_prompt(self, gate, text, reason):
        """Opt-out, empty history, and a missing overlay keep commands available."""
        app, svc, ov, load, save = gate
        if reason == "disabled":
            load.return_value = {"approvals": {"destructive_slash_confirm": False}}
        elif reason == "empty":
            app.query.return_value = []
        else:
            app.query_one.side_effect = NoMatches("missing")
        assert svc.handle_tui_command(text) is True
        ov.present.assert_not_called()
        if text == "/clear":
            app.run_worker.assert_called_once()
        else:
            app.cli._pending_input.put.assert_called_once_with(text)

    @pytest.mark.parametrize("config", [None, {"approvals": None}, {"approvals": []}, RuntimeError("read failed")])
    def test_bad_config_requires_confirmation(self, gate, config, caplog):
        """A malformed or unreadable config must keep the destructive gate on."""
        app, svc, ov, load, save = gate
        if isinstance(config, Exception):
            load.side_effect = config
        else:
            load.return_value = config
        svc.handle_tui_command("/clear")
        ov.present.assert_called_once()
        app.run_worker.assert_not_called()
        assert any(record.exc_info for record in caplog.records)

    @pytest.mark.parametrize("state", ["current", "queued", "full"])
    def test_pending_prompts_are_preserved(self, gate, state):
        """Repeated commands and a full queue must not evict an agent prompt."""
        app, svc, ov, load, save = gate
        if state == "current":
            ov.current_kind = InterruptKind.SLASH_CONFIRM
        elif state == "queued":
            ov._queue = [make_slash_confirm_payload("new", "detail", lambda value: None)]
        else:
            ov._queue = [InterruptPayload(kind=InterruptKind.APPROVAL)] * _MAX_QUEUE_DEPTH
        before = list(ov._queue)
        svc.handle_tui_command("/new")
        ov.present.assert_not_called()
        assert ov._queue == before
        app.cli._pending_input.put.assert_not_called()
        app._flash_hint.assert_called_with("Too many pending prompts" if state == "full" else "A confirmation is already open", 2.0)

    def test_save_failure_warns_and_runs_once(self, gate):
        """A failed opt-out save must warn without blocking the approved command."""
        app, svc, ov, load, save = gate
        save.return_value = False
        svc.handle_tui_command("/new")
        ov.present.call_args.args[0].on_resolve("always")
        assert "Could not save" in app._flash_hint.call_args_list[0].args[0]
        app.cli._pending_input.put.assert_called_once_with("/new")

    def test_missing_queue_does_not_claim_new_session(self, gate, caplog):
        """An unavailable CLI queue must report failure before the success hint."""
        app, svc, ov, load, save = gate
        app.cli = SimpleNamespace()
        svc.handle_tui_command("/new")
        ov.present.call_args.args[0].on_resolve("once")
        app._flash_hint.assert_called_once_with("/new unavailable", 2.0)
        assert "pending" in caplog.text

    def test_clear_guard_prevents_second_worker(self, gate):
        """Approval must retain the clear worker's existing reentry guard."""
        app, svc, ov, load, save = gate
        app._clear_animation_in_progress = True
        svc.handle_tui_command("/clear")
        ov.present.call_args.args[0].on_resolve("once")
        app.run_worker.assert_not_called()

    def test_running_agent_is_not_interrupted(self, gate):
        """Confirmed new sessions queue without changing the running turn."""
        app, svc, ov, load, save = gate
        app.agent_running = True
        svc.handle_tui_command("/new")
        ov.present.call_args.args[0].on_resolve("once")
        app.cli._pending_input.put.assert_called_once_with("/new")
        app.cli.agent.interrupt.assert_not_called()
