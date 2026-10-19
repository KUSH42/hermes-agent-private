"""EXC-7: IOService drop counter + per-turn summary."""
from __future__ import annotations

import asyncio
import types
import unittest
from unittest.mock import MagicMock, patch


def _make_app_with_full_queue():
    """Return a fake app whose output queue raises QueueFull on put_nowait."""
    app = MagicMock()
    q = MagicMock()
    q.put_nowait.side_effect = asyncio.QueueFull()
    q.maxsize = 4096
    app._output_queue = q
    app._event_loop = MagicMock()
    app._event_loop.call_soon_threadsafe.side_effect = lambda fn, *a: fn(*a)  # run _put_or_drop inline
    app._stream_ingress = None  # legacy queue path
    app.status_output_dropped = False
    app.status_output_pressure = False
    app._io_dropped_chunks_this_turn = 0
    return app


class TestIOServiceQueueOverflow(unittest.TestCase):
    def test_first_drop_increments_counter(self):
        """QueueFull increments _io_dropped_chunks_this_turn by 1."""
        from hermes_cli.tui.services.io import IOService
        import hermes_cli.tui.services.io as io_mod

        app = _make_app_with_full_queue()
        app._svc_transcript = None
        svc = IOService.__new__(IOService)
        svc.app = app

        mock_probe = MagicMock()

        with patch.object(io_mod, 'logger') as mock_logger:
            with patch('hermes_cli.tui.services.io._queue_probe', mock_probe, create=True):
                with patch('hermes_cli.tui.perf._queue_probe', mock_probe, create=True):
                    svc.write_output("some text")

        self.assertEqual(app._io_dropped_chunks_this_turn, 1)

    def test_first_drop_logs_warning(self):
        """First QueueFull logs a warning about queue overflow."""
        from hermes_cli.tui.services.io import IOService
        import hermes_cli.tui.services.io as io_mod

        app = _make_app_with_full_queue()
        app._svc_transcript = None
        svc = IOService.__new__(IOService)
        svc.app = app

        mock_probe = MagicMock()

        with patch.object(io_mod, 'logger') as mock_logger:
            with patch('hermes_cli.tui.services.io._queue_probe', mock_probe, create=True):
                with patch('hermes_cli.tui.perf._queue_probe', mock_probe, create=True):
                    svc.write_output("some text")

        mock_logger.warning.assert_called_once()
        warning_text = str(mock_logger.warning.call_args)
        self.assertIn("output queue full", warning_text)

    def test_turn_end_logs_drop_count_and_resets(self):
        """_lc_clear_output_dropped logs drop count and resets counter."""
        import hermes_cli.tui.services.lifecycle_hooks as app_mod
        from hermes_cli.tui.services.lifecycle_hooks import LifecycleService

        # Build minimal HermesApp-like namespace
        fake_app = types.SimpleNamespace(
            _io_dropped_chunks_this_turn=3,
            status_output_dropped=True,
        )

        with patch.object(app_mod, '_log') as mock_logger:
            # Call the method bound to our fake object
            LifecycleService.lc_clear_output_dropped(types.SimpleNamespace(app=fake_app))

        mock_logger.warning.assert_called_once()
        warning_text = str(mock_logger.warning.call_args)
        self.assertIn("3", warning_text)
        self.assertEqual(fake_app._io_dropped_chunks_this_turn, 0)
        self.assertFalse(fake_app.status_output_dropped)

    def test_turn_end_no_drops_no_warning(self):
        """_lc_clear_output_dropped with 0 drops does not log warning."""
        import hermes_cli.tui.services.lifecycle_hooks as app_mod
        from hermes_cli.tui.services.lifecycle_hooks import LifecycleService

        fake_app = types.SimpleNamespace(
            _io_dropped_chunks_this_turn=0,
            status_output_dropped=False,
        )

        with patch.object(app_mod, '_log') as mock_logger:
            LifecycleService.lc_clear_output_dropped(types.SimpleNamespace(app=fake_app))

        mock_logger.warning.assert_not_called()
        self.assertFalse(fake_app.status_output_dropped)


if __name__ == "__main__":
    unittest.main()
