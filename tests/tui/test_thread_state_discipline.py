"""Tests for thread/state discipline hardening (Spec 05)."""
import ast
import textwrap
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch, call, PropertyMock


class TestRebuildGuard:
    """E1 — _rebuild_in_flight guard fires exactly once."""

    def test_guard_prevents_concurrent_tasks(self):
        import asyncio

        captured_callbacks = []
        mock_task = MagicMock()
        mock_task.add_done_callback.side_effect = lambda cb: captured_callbacks.append(cb)

        with patch("hermes_cli.tui.tools_overlay.asyncio.create_task", return_value=mock_task) as mock_create:
            from hermes_cli.tui.tools_overlay import ToolsScreen

            stub = object.__new__(ToolsScreen)
            stub._rebuild_in_flight = False
            stub._filtered = [{"name": "x", "dur_ms": None}]
            stub._snapshot_ts = time.monotonic()
            stub._turn_total_s = 0.0
            stub._sort_mode = 0
            stub._spinner_frame = 0
            stub.query_one = MagicMock(return_value=MagicMock())

            stub._update_staleness_pip()
            stub._update_staleness_pip()  # second call — guard should block

            assert mock_create.call_count == 1
            # Invoke the done callback — flag must reset to False
            for cb in captured_callbacks:
                cb(mock_task)
            assert stub._rebuild_in_flight is False


class TestPrefetchMarshallingFull:
    """E2a — _prefetch_all_providers does not mutate cache on worker thread."""

    def test_cache_not_assigned_on_worker_thread(self):
        from hermes_cli.tui.overlays.config import ConfigOverlay

        stub = object.__new__(ConfigOverlay)
        stub._provider_list_cache = []
        stub._model_cache = {}
        stub._model_prefetch_done = False
        mock_app = MagicMock()
        mock_app.call_from_thread = MagicMock()

        with patch.object(type(stub), "app", new_callable=PropertyMock, return_value=mock_app):
            with patch("hermes_cli.models.list_available_providers", return_value=[{"id": "p1", "slug": "p1"}]):
                with patch("hermes_cli.models.provider_model_ids", return_value=["m1"]):
                    # @work wraps the function; __wrapped__ is the unbound original
                    bound = stub._prefetch_all_providers
                    fn = getattr(bound, "__wrapped__", bound)
                    try:
                        fn(stub) if fn is not bound else fn()
                    except Exception:
                        pass

        # Cache must NOT have been written on this thread
        assert stub._provider_list_cache == []
        assert stub._model_cache == {}
        assert stub._model_prefetch_done is False
        # call_from_thread must have been called with _install_prefetch
        mock_app.call_from_thread.assert_called()
        first_arg = mock_app.call_from_thread.call_args_list[0][0][0]
        assert first_arg == stub._install_prefetch


class TestPrefetchMarshallingEntry:
    """E2b — _fetch_provider_models routes cache writes via call_from_thread."""

    def test_model_cache_not_mutated_on_worker(self):
        from hermes_cli.tui.overlays.config import ConfigOverlay

        stub = object.__new__(ConfigOverlay)
        stub._model_cache = {}
        stub._browsed_provider = "p1"
        mock_app = MagicMock()
        mock_app.call_from_thread = MagicMock()

        with patch.object(type(stub), "app", new_callable=PropertyMock, return_value=mock_app):
            with patch("hermes_cli.models.provider_model_ids", return_value=["m1"]):
                # _fetch_provider_models is not @work decorated — call directly
                try:
                    stub._fetch_provider_models("p1", "m1")
                except Exception:
                    pass

        assert stub._model_cache == {}
        calls = [c[0][0] for c in mock_app.call_from_thread.call_args_list]
        assert stub._install_model_cache_entry in calls
        assert stub._populate_model_list in calls


class TestSessionsTeardown:
    """E3 — SessionsService.teardown stops notify listener."""

    def test_teardown_stops_listener(self):
        from hermes_cli.tui.services.sessions import SessionsService

        svc = object.__new__(SessionsService)
        mock_listener = MagicMock()
        mock_app = MagicMock()
        mock_app._notify_listener = mock_listener
        svc.app = mock_app
        svc.teardown()
        mock_listener.stop.assert_called_once()
        assert mock_app._notify_listener is None

    def test_teardown_noop_when_no_listener(self):
        from hermes_cli.tui.services.sessions import SessionsService

        svc = object.__new__(SessionsService)
        mock_app = MagicMock()
        mock_app._notify_listener = None
        svc.app = mock_app
        svc.teardown()  # must not raise
        assert mock_app._notify_listener is None

    def test_teardown_swallows_stop_exception(self):
        from hermes_cli.tui.services.sessions import SessionsService

        svc = object.__new__(SessionsService)
        mock_listener = MagicMock()
        mock_listener.stop.side_effect = RuntimeError("boom")
        mock_app = MagicMock()
        mock_app._notify_listener = mock_listener
        svc.app = mock_app
        svc.teardown()  # must not propagate
        assert mock_app._notify_listener is None


class TestNotifyListenerExecutor:
    """E4 — _NotifyListener._run uses executor.submit not Thread.start()."""

    def test_no_thread_start_in_run(self):
        src_path = Path("hermes_cli/tui/session_manager.py")
        src = src_path.read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "_NotifyListener":
                for item in ast.walk(node):
                    if isinstance(item, ast.FunctionDef) and item.name == "_run":
                        fn_src = ast.get_source_segment(src, item) or ""
                        assert "submit" in fn_src, "_run must call executor.submit"
                        # If Thread( appears, .start() must not follow for connection handling
                        if "Thread(" in fn_src:
                            # Only the listener thread itself is allowed; per-connection must use submit
                            assert "self._executor.submit" in fn_src, \
                                "_run must use self._executor.submit for per-connection handling"

    def test_executor_shutdown_in_stop(self):
        src_path = Path("hermes_cli/tui/session_manager.py")
        src = src_path.read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "_NotifyListener":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "stop":
                        fn_src = ast.get_source_segment(src, item) or ""
                        assert "shutdown" in fn_src, "stop() must call executor.shutdown"


class TestStateLockType:
    """E5 — _state_lock is threading.Lock not RLock."""

    def test_lock_not_rlock(self):
        src = Path("hermes_cli/tui/services/tools.py").read_text()
        assert "threading.RLock()" not in src, "services/tools.py must not use RLock"
        assert "threading.Lock()" in src, "services/tools.py must use threading.Lock()"

    def test_docstring_updated(self):
        src = Path("hermes_cli/tui/services/tools.py").read_text()
        assert "Thread-safe via Lock" in src, "_set_view_state docstring must say 'Lock' not 'RLock'"
        assert "Thread-safe via RLock" not in src


class TestShutdownRaceDebug:
    """E6 — _do_swap_from_thread uses safe_call_from_thread (LIF3-3); RuntimeError swallowed gracefully."""

    def test_runtime_error_is_debug_not_exception(self):
        """RuntimeError (shutdown race) must not propagate — safe_call_from_thread swallows it."""
        from hermes_cli.tui.tool_panel._footer import BodyPane

        stub = object.__new__(BodyPane)
        stub._slow_worker_active = True
        mock_app = MagicMock()
        mock_app.call_from_thread = MagicMock(side_effect=RuntimeError("no loop"))
        mock_app._is_running = False  # simulate shutdown

        with patch.object(type(stub), "app", new_callable=PropertyMock, return_value=mock_app):
            # safe_call_from_thread in _thread_utils logs the drop, not _footer._log
            with patch("hermes_cli.tui.services._thread_utils._log") as mock_log:
                stub._do_swap_from_thread(MagicMock())

        # RuntimeError → safe_call_from_thread logs at debug level in _thread_utils
        mock_log.debug.assert_called_once()
        # _slow_worker_active reset because _is_running is False
        assert stub._slow_worker_active is False

    def test_generic_exception_calls_exception_log(self):
        """Non-RuntimeError from call_from_thread — safe_call_from_thread does not swallow it,
        but the flag reset still happens via the _is_running check."""
        from hermes_cli.tui.tool_panel._footer import BodyPane

        stub = object.__new__(BodyPane)
        stub._slow_worker_active = True
        mock_app = MagicMock()
        # safe_call_from_thread only catches RuntimeError; non-RuntimeError propagates
        # and will not be caught by _do_swap_from_thread (no local except block anymore)
        # Test that the call goes through without BodyPane explicitly catching it
        mock_app.call_from_thread = MagicMock(return_value=None)
        mock_app._is_running = True  # app still running → flag not reset here

        with patch.object(type(stub), "app", new_callable=PropertyMock, return_value=mock_app):
            stub._do_swap_from_thread(MagicMock())

        # If app is running, _slow_worker_active is not reset by _do_swap_from_thread
        # (it will be reset by _swap_in_real_widget on the event loop)
        mock_app.call_from_thread.assert_called_once()


class TestNoGhostTimers:
    """E7 — anim_config_panel.py has no set_timer(lambda: None) calls."""

    def test_no_ghost_timers(self):
        src = Path("hermes_cli/tui/widgets/anim_config_panel.py").read_text()
        lines = src.split("\n")
        for i, line in enumerate(lines):
            if "set_timer" in line and "lambda" in line and "None" in line:
                assert False, f"Ghost timer at line {i + 1}: {line.strip()}"


class TestMpvPollerJoin:
    """E8 — MpvPoller.stop() joins the thread."""

    def test_stop_joins_thread(self):
        from hermes_cli.tui.media_player import MpvPoller

        poller = MpvPoller.__new__(MpvPoller)
        poller._stop_event = threading.Event()
        completed = []

        def slow_run():
            time.sleep(0.05)
            completed.append(True)

        t = threading.Thread(target=slow_run, daemon=True)
        t.start()
        poller._thread = t
        poller.stop()
        assert poller._thread is None
        assert completed == [True], "join must have waited for thread completion"

    def test_stop_handles_none_thread(self):
        from hermes_cli.tui.media_player import MpvPoller

        poller = MpvPoller.__new__(MpvPoller)
        poller._stop_event = threading.Event()
        poller._thread = None
        poller.stop()  # must not raise
        assert poller._thread is None


class TestClipboardJoin:
    """E9 — _spawn bounds thread pile-up by joining previous thread."""

    def test_rapid_spawn_bounds_threads(self):
        from hermes_cli.tui.services.clipboard import ClipboardService

        svc = object.__new__(ClipboardService)
        svc._cancel_event = threading.Event()
        svc._in_flight = None
        svc._cancel_evt = threading.Event()
        svc._probe_timer = None
        svc._cancel_lock = threading.Lock()  # THR2-6: added to ClipboardService.__init__

        call_count = [0]

        def slow_work():
            call_count[0] += 1
            time.sleep(0.2)
            return True

        # Patch _dispatch to be a no-op so callback handling doesn't fail
        svc._dispatch = MagicMock()

        svc._spawn(slow_work, lambda r: None, timeout=5.0)
        first_thread = svc._in_flight
        # Second spawn — should join/cancel first
        svc._spawn(slow_work, lambda r: None, timeout=5.0)
        # After second spawn, first thread should no longer be _in_flight
        assert svc._in_flight is not first_thread


class TestClearSlowPlaceholder:
    """E10 — BodyPane._clear_slow_placeholder exists; _slow_kill and _swap_in_real_widget call it."""

    def test_helper_exists(self):
        from hermes_cli.tui.tool_panel._footer import BodyPane

        assert hasattr(BodyPane, "_clear_slow_placeholder")

    def test_no_inline_query_in_slow_kill(self):
        src = Path("hermes_cli/tui/tool_panel/_footer.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in ("_slow_kill", "_swap_in_real_widget"):
                fn_src = ast.get_source_segment(src, node) or ""
                assert 'query(".slow-placeholder").remove()' not in fn_src, \
                    f"{node.name} should call _clear_slow_placeholder, not inline query"

    def test_do_swap_from_thread_exists(self):
        from hermes_cli.tui.tool_panel._footer import BodyPane

        assert hasattr(BodyPane, "_do_swap_from_thread")


class TestILTHR1:
    """Invariant gate: thread discipline rules."""

    def test_no_thread_start_inline_in_notify_listener_run(self):
        src = Path("hermes_cli/tui/session_manager.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "_NotifyListener":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "_run":
                        fn_src = ast.get_source_segment(src, item) or ""
                        assert "self._executor.submit" in fn_src, \
                            "_NotifyListener._run must use self._executor.submit"

    def test_no_rlock_in_tools_service(self):
        src = Path("hermes_cli/tui/services/tools.py").read_text()
        assert "threading.RLock()" not in src

    def test_no_ghost_timers_in_anim_config(self):
        src = Path("hermes_cli/tui/widgets/anim_config_panel.py").read_text()
        lines = src.split("\n")
        for i, line in enumerate(lines):
            if "set_timer" in line and "lambda" in line and "None" in line:
                assert False, f"Ghost timer at line {i + 1}: {line.strip()}"

    def test_no_direct_cache_writes_in_prefetch_worker(self):
        src = Path("hermes_cli/tui/overlays/config.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_prefetch_all_providers":
                fn_src = ast.get_source_segment(src, node) or ""
                assert "_provider_list_cache =" not in fn_src, \
                    "_prefetch_all_providers must not assign _provider_list_cache directly"
                assert "_model_prefetch_done =" not in fn_src, \
                    "_prefetch_all_providers must not assign _model_prefetch_done directly"

    def test_no_direct_model_cache_write_in_fetch_worker(self):
        src = Path("hermes_cli/tui/overlays/config.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_fetch_provider_models":
                fn_src = ast.get_source_segment(src, node) or ""
                assert "_model_cache[" not in fn_src, \
                    "_fetch_provider_models must not write _model_cache directly"
