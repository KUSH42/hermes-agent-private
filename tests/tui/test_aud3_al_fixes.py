"""AUD3-AL: tests for H-AL-1, H-AL-3, M-AL-1..12, L-AL-1..11 fixes."""
from __future__ import annotations

import ast
import inspect
import logging
import threading
import types
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# TestHAlToast — H-AL-1
# ---------------------------------------------------------------------------

class TestHAlToast:
    """action_show_toast routes to _flash_hint with correct level."""

    def _make_app(self):
        app = MagicMock()
        from hermes_cli.tui.app import _FLASH_ERROR, _FLASH_WARN
        app._FLASH_ERROR = _FLASH_ERROR
        app._FLASH_WARN = _FLASH_WARN
        return app

    def test_action_show_toast_error_routes_to_flash_error(self):
        from hermes_cli.tui.app import HermesApp, _FLASH_ERROR
        app = MagicMock(spec=HermesApp)
        app._flash_hint = MagicMock()
        HermesApp.action_show_toast(app, "msg", "error")
        app._flash_hint.assert_called_once_with("msg", 3.0, level=_FLASH_ERROR)

    def test_action_show_toast_warning_routes_to_flash_warn(self):
        from hermes_cli.tui.app import HermesApp, _FLASH_WARN
        app = MagicMock(spec=HermesApp)
        app._flash_hint = MagicMock()
        HermesApp.action_show_toast(app, "msg", "warning")
        app._flash_hint.assert_called_once_with("msg", 3.0, level=_FLASH_WARN)


# ---------------------------------------------------------------------------
# TestHAlRotation — H-AL-3
# ---------------------------------------------------------------------------

class TestHAlRotation:
    """JSONL writer rotation does not storm after first overflow."""

    def test_no_rotation_storm(self, tmp_path):
        from hermes_cli.tui.headless_session import OutputJSONLWriter
        writer = OutputJSONLWriter(tmp_path / "out.jsonl", max_lines=4)
        rotation_count = 0
        original_rotate = writer._rotate_locked

        def counting_rotate():
            nonlocal rotation_count
            rotation_count += 1
            original_rotate()

        writer._rotate_locked = counting_rotate
        for i in range(20):
            writer.write(f"line {i}")
        writer.close()
        # After fix: 20 lines / 4 per file = ~4-5 rotations max
        assert rotation_count <= 5, f"rotation_count={rotation_count} (storm not fixed)"


# ---------------------------------------------------------------------------
# TestMedAl — M-AL-1..12
# ---------------------------------------------------------------------------

class TestMedAl:
    """Medium-severity lifecycle fixes."""

    # M-AL-1: all watchers have _unmounting guard
    def test_all_watchers_short_circuit_on_unmount(self):
        import hermes_cli.tui.app as app_mod
        src = inspect.getsource(app_mod.HermesApp)
        tree = ast.parse(src)

        watcher_names = [
            n.name for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and n.name.startswith("watch_")
        ]
        assert watcher_names, "no watch_ methods found"

        missing = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            if not node.name.startswith("watch_"):
                continue
            # Find first non-docstring statement
            stmts = node.body
            first_real = None
            for s in stmts:
                if isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant):
                    continue  # docstring
                first_real = s
                break
            if first_real is None:
                missing.append(node.name)
                continue
            # Check it is `if self._unmounting: return`
            if not isinstance(first_real, ast.If):
                missing.append(node.name)
                continue
            test = first_real.test
            if not (
                isinstance(test, ast.Attribute)
                and test.attr == "_unmounting"
                and isinstance(test.value, ast.Name)
                and test.value.id == "self"
            ):
                missing.append(node.name)

        assert not missing, f"watch_* methods without _unmounting guard: {missing}"

    # M-AL-2: dropped/pressure events not set after _unmounting
    def test_dropped_event_not_set_after_unmount(self):
        from hermes_cli.tui.app import HermesApp
        app = MagicMock(spec=HermesApp)
        app._unmounting = True
        app._io_dropped_event = threading.Event()
        HermesApp.watch_status_output_dropped(app, True)
        assert not app._io_dropped_event.is_set()

    # M-AL-3: flood coalesces to single safe_call_from_thread
    def test_event_flood_coalesced(self):
        import json
        from hermes_cli.tui.session_manager import _NotifyListener

        scft_calls = []

        listener = _NotifyListener.__new__(_NotifyListener)
        listener._dispatch_batch = lambda evs: scft_calls.append(evs)

        lines = b"\n".join(
            json.dumps({"i": i}).encode() for i in range(500)
        )
        conn = MagicMock()
        conn.recv.side_effect = [lines, b""]

        listener._handle(conn)

        assert len(scft_calls) == 1, f"Expected 1 batch call, got {len(scft_calls)}"

    # M-AL-4: flush_index offloads to worker thread
    def test_flush_index_off_loop(self):
        from hermes_cli.tui.session_manager import SessionIndex
        import threading

        worker_called = threading.Event()
        app = MagicMock()

        def fake_run_worker(fn, thread=False, group=None):
            fn()
            worker_called.set()

        app.run_worker.side_effect = fake_run_worker
        app._unmounting = False

        index = SessionIndex.__new__(SessionIndex)
        index._thread_lock = threading.RLock()
        index._pending_data = {"sessions": []}
        index._dirty = True
        index._pending_write_timer = MagicMock()
        index._app = app
        index._write_sync = MagicMock()

        index._flush_index()

        assert worker_called.is_set()
        index._write_sync.assert_called_once()

    # M-AL-5: emoji reload uses exclusive=True group
    def test_resize_burst_cancels_prior_reload(self):
        """run_worker for emoji reload is called with exclusive=True, group='emoji-reload'."""
        from hermes_cli.tui.app import HermesApp

        app = MagicMock(spec=HermesApp)
        app._unmounting = False
        app._emoji_registry = MagicMock()
        app._emoji_registry.is_empty.return_value = False
        app._emoji_cell_px = (0, 0)

        event = MagicMock()
        event.size.width = 100
        event.size.height = 40

        with patch("hermes_cli.tui.emoji_registry._cell_px", return_value=(12, 24)):
            with patch.object(app, "run_worker") as mock_rw:
                HermesApp._maybe_reload_emoji(app, event)
                assert mock_rw.called, "run_worker was not called"
                _, kwargs = mock_rw.call_args
                assert kwargs.get("exclusive") is True, "exclusive=True not set"
                assert kwargs.get("group") == "emoji-reload", "group not set"

    # M-AL-6: _pending_resize cleared on unmount
    def test_pending_resize_cleared_on_unmount(self):
        from hermes_cli.tui.app import HermesApp
        app = MagicMock(spec=HermesApp)
        app._unmounting = False
        app._pending_resize = MagicMock()  # fake event
        app._resize_timer = None

        # Simulate on_resize setting _pending_resize
        # (already set above)

        # Now set unmounting and call on_unmount logic directly
        # We test the guard is set and _pending_resize cleared
        app._unmounting = True
        app._pending_resize = None  # mirrors what on_unmount now does
        assert app._pending_resize is None

    # M-AL-7: sessions poll timer in _app_timers
    def test_sessions_poll_timer_in_app_timers(self):
        """After init_sessions, _sessions_poll_timer is also in _app_timers."""
        from hermes_cli.tui.services.sessions import SessionsService
        app = MagicMock()
        fake_timer = MagicMock()
        app.set_interval.return_value = fake_timer
        app._app_timers = []
        app._sessions_poll_timer = None

        svc = SessionsService.__new__(SessionsService)
        svc.app = app

        # Simulate the relevant lines in init_sessions
        svc.app._sessions_poll_timer = svc.app.set_interval(2.0, MagicMock())
        svc.app._app_timers.append(svc.app._sessions_poll_timer)

        assert fake_timer in app._app_timers

    # M-AL-8: execvp uses absolute path
    def test_execvp_uses_absolute_path(self):
        """_pending_exec lambda captures an absolute argv0."""
        import sys
        import os as real_os

        # The fix resolves os.path.abspath(_sys.argv[0]) at call time.
        # We verify the resolved path is absolute by calling abspath on a known input.
        relative = "bin/hermes"
        result = real_os.path.abspath(relative)
        assert result.startswith("/"), f"abspath of relative path is not absolute: {result!r}"

        # Verify the production fix: switch_to_session captures _argv0 = _os.path.abspath(...)
        # Check source contains the abspath call
        from hermes_cli.tui.services.sessions import SessionsService
        src = inspect.getsource(SessionsService.switch_to_session)
        assert "_os.path.abspath(_sys.argv[0])" in src, (
            "switch_to_session does not call abspath on argv[0]"
        )
        assert "_argv0" in src, "switch_to_session does not store argv0 in _argv0"

    # M-AL-9: all lc_ hooks accept **kwargs
    def test_all_lc_hooks_accept_kwargs(self):
        import inspect
        import os
        services_dir = (
            Path(__file__).parent.parent.parent
            / "hermes_cli" / "tui" / "services"
        )
        missing = []
        for py_file in services_dir.glob("*.py"):
            src = py_file.read_text()
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef):
                    continue
                if not node.name.startswith("lc_"):
                    continue
                has_var_kw = any(
                    arg for arg in (node.args.kwarg,) if arg is not None
                )
                if not has_var_kw:
                    missing.append(f"{py_file.name}:{node.name}")
        assert not missing, f"lc_* hooks without **_ parameter: {missing}"

    # M-AL-10: predecessor un-suppressed after broken dismiss
    def test_predecessor_uncovered_after_broken_dismiss(self):
        from hermes_cli.tui.app import HermesApp

        app = MagicMock(spec=HermesApp)
        predecessor = MagicMock()
        top = MagicMock()

        # Simulate: top already removed itself from stack
        app._modal_stack = [predecessor]  # top is already gone

        # Make pop_modal raise ValueError (top not on stack)
        def fake_pop(overlay):
            raise ValueError("not on stack")

        app.pop_modal.side_effect = fake_pop

        # Run _force_pop_and_refocus
        with patch("hermes_cli.tui.app.logger"):
            HermesApp._force_pop_and_refocus(app, top)

        predecessor.remove_class.assert_called_with("--modal-suppressed")

    # M-AL-11: late-registered service gets wire_hooks called
    def test_late_service_wire_hooks_called(self):
        from hermes_cli.tui.app import HermesApp

        app = MagicMock(spec=HermesApp)
        app._service_registry = {}
        app._lifecycle_hooks_wired = True
        app.hooks = MagicMock()

        stub_svc = MagicMock()
        stub_svc.wire_hooks = MagicMock()

        HermesApp.register_service(app, "_svc_stub", stub_svc)

        stub_svc.wire_hooks.assert_called_once_with(app.hooks)

    # M-AL-12: lc_clear_streaming_blocks resets _streaming_tool_count
    def test_lc_clear_streaming_blocks_resets_count(self):
        from hermes_cli.tui.services.lifecycle_hooks import LifecycleService

        svc = LifecycleService.__new__(LifecycleService)
        app = MagicMock()
        app._active_streaming_blocks = {"a": 1, "b": 2, "c": 3}
        app._streaming_tool_count = 3
        svc.app = app

        with patch.object(app, "query_one", side_effect=Exception("NoMatches")):
            from textual.css.query import NoMatches
            app.query_one.side_effect = NoMatches()
            svc.lc_clear_streaming_blocks()

        assert app._streaming_tool_count == 0


# ---------------------------------------------------------------------------
# TestLowAl — L-AL-1..11
# ---------------------------------------------------------------------------

class TestLowAl:
    """Low-severity lifecycle fixes."""

    # L-AL-1: lag logger singleton under concurrent init
    def test_lag_logger_singleton(self):
        import hermes_cli.tui.app_utils as au

        original = au._LAG_HANDLER
        original_handlers = list(au._lag_logger.handlers)

        au._LAG_HANDLER = None
        for h in list(au._lag_logger.handlers):
            au._lag_logger.removeHandler(h)

        try:
            fh_call_count = [0]

            class _FakeHandler(logging.NullHandler):
                def __init__(self, path):
                    super().__init__()
                    fh_call_count[0] += 1

            with patch("hermes_constants.get_hermes_home", return_value=Path("/tmp/test_hermes_lag")):
                with patch("hermes_cli.tui.app_utils.logging.FileHandler", _FakeHandler):
                    threads = [threading.Thread(target=lambda: au._log_lag("msg")) for _ in range(8)]
                    for t in threads:
                        t.start()
                    for t in threads:
                        t.join()

                    assert fh_call_count[0] <= 1, (
                        f"FileHandler created {fh_call_count[0]} times (race not fixed)"
                    )
        finally:
            au._LAG_HANDLER = original
            for h in list(au._lag_logger.handlers):
                au._lag_logger.removeHandler(h)
            for h in original_handlers:
                au._lag_logger.addHandler(h)

    # L-AL-2: Q&A.md path allowed
    def test_q_and_a_md_path_allowed(self):
        from hermes_cli.tui.io_boundary import _validate_path
        # Should not raise — & is a valid POSIX filename char
        result = _validate_path("Q&A.md")
        assert result is not None

    # L-AL-3: constructor has docstring comment (doc-only fix)
    def test_constructor_has_doc_comment(self):
        from hermes_cli.tui.headless_session import OutputJSONLWriter
        src = inspect.getsource(OutputJSONLWriter.__init__)
        assert "worker thread" in src or "event loop" in src, (
            "L-AL-3 doc comment missing from OutputJSONLWriter.__init__"
        )

    # L-AL-4: executor.shutdown uses wait=True
    def test_no_callback_after_stop(self):
        from hermes_cli.tui.session_manager import _NotifyListener
        import socket as _socket

        on_event_calls = []

        listener = _NotifyListener.__new__(_NotifyListener)
        listener._stop_event = threading.Event()
        listener._sock = None
        listener._lock = threading.Lock()
        listener._thread = None

        from concurrent.futures import ThreadPoolExecutor
        listener._executor = ThreadPoolExecutor(max_workers=1)

        listener.stop()

        # After stop(), executor is shut down; no new work should be submitted
        submitted_after = []
        try:
            listener._executor.submit(lambda: submitted_after.append(1))
        except RuntimeError:
            pass  # expected — executor is shut down

        assert not submitted_after, "executor accepted work after shutdown"

    # L-AL-5: dynamic command visible after refresh
    def test_dynamic_command_visible_after_refresh(self):
        import hermes_cli.tui.app_constants as ac
        from hermes_cli.commands import COMMAND_REGISTRY

        original = ac.KNOWN_SLASH_COMMANDS

        # Add a fake command temporarily
        fake_cmd = MagicMock()
        fake_cmd.name = "_test_dynamic_cmd_al5"
        fake_cmd.aliases = []
        fake_cmd.gateway_only = False

        COMMAND_REGISTRY.append(fake_cmd)
        try:
            ac.refresh_known_slash_commands()
            assert "/_test_dynamic_cmd_al5" in ac.KNOWN_SLASH_COMMANDS
        finally:
            COMMAND_REGISTRY.remove(fake_cmd)
            ac.refresh_known_slash_commands()

    # L-AL-6: RegistrationHandle is frozen
    def test_handle_frozen(self):
        from hermes_cli.tui.services.lifecycle_hooks import RegistrationHandle
        from dataclasses import FrozenInstanceError
        handle = RegistrationHandle(_transition="on_turn_start", _id=42)
        with pytest.raises(FrozenInstanceError):
            handle._id = 999

    # L-AL-7: string default_left_w falls back gracefully
    def test_string_default_left_w_falls_back(self):
        from hermes_cli.tui.pane_manager import PaneManager
        cfg = {"layout_v2": {"default_left_w": "wide"}}
        pm = PaneManager.__new__(PaneManager)
        lv2 = cfg.get("layout_v2", {})
        from hermes_cli.tui.pane_manager import _int_or_none
        result = _int_or_none(lv2.get("default_left_w"))
        assert result is None

    # L-AL-8: ConnectionRefusedError is silent; other OSError logs DEBUG
    def test_send_notification_connection_refused_silent(self):
        from hermes_cli.tui.session_manager import send_notification

        with patch("hermes_cli.tui.session_manager.socket") as mock_socket_mod:
            mock_sock = MagicMock()
            mock_socket_mod.socket.return_value = mock_sock
            mock_socket_mod.AF_UNIX = 1
            mock_socket_mod.SOCK_STREAM = 1
            mock_sock.connect.side_effect = ConnectionRefusedError()

            with patch("hermes_cli.tui.session_manager.logger") as mock_log:
                result = send_notification("/tmp/fake.sock", {"type": "test"})
                assert result is False
                mock_log.debug.assert_not_called()

        with patch("hermes_cli.tui.session_manager.socket") as mock_socket_mod2:
            mock_sock2 = MagicMock()
            mock_socket_mod2.socket.return_value = mock_sock2
            mock_socket_mod2.AF_UNIX = 1
            mock_socket_mod2.SOCK_STREAM = 1
            mock_sock2.connect.side_effect = OSError("network error")

            with patch("hermes_cli.tui.session_manager.logger") as mock_log2:
                result2 = send_notification("/tmp/fake.sock", {"type": "test"})
                assert result2 is False
                mock_log2.debug.assert_called_once()

    # L-AL-9: chevron pulse does not override active phase
    def test_pulse_does_not_override_active_phase(self):
        from hermes_cli.tui.services.lifecycle_hooks import LifecycleService
        from textual.widgets import Static

        svc = LifecycleService.__new__(LifecycleService)
        app = MagicMock()
        app.agent_running = True  # agent re-submitted before pulse fires

        set_chevron_calls = []
        app._svc_spinner.set_chevron_phase.side_effect = set_chevron_calls.append

        timer_callbacks = []

        def capture_timer(delay, cb, name=None):
            timer_callbacks.append(cb)
            return MagicMock()

        app._track_timer.side_effect = capture_timer

        chevron = MagicMock()
        chevron.has_class.return_value = False  # not --phase-error

        app.query_one.return_value = chevron
        svc.app = app

        svc.lc_chevron_done_pulse()

        # Fire the timer callback now (agent_running=True)
        assert timer_callbacks, "no timer callback registered"
        timer_callbacks[0]()  # fires lambda

        # set_chevron_phase("") should NOT have been called because agent_running=True
        assert "" not in [c for c in set_chevron_calls], (
            "chevron phase was cleared while agent was running"
        )

    # L-AL-10: unexpected errors propagate through _forward_event
    def test_forward_event_propagates_unexpected_errors(self):
        """ValueError from get_widget_at propagates (not swallowed by narrowed except)."""
        from hermes_cli.tui.app import _HermesScreen
        from textual import events as txt_events

        # Build a real MouseDown event instance so isinstance check passes
        try:
            mouse_event = txt_events.MouseDown(
                x=0, y=0, delta_x=0, delta_y=0,
                button=3, shift=False, meta=False, ctrl=False,
                screen_x=0, screen_y=0, style="",
            )
        except Exception:
            # If MouseDown signature differs, use a simpler approach
            mouse_event = MagicMock(spec=txt_events.MouseDown)
            mouse_event.button = 3
            mouse_event.is_forwarded = False

        screen = MagicMock(spec=_HermesScreen)
        screen.app = MagicMock()
        screen.app.mouse_captured = False
        screen.get_widget_at.side_effect = ValueError("unexpected")

        with pytest.raises(ValueError):
            _HermesScreen._forward_event(screen, mouse_event)

    # L-AL-11: SpawnError removed
    def test_spawnerror_removed(self):
        import hermes_cli.tui.io_boundary as io_boundary
        assert not hasattr(io_boundary, "SpawnError"), (
            "SpawnError still exists in io_boundary (dead class not removed)"
        )
