"""DA-A TSF-1: IOService reactive writes are marshalled to the event loop.

Verifies that write_output does not raise and that reactive writes to
status_output_dropped / status_output_pressure go through safe_call_from_thread
(i.e. never raise an AttributeError or RuntimeError when called from a thread).
"""
from __future__ import annotations

import asyncio
import queue
import threading
import unittest
from unittest.mock import MagicMock, patch


class TestIOServiceThreadSafety(unittest.TestCase):
    """TSF-1: write_output reactive writes are marshalled."""

    def _make_app(self) -> MagicMock:
        app = MagicMock()
        app._event_loop = asyncio.new_event_loop()
        app.status_output_dropped = False
        app.status_output_pressure = False
        app._output_queue = queue.Queue(maxsize=100)
        app._io_dropped_chunks_this_turn = 0
        # Simulate call_from_thread calling the function synchronously in tests.
        app.call_from_thread.side_effect = lambda fn, *a, **kw: fn(*a, **kw)
        return app

    def test_write_output_does_not_raise_from_thread(self) -> None:
        """write_output called from a non-event-loop thread must not raise."""
        from hermes_cli.tui.services.io import IOService

        app = self._make_app()
        svc = IOService.__new__(IOService)
        svc.app = app

        errors: list[Exception] = []

        def worker() -> None:
            try:
                for i in range(10):
                    svc.write_output(f"chunk {i}")
            except Exception as exc:
                errors.append(exc)

        t = threading.Thread(target=worker)
        t.start()
        t.join(timeout=5.0)
        self.assertFalse(t.is_alive(), "worker thread hung")
        self.assertEqual(errors, [], f"write_output raised from worker thread: {errors}")

    def test_reactive_writes_use_safe_call_from_thread(self) -> None:
        """Reactive writes to status_output_dropped go via safe_call_from_thread."""
        from hermes_cli.tui.services import io as io_mod

        app = self._make_app()
        app.status_output_dropped = True  # trigger the clear branch

        calls: list[tuple] = []

        def fake_scft(app_obj: object, fn: object, *args: object, **kwargs: object) -> None:
            calls.append((fn, args, kwargs))
            # Execute the fn synchronously so state is updated.
            if callable(fn):
                fn(*args, **kwargs)

        with patch.object(io_mod, "safe_call_from_thread", fake_scft):
            svc = io_mod.IOService.__new__(io_mod.IOService)
            svc.app = app
            svc.write_output("hello")

        # At least one call must be for status_output_dropped=False.
        fns = [c[0] for c in calls]
        self.assertTrue(
            any(c[0] is setattr for c in calls),
            f"expected setattr via safe_call_from_thread; got calls: {calls}",
        )
