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
