# tests/tui/test_worker_exception_hardening.py
"""
TAUD-1 — Worker exception hardening regression tests.

All workers are called as plain functions with a minimal self stub — no full
Textual app needed.  We patch hermes_cli.tui.app.logger to assert that each
worker logs on crash, and we verify post-crash state invariants (e.g. the
git-poll flag is reset via finally).
"""
import types
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app_stub(**kwargs):
    """Return a SimpleNamespace that looks enough like HermesApp for direct calls."""
    defaults = dict(
        _git_poll_in_flight=False,
        _git_poller=None,
        _workspace_tracker=None,
        call_from_thread=MagicMock(),
        post_message=MagicMock(),
    )
    defaults.update(kwargs)
    return types.SimpleNamespace(**defaults)


def _run_init_workspace_tracker(stub):
    """Call _init_workspace_tracker body directly (bypassing Textual worker dispatch)."""
    from hermes_cli.tui.app import HermesApp
    # Unbound call: pass stub as self
    HermesApp._init_workspace_tracker.__wrapped__(stub)


def _run_git_poll(stub):
    from hermes_cli.tui.app import HermesApp
    HermesApp._run_git_poll.__wrapped__(stub)


def _run_analyze_complexity(stub, path: str):
    from hermes_cli.tui.app import HermesApp
    HermesApp._analyze_complexity.__wrapped__(stub, path)


# ---------------------------------------------------------------------------
# TestInitWorkspaceTrackerHardening
# ---------------------------------------------------------------------------

class TestInitWorkspaceTrackerHardening:
    def test_init_workspace_tracker_logs_on_exception(self):
        # Prod patches both _log and logger (aliases at module level, but rebinding
        # one doesn't rebind the other). Path: WorkspaceTracker raises → primary
        # try logs warning + falls back; fallback WorkspaceTracker also raises
        # (same patch) → _log.exception with "fallback construction also failed".
        stub = _make_app_stub(call_from_thread=MagicMock())
        with patch("hermes_cli.tui.app.WorkspaceTracker", side_effect=RuntimeError("boom")), \
             patch("hermes_cli.tui.app._log") as mock_log:
            _run_init_workspace_tracker(stub)
        mock_log.warning.assert_called_once()
        warn_msg = mock_log.warning.call_args[0][0]
        assert "_init_workspace_tracker" in warn_msg and "tracker construction failed" in warn_msg
        assert mock_log.warning.call_args.kwargs.get("exc_info") is True
        mock_log.exception.assert_called_once()
        exc_msg = mock_log.exception.call_args[0][0]
        assert "_init_workspace_tracker" in exc_msg and "fallback construction also failed" in exc_msg

    def test_init_workspace_tracker_does_not_propagate(self):
        stub = _make_app_stub(call_from_thread=MagicMock())
        with patch("hermes_cli.tui.app.WorkspaceTracker", side_effect=RuntimeError("boom")), \
             patch("hermes_cli.tui.app._log"):
            # Must not raise
            result = _run_init_workspace_tracker(stub)
        assert result is None


# ---------------------------------------------------------------------------
# TestGitPollHardening
# ---------------------------------------------------------------------------

class TestGitPollHardening:
    def _crashing_stub(self):
        bad_poller = MagicMock()
        bad_poller.poll.side_effect = RuntimeError("poll fail")
        return _make_app_stub(_git_poll_in_flight=True, _git_poller=bad_poller)

    def test_git_poll_resets_flag_on_exception(self):
        stub = self._crashing_stub()
        with patch("hermes_cli.tui.app.logger"):
            _run_git_poll(stub)
        assert stub._git_poll_in_flight is False

    def test_git_poll_logs_on_exception(self):
        stub = self._crashing_stub()
        with patch("hermes_cli.tui.app.logger") as mock_logger:
            _run_git_poll(stub)
        mock_logger.exception.assert_called_once()
        msg = mock_logger.exception.call_args[0][0]
        assert "git poll worker crashed" in msg

    def test_git_poll_next_call_fires_after_crash(self):
        """After a crash resets the flag, _trigger_git_poll must enqueue a new poll."""
        bad_poller = MagicMock()
        bad_poller.is_git_repo = True
        bad_poller.poll.side_effect = RuntimeError("poll fail")

        stub = _make_app_stub(
            _git_poll_in_flight=False,
            _git_poller=bad_poller,
            _git_poll_retrigger=False,
        )
        # Replace _run_git_poll with a mock so we can assert it's called
        stub._run_git_poll = MagicMock()

        # Simulate crash: flag was set to True before poll, crash fires, finally resets it
        stub._git_poll_in_flight = True
        with patch("hermes_cli.tui.app.logger"):
            _run_git_poll(stub)
        assert stub._git_poll_in_flight is False  # finally fired

        # Now trigger another poll — guard must let it through
        from hermes_cli.tui.app import HermesApp
        HermesApp._trigger_git_poll(stub)

        assert stub._git_poll_in_flight is True
        stub._run_git_poll.assert_called_once()


# ---------------------------------------------------------------------------
# TestAnalyzeComplexityHardening
# ---------------------------------------------------------------------------

class TestAnalyzeComplexityHardening:
    def test_analyze_complexity_logs_on_exception(self):
        tracker_stub = MagicMock()
        stub = _make_app_stub(_workspace_tracker=tracker_stub, call_from_thread=MagicMock())
        with patch("hermes_cli.tui.app.analyze_complexity", side_effect=ValueError("bad")), \
             patch("hermes_cli.tui.app.logger") as mock_logger:
            _run_analyze_complexity(stub, "some/path")
        mock_logger.exception.assert_called_once()
        msg = mock_logger.exception.call_args[0][0]
        assert "complexity analysis worker crashed" in msg
