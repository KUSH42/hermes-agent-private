"""Observe native app, screen, and archive-pane resize delivery."""
from __future__ import annotations

import asyncio
import errno
import fcntl
import json
import logging
import os
from pathlib import Path
import pty
import select
import signal
import struct
import sys
import tempfile
import termios
import time

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "specs/session-presentation-verification/rendering"))
from run import hashes, limits, timestamp
from pty_probe import save


def child(out, skin):
    from tests.tui.test_transcript_rollout import make_app, ready
    from tests.tui.test_transcript_store import batch, make_store

    resources, boundary = limits()
    assert os.isatty(0) and os.isatty(1)
    logging.basicConfig(filename=out / "child.log", level=logging.WARNING)
    with tempfile.TemporaryDirectory() as directory:
        db, store = make_store(Path(directory))
        store.append_batch("synthetic-capture", 1, batch("Synthetic resize source\n" * 80))
        app = make_app(db, store.session_id, skin)

        async def probe():
            try:
                await ready(app)
                panel = app._output_panel
                initial = tuple(app.size)
                observations = []
                for index, target in enumerate(((100, 32), initial)):
                    previous = tuple(panel.size)
                    save(out / "state.json", dict(step=index, target=target))
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        if (tuple(app.size) == target and tuple(app.screen.size) == target
                                and tuple(panel.size) != previous
                                and panel._last_resize_geom == tuple(panel.size)
                                and app._pending_resize is None
                                and app._app_resize_timer is None):
                            break
                        await asyncio.sleep(0.01)
                    else:
                        raise AssertionError("Native pane resize did not settle")
                    painted = asyncio.Event()
                    app.call_after_refresh(painted.set)
                    await asyncio.wait_for(painted.wait(), 5)
                    observations.append(dict(app=list(app.size), screen=list(app.screen.size),
                        pane=list(panel.size), delivered=list(panel._last_resize_geom)))
                save(out / "result.json", dict(passed=True, at=timestamp(), skin=skin,
                    initial=initial, observations=observations, resources=resources,
                    memory_events=(boundary / "memory.events").read_text(encoding="utf-8"),
                    source_hashes=hashes(("hermes_cli/tui/app.py",))))
                app.exit()
            except Exception:
                logging.exception("Native resize probe failed")
                save(out / "failure.json", dict(failed=True, at=timestamp()))
                app.exit(1)

        app.call_after_refresh(lambda: app.run_worker(probe(), group="resize-probe"))
        try:
            app.run()
            return int(bool(app.return_code))
        finally:
            db.close()


def parent(out):
    resources, _boundary = limits()
    out.mkdir(exist_ok=False)
    results = []
    for width, height in ((80, 24), (160, 48)):
        for skin in ("default", "mono"):
            case = out / f"{width}x{height}-{skin}"
            case.mkdir()
            pid, master = pty.fork()
            if pid == 0:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
                env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "LC_ALL") if key in os.environ}
                env.update(TERM="xterm-256color", PYTHONPATH=str(REPO),
                    HERMES_REDUCED_MOTION="1", HERMES_TYPEWRITER="0",
                    HERMES_HOME=str(case / "home"), HERMES_CLIPBOARD="0", TIRITH_ENABLED="false")
                python = str(REPO / "venv/bin/python")
                os.execve(python, [python, str(Path(__file__).resolve()), "--child", str(case), skin], env)
            raw = bytearray()
            reaped = False

            def pump():
                if select.select([master], [], [], 0.05)[0]:
                    try:
                        raw.extend(os.read(master, 65536))
                    except OSError as error:
                        if error.errno != errno.EIO:
                            raise
                        # Linux returns EIO when the PTY child closes its terminal.

            try:
                for index in range(2):
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline:
                        pump()
                        assert not (case / "failure.json").exists(), "Child resize check failed"
                        state_path = case / "state.json"
                        if state_path.exists():
                            state = json.loads(state_path.read_text(encoding="utf-8"))
                            if state["step"] == index:
                                break
                    else:
                        raise AssertionError("Native resize phase did not arrive")
                    target_width, target_height = state["target"]
                    fcntl.ioctl(master, termios.TIOCSWINSZ,
                                struct.pack("HHHH", target_height, target_width, 0, 0))
                    os.kill(pid, signal.SIGWINCH)
                deadline = time.monotonic() + 30
                while not (case / "result.json").exists() and time.monotonic() < deadline:
                    pump()
                    assert not (case / "failure.json").exists(), "Child resize check failed"
                result = json.loads((case / "result.json").read_text(encoding="utf-8"))
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    stopped, status = os.waitpid(pid, os.WNOHANG)
                    if stopped:
                        reaped = True
                        assert os.waitstatus_to_exitcode(status) == 0, status
                        break
                    pump()
                else:
                    raise AssertionError("Native resize child did not exit")
                results.append(result)
                print(f"{width}x{height} {skin}: passed", flush=True)
            finally:
                if not reaped and os.waitpid(pid, os.WNOHANG)[0] == 0:
                    os.kill(pid, signal.SIGTERM)
                    os.waitpid(pid, 0)
                os.close(master)
                (case / "terminal.bin").write_bytes(raw)
    save(out / "matrix.json", dict(passed=len(results) == 4, at=timestamp(),
        resources=resources, cases=results))


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        sys.exit(child(Path(sys.argv[2]), sys.argv[3]))
    parent(Path(sys.argv[1]).resolve())
