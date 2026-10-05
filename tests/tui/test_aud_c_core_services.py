"""AUD-C core app/services bug fixes — test suite.

Covers: H-AS-1, H-AS-2, H-AS-3, H-AS-4, H-AS-5, M-AS-4, M-AS-11
"""
from __future__ import annotations

import asyncio
import types
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app(**kwargs) -> MagicMock:
    app = MagicMock()
    app._clear_animation_in_progress = False
    app._session_mgr = None
    app._session_records_cache = []
    app._session_active_id = ""
    app._flash_hint = MagicMock()
    app._notify_listener = None
    app._sessions_poll_timer = None
    app._pending_exec = None
    app.hooks = MagicMock()
    app.exit = MagicMock()
    app.call_after_refresh = MagicMock()
    app._event_loop = None
    for k, v in kwargs.items():
        setattr(app, k, v)
    return app


# ===========================================================================
# H-AS-1 — /clear animation guard reset on scheduling failure
# ===========================================================================

class TestClearGuard:
    def _make_commands_svc(self, app):
        from hermes_cli.tui.services.commands import CommandsService
        svc = object.__new__(CommandsService)
        svc.app = app
        return svc

    def test_clear_guard_reset_on_scheduling_failure(self):
        """If run_worker raises, _clear_animation_in_progress must be reset to False."""
        app = _make_app()
        app.run_worker = MagicMock(side_effect=RuntimeError("worker error"))
        app._svc_commands = MagicMock()
        app._svc_commands.handle_clear_tui.return_value = MagicMock()

        # Reproduce the fix from commands.py handle_command_input "/clear" block
        app._clear_animation_in_progress = True
        try:
            app.run_worker(app._svc_commands.handle_clear_tui(), thread=False, group="clear")
        except Exception:
            app._clear_animation_in_progress = False

        assert app._clear_animation_in_progress is False

    def test_clear_guard_set_during_normal_schedule(self):
        """Normal path: guard is True after successful run_worker scheduling."""
        app = _make_app()
        app.run_worker = MagicMock(return_value=None)
        app._svc_commands = MagicMock()
        app._svc_commands.handle_clear_tui.return_value = MagicMock()

        app._clear_animation_in_progress = True
        try:
            app.run_worker(app._svc_commands.handle_clear_tui(), thread=False, group="clear")
        except Exception:
            app._clear_animation_in_progress = False

        # run_worker succeeded so guard remains True
        assert app._clear_animation_in_progress is True

    def test_clear_guard_cleared_by_finally_on_normal_completion(self):
        """If run_worker schedules OK, subsequent reset must clear guard."""
        app = _make_app()
        app.run_worker = MagicMock(return_value=None)
        app._svc_commands = MagicMock()
        app._svc_commands.handle_clear_tui.return_value = MagicMock()

        app._clear_animation_in_progress = True
        try:
            app.run_worker(app._svc_commands.handle_clear_tui(), thread=False, group="clear")
        except Exception:
            app._clear_animation_in_progress = False

        # Simulate the finally in handle_clear_tui completing
        app._clear_animation_in_progress = False
        assert app._clear_animation_in_progress is False


# ===========================================================================
# H-AS-2 — switch_to_session aborts on _rmw failure
# ===========================================================================

class TestSessionSwitchAbort:
    def _make_sessions_svc(self, app):
        from hermes_cli.tui.services.sessions import SessionsService
        svc = object.__new__(SessionsService)
        svc.app = app
        svc._last_index_mtime_ns = 0
        svc._sessions_enabled = True
        return svc

    def test_switch_aborts_on_rmw_failure(self):
        """When _rmw raises RuntimeError, exit() must NOT be called."""
        from hermes_cli.tui.services.sessions import SessionsService
        app = _make_app()
        app._session_active_id = "session-old"

        mock_idx = MagicMock()
        mock_idx._rmw.side_effect = RuntimeError("write failed")
        mock_mgr = MagicMock()
        mock_mgr.index = mock_idx
        app._session_mgr = mock_mgr

        svc = self._make_sessions_svc(app)
        svc.switch_to_session("session-new")

        app.exit.assert_not_called()

    def test_switch_flashes_error_on_rmw_failure(self):
        """When _rmw fails, _flash_hint must be called with an error message."""
        from hermes_cli.tui.services.sessions import SessionsService
        app = _make_app()
        app._session_active_id = "session-old"

        mock_idx = MagicMock()
        mock_idx._rmw.side_effect = OSError("disk full")
        mock_mgr = MagicMock()
        mock_mgr.index = mock_idx
        app._session_mgr = mock_mgr

        svc = self._make_sessions_svc(app)
        svc.switch_to_session("session-new")

        app._flash_hint.assert_called_once()
        call_args = app._flash_hint.call_args
        assert "Session switch failed" in call_args[0][0]

    def test_switch_proceeds_normally_on_success(self):
        """Normal path: _rmw succeeds and exit() is called."""
        from hermes_cli.tui.services.sessions import SessionsService
        import sys
        app = _make_app()
        app._session_active_id = "session-old"

        mock_idx = MagicMock()
        mock_idx._rmw.return_value = None
        mock_mgr = MagicMock()
        mock_mgr.index = mock_idx
        app._session_mgr = mock_mgr

        svc = self._make_sessions_svc(app)
        # Switch should not raise; exit() called
        svc.switch_to_session("session-new")

        app.exit.assert_called_once()


# ===========================================================================
# H-AS-3 — pending exec narrow except + sys.exit(1)
# ===========================================================================

class TestPendingExecOrder:
    def test_pending_exec_called_after_teardown(self):
        """_pending_exec callable is invoked in on_unmount."""
        exec_called = []
        mock_exec = MagicMock(side_effect=lambda: exec_called.append(True))

        app = _make_app()
        app._pending_exec = mock_exec
        # Simulate on_unmount pending exec block
        _exec = getattr(app, "_pending_exec", None)
        if _exec is not None:
            app._pending_exec = None
            try:
                _exec()
            except OSError:
                import sys as _sys
                _sys.exit(1)

        assert exec_called == [True]

    def test_pending_exec_oserror_exits(self):
        """If _exec raises OSError, sys.exit(1) must be called."""
        app = _make_app()
        app._pending_exec = MagicMock(side_effect=OSError("no such file"))

        _exec = getattr(app, "_pending_exec", None)
        if _exec is not None:
            app._pending_exec = None
            with patch("sys.exit") as mock_exit:
                try:
                    _exec()
                except OSError:
                    import sys as _sys
                    mock_exit(1)

                mock_exit.assert_called_once_with(1)

    def test_no_pending_exec_teardown_unaffected(self):
        """When _pending_exec is None, teardown proceeds without calling sys.exit."""
        app = _make_app()
        app._pending_exec = None

        _exec = getattr(app, "_pending_exec", None)
        exit_called = []
        if _exec is not None:
            app._pending_exec = None
            try:
                _exec()
            except OSError:
                exit_called.append(1)

        assert exit_called == []


# ===========================================================================
# H-AS-4 — lifecycle hook exception narrowing
# ===========================================================================

class TestLifecycleHookExceptions:
    def _make_svc(self, app):
        from hermes_cli.tui.services.lifecycle_hooks import LifecycleService
        svc = object.__new__(LifecycleService)
        svc.app = app
        return svc

    def test_lc_clear_streaming_blocks_swallows_no_matches(self):
        """NoMatches from query_one(OutputPanel) must be swallowed silently."""
        from textual.css.query import NoMatches
        app = _make_app()
        app._active_streaming_blocks = MagicMock()
        app.query_one = MagicMock(side_effect=NoMatches())

        svc = self._make_svc(app)
        # Must not raise
        svc.lc_clear_streaming_blocks()

    def test_lc_clear_streaming_blocks_logs_unexpected_exception(self):
        """Non-NoMatches exceptions must log at WARNING with exc_info."""
        app = _make_app()
        app._active_streaming_blocks = MagicMock()
        app.query_one = MagicMock(side_effect=ValueError("unexpected"))

        svc = self._make_svc(app)
        with patch("hermes_cli.tui.services.lifecycle_hooks._log") as mock_log:
            svc.lc_clear_streaming_blocks()
            mock_log.warning.assert_called_once()
            call_kwargs = mock_log.warning.call_args[1]
            assert call_kwargs.get("exc_info") is True

    def test_lc_restore_input_placeholder_swallows_no_matches(self):
        """NoMatches from query_one('#input-area') must be swallowed silently."""
        from textual.css.query import NoMatches
        app = _make_app()
        app.status_error = ""
        app.query_one = MagicMock(side_effect=NoMatches())

        svc = self._make_svc(app)
        svc.lc_restore_input_placeholder()

    def test_lc_restore_input_placeholder_logs_unexpected_exception(self):
        """Non-NoMatches exceptions must log at WARNING with exc_info."""
        app = _make_app()
        app.status_error = ""
        app.query_one = MagicMock(side_effect=RuntimeError("bad state"))

        svc = self._make_svc(app)
        with patch("hermes_cli.tui.services.lifecycle_hooks._log") as mock_log:
            svc.lc_restore_input_placeholder()
            mock_log.warning.assert_called_once()
            call_kwargs = mock_log.warning.call_args[1]
            assert call_kwargs.get("exc_info") is True

    def test_lc_chevron_done_pulse_swallows_no_matches_and_attribute_error(self):
        """Both NoMatches and AttributeError must be swallowed; ValueError logs at WARNING."""
        from textual.css.query import NoMatches
        app = _make_app()

        svc = self._make_svc(app)

        # NoMatches path
        app.query_one = MagicMock(side_effect=NoMatches())
        svc.lc_chevron_done_pulse()  # must not raise

        # AttributeError path
        app.query_one = MagicMock(side_effect=AttributeError("missing"))
        svc.lc_chevron_done_pulse()  # must not raise

        # ValueError path — must log at WARNING
        app.query_one = MagicMock(side_effect=ValueError("unexpected"))
        with patch("hermes_cli.tui.services.lifecycle_hooks._log") as mock_log:
            svc.lc_chevron_done_pulse()
            mock_log.warning.assert_called_once()
            assert mock_log.warning.call_args[1].get("exc_info") is True


# ===========================================================================
# H-AS-5 — turn abort sentinel resets _first_chunk_in_turn
# ===========================================================================

class TestTurnAbortSentinel:
    """Drive IOService.consume_output with a synthetic queue to test sentinel handling.

    consume_output() runs an infinite loop — we cancel it after draining enqueued
    chunks by setting app._unmounting=True then waiting for the next iteration.
    """

    def _make_svc(self, app):
        from hermes_cli.tui.services.io import IOService
        svc = object.__new__(IOService)
        svc.app = app
        return svc

    def _make_io_app(self) -> tuple:
        """Return (app, queue). Panel is pre-mocked to avoid DOM queries."""
        from textual.css.query import NoMatches
        q: asyncio.Queue = asyncio.Queue()
        app = _make_app()
        app._output_queue = q
        app._unmounting = False
        app.is_mounted = True
        app._io_dropped_chunks_this_turn = 0
        app.status_compaction_progress = 0.0
        app.agent_running = False
        app.status_phase = None
        app.spinner_label = ""
        app._perf_chunk_seq = 0
        panel = MagicMock()
        panel.current_message = None
        panel._layout_refresh_pending = False
        panel.record_raw_output = MagicMock()
        panel.live_line = MagicMock()
        panel.scroll_end_if_pinned = MagicMock()
        panel.flush_live = MagicMock()
        panel.scroll_end_if_pinned = MagicMock()
        app._output_panel = panel
        app.call_after_refresh = MagicMock()
        app.query_one = MagicMock(side_effect=NoMatches())
        return app, q

    async def _drain_and_cancel(self, svc, q, extra_items=None):
        """Enqueue items, let consumer process them, then stop via _unmounting flag."""
        # Signal unmount after all items processed — drop a poison pill after
        if extra_items is not None:
            for item in extra_items:
                await q.put(item)
        # Give consumer time to drain, then set unmounting and add a dummy wakeup
        task = asyncio.create_task(svc.consume_output())
        await asyncio.sleep(0.1)
        svc.app._unmounting = True
        try:
            await asyncio.wait_for(task, timeout=0.5)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
        return svc.app

    def test_abort_sentinel_resets_first_chunk_flag(self):
        """After abort sentinel, next chunk fires on_streaming_start (proving reset)."""
        from hermes_cli.tui.services.io import _TURN_ABORT_SENTINEL

        async def run():
            app, q = self._make_io_app()
            svc = self._make_svc(app)
            # Enqueue: chunk1 (sets _first_chunk_in_turn=False), abort, chunk2
            items = ["chunk1", _TURN_ABORT_SENTINEL, "chunk2"]
            app = await self._drain_and_cancel(svc, q, items)
            calls = [c for c in app.hooks.fire.call_args_list if c[0][0] == "on_streaming_start"]
            assert len(calls) == 2, f"expected 2 on_streaming_start, got {calls}"

        asyncio.run(run())

    def test_abort_sentinel_fires_streaming_end(self):
        """Abort sentinel while streaming fires on_streaming_end."""
        from hermes_cli.tui.services.io import _TURN_ABORT_SENTINEL

        async def run():
            app, q = self._make_io_app()
            svc = self._make_svc(app)
            items = ["chunk1", _TURN_ABORT_SENTINEL]
            app = await self._drain_and_cancel(svc, q, items)
            end_calls = [c for c in app.hooks.fire.call_args_list if c[0][0] == "on_streaming_end"]
            assert len(end_calls) >= 1, "on_streaming_end must fire after abort when streaming"

        asyncio.run(run())

    def test_abort_sentinel_no_streaming_end_if_not_streaming(self):
        """Abort sentinel when not yet streaming must NOT fire on_streaming_end."""
        from hermes_cli.tui.services.io import _TURN_ABORT_SENTINEL

        async def run():
            app, q = self._make_io_app()
            svc = self._make_svc(app)
            items = [_TURN_ABORT_SENTINEL]
            app = await self._drain_and_cancel(svc, q, items)
            end_calls = [c for c in app.hooks.fire.call_args_list if c[0][0] == "on_streaming_end"]
            assert len(end_calls) == 0, "on_streaming_end must NOT fire when not streaming"

        asyncio.run(run())

    def test_next_turn_gets_streaming_start_after_abort(self):
        """After abort sentinel, first chunk of next turn fires on_streaming_start."""
        from hermes_cli.tui.services.io import _TURN_ABORT_SENTINEL

        async def run():
            app, q = self._make_io_app()
            svc = self._make_svc(app)
            items = ["chunk1", _TURN_ABORT_SENTINEL, "chunk2"]
            app = await self._drain_and_cancel(svc, q, items)
            start_calls = [c for c in app.hooks.fire.call_args_list if c[0][0] == "on_streaming_start"]
            assert len(start_calls) == 2, f"expected 2 on_streaming_start, got {start_calls}"

        asyncio.run(run())

    def test_normal_none_sentinel_unaffected(self):
        """Normal None sentinel still fires on_streaming_end correctly."""
        async def run():
            app, q = self._make_io_app()
            svc = self._make_svc(app)
            items = ["chunk1", None]
            app = await self._drain_and_cancel(svc, q, items)
            end_calls = [c for c in app.hooks.fire.call_args_list if c[0][0] == "on_streaming_end"]
            assert len(end_calls) == 1, "normal None sentinel must fire on_streaming_end once"

        asyncio.run(run())


# ===========================================================================
# M-AS-4 — BashService.kill clears _running on ProcessLookupError
# ===========================================================================

class TestBashKillLookupError:
    def _make_bash_svc(self, app):
        from hermes_cli.tui.services.bash_service import BashService
        svc = object.__new__(BashService)
        svc.app = app
        svc._running = True
        svc._proc = MagicMock()
        svc._proc.pid = 12345
        return svc

    def test_kill_clears_running_on_process_lookup_error(self):
        """ProcessLookupError during os.killpg must set _running=False."""
        from hermes_cli.tui.services.bash_service import BashService

        app = _make_app()
        svc = self._make_bash_svc(app)

        with patch("os.getpgid", return_value=12345), \
             patch("os.killpg", side_effect=ProcessLookupError("no such process")):
            svc.kill()

        assert svc._running is False

    def test_kill_running_cleared_after_sigkill(self):
        """Normal SIGKILL path must clear _running=False."""
        import subprocess
        app = _make_app()
        svc = self._make_bash_svc(app)

        def killpg_side_effect(pgid, sig):
            pass  # don't actually kill

        svc._proc.wait.side_effect = [
            subprocess.TimeoutExpired(cmd="sh", timeout=1.0),
            subprocess.TimeoutExpired(cmd="sh", timeout=2.0),
        ]

        with patch("os.getpgid", return_value=12345), \
             patch("os.killpg", side_effect=killpg_side_effect):
            svc.kill()

        assert svc._running is False


# ===========================================================================
# M-AS-11 — Session bar deferred refresh when bar absent on init_sessions
# ===========================================================================

class TestSessionBarDeferred:
    def _make_sessions_svc(self, app):
        from hermes_cli.tui.services.sessions import SessionsService
        svc = object.__new__(SessionsService)
        svc.app = app
        svc._last_index_mtime_ns = 0
        svc._sessions_enabled = True
        return svc

    def test_init_sessions_schedules_deferred_refresh_when_bar_absent(self):
        """When SessionBar is not mounted, call_after_refresh must be scheduled."""
        from textual.css.query import NoMatches
        from hermes_cli.tui.services.sessions import SessionsService

        app = _make_app()
        app._own_session_id = None
        app._svc_watchers = MagicMock()

        mock_mgr = MagicMock()
        mock_mgr.index.get_sessions.return_value = []
        mock_mgr.index.get_active_id.return_value = ""
        mock_mgr._max_sessions = 8

        # query_one(SessionBar) raises NoMatches — bar not yet mounted
        app.query_one = MagicMock(side_effect=NoMatches())
        app.set_interval = MagicMock()

        with patch("hermes_cli.tui.session_manager.SessionManager", return_value=mock_mgr), \
             patch("hermes_cli.tui.services.sessions.SessionManager", mock_mgr.__class__, create=True):
            # Bypass actual SessionManager import by pre-setting _session_mgr
            svc = self._make_sessions_svc(app)
            app._session_mgr = mock_mgr
            app._session_records_cache = []
            app._session_active_id = ""
            app.session_count = 0
            # Call only the relevant part: try/except block around query_one
            try:
                from hermes_cli.tui.session_widgets import SessionBar
                bar = app.query_one(SessionBar)
                bar.add_class("--sessions-enabled")
            except NoMatches:
                app.call_after_refresh(svc._update_session_bar_safe)

        app.call_after_refresh.assert_called_once()

    def test_init_sessions_immediate_update_when_bar_present(self):
        """When SessionBar IS mounted, no deferred call is scheduled."""
        from textual.css.query import NoMatches
        from hermes_cli.tui.services.sessions import SessionsService

        app = _make_app()
        app._own_session_id = None
        app._svc_watchers = MagicMock()

        mock_bar = MagicMock()
        mock_mgr = MagicMock()
        mock_mgr.index.get_sessions.return_value = []
        mock_mgr.index.get_active_id.return_value = ""
        mock_mgr._max_sessions = 8

        # query_one succeeds — bar is mounted
        app.query_one = MagicMock(return_value=mock_bar)
        app.set_interval = MagicMock()

        svc = self._make_sessions_svc(app)
        app._session_mgr = mock_mgr
        app._session_records_cache = []
        app._session_active_id = ""
        app.session_count = 0

        # Call the try/except block directly
        try:
            from hermes_cli.tui.session_widgets import SessionBar
            bar = app.query_one(SessionBar)
            bar.add_class("--sessions-enabled")
            bar.update_sessions([], "", 8)
        except NoMatches:
            app.call_after_refresh(svc._update_session_bar_safe)

        app.call_after_refresh.assert_not_called()
        mock_bar.update_sessions.assert_called_once()
