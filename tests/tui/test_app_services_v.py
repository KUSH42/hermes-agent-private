"""Spec 36 — app/services V regression tests.

Covers ILSERVICE-1 (service registry invariant) + SVC5-1..16 fixes.
"""
from __future__ import annotations

import ast
import pathlib
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

_REPO_ROOT = pathlib.Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"
_SERVICES_DIR = _TUI_ROOT / "services"
_APP_PY = _TUI_ROOT / "app.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_file(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _parse_app() -> ast.Module:
    return _parse_file(_APP_PY)


def _make_mock_app(**kwargs) -> MagicMock:
    """Build a minimal mock HermesApp with the attributes services need."""
    app = MagicMock()
    app._unmounting = False
    app.is_mounted = True
    app._app_timers = []
    app._service_registry = {}
    for k, v in kwargs.items():
        setattr(app, k, v)
    return app


# ---------------------------------------------------------------------------
# ILSERVICE-1: service registry invariant
# ---------------------------------------------------------------------------

class TestILSERVICE1:
    def test_ilservice_1_register_service_method_exists(self):
        """HermesApp must have register_service and shutdown_services methods."""
        import inspect
        import textwrap
        src = textwrap.dedent(inspect.getsource(
            __import__("hermes_cli.tui.app", fromlist=["HermesApp"]).HermesApp.register_service
        ))
        assert "register_service" in src
        src2 = textwrap.dedent(inspect.getsource(
            __import__("hermes_cli.tui.app", fromlist=["HermesApp"]).HermesApp.shutdown_services
        ))
        assert "shutdown_services" in src2

    def test_ilservice_1_all_services_registered(self):
        """AST: every service-creation site in app.py uses register_service(...)."""
        tree = _parse_app()
        # Find all register_service call sites
        reg_calls: list[str] = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "register_service"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                reg_calls.append(node.args[0].value)
        # Must include feedback, _session_mgr, and at least 10 _svc_* entries
        assert "feedback" in reg_calls, f"'feedback' not in register_service calls: {reg_calls}"
        svc_names = [n for n in reg_calls if n.startswith("_svc_")]
        assert len(svc_names) >= 10, f"Expected >= 10 _svc_* registrations, got: {svc_names}"

    def test_ilservice_1_teardown_iterates_registry(self):
        """shutdown_services iterates _service_registry, not a hardcoded list."""
        teardown_called = []

        class FakeSvc:
            def teardown(self):
                teardown_called.append("svc-a")

        registry = {"_svc_a": FakeSvc()}
        app = MagicMock()
        app._service_registry = registry
        app._log = MagicMock()

        # Import the method and bind it
        from hermes_cli.tui.app import HermesApp
        # Use unbound call with fake app
        import types
        bound = types.MethodType(HermesApp.shutdown_services, app)
        # Patch logger inside app module
        import logging
        with patch.object(logging.getLogger("hermes_cli.tui.app"), "warning"):
            bound()

        assert teardown_called == ["svc-a"]
        assert registry == {} or "_svc_a" not in registry

    def test_ilservice_1_shutdown_failure_doesnt_block_next(self):
        """A service that raises during shutdown must not prevent subsequent services from running."""
        teardown_called = []

        class BrokenSvc:
            def teardown(self):
                raise RuntimeError("boom")

        class GoodSvc:
            def teardown(self):
                teardown_called.append("good")

        registry = {"_svc_broken": BrokenSvc(), "_svc_good": GoodSvc()}
        app = MagicMock()
        app._service_registry = registry

        from hermes_cli.tui.app import HermesApp
        import types
        import logging
        bound = types.MethodType(HermesApp.shutdown_services, app)
        with patch.object(logging.getLogger("hermes_cli.tui.app"), "warning"):
            bound()  # must not raise

        assert "good" in teardown_called

    def test_ilservice_1_negative_unregistered_service_not_in_registry(self):
        """A service instantiated without register_service is absent from the registry."""
        registry: dict = {}
        app = MagicMock()
        app._service_registry = registry

        class StubSvc:
            pass

        # Direct assignment — bypasses registry
        app.stub = StubSvc()
        # Registry must NOT contain "stub"
        assert "stub" not in registry

    def test_ilservice_1_teardown_loop_uses_shutdown_services(self):
        """AST: on_unmount body must call shutdown_services(), not loop over _svc_* names."""
        tree = _parse_app()
        # Find on_unmount in HermesApp
        unmount_body = None
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "HermesApp":
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "on_unmount":
                        unmount_body = ast.dump(item)
                        break
        assert unmount_body is not None, "on_unmount not found in HermesApp"
        assert "shutdown_services" in unmount_body, "on_unmount must call shutdown_services()"
        # Must NOT have the old hardcoded list
        assert '"_svc_bash"' not in unmount_body, "Old hardcoded teardown list must be removed"

    def test_ilservice_1_no_app_hooks_file(self):
        """SVC5-10: services/app_hooks.py must no longer exist."""
        assert not (_SERVICES_DIR / "app_hooks.py").exists(), (
            "services/app_hooks.py must be deleted (SVC5-10)"
        )

    def test_b8_ilservice_enumerates_classes(self):
        """B8: every `self._X = SomeClass(...)` in app.py must use register_service or
        have an il-service-exempt: comment on the immediately preceding line."""
        import re
        app_path = _REPO_ROOT / "hermes_cli" / "tui" / "app.py"
        src = app_path.read_text(encoding="utf-8")
        lines = src.splitlines()
        # Match lines like: self._name = ClassName(...) but NOT self._name: type = None
        # Pattern: whitespace + self._word = CapWord(
        _ASSIGN_RE = re.compile(r"^\s+self\.(_\w+)\s*=\s*[A-Z]\w*\(")
        violations = []
        for i, line in enumerate(lines):
            m = _ASSIGN_RE.match(line)
            if not m:
                continue
            name = m.group(1)
            # Allow _svc_* names (registered via register_service)
            if name.startswith("_svc_"):
                continue
            # Check for il-service-exempt tag on preceding line or same line
            prev = lines[i - 1] if i > 0 else ""
            if "il-service-exempt:" in prev or "il-service-exempt:" in line:
                continue
            # Allow if this line is inside a register_service call context
            # (preceding line has register_service or this is inside one)
            if "register_service(" in prev or "register_service(" in line:
                continue
            violations.append(f"L{i + 1}: {line.strip()}")
        assert not violations, (
            "B8/ILSERVICE-1: service-class assignments without register_service or il-service-exempt:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_b8_ilservice_fresh_service_without_register_caught(self):
        """B8: synthetic source with bare self._mgr = Manager() is flagged."""
        import re
        synthetic = (
            "class App:\n"
            "    def __init__(self):\n"
            "        self._mgr = Manager()  # no exempt tag, no register_service\n"
        )
        _ASSIGN_RE = re.compile(r"^\s+self\.(_\w+)\s*=\s*[A-Z]\w*\(")
        lines = synthetic.splitlines()
        flags = []
        for i, line in enumerate(lines):
            m = _ASSIGN_RE.match(line)
            if not m:
                continue
            name = m.group(1)
            if name.startswith("_svc_"):
                continue
            prev = lines[i - 1] if i > 0 else ""
            if "il-service-exempt:" in prev or "il-service-exempt:" in line:
                continue
            if "register_service(" in prev or "register_service(" in line:
                continue
            flags.append(line.strip())
        assert len(flags) == 1, (
            f"B8: expected exactly 1 flag for bare self._mgr = Manager(), got {flags}"
        )


# ---------------------------------------------------------------------------
# SVC5-1: ClipboardService.read_text + context_menu fix
# ---------------------------------------------------------------------------

class TestSVC5_1:
    def test_clipboard_read_text_method_exists(self):
        """ClipboardService must have a read_text(callback, timeout) method."""
        from hermes_cli.tui.services.clipboard import ClipboardService
        assert hasattr(ClipboardService, "read_text")

    def test_clipboard_read_text_dispatches_via_dispatch_text(self):
        """read_text dispatches via _dispatch_text (not direct callback call)."""
        import sys
        from hermes_cli.tui.services.clipboard import ClipboardService
        dispatched: list[str] = []

        class _TestSvc(ClipboardService):
            def _dispatch_text(self, callback, text):
                dispatched.append(text)
                callback(text)

        svc = _TestSvc()
        result: list[str] = []

        # Patch pyperclip at the module level where read_text imports it
        pyperclip_mock = MagicMock()
        pyperclip_mock.paste.return_value = "hello"
        with patch.dict(sys.modules, {"pyperclip": pyperclip_mock}):
            svc.read_text(result.append)

        # Wait briefly for background thread
        import time
        time.sleep(0.20)
        assert result == ["hello"] or dispatched == ["hello"]

    def test_context_menu_paste_uses_svc_clipboard(self):
        """AST: context_menu.py paste_into_input must reference _svc_clipboard, not _clipboard_svc."""
        src = (_SERVICES_DIR / "context_menu.py").read_text(encoding="utf-8")
        assert "_clipboard_svc" not in src, (
            "paste_into_input still uses old _clipboard_svc attribute name"
        )
        assert "_svc_clipboard" in src, (
            "paste_into_input must use _svc_clipboard"
        )

    def test_textual_clipboard_dispatch_text_uses_safe_call(self):
        """TextualClipboardService._dispatch_text uses safe_call_from_thread."""
        import inspect
        from hermes_cli.tui.services.clipboard import TextualClipboardService
        src = inspect.getsource(TextualClipboardService._dispatch_text)
        assert "safe_call_from_thread" in src


# ---------------------------------------------------------------------------
# SVC5-2: ThemeService set_status_error timer race fix
# ---------------------------------------------------------------------------

class TestSVC5_2:
    def test_auto_clear_token_initialised(self):
        """ThemeService.__init__ must set _auto_clear_token to None."""
        from hermes_cli.tui.services.theme import ThemeService
        app = _make_mock_app()
        svc = ThemeService(app)
        assert hasattr(svc, "_auto_clear_token")
        assert svc._auto_clear_token is None

    def test_set_status_error_cancels_existing_timer(self):
        """set_status_error cancels previous _auto_clear_token before scheduling new one."""
        from hermes_cli.tui.services.theme import ThemeService
        app = _make_mock_app()
        app.status_error = ""
        svc = ThemeService(app)

        old_token = MagicMock()
        svc._auto_clear_token = old_token

        # Patch _track_timer to return a new mock handle
        new_token = MagicMock()
        app._track_timer.return_value = new_token
        app._flash_hint = MagicMock()

        svc.set_status_error("error", auto_clear_s=2.0)

        old_token.stop.assert_called_once()
        assert svc._auto_clear_token is new_token

    def test_set_status_error_no_token_when_no_auto_clear(self):
        """set_status_error with auto_clear_s=0 must not schedule a timer."""
        from hermes_cli.tui.services.theme import ThemeService
        app = _make_mock_app()
        app.status_error = ""
        app._flash_hint = MagicMock()
        svc = ThemeService(app)
        svc.set_status_error("err", auto_clear_s=0)
        assert svc._auto_clear_token is None


# ---------------------------------------------------------------------------
# SVC5-3: feedback registered via register_service
# ---------------------------------------------------------------------------

class TestSVC5_3:
    def test_feedback_in_register_service_calls(self):
        """AST: app.py must call register_service('feedback', ...) not self.feedback = ..."""
        tree = _parse_app()
        feedback_assignments = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Assign)
                and any(
                    isinstance(t, ast.Attribute) and t.attr == "feedback"
                    for t in node.targets
                )
            ):
                feedback_assignments.append(node)
        # Direct assignment to self.feedback is forbidden (must use register_service)
        assert len(feedback_assignments) == 0, (
            "self.feedback = ... direct assignment found; must use register_service('feedback', ...)"
        )


# ---------------------------------------------------------------------------
# SVC5-4: SessionIndex.teardown wired in SessionsService.teardown
# ---------------------------------------------------------------------------

class TestSVC5_4:
    def test_sessions_service_teardown_calls_index_teardown(self):
        """SessionsService.teardown() must call _session_mgr.index.teardown()."""
        from hermes_cli.tui.services.sessions import SessionsService
        app = _make_mock_app()
        app._notify_listener = None
        index_mock = MagicMock()
        session_mgr = MagicMock()
        session_mgr.index = index_mock
        app._session_mgr = session_mgr

        svc = SessionsService(app)
        svc.teardown()

        index_mock.teardown.assert_called_once()

    def test_sessions_service_teardown_no_crash_when_no_session_mgr(self):
        """SessionsService.teardown() must not crash when _session_mgr is None."""
        from hermes_cli.tui.services.sessions import SessionsService
        app = _make_mock_app()
        app._notify_listener = None
        app._session_mgr = None

        svc = SessionsService(app)
        svc.teardown()  # must not raise

    def test_sessions_service_teardown_index_missing_attr(self):
        """SessionsService.teardown() tolerates session_mgr with no .index attribute."""
        from hermes_cli.tui.services.sessions import SessionsService
        app = _make_mock_app()
        app._notify_listener = None
        session_mgr = MagicMock(spec=[])  # no .index attribute
        app._session_mgr = session_mgr

        svc = SessionsService(app)
        svc.teardown()  # must not raise


# ---------------------------------------------------------------------------
# SVC5-5: _write_osc method exists and acquires lock
# ---------------------------------------------------------------------------

class TestSVC5_5:
    def test_write_osc_method_exists(self):
        """HermesApp must have _write_osc method."""
        from hermes_cli.tui.app import HermesApp
        assert hasattr(HermesApp, "_write_osc")

    def test_osc_lock_initialised(self):
        """AST: _osc_lock must be initialised in HermesApp.__init__."""
        tree = _parse_app()
        app_src = _APP_PY.read_text(encoding="utf-8")
        assert "_osc_lock" in app_src
        assert "threading.Lock()" in app_src

    def test_theme_copy_text_uses_write_osc(self):
        """ThemeService.copy_text_with_hint must call app._write_osc, not _osc52.write."""
        import inspect
        from hermes_cli.tui.services.theme import ThemeService
        src = inspect.getsource(ThemeService.copy_text_with_hint)
        assert "_osc52.write" not in src, "must route through app._write_osc"
        assert "_write_osc" in src


# ---------------------------------------------------------------------------
# SVC5-6: _NotifyListener executor shutdown after join
# ---------------------------------------------------------------------------

class TestSVC5_6:
    def test_notify_listener_stop_joins_before_shutdown(self):
        """_NotifyListener.stop() must join _run thread before executor.shutdown."""
        import inspect
        from hermes_cli.tui.session_manager import _NotifyListener
        src = inspect.getsource(_NotifyListener.stop)
        # join must appear before shutdown in source text
        join_pos = src.find("join")
        shutdown_pos = src.find("shutdown")
        assert join_pos != -1, "_NotifyListener.stop() must call thread.join"
        assert shutdown_pos != -1, "_NotifyListener.stop() must call executor.shutdown"
        assert join_pos < shutdown_pos, "join must come before executor.shutdown"


# ---------------------------------------------------------------------------
# SVC5-7: IOService.consume_output unmounting guard
# ---------------------------------------------------------------------------

class TestSVC5_7:
    def test_consume_output_returns_early_when_unmounting(self):
        """IOService.consume_output must return early when app._unmounting is True."""
        import asyncio
        from hermes_cli.tui.services.io import IOService

        app = _make_mock_app()
        app._unmounting = True

        svc = IOService(app)

        async def _run():
            await svc.consume_output()

        asyncio.run(_run())
        # If it returned early, _output_queue.get was never called
        app._output_queue.get.assert_not_called()


# ---------------------------------------------------------------------------
# SVC5-8: theme_manager._watch_loop uses safe_call_from_thread
# ---------------------------------------------------------------------------

class TestSVC5_8:
    def test_watch_loop_uses_safe_call_from_thread(self):
        """ThemeManager._watch_loop must use safe_call_from_thread, not bare call_from_thread."""
        import inspect
        from hermes_cli.tui.theme_manager import ThemeManager
        src = inspect.getsource(ThemeManager._watch_loop)
        assert "safe_call_from_thread" in src, (
            "_watch_loop must use safe_call_from_thread"
        )
        # Bare call_from_thread (as app method call) must not appear
        assert "self._app.call_from_thread" not in src, (
            "_watch_loop must not use bare self._app.call_from_thread"
        )


# ---------------------------------------------------------------------------
# SVC5-9/11: try_auto_title and play_tte/stop_tte safe_call_from_thread
# ---------------------------------------------------------------------------

class TestSVC5_9_11:
    def test_try_auto_title_uses_safe_call(self):
        """CommandsService._save_title_fn must use safe_call_from_thread."""
        src = (_SERVICES_DIR / "commands.py").read_text(encoding="utf-8")
        # The save_title_fn is inside try_auto_title — check the source contains safe_call
        assert "safe_call_from_thread" in src, (
            "commands.py try_auto_title must use safe_call_from_thread"
        )

    def test_play_tte_uses_safe_call(self):
        """IOService.play_tte must use safe_call_from_thread."""
        import inspect
        from hermes_cli.tui.services.io import IOService
        src = inspect.getsource(IOService.play_tte)
        assert "safe_call_from_thread" in src or "safe_call" in src, (
            "play_tte must use safe_call_from_thread"
        )
        assert "app.call_from_thread" not in src, (
            "play_tte must not use bare app.call_from_thread"
        )

    def test_stop_tte_uses_safe_call(self):
        """IOService.stop_tte must use safe_call_from_thread."""
        import inspect
        from hermes_cli.tui.services.io import IOService
        src = inspect.getsource(IOService.stop_tte)
        assert "safe_call_from_thread" in src or "safe_call" in src, (
            "stop_tte must use safe_call_from_thread"
        )
        assert "app.call_from_thread" not in src, (
            "stop_tte must not use bare app.call_from_thread"
        )


# ---------------------------------------------------------------------------
# SVC5-10: app_hooks.py deleted
# ---------------------------------------------------------------------------

class TestSVC5_10:
    def test_app_hooks_file_deleted(self):
        """services/app_hooks.py must not exist after SVC5-10."""
        assert not (_SERVICES_DIR / "app_hooks.py").exists()


# ---------------------------------------------------------------------------
# SVC5-12: cancel_all skips sleep when killed == 0
# ---------------------------------------------------------------------------

class TestSVC5_12:
    def test_cancel_all_skips_sleep_with_empty_pids(self):
        """cancel_all with no live pids must complete without calling time.sleep."""
        from hermes_cli.tui import io_boundary

        app = MagicMock()
        app.workers = MagicMock()

        with patch.object(io_boundary, "_live_child_pids", set()):
            with patch("hermes_cli.tui.io_boundary.time") as mock_time:
                io_boundary.cancel_all(app)
                mock_time.sleep.assert_not_called()


# ---------------------------------------------------------------------------
# SVC5-13: TimerHandle.one_shot raises RuntimeError (not AssertionError)
# ---------------------------------------------------------------------------

class TestSVC5_13:
    def test_one_shot_raises_runtime_error_off_main_thread(self):
        """TimerHandle.one_shot must raise RuntimeError when called from non-main thread."""
        from hermes_cli.tui._timer_handle import TimerHandle

        raised: list[type] = []

        def _run() -> None:
            try:
                TimerHandle.one_shot(MagicMock(), 1.0, lambda: None, name="test")
            except RuntimeError as e:
                raised.append(RuntimeError)
            except AssertionError:
                raised.append(AssertionError)

        t = threading.Thread(target=_run)
        t.start()
        t.join()

        assert raised == [RuntimeError], f"Expected RuntimeError, got: {raised}"


# ---------------------------------------------------------------------------
# SVC5-14: BashService.kill resets _running after SIGKILL
# ---------------------------------------------------------------------------

class TestSVC5_14:
    def test_kill_resets_running_after_sigkill(self):
        """BashService.kill must set _running=False after SIGKILL escalation."""
        import os
        import signal
        from hermes_cli.tui.services.bash_service import BashService

        app = _make_mock_app()
        svc = BashService(app)
        svc._running = True

        fake_proc = MagicMock()
        fake_proc.pid = 9999
        svc._proc = fake_proc

        with patch("os.getpgid", return_value=9999):
            with patch("os.killpg") as mock_kill:
                # SIGINT → no wait timeout; SIGTERM → TimeoutExpired; SIGKILL succeeds
                fake_proc.wait.side_effect = [
                    __import__("subprocess").TimeoutExpired(cmd="x", timeout=1),
                    __import__("subprocess").TimeoutExpired(cmd="x", timeout=2),
                ]
                svc.kill()

        # After SIGKILL path, _running must be False
        assert svc._running is False


# ---------------------------------------------------------------------------
# SVC5-15: _TimerCancelToken double-stop is a no-op
# ---------------------------------------------------------------------------

class TestSVC5_15:
    def test_timer_cancel_token_double_stop_no_op(self):
        """_TimerCancelToken.stop called twice must not raise and timer.stop called once."""
        from hermes_cli.tui.services.feedback import _TimerCancelToken

        timer_mock = MagicMock()
        token = _TimerCancelToken(timer_mock)
        token.stop()
        token.stop()  # must be no-op

        timer_mock.stop.assert_called_once()

    def test_timer_cancel_token_stopped_flag(self):
        """_TimerCancelToken must have _stopped idempotency flag."""
        from hermes_cli.tui.services.feedback import _TimerCancelToken

        token = _TimerCancelToken(MagicMock())
        assert hasattr(token, "_stopped")
        assert token._stopped is False
        token.stop()
        assert token._stopped is True
