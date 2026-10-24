"""Exercise real TTE cancellation and Textual restoration in two PTY sizes."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import gzip
import json
import os
from pathlib import Path
import platform
import pty
import select
import struct
import subprocess
import sys
import termios
import threading
import time
from unittest.mock import patch


def stamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def child(result_path):
    from textual.app import App
    from textual.widgets import Input, Static
    from terminaltexteffects.engine.terminal import Terminal
    from hermes_cli.tui.services.io import IOService

    class Probe(App):
        def __init__(self):
            super().__init__()
            self._suspend_busy = False
            self._suspend_lock = asyncio.Lock()
            self._svc_io = IOService(self)
            self.suspended = False
            self.resumes = 0
            self.mode = "normal"
            self.frame = threading.Event()
            self.rows = []
            self.late_writes = 0

        def compose(self):
            yield Static("TTE restoration probe")
            yield Input(id="input")

        @contextmanager
        def suspend(self):
            self.suspended = True
            with super().suspend():
                yield
            self.suspended = False
            self.resumes += 1

        def on_mount(self):
            self.workflow = asyncio.create_task(self.cycles())
            self.workflow.add_done_callback(self.cycle_done)

        def cycle_done(self, task):
            try:
                task.result()
            except Exception:
                import logging
                logging.getLogger(__name__).exception("terminal probe cycle failed")
                self.exit(return_code=1)

        async def cycles(self):
            original_print = Terminal.print

            def tracked_print(terminal, frame):
                if not self.suspended:
                    self.late_writes += 1
                self.frame.set()
                if self.mode == "failure":
                    raise RuntimeError("synthetic terminal write failure")
                return original_print(terminal, frame)

            with patch.object(Terminal, "print", tracked_print):
                for cycle in range(2):
                    for mode in ("cancel", "normal", "failure"):
                        self.mode = mode
                        self.frame.clear()
                        before = self.resumes
                        task = asyncio.create_task(self._svc_io.play_effects_async(
                            "print", "Probe", {"_frame_rate": 120},
                        ))
                        assert await asyncio.to_thread(self.frame.wait, 5)
                        started = time.monotonic()
                        if mode == "cancel":
                            for _ in range(3):
                                task.cancel()
                                await asyncio.sleep(0)
                            try:
                                await task
                            except asyncio.CancelledError:
                                # Cancellation is expected after restoration.
                                outcome = "cancelled"
                            else:
                                raise AssertionError("cancellation did not propagate")
                        else:
                            outcome = await task
                            assert outcome is (mode == "normal")
                        elapsed_ms = (time.monotonic() - started) * 1000
                        assert self.resumes == before + 1
                        assert not self._suspend_busy and not self._suspend_lock.locked()
                        self.rows.append({"cycle": cycle, "mode": mode, "outcome": outcome,
                                          "restoration_ms": elapsed_ms, "resumes": 1,
                                          "timestamp": stamp()})
            assert self.late_writes == 0
            self.query_one(Input).focus()
            self.query_one(Static).update("Restored: enter x")
            result_path.write_text(json.dumps({"ready_input": True, "rows": self.rows}))

        def on_input_changed(self, event):
            if event.value == "x":
                result_path.write_text(json.dumps({"ready_input": False, "input_restored": True,
                                                  "late_writes": self.late_writes, "rows": self.rows}))
                self.exit()

    Probe().run()


def controller(output):
    records = []
    for columns, rows in ((80, 24), (160, 48)):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        before = termios.tcgetattr(slave)
        state_path = output.with_name(f"tte-terminal-{columns}x{rows}.json")
        if state_path.exists():
            raise RuntimeError(f"Use a fresh result path: {state_path}")
        environment = {**os.environ, "TERM": "xterm-256color", "COLUMNS": str(columns), "LINES": str(rows)}
        process = subprocess.Popen([sys.executable, __file__, "--child", str(state_path)],
                                   stdin=slave, stdout=slave, stderr=slave, env=environment)
        data = bytearray()
        sent = False
        deadline = time.monotonic() + 30
        try:
            while process.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError("terminal probe exceeded 30 seconds")
                readable, _, _ = select.select([master], [], [], .02)
                if readable:
                    data.extend(os.read(master, 65536))
                if not sent and state_path.exists() and json.loads(state_path.read_text()).get("ready_input"):
                    os.write(master, b"x")
                    sent = True
            while select.select([master], [], [], 0)[0]:
                data.extend(os.read(master, 65536))
            assert process.returncode == 0
            state = json.loads(state_path.read_text())
            state.update({"size": [columns, rows], "terminal": "xterm-256color",
                          "termios_restored": termios.tcgetattr(slave) == before,
                          "cursor_show_emitted": b"\x1b[?25h" in data})
            assert state["input_restored"] and state["termios_restored"] and state["cursor_show_emitted"]
            records.append(state)
            state_path.unlink()
        finally:
            sanitized = data.decode("utf-8", errors="replace").replace(str(Path.cwd()), "<repo>").replace(str(Path.home()), "<home>")
            output.with_name(f"tte-terminal-{columns}x{rows}.ansi.gz").write_bytes(
                gzip.compress(sanitized.encode("utf-8"), mtime=0),
            )
            if process.poll() is None:
                process.kill()
            process.wait()
            os.close(master)
            os.close(slave)
    result = {"timestamp": stamp(), "python": platform.python_version(), "os": platform.system(),
              "passed": True, "records": records}
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.child:
        child(args.child)
    else:
        controller(args.output)
