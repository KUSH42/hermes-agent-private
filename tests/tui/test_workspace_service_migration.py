# tests/tui/test_workspace_service_migration.py
"""
WS-1 through WS-4 migration verification tests.

Strategy:
  - WatchersService is instantiated with a MagicMock app; no Textual app loop needed.
  - HermesApp source is inspected via AST/text to verify structural invariants.
  - Threading checks use real threads.
"""
from __future__ import annotations

import threading
import pathlib
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_svc():
    """Return a WatchersService with a MagicMock app."""
    from hermes_cli.tui.services.watchers import WatchersService
    app = MagicMock()
    svc = WatchersService.__new__(WatchersService)
    svc.app = app
    # Initialise service-owned workspace fields
    svc._workspace_tracker = None
    svc._git_poller = None
    svc._git_poll_h = None
    svc._git_poll_in_flight = False
    svc._git_poll_retrigger = False
    return svc, app


def _make_app_stub():
    """Return a minimal HermesApp-like stub for tests that inspect __dict__."""
    from hermes_cli.tui.app import HermesApp
    # Instantiate without running __init__ to avoid Textual App startup
    app = HermesApp.__new__(HermesApp)
    # Seed only workspace-related fields that remain on app after WS-3
    app._last_git_snapshot = None
    app._workspace_hint_shown = False
    return app


def _extract_hermes_app_init_src(text: str) -> str:
    """Extract the body of HermesApp.__init__ from source text.

    Finds the `class HermesApp` declaration, then the first `def __init__`
    inside that class, and collects lines until the next method definition
    at the same indentation level.
    """
    lines = text.splitlines()
    in_hermes_app = False
    in_init = False
    init_lines: list[str] = []

    for line in lines:
        # Detect the HermesApp class declaration
        if line.startswith("class HermesApp("):
            in_hermes_app = True
            continue
        # If we hit another top-level class after HermesApp, stop
        if in_hermes_app and line.startswith("class ") and not line.startswith("class HermesApp("):
            break
        if in_hermes_app and not in_init:
            if "    def __init__(" in line:
                in_init = True
            continue
        if in_init:
            # Stop at next method definition at the class-body indentation level
            if line.startswith("    def ") and "__init__" not in line:
                break
            init_lines.append(line)

    return "\n".join(init_lines)


# ---------------------------------------------------------------------------
# TestWS1Worker
# ---------------------------------------------------------------------------

class TestWS1Worker:
    """WS-1: start_workspace_tracker moved from _init_workspace_tracker."""

    def test_start_workspace_tracker_creates_tracker(self) -> None:
        """WorkspaceTracker must be constructed with cwd when not a git repo."""
        svc, app = _make_svc()

        import os
        fake_root = "/some/root"
        with (
            patch("hermes_cli.tui.workspace_tracker.WorkspaceTracker") as MockTracker,
            patch("hermes_cli.tui.workspace_tracker.GitPoller") as MockPoller,
            patch("subprocess.check_output", side_effect=RuntimeError("not a repo")),
            patch("os.getcwd", return_value=fake_root),
            patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread"),
        ):
            svc.start_workspace_tracker()

        # WorkspaceTracker must have been called with the fallback cwd root
        MockTracker.assert_called()
        args = MockTracker.call_args[0]
        assert args[0] == fake_root, f"Expected root={fake_root!r}, got {args[0]!r}"

    def test_start_workspace_tracker_calls_set_workspace_tracker(self) -> None:
        """safe_call_from_thread must be called with (app, app._set_workspace_tracker, tracker, poller)."""
        svc, app = _make_svc()

        fake_tracker = MagicMock(name="tracker")
        fake_poller = MagicMock(name="poller")

        scft_calls: list = []

        def fake_scft(target_app, fn, *args):
            scft_calls.append((target_app, fn, args))

        with (
            patch("hermes_cli.tui.workspace_tracker.WorkspaceTracker", return_value=fake_tracker),
            patch("hermes_cli.tui.workspace_tracker.GitPoller", return_value=fake_poller),
            patch("subprocess.check_output", return_value=b"/repo\n"),
            patch(
                "hermes_cli.tui.services._thread_utils.safe_call_from_thread",
                side_effect=fake_scft,
            ),
        ):
            svc.start_workspace_tracker()

        assert len(scft_calls) >= 1, "safe_call_from_thread was never called"
        first_app, first_fn, first_args = scft_calls[0]
        assert first_app is app, "First arg must be app"
        assert first_fn is app._set_workspace_tracker, "Second arg must be app._set_workspace_tracker"
        assert first_args[0] is fake_tracker
        assert first_args[1] is fake_poller

    def test_worker_exception_logged(self) -> None:
        """If WorkspaceTracker raises, _log.warning must be called with exc_info=True."""
        svc, app = _make_svc()

        with (
            patch(
                "hermes_cli.tui.workspace_tracker.WorkspaceTracker",
                side_effect=RuntimeError("boom"),
            ),
            patch("subprocess.check_output", side_effect=RuntimeError("not a repo")),
            patch("os.getcwd", return_value="/tmp"),
            patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread"),
            patch("hermes_cli.tui.services.watchers._log") as mock_log,
        ):
            svc.start_workspace_tracker()

        # _log.warning or _log.exception must be called
        assert mock_log.warning.called or mock_log.exception.called, (
            "Expected _log.warning or _log.exception on tracker construction failure"
        )
        # The primary warning must carry exc_info
        if mock_log.warning.called:
            _, kwargs = mock_log.warning.call_args
            assert kwargs.get("exc_info"), "_log.warning must be called with exc_info=True"


# ---------------------------------------------------------------------------
# TestWS2Methods
# ---------------------------------------------------------------------------

class TestWS2Methods:
    """WS-2: workspace methods moved to WatchersService."""

    def test_trigger_git_poll_calls_run_git_poll(self) -> None:
        """_trigger_git_poll must call app._run_git_poll when _git_poll_in_flight is False."""
        svc, app = _make_svc()
        svc._git_poller = MagicMock(is_git_repo=True)
        svc._git_poll_in_flight = False

        svc._trigger_git_poll()

        app._run_git_poll.assert_called_once()

    def test_workspace_service_refresh_overlay(self) -> None:
        """_refresh_workspace_overlay must call ov.refresh_data when overlay has --visible."""
        svc, app = _make_svc()

        fake_tracker = MagicMock(name="tracker")
        svc._workspace_tracker = fake_tracker
        fake_snapshot = MagicMock(name="snapshot")
        app._last_git_snapshot = fake_snapshot

        fake_ov = MagicMock()
        fake_ov.has_class.return_value = True
        app.query_one.return_value = fake_ov

        from hermes_cli.tui.overlays import WorkspaceOverlay
        svc._refresh_workspace_overlay()

        app.query_one.assert_called_once_with(WorkspaceOverlay)
        fake_ov.refresh_data.assert_called_once_with(fake_tracker, fake_snapshot)


# ---------------------------------------------------------------------------
# TestWS3Fields
# ---------------------------------------------------------------------------

class TestWS3Fields:
    """WS-3: workspace fields removed from HermesApp.__init__."""

    def test_workspace_fields_absent_from_app_init(self) -> None:
        """_workspace_tracker, _git_poller, _git_poll_h must NOT be in HermesApp.__init__."""
        src = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "app.py"
        text = src.read_text()
        init_src = _extract_hermes_app_init_src(text)

        for field in ("self._workspace_tracker", "self._git_poller",
                      "self._git_poll_h", "self._git_poll_in_flight",
                      "self._git_poll_retrigger"):
            assert field not in init_src, (
                f"HermesApp.__init__ still declares {field} — should live on WatchersService"
            )

    def test_last_git_snapshot_remains_on_app(self) -> None:
        """_last_git_snapshot and _workspace_hint_shown must stay in HermesApp.__init__."""
        src = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "app.py"
        text = src.read_text()
        init_src = _extract_hermes_app_init_src(text)

        assert "self._last_git_snapshot" in init_src, (
            "HermesApp.__init__ must still declare self._last_git_snapshot"
        )
        assert "self._workspace_hint_shown" in init_src, (
            "HermesApp.__init__ must still declare self._workspace_hint_shown"
        )


# ---------------------------------------------------------------------------
# TestWS4TimerThread
# ---------------------------------------------------------------------------

class TestWS4TimerThread:
    """WS-4: _track_timer must raise RuntimeError when called off the main thread."""

    def test_track_timer_raises_off_main_thread(self) -> None:
        """_track_timer called from a non-main thread must raise RuntimeError."""
        from hermes_cli.tui.app import HermesApp
        app = HermesApp.__new__(HermesApp)
        app._app_timers = []

        error_holder: list[Exception] = []

        def _run():
            try:
                app._track_timer(0.1, lambda: None)
            except RuntimeError as exc:
                error_holder.append(exc)

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        t.join(timeout=2.0)

        assert error_holder, "Expected RuntimeError from off-thread _track_timer call"
        assert "event loop thread" in str(error_holder[0]).lower(), (
            f"RuntimeError message should mention 'event loop thread', got: {error_holder[0]}"
        )

    def test_track_timer_main_thread_ok(self) -> None:
        """_track_timer called from the main thread must not raise."""
        from hermes_cli.tui.app import HermesApp
        app = HermesApp.__new__(HermesApp)
        app._app_timers = []

        with patch("hermes_cli.tui.app._TimerHandle") as MockHandle:
            MockHandle.one_shot.return_value = MagicMock()
            # Should not raise
            result = app._track_timer(0.1, lambda: None)

        MockHandle.one_shot.assert_called_once()
