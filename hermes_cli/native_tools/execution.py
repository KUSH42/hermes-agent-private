"""Bounded host execution for noninteractive native tools."""

import logging
import os
import selectors
import subprocess
import sys
import uuid
from pathlib import Path
import time
from dataclasses import dataclass


_log = logging.getLogger(__name__)


PROBE_SECONDS = 1.0
PROBE_BYTES = 64 * 1024
JOB_SECONDS = 2.0
JOB_BYTES = 8 * 1024 * 1024
CLEANUP_SECONDS = 0.1


class ExecutionError(Exception):
    """Carry an output-free failure code across the executor boundary."""

    def __init__(self, outcome, exit_code=None):
        super().__init__(outcome)
        self.outcome = outcome
        self.exit_code = exit_code


@dataclass(frozen=True)
class ExecutionResult:
    stdout: bytes
    stderr: bytes
    exit_code: int
    cleaned_up: bool = True


def check_deadline(deadline, cancel):
    if cancel.is_set():
        raise ExecutionError("cancelled")
    if time.monotonic() >= deadline - CLEANUP_SECONDS:
        raise ExecutionError("timeout")


class _Containment:
    """Own one Linux cgroup v2 subtree until its population reaches zero."""

    @staticmethod
    def delegated_root():
        if sys.platform != "linux":
            return None
        try:
            membership = Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines()
            relative = next(line[3:] for line in membership if line.startswith("0::"))
            mount = Path("/sys/fs/cgroup")
            current = mount / relative.lstrip("/")
            for candidate in (current, *current.parents):
                if candidate == mount.parent:
                    break
                if (candidate / "cgroup.kill").exists() and os.access(candidate, os.W_OK):
                    return candidate
        except (OSError, StopIteration):
            # Missing delegation makes this host unsupported; no child has started.
            return None
        return None

    def __init__(self):
        root = self.delegated_root()
        if root is None:
            raise ExecutionError("unsupported_executor")
        self.path = root / ("hermes-native-" + uuid.uuid4().hex)
        try:
            self.path.mkdir()
            if not all(os.access(self.path / name, os.W_OK) for name in ("cgroup.procs", "cgroup.kill")):
                self.path.rmdir()
                raise ExecutionError("unsupported_executor")
        except OSError:
            raise ExecutionError("unsupported_executor") from None

    def stop(self, child, deadline):
        try:
            (self.path / "cgroup.kill").write_text("1", encoding="ascii")
            if child is not None:
                # The trusted launcher can fail before joining the cgroup.
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=max(0, deadline - time.monotonic()))
            while "populated 1" in (self.path / "cgroup.events").read_text(encoding="ascii"):
                if time.monotonic() >= deadline:
                    raise ExecutionError("unsupported_executor")
                time.sleep(min(0.001, max(0, deadline - time.monotonic())))
            self.path.rmdir()
            if time.monotonic() > deadline:
                raise ExecutionError("unsupported_executor")
        except (OSError, subprocess.TimeoutExpired):
            raise ExecutionError("unsupported_executor") from None


# The isolated launcher disables site hooks and joins before target code runs.
_LAUNCHER = (
    "import os,sys; "
    "f=open(sys.argv[1]+'/cgroup.procs','w'); f.write(str(os.getpid())); f.close(); "
    "os.write(int(sys.argv[2]),b'1'); os.close(int(sys.argv[2])); "
    "os.execv(sys.argv[3],sys.argv[3:])"
)


class HostExecutor:
    """Run argv inside a delegated Linux cgroup v2 subtree."""

    supported_planes = frozenset({"host"})

    @property
    def bounded_cleanup(self):
        return _Containment.delegated_root() is not None

    def resolve(self, executable, deadline, cancel):
        # Isolate filesystem lookup too: a stalled PATH must not block callers.
        result = self.run(
            [sys.executable, "-c",
             "import os,shutil,sys; p=shutil.which(sys.argv[1]); "
             "sys.stdout.buffer.write(os.fsencode(p) if p else b'')", executable],
            "/", None, deadline, PROBE_BYTES, PROBE_BYTES, cancel,
        )
        if result.exit_code != 0:
            raise ExecutionError("launch_error", result.exit_code)
        return os.fsdecode(result.stdout) if result.stdout else None

    def run(self, argv, cwd, stdin_bytes, deadline, stdout_limit, stderr_limit, cancel):
        check_deadline(deadline, cancel)
        containment = _Containment()
        child = None
        ready_read, ready_write = os.pipe()
        selector = selectors.DefaultSelector()
        streams = {"stdout": bytearray(), "stderr": bytearray()}
        limits = {"stdout": stdout_limit, "stderr": stderr_limit}
        attached = False
        outcome = "launch_error"
        try:
            check_deadline(deadline, cancel)
            try:
                child = subprocess.Popen(
                    [sys.executable, "-I", "-S", "-c", _LAUNCHER, str(containment.path), str(ready_write), *argv],
                    cwd=cwd, stdin=subprocess.PIPE if stdin_bytes else subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                    pass_fds=(ready_write,),
                )
            except (OSError, ValueError):
                raise ExecutionError("launch_error") from None
            os.close(ready_write)
            ready_write = None
            os.set_blocking(ready_read, False)
            selector.register(ready_read, selectors.EVENT_READ, "ready")
            for name in streams:
                pipe = getattr(child, name)
                os.set_blocking(pipe.fileno(), False)
                selector.register(pipe, selectors.EVENT_READ, name)
            pending = memoryview(stdin_bytes or b"")
            if pending:
                os.set_blocking(child.stdin.fileno(), False)
                selector.register(child.stdin, selectors.EVENT_WRITE, "stdin")
            while selector.get_map() or child.poll() is None:
                check_deadline(deadline, cancel)
                for key, _ in selector.select(min(0.01, max(0, deadline - time.monotonic() - CLEANUP_SECONDS))):
                    if key.data == "ready":
                        attached = os.read(key.fd, 1) == b"1"
                        selector.unregister(key.fd)
                        if not attached:
                            raise ExecutionError("unsupported_executor")
                        continue
                    if key.data == "stdin":
                        try:
                            sent = os.write(key.fd, pending[:65536])
                            pending = pending[sent:]
                        except BrokenPipeError:
                            # A child can close stdin after it has enough input.
                            pending = pending[:0]
                        if not pending:
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                        continue
                    name = key.data
                    chunk = os.read(key.fd, min(65536, limits[name] - len(streams[name])))
                    if not chunk:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                    else:
                        streams[name].extend(chunk)
                        if len(streams[name]) >= limits[name]:
                            raise ExecutionError("output_limit")
            if not attached:
                raise ExecutionError("unsupported_executor")
            outcome = "success"
            return ExecutionResult(bytes(streams["stdout"]), bytes(streams["stderr"]), child.returncode)
        except ExecutionError as error:
            outcome = error.outcome
            raise
        finally:
            selector.close()
            os.close(ready_read)
            if ready_write is not None:
                os.close(ready_write)
            if child is not None:
                for pipe in (child.stdin, child.stdout, child.stderr):
                    if pipe is not None:
                        pipe.close()
            try:
                containment.stop(child, deadline)
            except ExecutionError as error:
                error.original_outcome = outcome
                raise error from None
