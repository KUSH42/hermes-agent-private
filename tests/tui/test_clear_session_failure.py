"""A session reset failure must keep the interface usable for recovery."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.services.commands import CommandsService


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [TimeoutError(), RuntimeError("synthetic failure")])
async def test_clear_reset_failure_preserves_messages_and_focus_for_recovery(error):
    panel = MagicMock()
    composer = MagicMock()
    app = SimpleNamespace(
        query=MagicMock(return_value=[panel]),
        query_one=MagicMock(return_value=composer),
        cli=MagicMock(),
        _flash_hint=MagicMock(),
        _clear_animation_in_progress=True,
    )
    app.cli.new_session.side_effect = error
    service = CommandsService.__new__(CommandsService)
    service.app = app

    with patch("hermes_cli.tui.services.commands.asyncio.sleep"), patch(
        "hermes_cli.tui.services.commands._log"
    ) as log:
        await service.handle_clear_tui()

    app.cli.new_session.assert_called_once_with(silent=True)
    panel.styles.animate.assert_called_with("opacity", value=1.0, duration=0.0)
    composer.focus.assert_called_once_with()
    app._flash_hint.assert_called_once_with(
        "Session reset failed. See log for details.", 5.0
    )
    log.exception.assert_called_once_with("Clear session reset failed")
    assert app._clear_animation_in_progress is False
    app.cli._push_tui_status.assert_not_called()


@pytest.mark.asyncio
async def test_clear_success_removes_prior_archive_and_restores_composer(tmp_path):
    """A completed slash reset must retire visible history through its archive owner."""
    import asyncio

    from hermes_cli.tui.input.widget import HermesInput
    from tests.tui.test_transcript_rollout import make_app, ready
    from tests.tui.test_transcript_store import batch, make_store

    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("synthetic prior transcript"))
    app = make_app(db, store.session_id)
    try:
        async with app.run_test(size=(100, 35)) as pilot:
            await ready(app)
            await pilot.pause()
            service = app._svc_transcript
            window = app._output_panel.history_window
            assert "entry" in window.views
            old_view = window.views["entry"]
            loop = asyncio.get_running_loop()

            async def reset_archive():
                transition = await service.prepare_session_transition("new")
                db.ensure_session("synthetic-clear-child", source="cli")
                app.cli.session_id = "synthetic-clear-child"
                await service.complete_session_transition(
                    app.cli.session_id, "new", transition["token"], store.session_id
                )

            def new_session(*, silent):
                assert silent is True
                asyncio.run_coroutine_threadsafe(reset_archive(), loop).result(timeout=10)

            app.cli.new_session.side_effect = new_session
            with patch.object(app, "_flash_hint") as flash:
                assert app._svc_commands.handle_tui_command("/clear") is True
                workers = list(app.workers)
                clear_workers = [worker for worker in workers if worker.group == "clear"]
                assert len(clear_workers) == 1
                await clear_workers[0].wait()
                await pilot.pause()
                app.cli.new_session.assert_called_once_with(silent=True)
                flash.assert_any_call("✨  Fresh start!", 2.0)
            assert old_view not in app._output_panel.walk_children()
            assert service.store.session_id == "synthetic-clear-child"
            assert service.store.history_extent()["entries"] == 0
            assert not service.input_gated
            assert app.focused is app.query_one(HermesInput)
            assert app._clear_animation_in_progress is False
    finally:
        db.close()
