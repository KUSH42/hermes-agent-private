"""BashService — executes shell commands in a background thread and streams
output to a BashOutputBlock widget."""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import time as _time
from typing import TYPE_CHECKING

from .base import AppService
from ._thread_utils import safe_call_from_thread

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from hermes_cli.tui.widgets.bash_output_block import BashOutputBlock

# CWD-2b: sentinel printed by the shell wrapper after every command to report
# the final working directory. Chosen to be long/unique — collision negligible.
_CWD_SENTINEL = "HERMES_CWD_8f7e2a1b="

# THR2-3: coalescing constants — batch up to 32 lines OR flush every 40ms
_BATCH_LINES = 32
_BATCH_FLUSH_MS = 40


class BashService(AppService):
    """Manages one-at-a-time shell command execution for bash-passthrough mode."""

    def __init__(self, app: "HermesApp") -> None:  # type: ignore[name-defined]
        super().__init__(app)
        self._proc: subprocess.Popen | None = None
        self._running: bool = False
        # CWD-2a: persistent CWD across consecutive bash commands
        self._bash_cwd: str = os.getcwd()

    @property
    def is_running(self) -> bool:
        return self._running

    def run(self, cmd: str) -> None:
        """Entry point called from the event loop (dispatch_input_submitted)."""
        history = getattr(self.app, "_svc_transcript", None)
        if history is not None and history.enabled is True and not history.permit_input():
            return
        block = self.app._mount_bash_block(cmd)
        self._running = True
        try:
            self.app._start_bash_worker(cmd, block)
            # SVC4-8: removed watchdog — @work dispatch failure now surfaces on
            # the next run() attempt rather than via a 1.5s defensive timer.
            # The safe_call_from_thread finally chain clears _running synchronously
            # on worker-thread errors, making the watchdog redundant.
        except Exception:
            self._running = False
            raise

    def kill(self) -> None:
        """Send SIGINT → SIGTERM → SIGKILL to the process group of the running command."""  # il-glyph-exempt: pre-DSR literal
        # H-SV-2: snapshot self._proc once and use the local ref throughout
        # escalation so a concurrent worker-thread clear cannot null the handle.
        proc = self._proc
        if proc is None:
            return
        try:
            pgid = os.getpgid(proc.pid)
        except ProcessLookupError:  # il-ex-1-exempt: process already gone before getpgid; expected
            return
        except OSError:
            _log.warning("BashService.kill: getpgid failed", exc_info=True)
            return
        try:
            os.killpg(pgid, signal.SIGINT)
            try:
                proc.wait(timeout=1.0)
                return
            except subprocess.TimeoutExpired:  # il-ex-1-exempt: best-effort wait — escalate to SIGTERM after 1s timeout
                pass
            os.killpg(pgid, signal.SIGTERM)
            try:
                proc.wait(timeout=2.0)
                return
            except subprocess.TimeoutExpired:  # il-ex-1-exempt: best-effort wait — escalate to SIGKILL after 2s timeout
                pass
            os.killpg(pgid, signal.SIGKILL)
            # SVC5-14: SIGKILL escalation always terminates — clear _running so new commands aren't refused
            self._running = False
        except ProcessLookupError:  # il-ex-1-exempt: expected — process already exited between SIGTERM send and handler entry; _running cleared
            # M-AS-4: process exited between SIGTERM send and handler; nothing to SIGKILL.
            self._running = False
            return
        except PermissionError:
            # SVC-L1: sandbox/capability blocked the kill; clear _running so new commands
            # aren't refused. The worker's own finally clears _proc/_running eventually.
            _log.warning("BashService.kill: PermissionError — sandbox or capability issue; clearing _running", exc_info=True)
            self._running = False
        except OSError:
            _log.warning("BashService.kill: unexpected OSError during escalation", exc_info=True)
        except Exception:
            _log.exception("BashService.kill: escalation failed unexpectedly")

    def _exec_sync(self, cmd: str, block: "BashOutputBlock") -> None:
        """Blocking execution — runs inside @work(thread=True, group='bash')."""
        history = getattr(self.app, "_svc_transcript", None)
        history_entry = None
        history_source = None
        if history is not None and history.enabled is True and history.ready:
            history.wait_ui()
            history_entry = history.reserve_entry("bash", metadata={"command": cmd, "phase": "STARTED"})
            history_source = history.reserve_source(history_entry, "bash")
            history._post(history.bind_widget, block, history_entry)
        start = _time.monotonic()
        exit_code = 1

        # CWD-2c: wrap command in sh -c so that:
        #   1. Shell features (pipes, redirects, &&) work correctly
        #   2. We append a pwd probe to capture the final CWD after any cd
        wrapped = (
            f"{{ {cmd}; }}; "
            f"__ex=$?; "
            f"printf '%s%s\\n' '{_CWD_SENTINEL}' \"$(pwd)\"; "
            f"exit \"$__ex\""
        )

        _extracted_cwd: str | None = None
        try:
            try:
                self._proc = subprocess.Popen(  # allow-sync-io: long-lived Popen in @work(thread=True, group='bash'), off event loop
                    ["sh", "-c", wrapped],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    start_new_session=True,  # own process group → killpg works
                    cwd=self._bash_cwd,      # CWD-2c: persistent CWD
                )
                # CWD-2d: strip the sentinel line from display; capture the CWD it carries
                # THR2-3: coalesce lines into batches to avoid event-loop flood
                _batch: list[str] = []
                _last_flush = _time.monotonic()
                for line in self._proc.stdout:
                    raw = line.rstrip("\n")
                    if raw.startswith(_CWD_SENTINEL):
                        _extracted_cwd = raw[len(_CWD_SENTINEL):]
                        continue  # do NOT push sentinel to display
                    # No per-line timeout: assumes subprocess writes continuously or closes stdout.
                    # A hung subprocess will stall this reader; parent kill (BashService.kill) is the backstop.
                    if history_source is not None:
                        begin, end = history.append_source(history_source, raw + "\n")
                        history.project(history_entry, raw + "\n", source_id=history_source, start=begin, end=end)
                    _batch.append(raw)
                    _now = _time.monotonic()
                    if len(_batch) >= _BATCH_LINES or (_now - _last_flush) * 1000 >= _BATCH_FLUSH_MS:
                        safe_call_from_thread(self.app, block.push_lines, list(_batch))
                        _batch = []
                        _last_flush = _now
                if _batch:
                    safe_call_from_thread(self.app, block.push_lines, _batch)
                try:
                    self._proc.wait(timeout=10.0)
                except subprocess.TimeoutExpired:  # il-ex-1-exempt: TimeoutExpired is expected when process hangs; kill() is explicit escalation, safe to skip traceback
                    self._proc.kill()
                    _log.warning("BashService._exec_sync: proc.wait timed out after 10s; SIGKILL sent")
                exit_code = self._proc.returncode
                if exit_code is None:
                    exit_code = -1
            except FileNotFoundError:  # il-ex-1-exempt: swallow
                safe_call_from_thread(self.app, block.push_lines, ["[error] sh not found"])
            except Exception as exc:
                _log.debug("BashService._exec_sync: unexpected error: %s", exc, exc_info=True)
                safe_call_from_thread(self.app, block.push_lines, [f"[error] {exc}"])
            finally:
                # H-SV-2: marshal _proc clear so event-loop reads are consistent with
                # worker writes (same constraint as _running per TSF-4).
                safe_call_from_thread(self.app, self._clear_proc)

            elapsed = _time.monotonic() - start
            if history_entry is not None:
                history._entries[history_entry]["metadata"].update(
                    phase="DONE" if exit_code == 0 else "ERROR", exit_code=exit_code, duration_ms=int(elapsed * 1000))
                history.project(history_entry, "", source_id=history_source, sealed=True)
                history.close_source(history_source)
            # CWD-2e: pass extracted CWD to _finalize so it can update status_cwd
            safe_call_from_thread(self.app, self._finalize, block, exit_code, elapsed, _extracted_cwd)
        finally:
            # TSF-4: marshal _running reset to event loop so event-loop reentry guard
            # reads the flag on the same thread that writes it; GIL alone is not enough.
            safe_call_from_thread(self.app, self._clear_running)

    def teardown(self) -> None:
        """LIF3-6: kill any running process on service teardown."""
        self.kill()

    def _clear_proc(self) -> None:
        """Event-loop: reset _proc handle (worker-thread marshal)."""
        self._proc = None

    def _clear_running(self) -> None:
        """Event-loop: reset _running flag (TSF-4 marshal)."""
        self._running = False

    def _finalize(
        self,
        block: "BashOutputBlock",
        exit_code: int,
        elapsed: float,
        new_cwd: str | None = None,
    ) -> None:
        """Called on event loop via call_from_thread. Clears state + marks block done."""
        if new_cwd:
            self._bash_cwd = new_cwd
            self.app.status_cwd = new_cwd  # reactive → triggers StatusBar refresh
            from hermes_cli.tui import osc8 as _osc8
            _osc8._invalidate_cwd_cache()  # L-SV-3: keep OSC 8 hyperlinks anchored to the new cwd
        block.mark_done(exit_code, elapsed)
