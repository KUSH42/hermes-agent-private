"""App resize work must preserve Textual screen and pane delivery."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from textual import events
from textual.app import App
from textual.geometry import Size

from hermes_cli.tui.app import HermesApp
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import batch, make_store


@pytest.mark.parametrize("debounce", [False, True])
def test_app_debounce_preserves_pending_screen_resize(debounce):
    """Cancelling screen delivery leaves the pane at its previous size."""
    event = events.Resize(Size(100, 32), Size(100, 32))
    screen_timer = MagicMock()
    app_timer = MagicMock()
    app = SimpleNamespace(
        is_mounted=True,
        _unmounting=False,
        _resize_timer=screen_timer,
        _resize_event=event,
        _app_resize_timer=None,
        _pending_resize=None,
        _RESIZE_DEBOUNCE_S=HermesApp._RESIZE_DEBOUNCE_S,
        _flush_resize=MagicMock(),
        set_timer=MagicMock(return_value=app_timer),
        screen=MagicMock(),
        _background_screens=[],
    )
    if debounce:
        HermesApp.on_resize(app, event)
        app.set_timer.assert_called_once_with(
            HermesApp._RESIZE_DEBOUNCE_S, app._flush_resize
        )
    if not screen_timer.stop.called:
        App._check_resize(app)
    app.screen.post_message.assert_called_once_with(event)
    assert app._resize_event is None


def test_resize_burst_retires_only_the_prior_app_debounce():
    """Coalescing app work must keep Textual's pending screen timer alive."""
    prior = MagicMock()
    screen = MagicMock()
    replacement = MagicMock()
    event = events.Resize(Size(100, 32), Size(100, 32))
    app = SimpleNamespace(
        is_mounted=True,
        _unmounting=False,
        _resize_timer=screen,
        _app_resize_timer=prior,
        _pending_resize=None,
        _RESIZE_DEBOUNCE_S=HermesApp._RESIZE_DEBOUNCE_S,
        _flush_resize=MagicMock(),
        set_timer=MagicMock(return_value=replacement),
    )
    HermesApp.on_resize(app, event)
    prior.stop.assert_called_once_with()
    screen.stop.assert_not_called()
    assert app._app_resize_timer is replacement
    assert app._pending_resize is event


def test_app_resize_flush_keeps_pending_screen_delivery_alive():
    """Finishing app work must preserve the framework's pending resize."""
    screen_timer = MagicMock()
    app = SimpleNamespace(
        _unmounting=False,
        _pending_resize=events.Resize(Size(100, 32), Size(100, 32)),
        _app_resize_timer=MagicMock(),
        _resize_timer=screen_timer,
        _maybe_reload_emoji=MagicMock(),
        _apply_min_size_overlay=MagicMock(),
        _compact_manual=True,
        compact=False,
        _pane_manager=None,
    )
    HermesApp._flush_resize(app)
    assert app._app_resize_timer is None
    assert app._pending_resize is None
    assert app._resize_timer is screen_timer
    screen_timer.stop.assert_not_called()
    app._apply_min_size_overlay.assert_called_once_with(100, 32)


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(80, 24), (160, 48)])
async def test_saved_session_pane_receives_extra_resize_and_return(tmp_path, size):
    """A 100×32 resize must reach the archive pane from either accepted size."""
    db, store = make_store(tmp_path)
    try:
        store.append_batch("synthetic-capture", 1, batch())
        app = make_app(db, store.session_id)
        async with app.run_test(size=size) as pilot:
            await ready(app)
            panel = app._output_panel
            for target in ((100, 32), size):
                await pilot.resize_terminal(*target)
                await pilot.pause(0.2)
                assert tuple(app.size) == target
                assert panel._last_resize_geom == tuple(panel.size)
                assert panel.size.width != 0
                assert app._pending_resize is None
                assert app._app_resize_timer is None
    finally:
        db.close()
