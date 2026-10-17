"""Archive-only display: no live output route and no eviction path (AOD-2, AOD-3)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hermes_cli.tui.widgets.output_panel import OutputPanel
from tests.tui.test_stream_ingress import _store_dir, callback, finish, make_live, wait_worker  # noqa: F401 -- autouse fixture
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store


class TestLiveRouteRemoved:
    def test_aod_2_uncaptured_stream_events_release_without_display(self):
        """Deleting the live route must not leak ingress bytes or queue text nobody reads."""
        app, history, ingress = make_live()
        app._output_queue = asyncio.Queue(maxsize=8)
        app.io = Mock()
        assert history.capture_started is False
        before = ingress.payload_bytes
        seen = []
        ingress.deliver(callback('assistant', seen), 'synthetic prose')
        ingress.deliver(callback('flush', seen), )
        wait_worker(ingress)
        app._event_loop.run()
        assert app._output_queue.empty()
        assert ingress.payload_bytes == before
        assert history.ledger.payload_bytes == 0
        finish(ingress)


class TestTurnEndResidency:
    @pytest.mark.asyncio
    async def test_aod_3_turn_end_schedules_history_window(self, tmp_path):
        """The archive window owns residency, so a turn end must still ask it to reconcile."""
        db, store = make_store(tmp_path)
        app = make_app(db, store.session_id)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            window = app._output_panel.history_window
            window.schedule = Mock()
            app._svc_transcript._apply_display_notification = lambda *a, **k: None
            assert not hasattr(OutputPanel, 'evict_old_turns')
            app.agent_running = True
            await pilot.pause()
            before = window.schedule.call_count
            app.agent_running = False
            await pilot.pause()
            assert window.schedule.call_count - before == 1
        db.close()
