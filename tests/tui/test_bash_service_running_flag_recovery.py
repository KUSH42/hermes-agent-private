"""EXC-3: BashService._running is always reset via finally in _exec_sync."""
from __future__ import annotations

import subprocess
import unittest
from unittest.mock import MagicMock, patch


def _make_service():
    from hermes_cli.tui.services.bash_service import BashService

    app = MagicMock()
    svc = BashService.__new__(BashService)
    svc.app = app
    svc._proc = None
    svc._running = False
    svc._bash_cwd = "/tmp"
    return svc, app


class TestBashServiceFlagRecovery(unittest.TestCase):
    def test_exec_failure_resets_running(self):
        """If Popen raises, _running must be False after _exec_sync returns."""
        svc, app = _make_service()
        svc._running = True

        block = MagicMock()

        with patch("subprocess.Popen", side_effect=OSError("no sh")):
            svc._exec_sync("echo hi", block)

        self.assertFalse(svc._running, "_running must be False after Popen failure")

    def test_call_from_thread_failure_resets_running(self):
        """If call_from_thread(_finalize) raises, _running must still be False."""
        svc, app = _make_service()
        svc._running = True

        block = MagicMock()

        # Popen succeeds but produces no output; call_from_thread raises
        mock_proc = MagicMock()
        mock_proc.stdout = iter([])
        mock_proc.wait.return_value = None
        mock_proc.returncode = 0

        # First call_from_thread (block.push_line) won't be hit (no stdout lines)
        # Second call_from_thread (_finalize) raises
        call_count = [0]

        def side_effect(fn, *args):
            call_count[0] += 1
            if call_count[0] == 1:
                raise RuntimeError("event loop gone")

        app.call_from_thread.side_effect = side_effect

        with patch("subprocess.Popen", return_value=mock_proc):
            with patch("hermes_cli.tui.services.bash_service._log") as mock_log:
                svc._exec_sync("echo hi", block)
                # _log.exception should have been called for the call_from_thread failure
                mock_log.exception.assert_called_once()

        self.assertFalse(svc._running, "_running must be False even when call_from_thread raises")


if __name__ == "__main__":
    unittest.main()
