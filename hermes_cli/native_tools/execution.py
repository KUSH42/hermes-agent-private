"""Bounded host execution for noninteractive native tools."""

import os
import selectors
import signal
import subprocess
import sys
import time
from dataclasses import dataclass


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


class HostExecutor:
    """Own a POSIX process group and bound resolution and pipe collection."""

    supported_planes = frozenset({"host"})

    @property
    def bounded_cleanup(self):
        return os.name == "posix"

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
        if not self.bounded_cleanup:
            raise ExecutionError("unsupported_executor")
        check_deadline(deadline, cancel)
        child = None
        selector = selectors.DefaultSelector()
        streams = {"stdout": bytearray(), "stderr": bytearray()}
        limits = {"stdout": stdout_limit, "stderr": stderr_limit}
        try:
            try:
                child = subprocess.Popen(
                    argv, cwd=cwd, stdin=subprocess.PIPE if stdin_bytes else subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                )
            except (OSError, ValueError):
                raise ExecutionError("launch_error") from None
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
            return ExecutionResult(bytes(streams["stdout"]), bytes(streams["stderr"]), child.returncode)
        finally:
            selector.close()
            if child is not None:
                # Kill the owned group even when its leader exited with pipes open.
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    # No process remains in this owned group.
                    pass
                for pipe in (child.stdin, child.stdout, child.stderr):
                    if pipe is not None:
                        pipe.close()
                try:
                    child.wait(timeout=max(0.001, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    raise ExecutionError("unsupported_executor") from None
