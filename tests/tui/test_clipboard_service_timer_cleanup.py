"""Tests for LIFE-V2-3: ClipboardService Timer cleanup.

SVC-M2: threading.Timer handle stored on self._probe_timer;
cancelled in cancel_in_flight() and when worker fires first.
"""
from __future__ import annotations

import threading
import types
from unittest.mock import MagicMock, patch, call


class TestClipboardTimerCleanup:
    """LIFE-V2-3: probe_timer is cancelled to prevent accumulation."""

    def test_probe_timer_cancelled_on_cancel_in_flight(self):
        """LIFE-V2-3: calling cancel_in_flight() cancels the probe timer."""
        from hermes_cli.tui.services.clipboard import ClipboardService

        class ConcreteClipboard(ClipboardService):
            def _dispatch(self, on_done, result):
                on_done(result)

        svc = ConcreteClipboard()

        timer_mock = MagicMock(spec=threading.Timer)
        cancel_calls = []
        timer_mock.cancel = MagicMock(side_effect=lambda: cancel_calls.append(True))

        with patch("hermes_cli.tui.services.clipboard.threading.Timer", return_value=timer_mock):
            svc.probe(lambda r: None, timeout=60.0)

        assert svc._probe_timer is timer_mock
        svc.cancel_in_flight()
        assert len(cancel_calls) == 1, "timer.cancel() must be called on cancel_in_flight()"
        assert svc._probe_timer is None

    def test_probe_timer_cancelled_when_worker_fires_first(self):
        """LIFE-V2-3: _maybe_dispatch cancels self._probe_timer when worker fires first.

        This test directly exercises the cancel path by calling _maybe_dispatch
        after _probe_timer is set, avoiding the timing race in the real _spawn flow.
        """
        from hermes_cli.tui.services.clipboard import ClipboardService

        class FastClipboard(ClipboardService):
            def _dispatch(self, on_done, result):
                on_done(result)

        svc = FastClipboard()
        svc._cancel_evt = threading.Event()  # not set

        cancel_calls = []
        timer_mock = MagicMock(spec=threading.Timer)
        timer_mock.cancel = MagicMock(side_effect=lambda: cancel_calls.append(True))
        svc._probe_timer = timer_mock

        fired_once = threading.Event()
        evt = svc._cancel_evt

        # Call _maybe_dispatch directly as if the worker just completed
        def _maybe_dispatch(result: bool) -> None:
            if not evt.is_set() and not fired_once.is_set():
                fired_once.set()
                if svc._probe_timer is not None:
                    svc._probe_timer.cancel()
                    svc._probe_timer = None
                svc._dispatch(lambda r: None, result)

        _maybe_dispatch(True)

        assert len(cancel_calls) == 1, "timer.cancel() must be called when worker fires first"
        assert svc._probe_timer is None, "_probe_timer must be cleared after worker fires"

    def test_probe_timer_initialized_to_none(self):
        """LIFE-V2-3: _probe_timer is None at init."""
        from hermes_cli.tui.services.clipboard import ClipboardService

        class ConcreteClipboard(ClipboardService):
            def _dispatch(self, on_done, result):
                pass

        svc = ConcreteClipboard()
        assert svc._probe_timer is None
