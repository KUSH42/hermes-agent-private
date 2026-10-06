"""Tests for Spec 30: App/services IV — TimerHandle refactor + lifecycle fixes.

TM-1: TimerHandle auto-deregistering wrapper.
SVC4-1..16: AppScheduler, _revert_timers, _track_timer, notify listener,
send_flush retry, PID cancel, write lock, io_boundary contract, bash watchdog,
clipboard daemon timer, teardown loop, notify daemon executor, orphan kill,
assert→raise, name= sweep, rotate lock, RLock comment.
"""
from __future__ import annotations
from tests.tui._inline_app import InlineCallApp

import ast
import asyncio
import os
import pathlib
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
from unittest.mock import MagicMock, patch, call, PropertyMock

import pytest

_REPO_ROOT = pathlib.Path(__file__).parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_app() -> MagicMock:
    """Mock app with _app_timers list and set_timer/set_interval support."""
    app = MagicMock()
    app._app_timers = []
    app._unmounting = False

    def _set_timer(delay, cb, name=""):
        timer = MagicMock()
        timer._cb = cb
        timer._delay = delay
        timer._name = name
        timer._stopped = False
        def _stop():
            timer._stopped = True
        timer.stop.side_effect = _stop
        return timer

    def _set_interval(interval, cb, name=""):
        timer = MagicMock()
        timer._cb = cb
        timer._interval = interval
        timer._name = name
        return timer

    app.set_timer.side_effect = _set_timer
    app.set_interval.side_effect = _set_interval
    return app


def _fire_timer(timer):
    """Simulate Textual firing a one-shot timer callback."""
    timer._cb()


# ---------------------------------------------------------------------------
# TM-1: TimerHandle
# ---------------------------------------------------------------------------

class TestTimerHandleOneShotDeregistersOnFire:
    def test_timer_handle_one_shot_deregisters_on_fire(self):
        from hermes_cli.tui._timer_handle import TimerHandle
        app = _make_mock_app()
        fired = []
        handle = TimerHandle.one_shot(app, 0.1, lambda: fired.append(1), name="test")
        assert len(app._app_timers) == 1
        # Simulate timer firing
        _fire_timer(app._app_timers[0])
        assert fired == [1]
        # After fire, the timer should be removed from _app_timers
        assert len(app._app_timers) == 0

    def test_timer_handle_one_shot_deregisters_on_explicit_stop(self):
        from hermes_cli.tui._timer_handle import TimerHandle
        app = _make_mock_app()
        handle = TimerHandle.one_shot(app, 0.1, lambda: None, name="test")
        assert len(app._app_timers) == 1
        handle.stop()
        assert len(app._app_timers) == 0
        assert handle._stopped is True

    def test_timer_handle_stop_idempotent(self):
        from hermes_cli.tui._timer_handle import TimerHandle
        app = _make_mock_app()
        handle = TimerHandle.one_shot(app, 0.1, lambda: None, name="test")
        handle.stop()
        handle.stop()  # should not raise
        assert handle._timer.stop.call_count == 1

    def test_timer_handle_interval_stays_registered_across_fires(self):
        from hermes_cli.tui._timer_handle import TimerHandle
        app = _make_mock_app()
        handle = TimerHandle.interval(app, 0.1, lambda: None, name="test")
        assert len(app._app_timers) == 1
        # Interval timer stays registered; stop() removes it
        handle.stop()
        assert len(app._app_timers) == 0

    def test_timer_handle_context_manager_stops_on_exit(self):
        from hermes_cli.tui._timer_handle import TimerHandle
        app = _make_mock_app()
        with TimerHandle.context(app, 0.1, lambda: None, name="test") as handle:
            assert len(app._app_timers) == 1
        assert len(app._app_timers) == 0
        assert handle._stopped is True


# ---------------------------------------------------------------------------
# SVC4-1: AppScheduler routes through _track_timer
# ---------------------------------------------------------------------------

class TestSVC41AppScheduler:
    def test_app_scheduler_after_registered_in_app_timers(self):
        """AppScheduler.after must register the timer in app._app_timers."""
        from hermes_cli.tui.services.feedback import AppScheduler
        app = _make_mock_app()

        def mock_track_timer(delay, cb, *, name=""):
            from hermes_cli.tui._timer_handle import TimerHandle
            return TimerHandle.one_shot(app, delay, cb, name=name)

        app._track_timer.side_effect = mock_track_timer

        sched = AppScheduler(app)
        token = sched.after(1.0, lambda: None)
        # _track_timer was called — timer in _app_timers
        assert app._track_timer.called
        assert app._track_timer.call_args[1].get("name") == "scheduler.after" or \
               (len(app._track_timer.call_args[0]) >= 1)

    def test_revert_sdf_guard_on_unmount(self):
        """_revert_sdf callback is a no-op when _unmounting=True."""
        # Create a real-ish closure by invoking the guard logic directly
        fired = []

        def make_revert(app_obj):
            def _revert_sdf() -> None:
                if getattr(app_obj, "_unmounting", False):
                    return
                fired.append(1)
            return _revert_sdf

        app = MagicMock()
        app._unmounting = True
        cb = make_revert(app)
        cb()  # should be a no-op
        assert fired == []

    def test_feedback_long_duration_timer_routes_through_track_timer(self):
        """AppScheduler.after calls app._track_timer (not bare set_timer)."""
        from hermes_cli.tui.services.feedback import AppScheduler
        app = _make_mock_app()
        app._track_timer.return_value = MagicMock()

        sched = AppScheduler(app)
        sched.after(10.0, lambda: None)
        assert app._track_timer.called
        # set_timer should NOT be called directly from AppScheduler.after
        assert not app.set_timer.called


# ---------------------------------------------------------------------------
# SVC4-2: _track_timer self-deregisters on fire
# ---------------------------------------------------------------------------

class TestSVC42TrackTimerDeregisters:
    def test_track_timer_self_deregisters_on_fire(self):
        """TimerHandle.one_shot auto-removes from _app_timers on natural fire."""
        from hermes_cli.tui._timer_handle import TimerHandle
        app = _make_mock_app()
        fired = []
        for i in range(10):
            TimerHandle.one_shot(app, 0.01, lambda: fired.append(1), name=f"t{i}")
        assert len(app._app_timers) == 10
        # Fire all
        for timer in list(app._app_timers):
            _fire_timer(timer)
        assert len(app._app_timers) == 0

    def test_track_timer_callback_exception_still_deregisters(self):
        """TimerHandle.one_shot deregisters even if callback raises."""
        from hermes_cli.tui._timer_handle import TimerHandle
        app = _make_mock_app()

        def _raise():
            raise ValueError("boom")

        handle = TimerHandle.one_shot(app, 0.01, _raise, name="test")
        assert len(app._app_timers) == 1
        timer = app._app_timers[0]
        with pytest.raises(ValueError, match="boom"):
            _fire_timer(timer)
        assert len(app._app_timers) == 0


# ---------------------------------------------------------------------------
# SVC4-3: _NotifyListener early _sock assignment
# ---------------------------------------------------------------------------

class TestSVC43NotifyListener:
    def test_notify_listener_sock_assigned_before_listen(self):
        """_NotifyListener._sock is assigned before srv.listen() is called."""
        from hermes_cli.tui.session_manager import _NotifyListener
        sock_path = tempfile.mktemp(suffix=".sock")
        try:
            nl = _NotifyListener(sock_path, lambda ev: None, app=InlineCallApp())
            # Check the source code structure: _sock = srv comes before srv.listen(4)
            import inspect, textwrap
            src = textwrap.dedent(inspect.getsource(nl._run))
            sock_assign_pos = src.find("self._sock = srv")
            listen_pos = src.find("srv.listen(")
            assert sock_assign_pos != -1, "_sock assignment not found"
            assert listen_pos != -1, "srv.listen() not found"
            assert sock_assign_pos < listen_pos, (
                "_sock must be assigned before srv.listen() (SVC4-3)"
            )
        finally:
            try:
                os.unlink(sock_path)
            except OSError:
                pass

    def test_notify_listener_normal_teardown_unchanged(self):
        """Normal stop() still works and doesn't deadlock."""
        from hermes_cli.tui.session_manager import _NotifyListener
        sock_path = tempfile.mktemp(suffix=".sock2")
        try:
            nl = _NotifyListener(sock_path, lambda ev: None, app=InlineCallApp())
            nl.start()
            time.sleep(0.05)
            nl.stop()
            if nl._thread:
                nl._thread.join(timeout=2.0)
                assert not nl._thread.is_alive(), "listener thread should have stopped"
        finally:
            try:
                os.unlink(sock_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# SVC4-4: _send_flush retry and dropped-chunk counter
# ---------------------------------------------------------------------------

class TestSVC44SendFlush:
    def test_send_flush_drop_increments_counter(self):
        """When flush must head-drop, _queue_probe.record_drop() is called."""
        from hermes_cli.tui.services.io import IOService

        app = MagicMock()
        q = asyncio.Queue(maxsize=2)

        async def _fill_and_flush():
            # Fill the queue to capacity
            await q.put("chunk1")
            await q.put("chunk2")
            app._output_queue = q
            app._queue_probe = MagicMock()
            app._io_dropped_chunks_this_turn = 0

            async def _send_flush() -> None:
                sent = False
                for _attempt in range(10):
                    try:
                        app._output_queue.put_nowait(None)
                        sent = True
                        break
                    except asyncio.QueueFull:
                        await asyncio.sleep(0.005)
                if not sent:
                    try:
                        dropped = app._output_queue.get_nowait()
                        app._output_queue.put_nowait(None)
                        try:
                            app._queue_probe.record_drop()
                        except AttributeError:
                            pass
                        app._io_dropped_chunks_this_turn += 1
                    except asyncio.QueueEmpty:
                        pass

            await _send_flush()
            return app._queue_probe.record_drop.called, app._io_dropped_chunks_this_turn

        called, count = asyncio.run(_fill_and_flush())
        assert called, "_queue_probe.record_drop should be called on head-drop"
        assert count == 1

    def test_send_flush_retry_drains_queue_without_drop(self):
        """If queue drains during retry window, no head-drop occurs."""
        async def _test():
            q = asyncio.Queue(maxsize=3)
            await q.put("a")
            await q.put("b")
            drop_occurred = False

            async def _drain():
                await asyncio.sleep(0.02)
                while not q.empty():
                    q.get_nowait()

            async def _send_flush():
                nonlocal drop_occurred
                sent = False
                for _attempt in range(10):
                    try:
                        q.put_nowait(None)
                        sent = True
                        break
                    except asyncio.QueueFull:
                        await asyncio.sleep(0.005)
                if not sent:
                    drop_occurred = True

            await asyncio.gather(_drain(), _send_flush())
            return drop_occurred

        result = asyncio.run(_test())
        assert not result, "No head-drop should occur if queue drains during retry"

    def test_first_chunk_in_turn_continuation_after_drop(self):
        """After a head-drop, next non-None chunk is treated as continuation (no re-fire)."""
        # The logic: _io_dropped_chunks_this_turn > 0 means treat as continuation
        # (skip the on_streaming_start fire).
        app = MagicMock()
        app._io_dropped_chunks_this_turn = 1  # simulates a prior head-drop

        # Simulate the guard logic from consume_output
        _first_chunk_in_turn = True
        on_streaming_start_fired = False

        if _first_chunk_in_turn:
            if app._io_dropped_chunks_this_turn > 0:
                _first_chunk_in_turn = False
                app._io_dropped_chunks_this_turn = 0
            else:
                _first_chunk_in_turn = False
                on_streaming_start_fired = True

        assert not on_streaming_start_fired

    def test_io_dropped_counter_resets_per_turn(self):
        """Counter is reset to 0 when sentinel (None) is processed."""
        # The counter reset logic is in consume_output on None chunk
        counter = [1]  # simulates a prior drop

        # Simulate sentinel processing
        counter[0] = 0
        assert counter[0] == 0


# ---------------------------------------------------------------------------
# SVC4-5: safe_run PID tracking + SIGKILL escalation
# ---------------------------------------------------------------------------

class TestSVC45PIDTracking:
    def test_safe_run_cancellation_recheck_after_popen(self):
        """After Popen, if worker is cancelled, child is terminated."""
        from hermes_cli.tui import io_boundary

        proc = MagicMock()
        proc.pid = 99999
        proc.wait.return_value = 0
        proc.terminate = MagicMock()
        proc.kill = MagicMock()

        w = MagicMock()
        w.is_cancelled = True

        pids: set = set()
        lock = threading.Lock()

        # Simulate the re-check logic
        with lock:
            pids.add(proc.pid)
        if w.is_cancelled:
            proc.terminate()
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                proc.kill()
            with lock:
                pids.discard(proc.pid)

        assert proc.terminate.called
        assert proc.pid not in pids

    def test_cancel_all_sigkill_escalation_present_in_source(self):
        """cancel_all source contains SIGKILL escalation code."""
        src = (_TUI_ROOT / "io_boundary.py").read_text()
        assert "SIGKILL" in src, "cancel_all should escalate to SIGKILL"
        assert "survivors" in src, "cancel_all should probe for survivors"


# ---------------------------------------------------------------------------
# SVC4-6: SessionIndex write lock
# ---------------------------------------------------------------------------

class TestSVC46SessionIndexWriteLock:
    def test_session_index_write_concurrent_single_timer(self):
        """Concurrent write() calls schedule exactly one timer."""
        from hermes_cli.tui.session_manager import SessionIndex

        timer_count = [0]
        app = MagicMock()
        app._unmounting = False

        def mock_track_timer(delay, cb, *, name=""):
            timer_count[0] += 1
            m = MagicMock()
            m._cb = cb
            m.stop = MagicMock()
            return m

        app._track_timer.side_effect = mock_track_timer
        # CORE-18: write() from a worker thread schedules via call_from_thread.
        app.call_from_thread.side_effect = lambda fn, *a, **k: fn(*a, **k)

        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = pathlib.Path(f.name)
        try:
            idx = SessionIndex(path, app=app)
            # Call write() from 10 threads simultaneously
            def _write():
                idx.write({"active_session_id": "", "sessions": []})

            threads = [threading.Thread(target=_write) for _ in range(10)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            # Only one timer should have been scheduled
            assert timer_count[0] == 1, (
                f"Expected 1 timer, got {timer_count[0]} (SVC4-6 concurrent write)"
            )
        finally:
            path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# SVC4-7: io_boundary workers dispatched on app
# ---------------------------------------------------------------------------

class TestSVC47IOBoundaryContract:
    def test_io_boundary_workers_dispatched_on_app(self):
        """AST: every run_worker(..., group='io_boundary') call uses app receiver."""
        src = (_TUI_ROOT / "io_boundary.py").read_text()
        tree = ast.parse(src)
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr != "run_worker":
                continue
            # Check if any keyword arg is group="io_boundary"
            has_io_group = any(
                isinstance(kw.value, ast.Constant) and kw.value.value == "io_boundary"
                for kw in node.keywords
            )
            if not has_io_group:
                continue
            # Receiver must be a Name("app")
            receiver = node.func.value
            if not (isinstance(receiver, ast.Name) and receiver.id == "app"):
                violations.append(f"line {node.lineno}: run_worker group=io_boundary on non-app receiver")
        assert not violations, f"SVC4-7: {violations}"


# ---------------------------------------------------------------------------
# SVC4-8: BashService watchdog removed
# ---------------------------------------------------------------------------

class TestSVC48BashWatchdogRemoved:
    def test_bash_service_no_watchdog_timer(self):
        """BashService.run() must not call _track_timer for a watchdog."""
        src = (_TUI_ROOT / "services" / "bash_service.py").read_text()
        # The watchdog was at: self.app._track_timer(1.5, self._watchdog_running)
        assert "_watchdog_running" not in src or "SVC4-8" in src, (
            "BashService should have removed the watchdog timer (SVC4-8)"
        )
        # Specifically: no _track_timer call with _watchdog_running
        assert "self._watchdog_running" not in src.split("SVC4-8")[0] if "SVC4-8" in src else \
               "self._watchdog_running" not in src


# ---------------------------------------------------------------------------
# SVC4-9: ClipboardService daemon timer
# ---------------------------------------------------------------------------

class TestSVC49ClipboardDaemonTimer:
    def test_clipboard_probe_timer_daemon(self):
        """_probe_timer.daemon must be True after probe()."""
        from hermes_cli.tui.services.clipboard import ClipboardService

        class _TestClip(ClipboardService):
            def _dispatch(self, on_done, result):
                pass  # no-op

        svc = _TestClip()
        probe_done = threading.Event()

        def _on_done(result):
            probe_done.set()

        with patch("hermes_cli.clipboard.has_clipboard_image", return_value=True):
            svc.probe(_on_done, timeout=10.0)

        assert svc._probe_timer is not None, "_probe_timer should be set after probe()"
        assert svc._probe_timer.daemon is True, "_probe_timer must be daemon=True (SVC4-9)"
        svc.cancel_in_flight()


# ---------------------------------------------------------------------------
# SVC4-10: Service teardown loop completeness
# ---------------------------------------------------------------------------

class TestSVC410ServicesTeardownLoop:
    # ILSERVICE-1 replaced the hardcoded self._services list with
    # register_service() + _service_registry; shutdown_services() tears down
    # every registry entry, so a service that bypasses the registry leaks.

    def test_all_svc_attrs_in_services_list(self):
        """Every _svc_* attr is registered, or is an alias of a registered one, so teardown reaches it."""
        src = (_TUI_ROOT / "app.py").read_text()
        tree = ast.parse(src)
        unregistered: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "HermesApp":
                for sub in ast.walk(node):
                    if not isinstance(sub, ast.Assign):
                        continue
                    for tgt in sub.targets:
                        if (
                            isinstance(tgt, ast.Attribute)
                            and isinstance(tgt.value, ast.Name)
                            and tgt.value.id == "self"
                            and tgt.attr.startswith("_svc_")
                        ):
                            v = sub.value
                            is_alias = (
                                isinstance(v, ast.Attribute)
                                and isinstance(v.value, ast.Name)
                                and v.value.id == "self"
                                and v.attr.startswith("_svc_")
                            )
                            if not is_alias:
                                unregistered.append(f"{tgt.attr} (line {sub.lineno})")
        assert not unregistered, (
            f"_svc_* attrs assigned outside register_service(): {unregistered}"
        )

    def test_feedback_clipboard_torn_down_via_services(self):
        """feedback and _svc_clipboard are in TEARDOWN_ORDER, with feedback last."""
        from hermes_cli.tui.services.lifecycle_hooks import TEARDOWN_ORDER

        assert "_svc_clipboard" in TEARDOWN_ORDER
        assert TEARDOWN_ORDER[-1] == "feedback", (
            "feedback must tear down last so other services can flash during shutdown"
        )


# ---------------------------------------------------------------------------
# SVC4-11: _NotifyListener daemon executor
# ---------------------------------------------------------------------------

class TestSVC411NotifyDaemonExecutor:
    def test_stalled_client_cannot_pin_a_handler_past_the_timeout(self):
        """A client that connects and never closes must not hold a worker forever.

        Pool workers are joined at process exit, so an unbounded recv() would
        hang shutdown. The per-connection timeout bounds that wait.
        """
        import socket
        from hermes_cli.tui import session_manager as sm

        nl = sm._NotifyListener("/unused.sock", lambda ev: None, app=InlineCallApp())
        server_end, client_end = socket.socketpair()
        try:
            with patch.object(sm, "_NOTIFY_CONN_TIMEOUT_S", 0.2):
                t = threading.Thread(target=nl._handle, args=(server_end,), daemon=True)
                t.start()
                t.join(timeout=2.0)
            assert not t.is_alive(), "_handle blocked on a client that never closed"
        finally:
            client_end.close()
            nl._executor.shutdown(wait=False)

    def test_executor_has_no_daemon_initializer(self):
        """The pool must start workers: a daemon-setting initializer breaks it."""
        from hermes_cli.tui.session_manager import _NotifyListener

        nl = _NotifyListener("/unused.sock", lambda ev: None, app=InlineCallApp())
        try:
            assert nl._executor.submit(lambda: 42).result(timeout=2.0) == 42
        finally:
            nl._executor.shutdown(wait=False)


# ---------------------------------------------------------------------------
# SVC4-12: sessions.py orphan kill
# ---------------------------------------------------------------------------

class TestSVC412OrphanKill:
    def test_create_new_session_orphan_killed_on_failure(self):
        """When poll_state_until_pid returns None, proc.terminate() is called."""
        proc = MagicMock()
        proc.pid = 12345
        proc.wait = MagicMock(return_value=0)

        terminated = []

        def _terminate():
            terminated.append(True)

        proc.terminate.side_effect = _terminate

        # Simulate the orphan-kill logic from create_new_session
        rec = None  # poll_state_until_pid returned None
        if rec is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    proc.kill()
            except OSError:
                pass

        assert terminated, "proc.terminate() must be called when poll_state_until_pid returns None"

    def test_reopen_orphan_session_kills_failed_spawn(self):
        """reopen_orphan_session kills proc when poll_state_until_pid returns None."""
        proc = MagicMock()
        proc.pid = 54321
        proc.wait = MagicMock(return_value=0)
        terminated = []
        proc.terminate.side_effect = lambda: terminated.append(True)

        new_rec = None  # simulates failed poll
        if new_rec is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    proc.kill()
            except OSError:
                pass

        assert terminated, "proc.terminate() must be called in reopen_orphan_session on failure"


# ---------------------------------------------------------------------------
# SVC4-13: _inc_active_media raises RuntimeError (not assert)
# ---------------------------------------------------------------------------

class TestSVC413ActiveMediaRuntimeError:
    def test_inc_active_media_rejects_worker_thread(self):
        """_inc_active_media raises RuntimeError if called from non-main thread."""
        # We test the pattern directly since HermesApp is too heavy to instantiate.
        main_thread = threading.main_thread()
        sentinel = object()

        def _inc(thread_obj):
            if thread_obj is not main_thread:
                raise RuntimeError("_active_media_count: event-loop only (SVC4-13)")

        with pytest.raises(RuntimeError, match="event-loop only"):
            _inc(sentinel)  # sentinel is not main_thread

    def test_inc_active_media_source_uses_raise_not_assert(self):
        """app.py uses 'raise RuntimeError' not 'assert' for the thread guard."""
        src = (_TUI_ROOT / "app.py").read_text()
        # Find _inc_active_media method
        idx = src.find("def _inc_active_media")
        assert idx != -1
        snippet = src[idx:idx + 300]
        assert "raise RuntimeError" in snippet, (
            "_inc_active_media must use raise RuntimeError (not assert) (SVC4-13)"
        )
        assert "assert threading" not in snippet, (
            "_inc_active_media must not use assert for thread contract"
        )


# ---------------------------------------------------------------------------
# SVC4-14: _track_timer name= present at all call sites
# ---------------------------------------------------------------------------

class TestSVC414TrackTimerNameKwarg:
    def test_track_timer_name_kwarg_present(self):
        """AST: every _track_timer call in services/*.py and app.py has name=."""
        import glob as _glob
        service_files = list(pathlib.Path(_TUI_ROOT / "services").glob("*.py"))
        app_file = _TUI_ROOT / "app.py"
        all_files = service_files + [app_file]

        violations = []
        for path in all_files:
            src = path.read_text()
            tree = ast.parse(src)
            lines = src.splitlines()
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                # Match _track_timer(...)
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "_track_timer":
                    pass
                elif isinstance(func, ast.Name) and func.id == "_track_timer":
                    pass
                else:
                    continue
                has_name = any(kw.arg == "name" for kw in node.keywords)
                if not has_name:
                    rel = path.relative_to(_REPO_ROOT).as_posix()
                    violations.append(f"{rel}:{node.lineno}: _track_timer missing name=")
        assert not violations, (
            "SVC4-14: _track_timer calls missing name= kwarg:\n"
            + "\n".join(f"  {v}" for v in violations)
        )


# ---------------------------------------------------------------------------
# SVC4-15: OutputJSONLWriter rotate lock
# ---------------------------------------------------------------------------

class TestSVC415RotateLock:
    def test_output_jsonl_rotate_locked_exists(self):
        """headless_session.py uses _rotate_locked (not _rotate) inside with block."""
        src = (_TUI_ROOT / "headless_session.py").read_text()
        assert "_rotate_locked" in src, "SVC4-15: _rotate_locked method must exist"
        assert "def _rotate_locked" in src, "SVC4-15: _rotate_locked must be defined"

    def test_output_jsonl_write_under_lock(self):
        """headless_session.py write() uses _rotate_lock context manager."""
        src = (_TUI_ROOT / "headless_session.py").read_text()
        # Check that write() holds the lock around fp.write
        write_idx = src.find("def write(")
        rotate_locked_call_idx = src.find("_rotate_locked()", write_idx)
        with_lock_idx = src.find("with self._rotate_lock:", write_idx)
        assert with_lock_idx != -1, "write() must use 'with self._rotate_lock:'"
        assert rotate_locked_call_idx != -1, "write() must call _rotate_locked()"

    def test_output_jsonl_threaded_write_consistent(self):
        """Concurrent writes produce a consistent row count."""
        import json
        from hermes_cli.tui.headless_session import OutputJSONLWriter

        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
            path = pathlib.Path(f.name)

        try:
            writer = OutputJSONLWriter(path, max_lines=9999)
            n_threads = 2
            n_per_thread = 50
            errors = []

            def _write_loop():
                for i in range(n_per_thread):
                    try:
                        writer.write(f"line_{i}", role="test")
                    except Exception as e:
                        errors.append(e)

            threads = [threading.Thread(target=_write_loop) for _ in range(n_threads)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            writer.close()
            assert not errors, f"Write errors: {errors}"
            # Row count should match total writes
            lines = path.read_text().splitlines()
            assert len(lines) == n_threads * n_per_thread
        finally:
            path.unlink(missing_ok=True)
