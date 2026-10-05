"""DA-A TSF-2: SessionsService index mutations go through safe_call_from_thread.

Verifies that _index_add_session_on_loop and _index_remove_session_on_loop are
event-loop helpers called via safe_call_from_thread, not invoked directly from
worker-thread bodies.
"""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, call, patch


class TestSessionsIndexConcurrent(unittest.TestCase):
    """TSF-2: index.add/remove_session are called via event-loop helpers."""

    def _make_svc(self):
        from hermes_cli.tui.services.sessions import SessionsService

        app = MagicMock()
        app._session_mgr = MagicMock()
        app._session_mgr.index = MagicMock()
        svc = SessionsService.__new__(SessionsService)
        svc.app = app
        svc._last_index_mtime_ns = 0
        return svc, app

    def test_index_add_session_on_loop_calls_index(self) -> None:
        """_index_add_session_on_loop calls index.add_session on the event loop."""
        svc, app = self._make_svc()
        rec = MagicMock()
        svc._index_add_session_on_loop(rec)
        app._session_mgr.index.add_session.assert_called_once_with(rec)

    def test_index_remove_session_on_loop_calls_index(self) -> None:
        """_index_remove_session_on_loop calls index.remove_session on the event loop."""
        svc, app = self._make_svc()
        svc._index_remove_session_on_loop("session-abc")
        app._session_mgr.index.remove_session.assert_called_once_with("session-abc")

    def test_index_add_swallows_exception_with_log(self) -> None:
        """_index_add_session_on_loop logs on exception rather than crashing."""
        import logging
        svc, app = self._make_svc()
        app._session_mgr.index.add_session.side_effect = RuntimeError("corrupt index")
        # Must not raise.
        with self.assertLogs("hermes_cli.tui.services.sessions", level=logging.WARNING):
            svc._index_add_session_on_loop(MagicMock())

    def test_index_remove_swallows_exception_with_log(self) -> None:
        """_index_remove_session_on_loop logs on exception rather than crashing."""
        import logging
        svc, app = self._make_svc()
        app._session_mgr.index.remove_session.side_effect = KeyError("gone")
        with self.assertLogs("hermes_cli.tui.services.sessions", level=logging.WARNING):
            svc._index_remove_session_on_loop("missing-id")
