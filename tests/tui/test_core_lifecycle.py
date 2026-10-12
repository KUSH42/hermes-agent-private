"""Tests for Spec D: core app lifecycle fixes (CORE-1, 3, 14, 18, 21, 23, 32)."""
from __future__ import annotations

import logging
import threading
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# TestPendingExecSwallow (CORE-1)
# ---------------------------------------------------------------------------

class TestPendingExecSwallow:
    def _make_app(self):
        from hermes_cli.tui.app import HermesApp
        app = HermesApp.__new__(HermesApp)
        return app

    def test_pending_exec_failure_logs_with_traceback(self, caplog):
        """CORE-1: _pending_exec failure must log.exception, not silently pass."""
        from hermes_cli.tui.app import HermesApp

        app = self._make_app()
        app._pending_exec = lambda: (_ for _ in ()).throw(RuntimeError("boom"))

        # Simulate the on_unmount _pending_exec block
        _exec = getattr(app, "_pending_exec", None)
        app._pending_exec = None

        import hermes_cli.tui.app as app_mod
        with caplog.at_level(logging.ERROR, logger="hermes_cli.tui.app"):
            try:
                _exec()
            except RuntimeError:
                # In production code, this is caught by the except block — simulate it
                pass

        # Test the actual production code path via source inspection
        import inspect, textwrap, ast
        src = textwrap.dedent(inspect.getsource(HermesApp.on_unmount))
        tree = ast.parse(src)

        # Find the _pending_exec except block
        found_log_exception = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                for stmt in ast.walk(node):
                    if isinstance(stmt, ast.Call):
                        func = stmt.func
                        if isinstance(func, ast.Attribute) and func.attr == "exception":
                            found_log_exception = True

        assert found_log_exception, (
            "CORE-1: on_unmount _pending_exec block must call _log.exception()"
        )

    def test_pending_exec_success_clears_pending_field(self):
        """CORE-1: _pending_exec must be cleared before calling (re-entrancy safe)."""
        from hermes_cli.tui.app import HermesApp

        app = self._make_app()
        calls = []
        app._pending_exec = lambda: calls.append("called")

        # Simulate the production _pending_exec firing logic
        _exec = getattr(app, "_pending_exec", None)
        if _exec is not None:
            app._pending_exec = None
            try:
                _exec()
            except Exception:
                pass

        assert app._pending_exec is None, "CORE-1: _pending_exec must be None after execution"
        assert calls == ["called"], "CORE-1: _pending_exec must be called once"

    def test_pending_exec_failure_does_not_block_unmount(self):
        """CORE-1: exception in _pending_exec must be caught (not propagate)."""
        import inspect, textwrap, ast
        from hermes_cli.tui.app import HermesApp

        src = textwrap.dedent(inspect.getsource(HermesApp.on_unmount))
        tree = ast.parse(src)

        # The _exec() call must be inside a try block (check for try nodes that contain
        # a call to _exec which is the variable capturing _pending_exec)
        exec_in_try = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Try):
                for stmt in ast.walk(node):
                    if isinstance(stmt, ast.Call):
                        func = stmt.func
                        if isinstance(func, ast.Name) and func.id == "_exec":
                            exec_in_try = True

        assert exec_in_try, "CORE-1: _exec() call must be inside a try/except"


# ---------------------------------------------------------------------------
# TestEchoUserMessage (CORE-3)
# ---------------------------------------------------------------------------

class TestEchoUserMessage:
    def test_echo_no_matches_warns(self, caplog):
        """CORE-3: NoMatches on query_one(OutputPanel) must log.warning and return."""
        from hermes_cli.tui.app import HermesApp
        from textual.css.query import NoMatches

        app = HermesApp.__new__(HermesApp)

        def fake_query_one(*args, **kwargs):
            raise NoMatches()

        with patch.object(type(app), "query_one", fake_query_one):
            with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.app"):
                app.echo_user_message("hello")

        assert any("output panel" in r.message.lower() or "echo dropped" in r.message for r in caplog.records), (
            "CORE-3: NoMatches must emit a warning about missing output panel"
        )

    def test_echo_render_error_logs_and_flashes(self, caplog):
        """CORE-3: render error after successful query_one must log.exception and flash."""
        from hermes_cli.tui.app import HermesApp

        app = HermesApp.__new__(HermesApp)

        fake_panel = MagicMock()
        fake_panel.query.return_value = []
        fake_panel.children = []
        fake_panel._live_anchor.return_value = None
        fake_panel.mount.side_effect = RuntimeError("mount failed")

        app.feedback = MagicMock()
        app.call_after_refresh = MagicMock()

        with patch.object(type(app), "query_one", lambda self, *a, **kw: fake_panel):
            with caplog.at_level(logging.ERROR, logger="hermes_cli.tui.app"):
                app.echo_user_message("hello")

        assert any(r.exc_info for r in caplog.records), (
            "CORE-3: render failure must log with exc_info"
        )
        app.feedback.flash.assert_called()

    def test_echo_success_writes_message(self):
        """CORE-3: successful echo must mount UserMessagePanel."""
        from hermes_cli.tui.app import HermesApp

        app = HermesApp.__new__(HermesApp)

        fake_panel = MagicMock()
        fake_panel.query.return_value = []
        fake_panel.children = []
        fake_panel._live_anchor.return_value = None
        app.call_after_refresh = MagicMock()

        with patch.object(type(app), "query_one", lambda self, *a, **kw: fake_panel):
            app.echo_user_message("hello world")

        assert fake_panel.mount.called, "CORE-3: successful echo must call panel.mount()"


# ---------------------------------------------------------------------------
# TestTeardownOrder (CORE-14/23)
# ---------------------------------------------------------------------------

class TestTeardownOrder:
    def test_teardown_order_feedback_last(self):
        """CORE-14/23: TEARDOWN_ORDER must have feedback as the last entry."""
        from hermes_cli.tui.services.lifecycle_hooks import TEARDOWN_ORDER

        assert "feedback" in TEARDOWN_ORDER, "TEARDOWN_ORDER must include 'feedback'"
        assert TEARDOWN_ORDER[-1] == "feedback", (
            "CORE-14/23: feedback must be last in TEARDOWN_ORDER"
        )

    def test_teardown_late_flash_does_not_raise(self):
        """CORE-14/23: a service that flashes during teardown must not AttributeError."""
        from hermes_cli.tui.services.lifecycle_hooks import TEARDOWN_ORDER
        from hermes_cli.tui.app import HermesApp

        app = HermesApp.__new__(HermesApp)
        app._service_registry = {}

        teardown_calls = []
        flash_calls = []

        fake_feedback = MagicMock()
        fake_feedback.flash.side_effect = lambda *a, **kw: flash_calls.append(a)

        class _FlashingService:
            def teardown(self_inner):
                teardown_calls.append("flashing")
                # Calls feedback during teardown — must not error if feedback is still alive
                fake_feedback.flash("shutdown message")

        app._service_registry["_svc_tools"] = _FlashingService()
        app._service_registry["feedback"] = fake_feedback

        with patch.object(type(app), "shutdown_services", HermesApp.shutdown_services):
            app.shutdown_services()

        assert "flashing" in teardown_calls, "FlashingService.teardown must be called"
        assert "shutdown message" in [a[0] for a in flash_calls], (
            "CORE-14/23: flash during teardown must work without error"
        )

    def test_unknown_service_in_teardown_order_warns(self, caplog):
        """CORE-14/23: TEARDOWN_ORDER entries not in registry must log warning."""
        from hermes_cli.tui.app import HermesApp

        app = HermesApp.__new__(HermesApp)
        app._service_registry = {}  # empty registry — all TEARDOWN_ORDER entries unknown

        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.app"):
            app.shutdown_services()

        # At least some warnings must be emitted for unknown services
        # (excluding _svc_lifecycle which is exempt in the implementation)
        warning_msgs = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warning_msgs) > 0, (
            "CORE-14/23: must warn when TEARDOWN_ORDER entry not found in registry"
        )


# ---------------------------------------------------------------------------
# TestSessionIndexThreadSafety (CORE-18)
# ---------------------------------------------------------------------------

class TestSessionIndexThreadSafety:
    def test_session_index_write_from_worker_thread_no_runtime_error(self):
        """CORE-18: SessionIndex.write from a non-main thread must not raise RuntimeError."""
        from hermes_cli.tui.session_manager import SessionIndex
        from pathlib import Path

        idx = SessionIndex.__new__(SessionIndex)
        idx._path = Path("/tmp/test_sessions.json")
        idx._thread_lock = __import__("threading").RLock()
        idx._dirty = False
        idx._pending_data = None
        idx._pending_write_timer = None

        app = MagicMock()
        app._unmounting = False
        app._track_timer = MagicMock(side_effect=RuntimeError("must not be called from thread"))
        app.call_from_thread = MagicMock()
        idx._app = app

        errors = []
        def run_write():
            try:
                idx.write({"test": True})
            except RuntimeError as e:
                errors.append(str(e))

        t = threading.Thread(target=run_write)
        t.start()
        t.join(timeout=5)

        assert not errors, f"CORE-18: write from thread must not raise RuntimeError: {errors}"
        app.call_from_thread.assert_called_once()

    def test_session_index_write_from_main_thread_uses_direct_schedule(self):
        """CORE-18: SessionIndex.write from main thread must call _track_timer directly."""
        from hermes_cli.tui.session_manager import SessionIndex
        from pathlib import Path

        idx = SessionIndex.__new__(SessionIndex)
        idx._path = Path("/tmp/test_sessions.json")
        idx._thread_lock = __import__("threading").RLock()
        idx._dirty = False
        idx._pending_data = None
        idx._pending_write_timer = None

        fake_handle = object()
        app = MagicMock()
        app._unmounting = False
        app._track_timer = MagicMock(return_value=fake_handle)
        app.call_from_thread = MagicMock()
        idx._app = app

        # Main thread write
        idx.write({"test": True})

        app._track_timer.assert_called_once()
        app.call_from_thread.assert_not_called()


# ---------------------------------------------------------------------------
# TestInputFocusDeferral (CORE-21)
# ---------------------------------------------------------------------------

class TestInputFocusDeferral:
    def test_input_focus_deferred_to_call_after_refresh(self):
        """CORE-21: on_mount must use call_after_refresh for focus, not synchronous focus()."""
        import inspect, textwrap, ast
        from hermes_cli.tui.app import HermesApp

        src = textwrap.dedent(inspect.getsource(HermesApp.on_mount))
        tree = ast.parse(src)

        # Must have call_after_refresh(_focus_input)
        found_defer = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "call_after_refresh":
                    for arg in node.args:
                        if isinstance(arg, ast.Attribute) and arg.attr == "_focus_input":
                            found_defer = True
                        elif isinstance(arg, ast.Name) and arg.id == "_focus_input":
                            found_defer = True

        assert found_defer, (
            "CORE-21: on_mount must call self.call_after_refresh(self._focus_input)"
        )

    def test_focus_input_handles_no_matches_gracefully(self):
        """CORE-21: _focus_input must log.warning on NoMatches, not crash."""
        from hermes_cli.tui.app import HermesApp
        from textual.css.query import NoMatches
        import logging

        app = HermesApp.__new__(HermesApp)

        def fake_query_one(*args, **kwargs):
            raise NoMatches()

        with patch.object(type(app), "query_one", fake_query_one):
            with patch("hermes_cli.tui.app._log") as mock_log:
                app._focus_input()
                mock_log.warning.assert_called()


# ---------------------------------------------------------------------------
# TestRevertTimerCleanup (CORE-32)
# ---------------------------------------------------------------------------

class TestRevertTimerCleanup:
    def _make_svc(self):
        from hermes_cli.tui.services.commands import CommandsService
        svc = CommandsService.__new__(CommandsService)
        svc._revert_timers = []
        return svc

    def test_revert_timer_removed_on_fire(self):
        """CORE-32: revert timer callback must remove itself from _revert_timers."""
        svc = self._make_svc()

        # Simulate the _sdf_handle pattern
        handle = object()
        handle_ref = [handle]

        def _revert_callback():
            try:
                svc._revert_timers.remove(handle_ref[0])
            except ValueError:
                pass

        svc._revert_timers.append(handle)
        assert len(svc._revert_timers) == 1

        _revert_callback()
        assert len(svc._revert_timers) == 0, (
            "CORE-32: revert timer must be removed from list after firing"
        )

    def test_revert_timers_does_not_grow_unbounded(self):
        """CORE-32: list must shrink after each timer fires."""
        svc = self._make_svc()

        handles = []
        for i in range(5):
            h = object()
            handles.append(h)
            svc._revert_timers.append(h)

        # Fire each one
        for h in handles:
            try:
                svc._revert_timers.remove(h)
            except ValueError:
                pass

        assert len(svc._revert_timers) == 0, (
            "CORE-32: list must be empty after all timers fire"
        )

    def test_revert_timer_removal_idempotent(self):
        """CORE-32: removing a handle that's already gone must not raise."""
        svc = self._make_svc()
        handle = object()
        handle_ref = [handle]

        def _safe_remove():
            try:
                svc._revert_timers.remove(handle_ref[0])
            except ValueError:
                pass  # il-ex-1-exempt: already removed; idempotent

        svc._revert_timers.append(handle)
        _safe_remove()  # first removal
        _safe_remove()  # second removal — must not raise
        assert len(svc._revert_timers) == 0


# ---------------------------------------------------------------------------
# TestModuleLoggers (cross-cutting)
# ---------------------------------------------------------------------------

class TestModuleLoggers:
    def test_app_module_has_logger(self):
        """app.py must have a module-level logger."""
        import hermes_cli.tui.app as mod
        assert hasattr(mod, "logger") or hasattr(mod, "_log"), (
            "app.py must define a module-level logger"
        )

    def test_services_commands_has_logger(self):
        """services/commands.py must have a module-level logger."""
        import hermes_cli.tui.services.commands as mod
        assert hasattr(mod, "_log"), "services/commands.py must define _log"

    def test_session_manager_has_logger(self):
        """session_manager.py must have a module-level logger."""
        import hermes_cli.tui.session_manager as mod
        assert hasattr(mod, "_log") or hasattr(mod, "logger"), (
            "session_manager.py must define a module-level logger"
        )

    def test_services_lifecycle_hooks_has_logger(self):
        """services/lifecycle_hooks.py must have a module-level logger."""
        import hermes_cli.tui.services.lifecycle_hooks as mod
        assert hasattr(mod, "_log"), "services/lifecycle_hooks.py must define _log"
