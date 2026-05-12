"""Tests for LIFE-V2-6: classifier pool cooperative cancel.

STR-CLASSIFIER-POOL-LEAK: Future.cancel() returns False when RUNNING;
cancel_event gives pool a signal to drop enqueued work.
"""
from __future__ import annotations

import concurrent.futures
import threading
import types
from unittest.mock import MagicMock, patch


class TestClassifierCooperativeCancel:
    """LIFE-V2-6: cancel_event is set on timeout, _classify_with_cancel respects it."""

    def test_cancel_event_set_on_timeout(self):
        """LIFE-V2-6: when Future times out, cancel_event.set() is called."""
        from hermes_cli.tui.services import tools as tools_mod

        cancel_events_seen = []

        def fake_submit(fn, payload, cancel_event):
            cancel_events_seen.append(cancel_event)
            fut = concurrent.futures.Future()
            # Leave future in pending state so result() times out
            return fut

        with patch.object(tools_mod._CLASSIFIER_EXECUTOR, "submit", side_effect=fake_submit):
            with patch.object(tools_mod, "_CLASSIFIER_TIMEOUT_S", 0.001):
                tools_mod._classify_with_timeout("payload")

        assert len(cancel_events_seen) == 1
        assert cancel_events_seen[0].is_set(), "cancel_event must be set after timeout"

    def test_classify_with_cancel_returns_text_if_cancelled(self):
        """LIFE-V2-6: _classify_with_cancel returns TEXT ResultKind when event is pre-set."""
        from hermes_cli.tui.services.tools import _classify_with_cancel
        from hermes_cli.tui.tool_payload import ResultKind

        cancel_event = threading.Event()
        cancel_event.set()

        result = _classify_with_cancel("some payload", cancel_event)

        assert result.kind == ResultKind.TEXT
        assert result.confidence == 0.0

    def test_starvation_count_increments_on_timeout(self):
        """LIFE-V2-6: _pool_starvation_count increments by 1 for each timeout."""
        from hermes_cli.tui.services import tools as tools_mod

        def fake_submit(fn, payload, cancel_event):
            fut = concurrent.futures.Future()
            return fut

        original_count = tools_mod._pool_starvation_count

        with patch.object(tools_mod._CLASSIFIER_EXECUTOR, "submit", side_effect=fake_submit):
            with patch.object(tools_mod, "_CLASSIFIER_TIMEOUT_S", 0.001):
                tools_mod._classify_with_timeout("payload1")
                tools_mod._classify_with_timeout("payload2")

        assert tools_mod._pool_starvation_count == original_count + 2, (
            "_pool_starvation_count must increment once per timeout"
        )
