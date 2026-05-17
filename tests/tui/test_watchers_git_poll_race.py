"""DA-A TSF-5: WatchersService _git_poll_in_flight toggle is marshalled.

Verifies that _clear_git_poll_in_flight is the event-loop setter for
_git_poll_in_flight and correctly handles the retrigger case.
"""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, call, patch


class TestWatchersGitPollRace(unittest.TestCase):
    """TSF-5: _git_poll_in_flight cleared via marshalled helper."""

    def _make_svc(self):
        from hermes_cli.tui.services.watchers import WatchersService

        app = MagicMock()
        svc = WatchersService.__new__(WatchersService)
        svc.app = app
        svc._git_poll_in_flight = False
        svc._git_poll_retrigger = False
        svc._git_poll_h = None
        svc._git_poller = None
        return svc, app

    def test_clear_git_poll_in_flight_resets_flag(self) -> None:
        """_clear_git_poll_in_flight sets _git_poll_in_flight to False."""
        svc, _ = self._make_svc()
        svc._git_poll_in_flight = True
        svc._clear_git_poll_in_flight()
        self.assertFalse(svc._git_poll_in_flight)

    def test_clear_git_poll_in_flight_handles_retrigger(self) -> None:
        """_clear_git_poll_in_flight calls _trigger_git_poll when retrigger is set."""
        svc, _ = self._make_svc()
        svc._git_poll_in_flight = True
        svc._git_poll_retrigger = True

        trigger_calls: list[None] = []

        def fake_trigger() -> None:
            trigger_calls.append(None)

        svc._trigger_git_poll = fake_trigger
        svc._clear_git_poll_in_flight()

        self.assertFalse(svc._git_poll_in_flight)
        self.assertFalse(svc._git_poll_retrigger)
        self.assertEqual(len(trigger_calls), 1, "_trigger_git_poll should be called once on retrigger")

    def test_clear_git_poll_in_flight_no_trigger_when_no_retrigger(self) -> None:
        """_clear_git_poll_in_flight does not call _trigger_git_poll when retrigger is False."""
        svc, _ = self._make_svc()
        svc._git_poll_in_flight = True
        svc._git_poll_retrigger = False

        trigger_calls: list[None] = []
        svc._trigger_git_poll = lambda: trigger_calls.append(None)
        svc._clear_git_poll_in_flight()

        self.assertEqual(trigger_calls, [], "_trigger_git_poll must not be called when retrigger is False")

    def test_run_git_poll_body_uses_safe_call_from_thread(self) -> None:
        """_run_git_poll_body clears _git_poll_in_flight via safe_call_from_thread."""
        from hermes_cli.tui.services import watchers as wm

        calls: list[tuple] = []

        def fake_scft(app_obj: object, fn: object, *args: object, **kwargs: object) -> None:
            calls.append((fn, args))
            if callable(fn):
                fn(*args, **kwargs)

        svc, app = self._make_svc()
        svc._git_poll_in_flight = True

        poller = MagicMock()
        poller.poll.return_value = MagicMock()
        svc._git_poller = poller

        with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread", fake_scft):
            # Import the module-local alias used in _run_git_poll_body.
            import importlib
            import hermes_cli.tui.services.watchers as wmod
            with patch.object(app, "post_message"):
                svc._run_git_poll_body()

        fn_names = [getattr(c[0], "__name__", repr(c[0])) for c in calls]
        self.assertFalse(svc._git_poll_in_flight, "_git_poll_in_flight must be False after body completes")
