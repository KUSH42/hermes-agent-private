"""A terminal hangup must end Textual without leaving input threads alive."""

from __future__ import annotations

import logging
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def shutdown(monkeypatch):
    import cli

    monkeypatch.setattr(cli, "_shutdown_signal_lock", threading.Lock())
    monkeypatch.setattr(cli, "_signal_exit_watchdog", None)
    monkeypatch.setattr(cli, "_cleanup_finished", threading.Event())
    monkeypatch.setattr(cli, "_cleanup_done", False)
    monkeypatch.setattr(cli, "_tui_run_started", True)
    monkeypatch.setattr(cli, "_hermes_app", None)
    monkeypatch.setenv("HERMES_SIGTERM_GRACE", "0")
    monkeypatch.setattr("prompt_toolkit.application.current.get_app_or_none", lambda: None)
    return cli


class TestHUP1RequestExit:
    @pytest.mark.parametrize("signum", [signal.SIGHUP, signal.SIGTERM])
    def test_hup1_running_tui_schedules_exit_without_interrupt(self, shutdown, monkeypatch, signum):
        """A scheduled Textual exit permits its driver to join the input thread."""
        app = SimpleNamespace(_loop=Mock(), exit=Mock())
        watchdog = Mock()
        monkeypatch.setattr(shutdown, "_hermes_app", app)
        monkeypatch.setattr(shutdown, "_start_signal_exit_watchdog", watchdog)

        shutdown._handle_shutdown_signal(SimpleNamespace(), signum)

        app._loop.call_soon_threadsafe.assert_called_once_with(app.exit)
        watchdog.assert_called_once_with(signum)
        assert shutdown._shutdown_signal_lock.acquire(blocking=False)
        shutdown._shutdown_signal_lock.release()

    def test_hup1_watchdog_starts_before_grace(self, shutdown, monkeypatch):
        """Agent grace must count against the signal exit limit."""
        calls = []
        app = SimpleNamespace(_loop=Mock(), exit=Mock())
        monkeypatch.setattr(shutdown, "_hermes_app", app)
        monkeypatch.setattr(shutdown, "_start_signal_exit_watchdog", lambda signum: calls.append("watchdog"))
        monkeypatch.setattr(shutdown, "time", SimpleNamespace(sleep=lambda delay: calls.append(("sleep", delay))))
        monkeypatch.setenv("HERMES_SIGTERM_GRACE", "0.2")
        agent = Mock()

        shutdown._handle_shutdown_signal(SimpleNamespace(agent=agent, _agent_running=True), signal.SIGHUP)

        assert calls == ["watchdog", ("sleep", 0.2)]
        agent.interrupt.assert_called_once_with(f"received signal {signal.SIGHUP}")

    @pytest.mark.parametrize("app", [None, SimpleNamespace(_loop=None)])
    def test_hup1_no_tui_loop_raises_keyboard_interrupt(self, shutdown, monkeypatch, app):
        """Cleared app references must not disable the process exit limit."""
        watchdog = Mock()
        monkeypatch.setattr(shutdown, "_hermes_app", app)
        monkeypatch.setattr(shutdown, "_start_signal_exit_watchdog", watchdog)

        with pytest.raises(KeyboardInterrupt):
            shutdown._handle_shutdown_signal(SimpleNamespace(), signal.SIGHUP)

        watchdog.assert_called_once_with(signal.SIGHUP)
        assert not shutdown._shutdown_signal_lock.locked()

    def test_hup1_never_started_tui_preserves_fallback(self, shutdown, monkeypatch):
        """The prompt_toolkit fallback must keep its existing shutdown behavior."""
        watchdog = Mock()
        monkeypatch.setattr(shutdown, "_tui_run_started", False)
        monkeypatch.setattr(shutdown, "_start_signal_exit_watchdog", watchdog)

        with pytest.raises(KeyboardInterrupt):
            shutdown._handle_shutdown_signal(SimpleNamespace(), signal.SIGTERM)

        watchdog.assert_not_called()

    def test_hup1_scheduling_failure_logs_and_falls_back(self, shutdown, monkeypatch, caplog):
        """A closed Textual loop must retain a traceback and reach fallback."""
        app = SimpleNamespace(_loop=Mock(), exit=Mock())
        app._loop.call_soon_threadsafe.side_effect = RuntimeError("closed test loop")
        monkeypatch.setattr(shutdown, "_hermes_app", app)
        monkeypatch.setattr(shutdown, "_start_signal_exit_watchdog", Mock())

        with caplog.at_level(logging.ERROR), pytest.raises(KeyboardInterrupt):
            shutdown._handle_shutdown_signal(SimpleNamespace(), signal.SIGHUP)

        assert any(record.message == "Textual exit scheduling failed" and record.exc_info for record in caplog.records)


class TestHUP2ExitWatchdog:
    def test_hup2_completed_cleanup_waits_for_log_before_exit(self, shutdown, monkeypatch):
        """Completed cleanup must not let forced exit skip its shutdown log."""
        entered = threading.Event()
        release = threading.Event()
        exited = threading.Event()
        calls = []
        threads = []
        original_thread = threading.Thread

        def construct(*args, **kwargs):
            thread = original_thread(*args, **kwargs)
            threads.append(thread)
            return thread

        def log_error(*args):
            entered.set()
            release.wait()
            calls.append("log")

        def forced_exit(code):
            calls.append(code)
            exited.set()

        shutdown._cleanup_finished.set()
        monkeypatch.setattr(shutdown, "threading", SimpleNamespace(Thread=construct))
        monkeypatch.setattr(shutdown, "time", SimpleNamespace(sleep=lambda delay: None, monotonic=time.monotonic))
        monkeypatch.setattr(shutdown, "logger", SimpleNamespace(error=log_error))
        monkeypatch.setattr(shutdown, "_run_cleanup", Mock())
        monkeypatch.setattr(shutdown, "_SIGNAL_CLEANUP_LIMIT_S", 1.0)
        monkeypatch.setattr(shutdown.os, "_exit", forced_exit)
        try:
            shutdown._start_signal_exit_watchdog(signal.SIGHUP)
            assert entered.wait(2)
            assert not exited.wait(0.02), calls
            release.set()
            assert exited.wait(2)
            assert calls == ["log", 129]
        finally:
            release.set()
            for thread in threads:
                thread.join(2)
        assert all(not thread.is_alive() for thread in threads)

    def test_hup2_signal_during_construction_reuses_watchdog(self):
        """Worker-delivered nested signals must not interrupt watchdog startup."""
        program = textwrap.dedent('''
            import signal
            import threading
            import time
            from types import SimpleNamespace
            import cli

            real_thread = threading.Thread
            release_worker = threading.Event()
            worker_ready = threading.Event()
            release_watchdog = threading.Event()
            exits = []
            scheduled = []
            constructed = []
            started = []
            entries = []
            constructing = False
            injected = False
            depth = 0

            def worker_body():
                signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGHUP, signal.SIGTERM})
                worker_ready.set()
                release_worker.wait()

            worker = real_thread(target=worker_body)
            worker.start()
            assert worker_ready.wait(2)

            def construct(*args, **kwargs):
                global constructing, injected
                constructed.append(kwargs['name'])
                if not injected:
                    injected = True
                    constructing = True
                    signal.pthread_kill(worker.ident, signal.SIGHUP)
                    deadline = time.monotonic() + 2
                    while len(entries) < 2 and time.monotonic() < deadline:
                        time.sleep(0.001)
                    assert len(entries) == 2 and entries[1] == (2, True), entries
                    constructing = False
                thread = real_thread(*args, **kwargs)
                start = thread.start
                def record_start():
                    started.append(thread.name)
                    start()
                thread.start = record_start
                return thread

            cli.threading = SimpleNamespace(Thread=construct)
            cli.time = SimpleNamespace(sleep=lambda delay: release_watchdog.wait(), monotonic=time.monotonic)
            cli.os = SimpleNamespace(_exit=lambda code: exits.append(code))
            cli._run_cleanup = lambda: cli._cleanup_finished.set()
            cli._hermes_app = SimpleNamespace(
                _loop=SimpleNamespace(call_soon_threadsafe=lambda callback: scheduled.append(callback)),
                exit=lambda: None,
            )
            cli._tui_run_started = True
            cli.os.getenv = lambda key, default: '0'

            def handler(signum, frame):
                global depth
                depth += 1
                entries.append((depth, constructing))
                try:
                    cli._handle_shutdown_signal(SimpleNamespace(), signum)
                finally:
                    depth -= 1

            previous = signal.signal(signal.SIGHUP, handler)
            try:
                signal.raise_signal(signal.SIGHUP)
                assert constructed == ['signal-exit-watchdog'], constructed
                assert started == ['signal-exit-watchdog'], started
                assert len(scheduled) == 1, scheduled
                assert not cli._shutdown_signal_lock.locked()
            finally:
                signal.signal(signal.SIGHUP, previous)
                release_worker.set()
                worker.join(2)
                release_watchdog.set()
                if cli._signal_exit_watchdog is not None:
                    cli._signal_exit_watchdog.join(2)
            assert exits == [128 + signal.SIGHUP], exits
            assert not worker.is_alive()
        ''')
        result = subprocess.run([sys.executable, "-c", program], cwd=Path(__file__).resolve().parents[2],
                                capture_output=True, text=True, timeout=15)
        assert result.returncode == 0, result.stdout + result.stderr

    @pytest.mark.parametrize("logging_mode", ["normal", "failed", "blocked"])
    def test_hup2_watchdog_runs_cleanup_then_exits(self, shutdown, monkeypatch, logging_mode):
        """Failed or blocked logging must not disable the forced exit limit."""
        calls = []
        log_calls = []
        release = threading.Event()
        finished = threading.Event()
        original_thread = threading.Thread
        threads = []

        def construct(*args, **kwargs):
            thread = original_thread(*args, **kwargs)
            threads.append(thread)
            return thread

        def log_error(*args):
            log_calls.append(args)
            calls.append("log")
            if logging_mode == "failed":
                raise RuntimeError("test logger failure")
            if logging_mode == "blocked":
                release.wait()

        def cleanup():
            calls.append("cleanup")
            shutdown._cleanup_finished.set()

        def forced_exit(code):
            calls.append(code)
            finished.set()

        monkeypatch.setattr(shutdown, "threading", SimpleNamespace(Thread=construct))
        monkeypatch.setattr(shutdown, "time", SimpleNamespace(sleep=lambda delay: None, monotonic=time.monotonic))
        monkeypatch.setattr(shutdown, "logger", SimpleNamespace(error=log_error))
        monkeypatch.setattr(shutdown, "_run_cleanup", cleanup)
        monkeypatch.setattr(shutdown, "_SIGNAL_CLEANUP_LIMIT_S", 0.1)
        monkeypatch.setattr(shutdown.os, "_exit", forced_exit)
        try:
            watchdog = shutdown._start_signal_exit_watchdog(signal.SIGHUP)
            assert finished.wait(2), calls
            watchdog.join(2)
            assert log_calls == [("Still running %.1f s after signal %s; forcing exit",
                                  shutdown._SIGNAL_EXIT_GRACE_S, signal.SIGHUP)]
            assert calls[:1] == ["log"]
            assert calls[-1] == 129
            if logging_mode != "blocked":
                assert calls == ["log", "cleanup", 129]
            else:
                assert "cleanup" not in calls
        finally:
            release.set()
            for thread in threads:
                thread.join(2)
        assert calls.count("cleanup") == 1

    def test_hup2_blocked_cleanup_still_exits(self, shutdown, monkeypatch):
        """Resource cleanup must not keep the process alive past its limit."""
        self._check_blocked_cleanup(shutdown, monkeypatch, already_started=False)

    def test_hup2_already_started_cleanup_waits_for_completion(self, shutdown, monkeypatch):
        """Starting cleanup must not claim that its resource work has finished."""
        self._check_blocked_cleanup(shutdown, monkeypatch, already_started=True)

    def _check_blocked_cleanup(self, shutdown, monkeypatch, already_started):
        release = threading.Event()
        entered = threading.Event()
        exited = threading.Event()
        cleanup_threads = []
        original_thread = threading.Thread

        def cleanup():
            if shutdown._cleanup_done:
                return
            shutdown._cleanup_done = True
            entered.set()
            release.wait()
            shutdown._cleanup_finished.set()

        def construct(*args, **kwargs):
            thread = original_thread(*args, **kwargs)
            cleanup_threads.append(thread)
            return thread

        monkeypatch.setattr(shutdown, "threading", SimpleNamespace(Thread=construct))
        monkeypatch.setattr(shutdown, "time", SimpleNamespace(sleep=lambda delay: None, monotonic=time.monotonic))
        monkeypatch.setattr(shutdown, "_SIGNAL_CLEANUP_LIMIT_S", 0.1)
        monkeypatch.setattr(shutdown, "_run_cleanup", cleanup)
        codes = []
        monkeypatch.setattr(shutdown.os, "_exit", lambda code: (codes.append(code), exited.set()))
        if already_started:
            first = original_thread(target=cleanup, daemon=True)
            cleanup_threads.append(first)
            first.start()
            assert entered.wait(2)
        try:
            watchdog = shutdown._start_signal_exit_watchdog(signal.SIGHUP)
            assert entered.wait(2)
            assert not exited.wait(0.02)
            assert exited.wait(2)
            assert codes == [129]
            assert not shutdown._cleanup_finished.is_set()
        finally:
            release.set()
            for thread in cleanup_threads:
                thread.join(2)
        assert not watchdog.is_alive()

    def test_hup2_second_signal_reuses_watchdog(self, shutdown, monkeypatch):
        """Sequential shutdown signals must share one daemon watchdog."""
        release = threading.Event()
        monkeypatch.setattr(shutdown, "time", SimpleNamespace(sleep=lambda delay: release.wait(), monotonic=time.monotonic))
        monkeypatch.setattr(shutdown, "_run_cleanup", lambda: shutdown._cleanup_finished.set())
        monkeypatch.setattr(shutdown.os, "_exit", Mock())
        try:
            first = shutdown._start_signal_exit_watchdog(signal.SIGHUP)
            second = shutdown._start_signal_exit_watchdog(signal.SIGTERM)
            assert first is second
            assert first.daemon
            assert first.name == "signal-exit-watchdog"
        finally:
            release.set()
            if shutdown._signal_exit_watchdog is not None:
                shutdown._signal_exit_watchdog.join(2)

    @pytest.mark.parametrize("exception", [None, SystemExit(4)])
    def test_hup2_real_cleanup_sets_finished_after_work(self, shutdown, monkeypatch, exception):
        """Cleanup completion must be reported after normal or exceptional resource work."""
        self._patch_resources(shutdown, monkeypatch)
        checked = []

        def terminals():
            assert not shutdown._cleanup_finished.is_set()
            checked.append("terminals")
            if exception is not None:
                raise exception

        monkeypatch.setattr(shutdown, "_cleanup_all_terminals", terminals)
        if exception is None:
            shutdown._run_cleanup()
        else:
            with pytest.raises(SystemExit) as raised:
                shutdown._run_cleanup()
            assert raised.value is exception
        assert checked == ["terminals"]
        assert shutdown._cleanup_finished.is_set()

    def test_hup2_duplicate_cleanup_does_not_claim_completion(self, shutdown, monkeypatch):
        """A duplicate cleanup call must leave completion to the active resource worker."""
        self._patch_resources(shutdown, monkeypatch)
        entered = threading.Event()
        release = threading.Event()

        def terminals():
            entered.set()
            release.wait()

        monkeypatch.setattr(shutdown, "_cleanup_all_terminals", terminals)
        first = threading.Thread(target=shutdown._run_cleanup, daemon=True)
        first.start()
        try:
            assert entered.wait(2)
            shutdown._run_cleanup()
            assert not shutdown._cleanup_finished.is_set()
        finally:
            release.set()
            first.join(2)
        assert not first.is_alive()
        assert shutdown._cleanup_finished.is_set()

    @staticmethod
    def _patch_resources(shutdown, monkeypatch):
        monkeypatch.setattr(shutdown, "_cleanup_all_terminals", Mock())
        monkeypatch.setattr(shutdown, "_cleanup_all_browsers", Mock())
        monkeypatch.setattr(shutdown, "_active_agent_ref", None)
        monkeypatch.setattr("tools.mcp_tool.shutdown_mcp_servers", Mock())
        monkeypatch.setattr("agent.auxiliary_client.shutdown_cached_clients", Mock())
        monkeypatch.setattr("hermes_cli.plugins.invoke_hook", Mock())
