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
        if argv[0] == sys.executable:
            return HostExecutor().run(argv, cwd, stdin_bytes, deadline, stdout_limit, stderr_limit, cancel)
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
    kwargs.setdefault("managed_lookup", None)
    return Registry([descriptor(), reference()], settings={} if settings is None else settings,
                    order={"FILE_LIST": ("native", "python")}, references={"FILE_LIST": "native"}, **kwargs)


def lookup_argv(pair):
    return [sys.executable, "-c", "import sys; sys.stdout.write(" + repr(json.dumps(pair)) + ")"]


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

    pinned = registry(managed_lookup=lambda name: lookup_argv(("/managed/native", "1.0.0")))
    assert pinned.status(context())[0]["pin_state"] == "pinned"
    mismatch = registry(managed_lookup=lambda name: lookup_argv(("/managed/native", "0.9.0")))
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


def executable_fixture(tmp_path):
    script = tmp_path / "native-fixture"
    script.write_text(f"#!{sys.executable}\n" + '''import json, os, subprocess, sys, time
from pathlib import Path
if sys.argv[1] == '--version':
    print('1.0.0')
    raise SystemExit(0)
mode, record = sys.argv[1:]
child_code = """import json,os,sys,time
from pathlib import Path
os.setsid()
Path(sys.argv[1]).write_text(json.dumps({'pid':os.getpid(),'membership':Path('/proc/self/cgroup').read_text()}))
os.close(1); os.close(2)
time.sleep(60)
"""
subprocess.Popen([sys.executable, '-c', child_code, record])
while not Path(record).exists():
    time.sleep(0.001)
if mode == 'success':
    raise SystemExit(0)
if mode == 'overflow':
    os.write(1, b'x'*100000)
time.sleep(60)
''')
    script.chmod(0o755)
    return script


def assert_fixture_stopped(record):
    data = json.loads(record.read_text())
    assert "hermes-native-" in data["membership"], data
    stat = f"/proc/{data['pid']}/stat"
    if os.path.exists(stat):
        # Zombies have no live execution and do not populate a cgroup.
        with open(stat) as source:
            assert source.read().split(") ", 1)[1].startswith("Z "), data
    return data


@pytest.mark.parametrize("mode", ["success", "timeout", "cancel", "overflow"])
def test_detached_descendant_cannot_survive_cleanup(tmp_path, monkeypatch, mode):
    """Session detachment and parent exit must not leave owned work alive."""
    from hermes_cli.native_tools import execution

    script = executable_fixture(tmp_path)
    record = tmp_path / "descendant.json"
    cancel = threading.Event()
    direct = []
    popen = execution.subprocess.Popen

    def capture(*args, **kwargs):
        child = popen(*args, **kwargs)
        direct.append(child)
        return child

    monkeypatch.setattr(execution.subprocess, "Popen", capture)
    started = time.monotonic()
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(HostExecutor().run, [str(script), mode, str(record)], str(tmp_path),
                             None, started + 0.7, 1024, 1024, cancel)
        if mode == "cancel":
            while not record.exists() and time.monotonic() < started + 0.5:
                time.sleep(0.001)
            assert record.exists()
            cancel.set()
        if mode == "success":
            assert future.result(timeout=2).cleaned_up
        else:
            with pytest.raises(ExecutionError) as caught:
                future.result(timeout=2)
            assert caught.value.outcome == {"cancel": "cancelled", "overflow": "output_limit", "timeout": "timeout"}[mode]
    data = assert_fixture_stopped(record)
    assert direct[0].returncode is not None
    with pytest.raises(ChildProcessError):
        os.waitpid(direct[0].pid, os.WNOHANG)
    elapsed = time.monotonic() - started
    assert elapsed < 0.9
    print(json.dumps({"mode": mode, "elapsed": elapsed, "child": direct[0].pid, **data}))


@pytest.mark.parametrize("mode", ["success", "timeout", "overflow", "cancel"])
def test_registry_cleanup_contains_detached_descendants(tmp_path, mode):
    """Public calls must contain descendants before success or reference fallback."""
    script = executable_fixture(tmp_path)
    record = tmp_path / "registry-descendant.json"
    native = replace(descriptor(), executable=str(script), seconds=0.7, stdout_limit=1024,
                     build=lambda payload: Job((mode, str(record))))
    r = Registry([native, reference()], managed_lookup=None,
                 order={"FILE_LIST": ("native", "python")}, references={"FILE_LIST": "native"})
    c = context(HostExecutor())
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(r.call, "FILE_LIST", Request("query"), c)
        if mode == "cancel":
            end = time.monotonic() + 1
            while not record.exists() and time.monotonic() < end:
                time.sleep(0.001)
            assert record.exists()
            c.cancel.set()
        result = future.result(timeout=2)
    assert_fixture_stopped(record)
    assert result.reason == ("cancelled" if mode == "cancel" else None)
    if mode != "cancel":
        assert result.descriptor == ("native" if mode == "success" else "python")


def test_unsupported_containment_rejects_before_spawn(monkeypatch):
    """Unclaimed hosts keep Python behavior without launching a native child."""
    from hermes_cli.native_tools import execution

    monkeypatch.setattr(execution._Containment, "delegated_root", staticmethod(lambda: None))

    def forbidden(*args, **kwargs):
        raise AssertionError("unsupported host launched a child")

    monkeypatch.setattr(execution.subprocess, "Popen", forbidden)
    c = context(HostExecutor())
    r = registry()
    result = r.call("FILE_LIST", Request("query"), c)
    assert result.descriptor == "python"
    assert result.attempts[0].outcome == "unsupported_executor"
    assert r.call("FILE_LIST", Request("query", "native"), c).reason == "unsupported_executor"
    rows = r.status(c)
    assert rows[0]["degraded_reason"] == "unsupported_executor"
    assert rows[1]["available"]
    with pytest.raises(ExecutionError, match="unsupported_executor"):
        c.executor.run([sys.executable], "/", None, time.monotonic() + 1, 1024, 1024, c.cancel)


def test_claimed_host_setup_failure_is_terminal_before_spawn(monkeypatch):
    """A failed per-spawn containment check must not start fallback work."""
    from hermes_cli.native_tools import execution

    monkeypatch.setattr(HostExecutor, "bounded_cleanup", property(lambda self: True))

    def reject(self):
        raise ExecutionError("unsupported_executor")

    monkeypatch.setattr(execution._Containment, "__init__", reject)

    def forbidden(*args, **kwargs):
        raise AssertionError("containment setup failure launched a child")

    monkeypatch.setattr(execution.subprocess, "Popen", forbidden)
    result = registry().call("FILE_LIST", Request("query"), context(HostExecutor()))
    assert result.reason == "unsupported_executor"
    assert not result.ok and not result.attempts


@pytest.mark.parametrize("outcome", ["success", "timeout", "cancelled"])
@pytest.mark.parametrize("failure", ["verification", "deadline"])
def test_unverified_cleanup_overrides_execution_and_prevents_fallback(tmp_path, monkeypatch, outcome, failure):
    """Cleanup uncertainty is terminal even when work succeeds or cancellation wins."""
    from hermes_cli.native_tools import execution

    stop = execution._Containment.stop

    def uncertain(self, child, deadline):
        if failure == "deadline":
            try:
                stop(self, child, time.monotonic() - 1)
            finally:
                # Renew fixture cleanup only; the injected job remains failed.
                if self.path.exists():
                    stop(self, child, time.monotonic() + 0.5)
        else:
            stop(self, child, deadline)
        raise ExecutionError("unsupported_executor")

    monkeypatch.setattr(execution._Containment, "stop", uncertain)
    cancel = threading.Event()
    code = "pass" if outcome == "success" else "import time; time.sleep(60)"
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(HostExecutor().run, [sys.executable, "-c", code], "/", None,
                             time.monotonic() + 0.4, 1024, 1024, cancel)
        if outcome == "cancelled":
            time.sleep(0.05)
            cancel.set()
        with pytest.raises(ExecutionError, match="unsupported_executor"):
            future.result(timeout=2)
    # The real cleanup above prevents fixture leaks; injection proves precedence.
    class Uncertain(FakeExecutor):
        def run(self, *args):
            raise ExecutionError("unsupported_executor")

    result = registry().call("FILE_LIST", Request("query"), context(Uncertain()))
    assert result.reason == "unsupported_executor" and not result.ok


@pytest.mark.parametrize("mode", ["stall", "version_stall", "none", "invalid", "missing", "parse", "exit"])
def test_managed_failure_preserves_path_with_original_deadline(tmp_path, monkeypatch, mode):
    """Managed failures must leave a bounded second stage for PATH."""
    from hermes_cli.native_tools import execution

    script = executable_fixture(tmp_path)
    monkeypatch.setattr(execution, "PROBE_SECONDS", 0.8)
    helper = [sys.executable, "-c", "import time; time.sleep(60)"] if mode == "stall" else (
        [sys.executable, "-c", "raise SystemExit(2)"] if mode == "invalid" else lookup_argv((str(tmp_path / 'missing'), '1.0.0')))
    if mode == "none":
        helper = [sys.executable, "-c", "raise SystemExit(1)"]
    if mode in {"parse", "exit", "version_stall"}:
        bad = tmp_path / "bad"
        bad.write_text(f"#!{sys.executable}\n" + ("import time; time.sleep(60)\n" if mode == "version_stall" else "print('')\n" if mode == "parse" else "raise SystemExit(3)\n"))
        bad.chmod(0o755)
        helper = lookup_argv((str(bad), "1.0.0"))
    calls = []

    class Timed(HostExecutor):
        def resolve(self, executable, deadline, cancel):
            calls.append(("path", time.monotonic(), deadline))
            return str(script)

        def run(self, argv, cwd, stdin, deadline, *args):
            calls.append(("start", time.monotonic(), deadline))
            try:
                return super().run(argv, cwd, stdin, deadline, *args)
            finally:
                calls.append(("stop", time.monotonic(), deadline))

    record = tmp_path / "path-job.json"
    native = replace(descriptor(), build=lambda payload: Job(("success", str(record))))
    r = Registry([native, reference()], managed_lookup=lambda name: helper,
                 order={"FILE_LIST": ("native", "python")}, references={"FILE_LIST": "native"})
    c = context(Timed())
    started = time.monotonic()
    result = r.call("FILE_LIST", Request("query", "native"), c)
    assert result.ok and result.descriptor == "native"
    assert_fixture_stopped(record)
    row = r.status(c)[0]
    assert row["path"] == str(script) and row["pin_state"] == "unpinned"
    assert sum(1 for item in calls if item[0] == "path") == 1
    assert calls[0][2] < next(item[2] for item in calls if item[0] == "path")
    assert next(item[1] for item in calls if item[0] == "path") < started + 0.8
    assert all(stopped <= deadline for kind, stopped, deadline in calls if kind == "stop")
    r.refresh("FILE_LIST", c)
    assert r.status(c)[0]["path"] == str(script)
    assert sum(1 for item in calls if item[0] == "path") == 2
    print(json.dumps({"mode": mode, "started": started, "operations": calls}))


@pytest.mark.parametrize("cancel", [False, True])
def test_stalled_managed_lookup_cannot_outlive_budget_or_last_waiter(tmp_path, monkeypatch, cancel):
    """The last waiter must wait for helper containment cleanup."""
    from hermes_cli.native_tools import execution

    script = executable_fixture(tmp_path)
    record = tmp_path / "helper-descendant.json"
    helper = [str(script), "timeout", str(record)]
    monkeypatch.setattr(execution, "PROBE_SECONDS", 0.8)

    class Missing(HostExecutor):
        def resolve(self, executable, deadline, token):
            assert_fixture_stopped(record)
            return None

    r = registry(managed_lookup=lambda name: helper)
    c = context(Missing())
    started = time.monotonic()
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(r.call, "FILE_LIST", Request("query", "native"), c)
        if cancel:
            while not record.exists() and time.monotonic() < started + 0.3:
                time.sleep(0.001)
            assert record.exists()
            c.cancel.set()
        result = future.result(timeout=2)
    assert result.reason == ("cancelled" if cancel else "unavailable")
    if not cancel:
        assert result.attempts[0].outcome == "timeout"
    stopped = assert_fixture_stopped(record)
    elapsed = time.monotonic() - started
    assert elapsed < 1.0
    print(json.dumps({"cancelled": cancel, "elapsed": elapsed, "helper_stopped": True, **stopped}))


def test_insufficient_probe_budget_starts_no_work(monkeypatch):
    """A probe cannot start when its two stages cannot reserve cleanup."""
    from hermes_cli.native_tools import execution

    monkeypatch.setattr(execution, "PROBE_SECONDS", 2 * execution.CLEANUP_SECONDS)

    def forbidden(*args):
        raise AssertionError("insufficient probe started work")

    c = context()
    c.executor.resolve = forbidden
    r = registry(managed_lookup=forbidden)
    result = r.call("FILE_LIST", Request("query", "native"), c)
    assert result.reason == "unavailable" and result.attempts[0].outcome == "timeout"
    assert not c.executor.jobs


@pytest.mark.parametrize("outcome", ["timeout", "parse_error"])
def test_probe_failure_cannot_count_as_failed_invocation(outcome):
    """Cached probe diagnostics must not demote an uninvoked capability."""
    class FailedProbe(FakeExecutor):
        def run(self, *args):
            if not self.outcome:
                raise ExecutionError(outcome)
            return super().run(*args)

    c = context(FailedProbe())
    r = registry()
    for _ in range(3):
        assert r.call("FILE_LIST", Request("query", "native"), c).reason == "unavailable"
    row = r.status(c)[0]
    assert row["failure_count"] == 0 and not row["demoted"] and not c.executor.jobs
    r.refresh("FILE_LIST", c)
    c.executor.outcome = "exit_error"
    for _ in range(3):
        r.call("FILE_LIST", Request("query", "native"), c)
    assert r.status(c)[0]["demoted"]


@pytest.mark.parametrize("stage", ["probe", "native", "native_error", "python", "status"])
def test_session_release_cannot_recreate_state_after_inflight_work(stage):
    """Closing a session must cancel registered work and prevent late state writes."""
    entered, finish = threading.Event(), threading.Event()
    tokens = []

    def blocked(payload, ctx, deadline):
        tokens.append(ctx.cancel)
        entered.set()
        assert finish.wait(1)
        return "late"

    class Blocked(FakeExecutor):
        def run(self, argv, cwd, stdin, deadline, stdout_limit, stderr_limit, cancel):
            if argv[-1] != "--version":
                tokens.append(cancel)
                entered.set()
                assert finish.wait(1)
            return super().run(argv, cwd, stdin, deadline, stdout_limit, stderr_limit, cancel)

    c = context(Blocked(outcome="exit_error" if stage == "native_error" else None))
    r = registry()
    if stage in {"probe", "status"}:
        c.executor.release.clear()
        entered = c.executor.entered
    if stage == "python":
        r = Registry([replace(reference(), adapter=blocked)], managed_lookup=None,
                     order={"FILE_LIST": ("python",)}, references={"FILE_LIST": "python"})
    with ThreadPoolExecutor(1) as pool:
        future = (pool.submit(r.status, c) if stage == "status" else
                  pool.submit(r.call, "FILE_LIST", Request("query"), c))
        assert entered.wait(1)
        r.release_session(c.plane, c.session_id)
        assert not c.cancel.is_set()
        assert all(token.is_set() for token in tokens)
        finish.set()
        c.executor.release.set()
        result = future.result(timeout=2)
        if stage == "status":
            assert all(row["degraded_reason"] == "cancelled" for row in result)
        else:
            assert result.reason == "cancelled"
    r.refresh("FILE_LIST", c)
    assert r.call("FILE_LIST", Request("query"), c).reason == "cancelled"
    assert all(row["degraded_reason"] == "cancelled" for row in r.status(c))
    assert not r._probes and not r._failures and not r._last and not r._active
    assert r.call("FILE_LIST", Request("query"), replace(c, session_id="other")).ok


@pytest.mark.parametrize("stage", ["probe", "native", "python"])
def test_session_closure_before_dispatch_starts_no_work(monkeypatch, stage):
    """Closure must win admission races before probes or adapters dispatch."""
    r = registry()
    c = context()
    if stage == "python":
        r.update_settings({"file_list": "python"})
    if stage == "native":
        assert r.status(c)[0]["available"]
    gate = r._probe if stage == "probe" else r._dispatch
    entered, resume = threading.Event(), threading.Event()

    dispatched = 0

    def pause(*args):
        nonlocal dispatched
        dispatched += 1
        if stage == "native" and dispatched == 1:
            return gate(*args)
        entered.set()
        assert resume.wait(1)
        return gate(*args)

    monkeypatch.setattr(r, "_probe" if stage == "probe" else "_dispatch", pause)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(r.call, "FILE_LIST", Request("query"), c)
        assert entered.wait(1)
        r.release_session(c.plane, c.session_id)
        resume.set()
        assert future.result(timeout=2).reason == "cancelled"
    assert not c.executor.jobs
    assert not r._probes and not r._failures and not r._last


@pytest.mark.parametrize("outcome", ["cancelled", "unsupported_executor"])
def test_terminal_managed_failure_never_resolves_path(outcome):
    """Cancellation and cleanup uncertainty must prevent native fallback."""
    class Terminal(FakeExecutor):
        def run(self, *args):
            raise ExecutionError(outcome)

        def resolve(self, *args):
            raise AssertionError("terminal managed failure reached PATH")

    result = registry(managed_lookup=lambda name: ["helper"]).call(
        "FILE_LIST", Request("query"), context(Terminal()))
    assert result.reason == outcome and not result.ok


def test_cancelled_waiter_preserves_other_waiters_managed_lookup(tmp_path):
    """One caller cannot cancel a shared helper that another caller needs."""
    script = executable_fixture(tmp_path)
    record, release = tmp_path / "helper.json", tmp_path / "release"
    code = ("import json,os,time; from pathlib import Path; "
            "Path(" + repr(str(record)) + ").write_text(json.dumps({'pid':os.getpid(),"
            "'membership':Path('/proc/self/cgroup').read_text()})); "
            "release=Path(" + repr(str(release)) + "); "
            "exec('while not release.exists(): time.sleep(0.001)'); "
            "print(" + repr(json.dumps([str(script), "1.0.0"])) + ")")
    native = replace(descriptor(), adapter=lambda payload, ctx, deadline: "value")
    r = Registry([native], managed_lookup=lambda name: [sys.executable, "-c", code],
                 order={"FILE_LIST": ("native",)}, references={"FILE_LIST": "native"})
    c = context(HostExecutor())
    other = replace(c, cancel=threading.Event())
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(r.call, "FILE_LIST", Request("query"), c)
        second = pool.submit(r.call, "FILE_LIST", Request("query"), other)
        end = time.monotonic() + 0.3
        while time.monotonic() < end:
            with r._lock:
                slot = r._probes.get((c.plane, c.session_id, "fixture"))
                ready = slot is not None and slot.waiters == 2 and record.exists()
            if ready:
                break
            time.sleep(0.001)
        assert ready
        c.cancel.set()
        assert first.result(timeout=1).reason == "cancelled"
        os.kill(json.loads(record.read_text())["pid"], 0)
        release.touch()
        assert second.result(timeout=1).ok
    assert_fixture_stopped(record)


@pytest.mark.parametrize("mode", ["success", "timeout", "cancel"])
def test_native_job_cleanup_failure_overrides_outcome_after_session_release(tmp_path, monkeypatch, caplog, mode):
    """Uncertain job cleanup must remain terminal when release cancels the call."""
    from hermes_cli.native_tools import execution

    script = executable_fixture(tmp_path)
    record = tmp_path / "uncertain-descendant.json"
    native = replace(descriptor(), executable=str(script), seconds=0.6,
                     build=lambda payload: Job((mode, str(record))))
    r = Registry([native, reference()], managed_lookup=None,
                 order={"FILE_LIST": ("native", "python")}, references={"FILE_LIST": "native"})
    c = context(HostExecutor())
    stop = execution._Containment.stop

    def uncertain(self, child, deadline):
        stop(self, child, deadline)
        if child is not None and child.args[-2] == mode:
            raise ExecutionError("unsupported_executor")

    monkeypatch.setattr(execution._Containment, "stop", uncertain)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(r.call, "FILE_LIST", Request("query"), c)
        if mode == "cancel":
            end = time.monotonic() + 1
            while not record.exists() and time.monotonic() < end:
                time.sleep(0.001)
            assert record.exists()
            r.release_session(c.plane, c.session_id)
        result = future.result(timeout=2)
    assert result.reason == "unsupported_executor" and not result.ok
    assert not any(attempt.descriptor == "python" for attempt in result.attempts)
    assert_fixture_stopped(record)
    assert "native (" + {"cancel": "cancelled"}.get(mode, mode) + ")" in caplog.text


def test_launcher_cannot_run_site_hooks_before_containment(tmp_path, monkeypatch):
    """Python startup hooks must not execute outside the owned cgroup."""
    marker = tmp_path / "startup-hook"
    (tmp_path / "sitecustomize.py").write_text(
        "from pathlib import Path; Path(" + repr(str(marker)) + ").touch()\n")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    result = HostExecutor().run([sys.executable, "-I", "-S", "-c", "pass"], "/", None,
                                time.monotonic() + 1, 1024, 1024, threading.Event())
    assert result.cleaned_up and result.exit_code == 0
    assert not marker.exists()
