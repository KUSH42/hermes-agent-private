"""EXC-2: resume_session logs crash and dispatches toast."""
from __future__ import annotations

import types
import unittest
from unittest.mock import MagicMock, patch


class TestResumeSessionCrash(unittest.TestCase):
    def _make_service(self):
        from hermes_cli.tui.services.sessions import SessionsService

        cli = MagicMock()
        cli._handle_resume_command.side_effect = RuntimeError("boom")

        app = MagicMock()
        app.cli = cli

        svc = SessionsService.__new__(SessionsService)
        svc.app = app
        return svc, app

    def test_exception_logs_and_toasts(self):
        svc, app = self._make_service()

        log_calls = []
        toast_args = []

        def fake_call_from_thread(fn, *args):
            toast_args.append((fn, args))

        app.call_from_thread.side_effect = fake_call_from_thread

        with patch("hermes_cli.tui.services.sessions._log") as mock_log:
            # Invoke the worker body directly (bypass @work decorator)
            # Extract the underlying function from the wrapped worker
            import inspect
            import textwrap

            # Call the method body directly by temporarily binding it
            fn = type(svc).resume_session
            # The @work decorator wraps the function; get the original
            raw = getattr(fn, "__wrapped__", fn)
            try:
                raw(svc, "sess-abc")
            except Exception:
                pass

            # _log.exception should have been called
            self.assertTrue(
                mock_log.exception.called,
                "Expected _log.exception to be called on resume_session crash",
            )
            # call_from_thread should have been called with toast action
            self.assertTrue(
                app.call_from_thread.called,
                "Expected call_from_thread for toast after crash",
            )
            call_args = app.call_from_thread.call_args
            self.assertIn("action_show_toast", str(call_args) + str(call_args[0]))


if __name__ == "__main__":
    unittest.main()
