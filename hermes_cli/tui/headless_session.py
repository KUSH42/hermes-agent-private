"""HeadlessSession — background (non-interactive) agent pipeline.

Used when the TUI is not active: CI, scripted automation, or worktree sessions
that run without a terminal. Writes structured JSONL output to disk and provides
the same agent lifecycle API as HermesApp without any Textual widgets.

This module is NOT a test harness. It is the production path for headless runs.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading

from hermes_cli.tui.env import is_truthy_env
import time
from collections import deque
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# SVC3-16: env gate for in-memory buffered writes (default off pending telemetry)
_BUFFERED_OUTPUT = is_truthy_env("HERMES_HEADLESS_BUFFERED_OUTPUT")
_FLUSH_LINES = 64
_FLUSH_INTERVAL_S = 0.5


class OutputJSONLWriter:
    """Append-only output.jsonl writer with ring-buffer rotation. Plain text only (ANSI stripped)."""

    _MAX_ROWS: int = 2000

    def __init__(self, path: Path, max_lines: int = 2000) -> None:
        # L-AL-3: this constructor must be called from a worker thread or the
        # headless-session startup path, not the event loop.
        self._path = path
        self._MAX_ROWS = max_lines  # allow override per-instance
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = open(self._path, "a")  # append-only; creates if absent  # allow-sync-io: long-lived writer, headless only
        self._row_count = 0
        self._ring: deque[str] = deque(maxlen=self._MAX_ROWS)
        # SVC3-16: in-memory buffer (only when HERMES_HEADLESS_BUFFERED_OUTPUT=1)
        self._buf: list[str] = []
        self._last_flush: float = time.monotonic()
        self._rotate_lock = threading.Lock()

    def write(self, text: str, role: str = "assistant") -> None:
        import re as _re
        # Strip ANSI escape sequences
        plain = _re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', text)
        # Strip Rich markup tags (handles [bold], [bold red], [link=x], [#ff0000], etc.)
        plain = _re.sub(r'\[[^\[\]\n]*\]', '', plain)
        entry = {"ts": time.time(), "text": plain, "role": role}
        line = json.dumps(entry) + "\n"
        self._ring.append(line)
        if _BUFFERED_OUTPUT:
            self._buf.append(line)
            now = time.monotonic()
            if len(self._buf) >= _FLUSH_LINES or (now - self._last_flush) >= _FLUSH_INTERVAL_S:
                self._flush_buf()
        else:
            with self._rotate_lock:
                try:
                    self._fp.write(line)
                    self._fp.flush()
                    self._row_count += 1
                    if self._row_count > self._MAX_ROWS:
                        self._rotate_locked()
                except OSError:
                    logger.warning("HeadlessSession: failed to write output.jsonl", exc_info=True)

    def _flush_buf(self) -> None:
        """Flush in-memory buffer to disk (buffered mode only)."""
        if not self._buf:
            return
        lines, self._buf = self._buf, []
        self._last_flush = time.monotonic()
        with self._rotate_lock:
            try:
                self._fp.writelines(lines)  # allow-sync-io: batch write, headless only
                self._row_count += len(lines)
                if self._row_count > self._MAX_ROWS:
                    self._rotate_locked()
            except OSError:
                logger.warning("HeadlessSession: failed to flush output.jsonl buffer", exc_info=True)

    def _rotate_locked(self) -> None:
        """Truncate file and re-write the last _MAX_ROWS lines from the ring.

        SVC4-15: caller MUST hold _rotate_lock before calling. The inner
        acquire(blocking=False) guard is removed — callers are responsible for
        holding the lock to prevent double-rotation near the threshold.
        """
        try:
            self._fp.close()
            with open(self._path, "w") as f:  # allow-sync-io: rotation is infrequent, headless only
                f.writelines(self._ring)
            self._fp = open(self._path, "a")  # allow-sync-io: reopen after rotation
            self._row_count = 0
        except OSError:
            logger.warning("HeadlessSession: failed to rotate output.jsonl", exc_info=True)

    def close(self) -> None:
        if _BUFFERED_OUTPUT:
            self._flush_buf()
        try:
            self._fp.flush()
            self._fp.close()
        except OSError:
            logger.debug("HeadlessSession: failed to close output.jsonl", exc_info=True)

    def load_lines(self) -> list[dict]:
        if not self._path.exists():
            return []
        import itertools as _it
        lines = []
        try:
            with self._path.open() as f:
                raw_lines = list(_it.islice(f, self._MAX_ROWS))  # M-AL-10: streaming read capped at _MAX_ROWS; avoids loading entire file
        except OSError:
            logger.debug("HeadlessSession: failed to read output.jsonl", exc_info=True)
            return []
        for line in raw_lines:
            line = line.strip()
            if not line:
                continue
            try:
                lines.append(json.loads(line))
            except json.JSONDecodeError:  # il-ex-1-exempt: swallow
                pass
        return lines


class HeadlessSession:
    """Runs agent pipeline with no TUI. Writes output to output.jsonl; handles IPC."""

    def __init__(
        self,
        cli: object,
        session_id: str,
        session_dir: Path,
        output_buffer_lines: int = 2000,
    ) -> None:
        self._cli = cli
        self._session_id = session_id
        self._session_dir = Path(session_dir) / session_id
        self._session_dir.mkdir(parents=True, exist_ok=True)
        self._writer = OutputJSONLWriter(
            self._session_dir / "output.jsonl",
            max_lines=output_buffer_lines,
        )
        self._socket_path = str(self._session_dir / "notify.sock")

    def run(self) -> None:
        """Register PID in state.json, then run the CLI agent loop."""
        self._register_pid()
        try:
            self._cli.run()
        finally:
            try:
                self._on_complete()
            finally:
                try:
                    self._writer.close()
                except Exception:  # il-ex-1-exempt: best-effort writer close on shutdown; OS error logged
                    logger.warning("HeadlessSession.run: writer.close failed", exc_info=True)

    def _register_pid(self) -> None:
        state = {
            "id": self._session_id,
            "branch": self._get_branch(),
            "worktree_path": str(self._session_dir),
            "pid": os.getpid(),
            "socket_path": self._socket_path,
            "agent_running": False,
            "last_event": "started",
        }
        state_path = self._session_dir / "state.json"
        state_path.write_text(json.dumps(state, indent=2))

    def _get_branch(self) -> str:
        import subprocess
        try:
            result = subprocess.run(  # allow-sync-io: init-time, one-shot, no event loop running
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True,
                text=True,
                timeout=3,
                cwd=str(self._session_dir),
            )
            return result.stdout.strip()
        except (subprocess.SubprocessError, OSError):  # L-AL-8: narrowed from Exception; only SubprocessError/OSError expected from subprocess.run
            logger.debug("HeadlessSession._get_branch: subprocess failed", exc_info=True)
            return ""

    def _on_complete(self) -> None:
        from hermes_cli.tui.session_manager import SessionIndex, send_notification
        try:
            idx = SessionIndex(self._session_dir.parent / "sessions.json")
            active_id = idx.get_active_id()
        except (OSError, json.JSONDecodeError):
            logger.warning(
                "HeadlessSession._on_complete: failed to read session index",
                exc_info=True,
            )
            return
        except Exception:  # il-ex-1-exempt: unexpected index read failure — log loudly
            logger.exception(
                "HeadlessSession._on_complete: unexpected error reading session index"
            )
            return
        if active_id and active_id != self._session_id:
            try:
                send_notification(
                    str(self._session_dir.parent / active_id / "notify.sock"),
                    {
                        "type": "agent_complete",
                        "session_id": self._session_id,
                        "message": "agent finished",
                    },
                )
            except OSError:
                logger.warning(
                    "HeadlessSession._on_complete: notification send failed",
                    exc_info=True,
                )

    def write_output(self, text: str, role: str = "assistant") -> None:
        self._writer.write(text, role)

    def load_history(self) -> list[dict]:
        return self._writer.load_lines()
