"""Acceptance checks for the native registry boundary."""

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from hermes_cli.native_tools import (
    Context, Descriptor, ExecutionError, ExecutionResult, HostExecutor, Job, Registry, Request,
)
from hermes_cli.native_tools.execution import PROBE_SECONDS


class FakeExecutor:
    supported_planes = frozenset({"host", "environment"})
    bounded_cleanup = True

    def __init__(self, missing=False, outcome=None):
        self.missing = missing
        self.outcome = outcome
        self.probes = 0
        self.jobs = []
        self.threads = []
        self.entered = threading.Event()
        self.release = threading.Event()
        self.release.set()

    def resolve(self, executable, deadline, cancel):
        self.threads.append(threading.get_ident())
        self.entered.set()
        while not self.release.wait(0.005):
            if cancel.is_set():
                raise ExecutionError("cancelled")
            if time.monotonic() >= deadline - 0.1:
                raise ExecutionError("timeout")
        return None if self.missing else "/synthetic/native"

    def run(self, argv, cwd, stdin_bytes, deadline, stdout_limit, stderr_limit, cancel):
        self.threads.append(threading.get_ident())
        if argv[-1] == "--version":
            self.probes += 1
            return ExecutionResult(b"1.0.0\n", b"", 0)
        self.jobs.append(argv)
        if self.outcome:
            raise ExecutionError(self.outcome)
        return ExecutionResult(b"value", b"", 0)


def descriptor(identity="native", **kwargs):
    return Descriptor(identity, "FILE_LIST", executable="fixture",
                      planes=frozenset({"host", "environment"}), validate=lambda p: isinstance(p, str),
                      build=lambda p: Job((p,)), parse=lambda out: out.stdout.decode(), **kwargs)


def reference():
    return Descriptor("python", "FILE_LIST", planes=frozenset({"host", "environment"}),
                      validate=lambda p: isinstance(p, str), adapter=lambda p, c, deadline: "fallback")


def registry(settings=None, **kwargs):
    return Registry([descriptor(), reference()], settings={} if settings is None else settings,
                    order={"FILE_LIST": ("native", "python")}, references={"FILE_LIST": "native"}, **kwargs)


def context(executor=None, session="synthetic-session", plane="host"):
    return Context(plane, session, "/", 7, executor or FakeExecutor())


def test_plane_identity_prevents_host_probe_leak():
    r = registry()
    host = context()
    remote = context(FakeExecutor(missing=True), plane="environment")
    assert r.call("FILE_LIST", Request("query"), host).descriptor == "native"
    result = r.call("FILE_LIST", Request("query"), remote)
    assert result.descriptor == "python"
    assert [a.outcome for a in result.attempts] == ["missing", "success"]
    assert remote.executor.probes == 0
    assert r.call("FILE_LIST", Request("query"), replace(remote, executor=object())).reason == "unsupported_executor"
    assert r.call("FILE_LIST", Request("query"), replace(host, plane=[])).reason == "invalid_request"

    pinned = registry(managed_lookup=lambda name: ("/managed/native", "1.0.0"))
    assert pinned.status(context())[0]["pin_state"] == "pinned"
    mismatch = registry(managed_lookup=lambda name: ("/managed/native", "0.9.0"))
    assert mismatch.status(context())[0]["pin_state"] == "unpinned"
    assert mismatch.status(context())[0]["version"] == "1.0.0"

    from hermes_cli.native_tools import parse_version

    for executable, output in (("rg", b"ripgrep 1.2.3\nfeatures"), ("fd", b"fd 1.2.3\n"),
                               ("fzf", b"1.2.3 (synthetic)\n")):
        assert parse_version(executable, output) == "1.2.3"
        with pytest.raises(ExecutionError):
            parse_version(executable, b"malformed")


def test_concurrent_requests_share_one_probe(caplog):
    r = registry()
    c = context()
    c.executor.release.clear()
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(r.call, "FILE_LIST", Request("query"), c)
        assert c.executor.entered.wait(1)
        second = pool.submit(r.call, "FILE_LIST", Request("query"), replace(c, generation=8))
        c.executor.release.set()
        assert first.result().generation == 7
        assert second.result().generation == 8
    assert c.executor.probes == 1
    blocked = context(session="blocked")
    blocked.executor.release.clear()
    started = time.monotonic()
    result = r.call("FILE_LIST", Request("query", "native"), blocked)
    assert result.reason == "unavailable"
    assert result.attempts[0].outcome == "timeout"
    assert not blocked.executor.jobs
    assert time.monotonic() - started < PROBE_SECONDS + 0.3

    # One cancelled waiter must leave a shared probe alive for the other caller.
    shared = context(session="shared")
    shared.executor.release.clear()
    cancelled = replace(shared, cancel=threading.Event())
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(r.call, "FILE_LIST", Request("query"), cancelled)
        assert shared.executor.entered.wait(1)
        second = pool.submit(r.call, "FILE_LIST", Request("query"), shared)
        end = time.monotonic() + 1
        while time.monotonic() < end:
            with r._lock:
                if r._probes[(shared.plane, shared.session_id, "fixture")].waiters == 2:
                    break
            time.sleep(0.005)
        cancelled.cancel.set()
        assert first.result().reason == "cancelled"
        shared.executor.release.set()
        assert second.result().ok
    assert shared.executor.probes == 1

    abandoned = context(session="abandoned")
    abandoned.executor.release.clear()
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(r.call, "FILE_LIST", Request("query"), abandoned)
        assert abandoned.executor.entered.wait(1)
        abandoned.cancel.set()
        assert running.result(timeout=2).reason == "cancelled"
    abandoned.executor.release.set()
    assert r.call("FILE_LIST", Request("query"), replace(abandoned, cancel=threading.Event())).ok

    class BrokenExecutor(FakeExecutor):
        def resolve(self, executable, deadline, cancel):
            raise ValueError("synthetic-private-input")

    broken = context(BrokenExecutor(), session="broken")
    with ThreadPoolExecutor(2) as pool:
        calls = [pool.submit(r.call, "FILE_LIST", Request("query", "native"), broken) for _ in range(2)]
        assert all(call.result(timeout=2).reason == "unavailable" for call in calls)
    assert "synthetic-private-input" not in caplog.text


@pytest.mark.parametrize("mode", ["hang", "stdout", "stderr", "pipes", "cancel"])
def test_timeout_and_output_overflow_kill_child(tmp_path, mode):
    """Failed native children and inherited pipes cannot block reference fallback."""
    script = tmp_path / "fixture"
    script.write_text(f"#!{sys.executable}\n" + '''import os, subprocess, sys, time
if sys.argv[1] == '--version':
    print('1.0.0')
    sys.exit(0)
open(sys.argv[2], 'w').write(str(os.getpid()))
if sys.argv[1] in ('stdout', 'stderr'):
    os.write(1 if sys.argv[1] == 'stdout' else 2, b'x' * 100000)
elif sys.argv[1] == 'pipes':
    subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
else:
    time.sleep(60)
''')
    script.chmod(0o755)
    pid_file = tmp_path / "child.pid"
    native = replace(descriptor(), executable=str(script), seconds=0.5,
                     stdout_limit=1024, stderr_limit=1024,
                     build=lambda p: Job((p, str(pid_file))))
    r = Registry([native, reference()], order={"FILE_LIST": ("native", "python")}, references={"FILE_LIST": "native"})
    c = replace(context(HostExecutor()), cwd=str(tmp_path))
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(r.call, "FILE_LIST", Request(mode), c)
        if mode == "cancel":
            end = time.monotonic() + 2
            while not pid_file.exists() and time.monotonic() < end:
                time.sleep(0.005)
            c.cancel.set()
        result = future.result(timeout=3)
    assert pid_file.exists()
    pid = int(pid_file.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    with pytest.raises(ProcessLookupError):
        os.killpg(pid, 0)
    if mode == "cancel":
        assert result.reason == "cancelled"
        assert not result.ok
    else:
        assert result.descriptor == "python"
        assert result.attempts[0].outcome == ("output_limit" if mode in {"stdout", "stderr"} else "timeout")


def test_three_failures_demote_backend():
    r = registry()
    c = context(FakeExecutor(outcome="exit_error"))
    for _ in range(3):
        assert r.call("FILE_LIST", Request("query"), c).descriptor == "python"
    result = r.call("FILE_LIST", Request("query"), c)
    assert result.attempts[0].outcome == "demoted"
    assert r.call("FILE_LIST", Request("query", "native"), c).reason == "unavailable"
    assert r.call("FILE_LIST", Request("query"), context()).descriptor == "python"
    assert r.call("FILE_LIST", Request("query"), context(session="other")).descriptor == "native"
    r.refresh("FILE_LIST", c)
    c.executor.outcome = None
    assert r.call("FILE_LIST", Request("query"), c).descriptor == "native"
    c.executor.outcome = "exit_error"
    r.call("FILE_LIST", Request("query"), c)
    c.executor.outcome = None
    r.call("FILE_LIST", Request("query"), c)
    assert r.status(c)[0]["failure_count"] == 1
    r.release_session(c.plane, c.session_id)
    assert r.status(c)[0]["failure_count"] == 0


def test_invalid_setting_preserves_last_valid_selection(tmp_path, monkeypatch):
    r = registry({"file_list": "native"})
    c = context()
    c.executor.release.clear()
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(r.call, "FILE_LIST", Request("query"), c)
        assert c.executor.entered.wait(1)
        assert not r.update_settings({"file_list": "python"})
        assert r.update_settings({"file_list": 7, "unknown": "auto", "registry_enabled": "yes"})
        c.executor.release.set()
        assert running.result().descriptor == "native"
    assert r.call("FILE_LIST", Request("query"), c).descriptor == "python"
    assert r.settings["registry_enabled"] is False

    from hermes_cli import config

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(config, "is_managed", lambda: False)
    config.set_config_value("native_tools.file_list", "fd")
    before = (tmp_path / "config.yaml").read_bytes()
    with pytest.raises(SystemExit) as error:
        config.set_config_value("native_tools.file_list", "unknown")
    assert error.value.code == 2
    assert (tmp_path / "config.yaml").read_bytes() == before
    assert config.validate_config_structure({"native_tools": {"file_list": 3}})


@pytest.mark.parametrize("outcome", [None, "timeout", "output_limit", "launch_error", "parse_error", "exit_error", "cancelled"])
def test_explicit_backend_skips_bench_ranking(outcome):
    r = registry(eligibility=lambda capability, c: (("python",), {"native"}))
    c = context(FakeExecutor(outcome=outcome))
    assert r.call("FILE_LIST", Request("query"), c).descriptor == "python"
    result = r.call("FILE_LIST", Request("query", "native"), c)
    assert len(result.attempts) <= 1
    assert result.reason == (None if outcome is None else "cancelled" if outcome == "cancelled" else "exhausted")
    assert r.settings["file_list"] == "auto"
    assert r.call("FILE_LIST", Request("query", "missing"), c).reason == "invalid_request"
    assert r.call("FILE_LIST", Request(7), c).reason == "invalid_request"
    assert r.call("FILE_LIST", Request("query", "native"), context(FakeExecutor(missing=True), session="missing")).reason == "unavailable"


@pytest.mark.parametrize("invalid", [False, True, "null", "number", "unknown_key"])
def test_status_runs_without_optional_binaries(tmp_path, invalid):
    """The real CLI prints fresh observations and rejects invalid config without jobs."""
    content = {
        False: "native_tools:\n  file_list: auto\n",
        True: "native_tools:\n  file_list: unknown\n",
        "null": "native_tools: null\n",
        "number": "native_tools:\n  file_list: 3\n",
        "unknown_key": "native_tools:\n  unknown: auto\n",
    }
    (tmp_path / "config.yaml").write_text(content[invalid])
    env = {**os.environ, "HERMES_HOME": str(tmp_path), "PATH": ""}
    result = subprocess.run([sys.executable, "-m", "hermes_cli.main", "native", "status"],
                            env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == (2 if invalid else 0), result.stderr
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    assert rows
    assert all(not row["available"] and row["path"] is None for row in rows)
    assert all(row["failure_count"] == 0 and row["last_actual_backend"] is None for row in rows)
    assert not (tmp_path / "bin").exists()
    assert subprocess.run([sys.executable, "-m", "hermes_cli.main", "native", "status", "extra"],
                          env=env, capture_output=True, timeout=20).returncode == 2


def test_empty_path_preserves_reference_behavior():
    r = registry()
    c = context(FakeExecutor(missing=True))
    result = r.call("FILE_LIST", Request("query"), c)
    assert result.value == "fallback" and result.descriptor == "python"
    assert [a.outcome for a in result.attempts] == ["missing", "success"]
    no_reference = Registry([descriptor()], order={"FILE_LIST": ("native",)}, references={"FILE_LIST": "native"})
    assert no_reference.call("FILE_LIST", Request("query"), c).reason == "exhausted"
    assert no_reference.call("FILE_LIST", Request("query"), replace(c, cwd="relative")).reason == "invalid_request"

    class NoMatchExecutor(FakeExecutor):
        def run(self, argv, *args):
            return super().run(argv, *args) if argv[-1] == "--version" else ExecutionResult(b"", b"", 1)

    no_match = Registry([replace(descriptor(), accepted_exits=frozenset({0, 1}), parse=lambda output: [])],
                        order={"FILE_LIST": ("native",)}, references={"FILE_LIST": "native"})
    result = no_match.call("FILE_LIST", Request("query"), context(NoMatchExecutor()))
    assert result.ok and result.value == []


def test_event_loop_rejection_keeps_native_work_in_workers():
    """A mounted Textual app must reject direct calls and execute probes in workers."""
    from textual.app import App

    r = registry()
    c = context()
    traces = []

    class ProbeApp(App):
        async def on_mount(self):
            loop_thread = threading.get_ident()
            direct = r.call("FILE_LIST", Request("query"), c)
            assert direct.reason == "wrong_thread"
            assert not c.executor.threads
            assert all(row["degraded_reason"] == "wrong_thread" for row in r.status(c))

            def work():
                result = r.call("FILE_LIST", Request("query"), c)
                traces.append((loop_thread, list(c.executor.threads), result.ok))
                self.call_from_thread(self.exit)

            self.run_worker(work, thread=True)

    async def run():
        async with ProbeApp().run_test() as pilot:
            for _ in range(100):
                if traces:
                    break
                await pilot.pause(0.01)

    asyncio.run(run())
    assert traces and traces[0][2]
    assert all(worker != traces[0][0] for worker in traces[0][1])
    if trace_path := os.environ.get("HERMES_NATIVE_TRACE_PATH"):
        with open(trace_path, "w") as trace:
            json.dump({"event_loop_thread": traces[0][0], "execution_threads": traces[0][1],
                       "worker_success": traces[0][2]}, trace)


def test_disabled_migration_restores_existing_consumer_path(tmp_path, monkeypatch):
    """The shared default keeps all consumer migrations opt-in."""
    from hermes_cli.config import DEFAULT_CONFIG

    assert DEFAULT_CONFIG["native_tools"]["registry_enabled"] is False
    r = registry()
    assert r.settings["registry_enabled"] is False
    assert not r.update_settings({"registry_enabled": True})
    assert r.settings["registry_enabled"] is True
    assert not r.update_settings({"registry_enabled": False})
    assert r.settings["registry_enabled"] is False
    assert r.update_settings({"registry_enabled": 1})
    assert r.settings["registry_enabled"] is False

    from hermes_cli.commands import SlashCommandCompleter

    def forbidden(*args, **kwargs):
        raise AssertionError("An unmigrated consumer entered the registry")

    monkeypatch.setattr(Registry, "call", forbidden)
    (tmp_path / "synthetic.py").touch()
    for enabled in (False, True, False):
        r.update_settings({"registry_enabled": enabled})
        completions = list(SlashCommandCompleter._path_completions(str(tmp_path) + "/"))
        assert any(os.path.basename(item.text) == "synthetic.py" for item in completions)
