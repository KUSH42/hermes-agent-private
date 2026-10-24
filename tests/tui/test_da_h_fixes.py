"""DA-H targeted tests: C3, M22, M23, M24 fixes."""
from __future__ import annotations

import asyncio
import re
from unittest.mock import AsyncMock, MagicMock, patch


class TestC3FlashTwoArgs:
    """C3: echo_user_message except block calls flash with two positional args."""

    def test_flash_called_with_channel_and_message(self) -> None:
        """flash() must be called as flash(channel, message); one-arg call raises TypeError."""
        from hermes_cli.tui import app as _app_mod

        flash_calls: list[tuple] = []

        class _FakeFeedback:
            def flash(self, *args, **kwargs):
                flash_calls.append(args)

        # Simulate the inner mount path raising so we reach the except branch
        fake_panel = MagicMock()
        fake_panel._live_anchor.return_value = None
        fake_panel.mount.side_effect = RuntimeError("mount failed")

        fake_self = MagicMock(spec=_app_mod.HermesApp)
        fake_self.query_one.return_value = fake_panel
        fake_self.feedback = _FakeFeedback()
        fake_self.call_after_refresh = MagicMock()

        _app_mod.HermesApp.echo_user_message(fake_self, "hello", images=[])

        assert len(flash_calls) == 1, f"expected 1 flash call, got {flash_calls}"
        args = flash_calls[0]
        assert len(args) == 2, (
            f"flash() must be called with (channel, message); got args={args}"
        )
        assert args[0] == "hint-bar", f"channel must be 'hint-bar', got {args[0]!r}"


class TestM22SwitchSessionLogsPreExecvpFailures:
    """M22: pre-execvp cleanup failures must be logged, not silently swallowed."""

    def _make_svc(self, fake_app):
        from hermes_cli.tui.services import sessions as _sess_mod

        svc = _sess_mod.SessionsService.__new__(_sess_mod.SessionsService)
        svc.app = fake_app
        return svc

    def _make_fake_app(self, current_id: str = "current") -> MagicMock:
        fake_app = MagicMock()
        fake_app._session_active_id = current_id
        fake_app._sessions_enabled_override = True
        fake_app._session_mgr = None
        fake_app._notify_listener = None
        fake_app._sessions_poll_timer = None
        fake_app._pending_exec = None
        return fake_app

    def test_notify_listener_stop_failure_is_logged(self) -> None:
        """If _notify_listener.stop() raises, _log.debug must be called with exc_info=True."""
        from hermes_cli.tui.services import sessions as _sess_mod

        fake_app = self._make_fake_app("current")
        fake_listener = MagicMock()
        fake_listener.stop.side_effect = RuntimeError("listener already closed")
        fake_app._notify_listener = fake_listener

        svc = self._make_svc(fake_app)

        with patch.object(_sess_mod, "_log") as mock_log:
            svc.switch_to_session("other-session")

        debug_calls = mock_log.debug.call_args_list
        exc_info_calls = [c for c in debug_calls if c.kwargs.get("exc_info")]
        assert exc_info_calls, (
            "Expected _log.debug(..., exc_info=True) for notify_listener.stop failure; "
            f"debug calls were: {debug_calls}"
        )

    def test_poll_timer_stop_failure_is_logged(self) -> None:
        """If _sessions_poll_timer.stop() raises, _log.debug must be called."""
        from hermes_cli.tui.services import sessions as _sess_mod

        fake_app = self._make_fake_app("current")
        fake_timer = MagicMock()
        fake_timer.stop.side_effect = AttributeError("timer expired")
        fake_app._sessions_poll_timer = fake_timer

        svc = self._make_svc(fake_app)

        with patch.object(_sess_mod, "_log") as mock_log:
            svc.switch_to_session("other-session")

        debug_calls = mock_log.debug.call_args_list
        exc_info_calls = [c for c in debug_calls if c.kwargs.get("exc_info")]
        assert exc_info_calls, (
            "Expected _log.debug(..., exc_info=True) for poll_timer.stop failure; "
            f"debug calls were: {debug_calls}"
        )


class TestM23MountMinimapFlagSafety:
    """M23: _mount_minimap flag handling with split try blocks."""

    def _make_svc(self, fake_app):
        from hermes_cli.tui.services import browse as _browse_mod

        svc = _browse_mod.BrowseService.__new__(_browse_mod.BrowseService)
        svc.app = fake_app
        return svc

    def test_no_output_panel_sets_flag_false(self) -> None:
        """NoMatches on query_one(OutputPanel) must set flag to False."""
        from hermes_cli.tui.services import browse as _browse_mod
        from textual.css.query import NoMatches

        fake_app = MagicMock()
        fake_app.query_one.side_effect = NoMatches()
        fake_app._browse_minimap = True  # stale True from a prior mount

        svc = self._make_svc(fake_app)

        result = asyncio.get_event_loop().run_until_complete(svc._mount_minimap())

        assert result is False
        assert fake_app._browse_minimap is False

    def test_mount_failure_sets_flag_false(self) -> None:
        """RuntimeError from output.mount() must set flag to False."""
        fake_output = MagicMock()
        fake_output.mount = AsyncMock(side_effect=RuntimeError("mount failed"))

        fake_app = MagicMock()
        fake_app.query_one.return_value = fake_output
        fake_app._browse_minimap = None

        svc = self._make_svc(fake_app)

        result = asyncio.get_event_loop().run_until_complete(svc._mount_minimap())

        assert result is False
        assert fake_app._browse_minimap is False

    def test_successful_mount_sets_flag_true(self) -> None:
        """Successful mount must set flag to True."""
        fake_output = MagicMock()
        fake_output.mount = AsyncMock(return_value=None)

        fake_app = MagicMock()
        fake_app.query_one.return_value = fake_output
        fake_app._browse_minimap = None

        svc = self._make_svc(fake_app)

        result = asyncio.get_event_loop().run_until_complete(svc._mount_minimap())

        assert result is True
        assert fake_app._browse_minimap is True


class TestM24StreamingNoStaleLineno:
    """M24: FileRenderer.finalize debug message must not embed a stale line number."""

    def test_no_hardcoded_lineno_in_finalize_debug(self) -> None:
        """The _log.debug call in FileRenderer.finalize's except block must not
        contain a ':NNN:' pattern — that is the stale-lineno anti-pattern."""
        import inspect
        import textwrap
        from hermes_cli.tui.body_renderers.streaming import FileRenderer

        src = textwrap.dedent(inspect.getsource(FileRenderer.finalize))
        debug_calls = re.findall(r'_log\.debug\(["\']([^"\']+)["\']', src)
        stale_lineno_re = re.compile(r":\d+:")
        offenders = [msg for msg in debug_calls if stale_lineno_re.search(msg)]
        assert not offenders, (
            "FileRenderer.finalize has debug messages with embedded line numbers "
            f"(stale after refactors): {offenders}"
        )
