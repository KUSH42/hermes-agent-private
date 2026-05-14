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
        block = self.app._mount_bash_block(cmd)
        self._running = True
        try:
            self.app._start_bash_worker(cmd, block)
            # EXC2-10: watchdog — if the worker fails to start and never sets _proc,
            # _running stays True and blocks all subsequent commands. Clear it after 1.5s.
            # SVC3-6: only schedule if the worker actually started; guard with is_mounted.
            if self._running:
                self.app._track_timer(1.5, self._watchdog_running)
        except Exception:
            self._running = False
            raise

    def _watchdog_running(self) -> None:
        """Clear _running if proc was never started (worker start failure guard)."""
        if not getattr(self.app, "is_mounted", True):
            return
        if self._running and self._proc is None:
            _log.warning("BashService: watchdog fired — _running=True but no proc after 1.5s; clearing")
            self._running = False

    def kill(self) -> None:
        """Send SIGINT → SIGTERM → SIGKILL to the process group of the running command."""  # il-glyph-exempt: pre-DSR literal
        proc = self._proc
        if proc is None:
            return
        try:
            pgid = os.getpgid(proc.pid)
        except ProcessLookupError:  # il-ex-1-swallow: process already gone before kill; expected
            return
        except OSError:
            _log.warning("BashService.kill: getpgid failed", exc_info=True)
            return
        try:
            os.killpg(pgid, signal.SIGINT)
            try:
                proc.wait(timeout=1.0)
                return
            except subprocess.TimeoutExpired:  # il-ex-1-swallow: escalate to SIGTERM after 1s timeout
                pass
            os.killpg(pgid, signal.SIGTERM)
            try:
                proc.wait(timeout=2.0)
                return
            except subprocess.TimeoutExpired:  # il-ex-1-swallow: escalate to SIGKILL after 2s timeout
                pass
            os.killpg(pgid, signal.SIGKILL)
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
                except subprocess.TimeoutExpired:  # il-ex-1-swallow: leaving zombie is best-effort; returncode already captured
                    _log.warning("BashService._exec_sync: proc.wait timed out after 10s; leaving zombie")
                exit_code = self._proc.returncode
            except FileNotFoundError:  # il-ex-1-exempt: swallow
                safe_call_from_thread(self.app, block.push_lines, ["[error] sh not found"])
            except Exception as exc:
                _log.debug("BashService._exec_sync: unexpected error: %s", exc, exc_info=True)
                safe_call_from_thread(self.app, block.push_lines, [f"[error] {exc}"])
            finally:
                self._proc = None

            elapsed = _time.monotonic() - start
            # CWD-2e: pass extracted CWD to _finalize so it can update status_cwd
            safe_call_from_thread(self.app, self._finalize, block, exit_code, elapsed, _extracted_cwd)
        finally:
            self._running = False

    def _finalize(
        self,
        block: "BashOutputBlock",
        exit_code: int,
        elapsed: float,
        new_cwd: str | None = None,
    ) -> None:
        """Called on event loop via call_from_thread. Clears state + marks block done.

        Note: self._running is reset by the _exec_sync finally block (not here),
        so the flag is always cleared even if call_from_thread fails.
        """
        if new_cwd:
            self._bash_cwd = new_cwd
            self.app.status_cwd = new_cwd  # reactive → triggers StatusBar refresh
        block.mark_done(exit_code, elapsed)
