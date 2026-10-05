"""Tests for LIF3-1..10 — service teardown, call_from_thread discipline, timer/motion asserts."""
from __future__ import annotations

import ast
import textwrap
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch, PropertyMock


# ---------------------------------------------------------------------------
# LIF3-1: LifecycleService teardown called via service loop, not directly
# ---------------------------------------------------------------------------

class TestLifecycleServiceTeardown:
    def test_lifecycle_service_teardown_called_via_loop(self):
        """LifecycleService.teardown() must delegate to hooks.shutdown()."""
        from hermes_cli.tui.services.lifecycle_hooks import LifecycleService

        stub_app = MagicMock()
        svc = LifecycleService.__new__(LifecycleService)
        svc._app = stub_app
        from hermes_cli.tui.services.lifecycle_hooks import AgentLifecycleHooks
        svc.hooks = AgentLifecycleHooks(stub_app)
        assert not svc.hooks._shutdown
        svc.teardown()
        assert svc.hooks._shutdown

    def test_no_direct_hooks_shutdown_in_on_unmount(self):
        """on_unmount must NOT call self.hooks.shutdown() directly (LIF3-1: moved to LifecycleService.teardown)."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/app.py"
        tree = ast.parse(textwrap.dedent(src.read_text()))

        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "on_unmount":
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.Attribute) and child.attr == "shutdown":
                    value = child.value
                    if isinstance(value, ast.Attribute) and value.attr == "hooks":
                        raise AssertionError(
                            "on_unmount calls self.hooks.shutdown() directly — must go through LifecycleService.teardown()"
                        )


# ---------------------------------------------------------------------------
# LIF3-2: _safe_callback uses safe_call_from_thread
# ---------------------------------------------------------------------------

class TestIoBoundarySafeCallback:
    def test_safe_callback_no_log_exception_on_shutdown(self):
        """_safe_callback dropped calls (shutdown RuntimeError) must NOT raise."""
        import threading as _threading
        from hermes_cli.tui import io_boundary

        mock_app = MagicMock()
        mock_app.call_from_thread.side_effect = RuntimeError("loop closed")

        result = {}

        def _worker():
            try:
                io_boundary._safe_callback(mock_app, lambda: None)
                result["ok"] = True
            except Exception as exc:
                result["exc"] = exc

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2)
        assert result.get("ok"), f"_safe_callback raised from worker thread: {result.get('exc')}"

    def test_safe_callback_main_thread_assert(self):
        """_safe_callback called from main thread must raise AssertionError."""
        from hermes_cli.tui import io_boundary
        import pytest

        mock_app = MagicMock()
        # We're on the main thread here
        with pytest.raises(AssertionError, match="event loop thread"):
            io_boundary._safe_callback(mock_app, lambda: None)

    def test_safe_callback_none_cb_is_noop(self):
        """_safe_callback with cb=None must return without calling call_from_thread."""
        from hermes_cli.tui import io_boundary

        mock_app = MagicMock()
        result = {}

        def _worker():
            io_boundary._safe_callback(mock_app, None)
            result["ok"] = True

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2)
        assert result.get("ok")
        mock_app.call_from_thread.assert_not_called()


# ---------------------------------------------------------------------------
# LIF3-3: _do_swap_from_thread uses safe_call_from_thread
# ---------------------------------------------------------------------------

class TestFooterSwap:
    def test_footer_swap_uses_safe_call_from_thread(self):
        """_do_swap_from_thread must use safe_call_from_thread, not raw call_from_thread."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/tool_panel/_footer.py"
        text = src.read_text()
        # The method body must not call app.call_from_thread directly
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "_do_swap_from_thread":
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.Attribute) and child.attr == "call_from_thread":
                    raise AssertionError(
                        "_do_swap_from_thread calls app.call_from_thread directly; must use safe_call_from_thread"
                    )

    def test_footer_swap_resets_flag_on_shutdown_drop(self):
        """When app._is_running is False after safe_call_from_thread, _slow_worker_active is reset."""
        from hermes_cli.tui.tool_panel._footer import BodyPane

        stub = object.__new__(BodyPane)
        stub._slow_worker_active = True

        mock_app = MagicMock()
        mock_app._is_running = False

        with patch("hermes_cli.tui.tool_panel._footer.safe_call_from_thread") as mock_scft:
            with patch.object(type(stub), "app", new_callable=PropertyMock, return_value=mock_app):
                stub._do_swap_from_thread(MagicMock())

        assert stub._slow_worker_active is False


# ---------------------------------------------------------------------------
# LIF3-4: Main-thread asserts on timer/motion mutations
# ---------------------------------------------------------------------------

class TestMainThreadAsserts:
    def test_track_timer_asserts_main_thread(self):
        """_track_timer called from a worker thread must raise AssertionError."""
        import pytest

        mock_app = MagicMock()
        mock_app._app_timers = []
        mock_app.set_timer = MagicMock(return_value=MagicMock())
        mock_app.call_from_thread = MagicMock()

        from hermes_cli.tui.app import HermesApp
        result = {}

        def _worker():
            try:
                HermesApp._track_timer(mock_app, 0.1, lambda: None)
                result["ok"] = True
            except AssertionError as exc:
                result["exc"] = str(exc)

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2)
        assert "exc" in result, "_track_timer did not raise AssertionError from worker thread"
        assert "event loop" in result["exc"]

    def test_motion_register_asserts_main_thread(self):
        """MotionService.register called from worker thread must raise AssertionError."""
        from hermes_cli.tui.services.motion import MotionService, Channel

        svc = MotionService.__new__(MotionService)
        svc._active = set()
        svc._budget = 3

        result = {}

        def _worker():
            try:
                svc.register(Channel.SPINNER)
                result["ok"] = True
            except AssertionError as exc:
                result["exc"] = str(exc)

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2)
        assert "exc" in result, "MotionService.register did not raise from worker thread"
        assert "event loop" in result["exc"]

    def test_motion_unregister_asserts_main_thread(self):
        """MotionService.unregister called from worker thread must raise AssertionError."""
        from hermes_cli.tui.services.motion import MotionService, Channel

        svc = MotionService.__new__(MotionService)
        svc._active = {Channel.SPINNER}
        svc._budget = 3

        result = {}

        def _worker():
            try:
                svc.unregister(Channel.SPINNER)
                result["ok"] = True
            except AssertionError as exc:
                result["exc"] = str(exc)

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2)
        assert "exc" in result, "MotionService.unregister did not raise from worker thread"
        assert "event loop" in result["exc"]

    def test_timer_handle_one_shot_asserts_main_thread(self):
        """TimerHandle.one_shot called from worker thread must raise AssertionError."""
        from hermes_cli.tui._timer_handle import TimerHandle

        mock_app = MagicMock()
        mock_app._app_timers = []
        result = {}

        def _worker():
            try:
                TimerHandle.one_shot(mock_app, 0.1, lambda: None, name="test")
                result["ok"] = True
            except AssertionError as exc:
                result["exc"] = str(exc)

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2)
        assert "exc" in result, "TimerHandle.one_shot did not raise from worker thread"
        assert "event loop" in result["exc"]

    def test_timer_handle_interval_asserts_main_thread(self):
        """TimerHandle.interval called from worker thread must raise AssertionError."""
        from hermes_cli.tui._timer_handle import TimerHandle

        mock_app = MagicMock()
        mock_app._app_timers = []
        result = {}

        def _worker():
            try:
                TimerHandle.interval(mock_app, 0.1, lambda: None, name="test")
                result["ok"] = True
            except AssertionError as exc:
                result["exc"] = str(exc)

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2)
        assert "exc" in result, "TimerHandle.interval did not raise from worker thread"
        assert "event loop" in result["exc"]


# ---------------------------------------------------------------------------
# LIF3-5: _track_timer delegates to TimerHandle.one_shot
# ---------------------------------------------------------------------------

class TestTrackTimerDelegates:
    def test_track_timer_self_deregisters_on_fire(self):
        """Timer returned by _track_timer removes itself from _app_timers on fire."""
        from hermes_cli.tui._timer_handle import TimerHandle

        app_timers: list = []
        fired: list[bool] = []
        callbacks_registered: list = []

        class _FakeApp:
            _app_timers = app_timers

            def set_timer(self, delay, cb, *, name=None):
                # Capture the wrapped callback so we can fire it
                callbacks_registered.append(cb)
                fake_timer = MagicMock()
                # Simulate _app_timers.append side-effect already done by TimerHandle
                return fake_timer

        fake_app = _FakeApp()
        cb = lambda: fired.append(True)  # noqa: E731
        handle = TimerHandle.one_shot(fake_app, 0.1, cb, name="test")
        assert len(app_timers) == 1

        # Fire the wrapped callback — handle should deregister
        callbacks_registered[0]()
        assert fired == [True]
        assert len(app_timers) == 0


# ---------------------------------------------------------------------------
# LIF3-6: BashService.teardown kills the process
# ---------------------------------------------------------------------------

class TestBashServiceTeardown:
    def test_bash_service_teardown_kills(self):
        """BashService.teardown() must call kill()."""
        from hermes_cli.tui.services.bash_service import BashService

        stub = BashService.__new__(BashService)
        stub._proc = None
        stub._running = False
        stub._bash_cwd = "/tmp"

        with patch.object(stub, "kill") as mock_kill:
            stub.teardown()

        mock_kill.assert_called_once()

    def test_bash_kill_runs_before_dependent_services(self):
        """_svc_bash must appear before _svc_watchers in the teardown tuple (ordering gate)."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/app.py"
        text = src.read_text()
        tree = ast.parse(text)

        # Find the teardown tuple in on_unmount
        order: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "on_unmount":
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.For):
                    # Look for the tuple/list of service attr names
                    if isinstance(child.iter, ast.Tuple):
                        for elt in child.iter.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                order.append(elt.value)

        assert "_svc_bash" in order, "_svc_bash not found in teardown tuple"
        assert "_svc_watchers" in order, "_svc_watchers not found in teardown tuple"
        bash_idx = order.index("_svc_bash")
        watchers_idx = order.index("_svc_watchers")
        assert bash_idx < watchers_idx, (
            f"_svc_bash (idx {bash_idx}) must run before _svc_watchers (idx {watchers_idx})"
        )


# ---------------------------------------------------------------------------
# LIF3-7: Watcher delegators guard _unmounting
# ---------------------------------------------------------------------------

class TestWatcherDelegatorsUnmountGuard:
    def test_watcher_delegators_noop_when_unmounting(self):
        """watch_compact and friends must return early when _unmounting is True."""
        from hermes_cli.tui.app import HermesApp

        mock_svc_watchers = MagicMock()
        stub = object.__new__(HermesApp)
        stub._unmounting = True
        stub._svc_watchers = mock_svc_watchers

        HermesApp.watch_compact(stub, True)
        HermesApp.watch_voice_mode(stub, True)
        HermesApp.watch_status_error(stub, "err")
        HermesApp.watch_sudo_state(stub, MagicMock())
        HermesApp.watch_clarify_state(stub, MagicMock())

        mock_svc_watchers.on_compact.assert_not_called()
        mock_svc_watchers.on_voice_mode.assert_not_called()
        mock_svc_watchers.on_status_error.assert_not_called()
        mock_svc_watchers.on_sudo_state.assert_not_called()
        mock_svc_watchers.on_clarify_state.assert_not_called()

    def test_lif3_10_watcher_no_attribute_error_on_teardown(self):
        """watch_* delegators must not raise AttributeError when _svc_watchers is None (teardown race)."""
        from hermes_cli.tui.app import HermesApp

        stub = object.__new__(HermesApp)
        stub._unmounting = True
        stub._svc_watchers = None  # simulate teardown race

        # Should return early without AttributeError because _unmounting guard fires first
        HermesApp.watch_compact(stub, True)
        HermesApp.watch_voice_recording(stub, False)
        HermesApp.watch_undo_state(stub, MagicMock())


# ---------------------------------------------------------------------------
# LIF3-8: TextualClipboardService instantiated and wired
# ---------------------------------------------------------------------------

class TestClipboardService:
    def test_clipboard_service_instantiated(self):
        """HermesApp must have _svc_clipboard attribute that is a TextualClipboardService."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/app.py"
        text = src.read_text()
        assert "_svc_clipboard" in text, "_svc_clipboard not found in app.py"
        assert "TextualClipboardService" in text, "TextualClipboardService not imported/used in app.py"

    def test_clipboard_service_in_teardown_tuple(self):
        """_svc_clipboard must appear in the teardown service tuple in on_unmount."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/app.py"
        tree = ast.parse(src.read_text())

        found = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "on_unmount":
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.For) and isinstance(child.iter, ast.Tuple):
                    for elt in child.iter.elts:
                        if isinstance(elt, ast.Constant) and elt.value == "_svc_clipboard":
                            found = True
        assert found, "_svc_clipboard not in teardown tuple in on_unmount"

    def test_clipboard_service_uses_safe_call_from_thread(self):
        """TextualClipboardService._dispatch must use safe_call_from_thread, not raw call_from_thread."""
        from hermes_cli.tui.services.clipboard import TextualClipboardService

        mock_app = MagicMock()
        svc = TextualClipboardService(mock_app)
        fired: list[bool] = []

        with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as mock_scft:
            # Patch the import inside _dispatch
            with patch("hermes_cli.tui.services.clipboard.TextualClipboardService._dispatch") as _:
                pass

        # Real test: _dispatch should import and call safe_call_from_thread
        from hermes_cli.tui.services import _thread_utils
        called_with: list = []

        original_scft = _thread_utils.safe_call_from_thread

        def capture_scft(app, fn, *args, **kwargs):
            called_with.append((app, fn, args))

        _thread_utils.safe_call_from_thread = capture_scft
        try:
            svc._dispatch(lambda v: fired.append(v), True)
        finally:
            _thread_utils.safe_call_from_thread = original_scft

        assert len(called_with) == 1, "safe_call_from_thread was not called in _dispatch"
        assert called_with[0][0] is mock_app


# ---------------------------------------------------------------------------
# LIF3-9: _app_timers cleanup with list+clear
# ---------------------------------------------------------------------------

class TestAppTimersCleanup:
    def test_app_timers_cleanup_no_value_error_swallow(self):
        """Timer cleanup uses list+clear pattern; stop() exceptions are logged not silently swallowed."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/app.py"
        text = src.read_text()

        # The while-pop pattern must be gone
        assert "while self._app_timers" not in text, (
            "Old while-pop pattern still present in app.py — should use list+clear"
        )
        # The new pattern must be present
        assert "_app_timers.clear()" in text, "_app_timers.clear() not found in app.py"

    def test_app_timers_cleanup_logs_on_stop_failure(self):
        """Timer stop exception during cleanup must emit _log.debug, not be silently ignored."""
        src = Path(__file__).parents[2] / "hermes_cli/tui/app.py"
        text = src.read_text()
        # Must have the il-ex-1-swallow tag with debug log nearby the cleanup block
        assert "il-ex-1-swallow: timer already stopped during shutdown" in text
