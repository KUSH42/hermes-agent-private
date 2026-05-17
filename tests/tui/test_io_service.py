"""Tests for IOService thread safety (B-1: _io_dropped_chunks_this_turn counter)."""
from __future__ import annotations

import asyncio
import threading
from unittest.mock import MagicMock, patch

import pytest


def _make_mock_app():
    """Build a minimal mock HermesApp-like object for IOService tests."""
    app = MagicMock()
    app._event_loop = MagicMock()
    app._io_dropped_chunks_this_turn = 0
    app._io_dropped_lock = threading.Lock()
    # threading.Event mirrors
    app._io_dropped_event = threading.Event()
    app._io_pressure_event = threading.Event()
    app.status_output_dropped = False
    app.status_output_pressure = False
    # Make output queue always raise QueueFull
    queue = MagicMock()
    queue.put_nowait = MagicMock(side_effect=asyncio.QueueFull())
    queue.maxsize = 1000
    app._output_queue = queue
    return app


def test_io_dropped_counter_thread_safe():
    """50 concurrent write_output calls all hitting QueueFull increment the counter to 50."""
    from hermes_cli.tui.services.io import IOService

    app = _make_mock_app()

    # Patch _CPYTHON_FAST_PATH to True so the put_nowait path is taken
    with patch("hermes_cli.tui.services.io._CPYTHON_FAST_PATH", True), \
         patch("hermes_cli.tui.perf._queue_probe") as mock_probe:
        mock_probe.record_drop = MagicMock()

        svc = IOService.__new__(IOService)
        svc._app = app  # bypass AppService.__init__

        # Override the app property to return our mock directly
        type(svc).app = property(lambda self: app)

        # safe_call_from_thread must be a no-op so it doesn't attempt real Textual calls
        with patch("hermes_cli.tui.services.io.safe_call_from_thread"):
            errors: list[Exception] = []
            barrier = threading.Barrier(50)

            def worker():
                try:
                    barrier.wait()
                    svc.write_output("x")
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=worker) for _ in range(50)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

    assert not errors, f"Worker errors: {errors}"
    assert app._io_dropped_chunks_this_turn == 50
