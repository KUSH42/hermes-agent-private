"""TDB-C C-1: switch_to_session flushes active_session_id synchronously before execvp."""
from __future__ import annotations
import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
from hermes_cli.tui.session_manager import SessionIndex, SessionManager


def _make_sessions_service(tmp_path):
    from hermes_cli.tui.services.sessions import SessionsService
    sessions_json = tmp_path / "sessions.json"
    sessions_json.write_text(json.dumps({"active_session_id": "old-session-id", "sessions": []}, indent=2))
    mgr = SessionManager(tmp_path, app=None)
    assert mgr.index._path == sessions_json
    app = MagicMock()
    app._session_mgr = mgr
    app._session_active_id = "old-session-id"
    app._sessions_enabled_override = True
    app._notify_listener = None
    app._sessions_poll_timer = None
    app.hooks = MagicMock()
    app._pending_exec = None
    svc = SessionsService.__new__(SessionsService)
    svc.app = app
    svc._last_index_mtime_ns = 0
    return svc, sessions_json


def test_switch_to_session_persists_active_id(tmp_path):
    """active_session_id must be in sessions.json before execvp replaces the process.

    C-1: _rmw(sync=True) writes inline -- no 0.2s debounce -- before execvp.
    """
    svc, sessions_json = _make_sessions_service(tmp_path)
    execvp_calls = []
    def fake_exit():
        if svc.app._pending_exec is not None:
            svc.app._pending_exec()
    with patch("os.execvp", side_effect=lambda prog, args: execvp_calls.append((prog, args))):
        svc.app.exit = fake_exit
        svc.switch_to_session("new-session-id")
    assert len(execvp_calls) == 1, "os.execvp was not called"
    data = json.loads(sessions_json.read_text())
    assert data["active_session_id"] == "new-session-id", (
        f"active_session_id='{data['active_session_id']}' -- debounced write not flushed before execvp"
    )
