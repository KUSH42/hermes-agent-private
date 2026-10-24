"""Replay synthetic overflow, wheel anchoring, rejoin, and resize in Textual."""
from __future__ import annotations

import argparse
import asyncio
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

from tests.tui.test_transcript_frame_continuity import FrameRecorder
from tests.tui.test_transcript_panel_integration import produce
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store
from tools.tui_audit.tmux_driver import TmuxDriver


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def child(directory, *, cols=80, rows=24, effects=False):
    logging.basicConfig(filename=directory / "child.log", level=logging.WARNING)
    os.environ["HERMES_TYPEWRITER"] = "0"
    os.environ["HERMES_REDUCED_MOTION"] = "0" if effects else "1"
    os.environ["TVV_TRACE_DIR"] = str(directory)
    with tempfile.TemporaryDirectory(prefix="tvv-terminal-") as temporary:
        db, store = make_store(Path(temporary))
        app = make_app(db, store.session_id)

        async def command(expected):
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                path = directory / "command.json"
                if path.exists() and json.loads(path.read_text(encoding="utf-8")) == expected:
                    return
                await asyncio.sleep(.02)
            raise TimeoutError("Synthetic terminal command did not arrive")

        async def probe():
            recorder = None
            try:
                await ready(app)
                ctx = SimpleNamespace(app=app, service=app._svc_transcript,
                                      window=app._output_panel.history_window)
                await produce(ctx, app.echo_user_message, "Synthetic terminal viewport check")
                app.agent_running = True
                recorder = FrameRecorder(ctx, "terminal")
                await produce(ctx, app.write_output, "```python\n")
                recorder.phase = "overflow"
                for index in range(100):
                    await produce(ctx, app.write_output, f"print({index})\n")
                    await asyncio.sleep(.02)
                await asyncio.sleep(.3)
                panel = app._output_panel
                panel.focus(scroll_visible=False)
                save(directory / "ready.json", dict(
                    executable=sys.executable.replace(str(Path.home()), "<HOME>"),
                    app_module="hermes_cli/tui/app.py", python=platform.python_version(),
                    linux=platform.platform(), textual=importlib.metadata.version("textual"),
                    term=os.environ["TERM"], size=list(app.size),
                    source="synthetic provider; direct supported app entry points",
                    typewriter=False, effects=effects,
                ))
                await command("grow")
                anchor = ctx.window.capture_anchor()
                before = dict(scroll=panel.scroll_y, follow=panel.scroll_state.value,
                              anchor=vars(anchor) if anchor else None)
                visible = recorder.frames[-1]["rows"]
                markers = [row.strip() for row in visible if "print(" in row]
                marker = markers[min(2, len(markers) - 1)]
                expected_row = next(i for i, row in enumerate(visible) if marker in row)
                start_frame = len(recorder.frames)
                assert before["follow"] == "anchored"
                recorder.phase = "anchored-growth"
                for index in range(100, 108):
                    await produce(ctx, app.write_output, f"print({index})\n")
                    await asyncio.sleep(.08)
                bad_frames = [frame["frame"] for frame in recorder.frames[start_frame:]
                              if [i for i, row in enumerate(frame["rows"]) if marker in row] != [expected_row]]
                assert recorder.frames[start_frame:] and not bad_frames, (marker, expected_row, bad_frames)
                recorder.phase = "resize-anchored"
                recorder.watch_marker(marker, expected_row)
                start_resize = len(recorder.frames)
                recorder.expect_resize((90, 28))
                save(directory / "grown.json", dict(before=before, scroll=panel.scroll_y,
                    follow=panel.scroll_state.value, maximum=panel.max_scroll_y,
                    marker=marker, expected_row=expected_row, bad_frames=bad_frames))
                await command("anchored-resized")
                async with asyncio.timeout(5):
                    await recorder.resize_painted.wait()
                    # A resized paint can precede the reconcile that restores its anchor.
                    while True:
                        events = [event for event in recorder.events
                                  if event["phase"] == "resize-anchored"]
                        delivered = max(event["sequence"] for event in events
                                        if event["kind"] == "resize-delivery")
                        started = [event["sequence"] for event in events
                                   if event["kind"] == "reconcile-begin"
                                   and event["sequence"] > delivered]
                        ended = [event["sequence"] for event in events
                                 if event["kind"] == "reconcile-end"]
                        if started and ended and max(ended) > max(started):
                            break
                        await asyncio.sleep(.02)
                anchored_frames = recorder.frames[start_resize:]
                assert anchored_frames
                assert panel.scroll_state.value == "anchored"
                assert all([i for i, row in enumerate(frame["rows"]) if marker in row] == [expected_row]
                           for frame in anchored_frames)
                recorder.assert_resize_trace("resize-anchored")
                recorder.markers.clear()
                recorder.phase = "terminal-rejoin"
                save(directory / "anchored-resized.json", dict(size=list(app.size),
                    follow=panel.scroll_state.value, marker=marker, expected_row=expected_row,
                    frames=len(anchored_frames)))
                await command("rejoin")
                await asyncio.sleep(.3)
                assert panel.scroll_state.value == "pinned" and ctx.window.at_live_edge
                assert panel.scroll_y == panel.max_scroll_y
                recorder.phase = "resize-pinned"
                recorder.expect_resize((100, 32))
                save(directory / "rejoined.json", dict(follow=panel.scroll_state.value,
                    scroll=panel.scroll_y, maximum=panel.max_scroll_y))
                await command("resized")
                await asyncio.wait_for(recorder.resize_painted.wait(), 5)
                recorder.assert_resize_trace("resize-pinned")
                assert panel.scroll_state.value == "pinned" and ctx.window.at_live_edge
                assert panel.scroll_y == panel.max_scroll_y
                recorder.phase = "resize-return"
                recorder.expect_resize((cols, rows))
                save(directory / "resized.json", dict(size=list(app.size), scroll=panel.scroll_y,
                    maximum=panel.max_scroll_y, follow=panel.scroll_state.value))
                await command("restored")
                await asyncio.wait_for(recorder.resize_painted.wait(), 5)
                assert panel.scroll_state.value == "pinned" and ctx.window.at_live_edge
                assert panel.scroll_y == panel.max_scroll_y
                save(directory / "restored.json", dict(size=list(app.size), scroll=panel.scroll_y,
                    maximum=panel.max_scroll_y, follow=panel.scroll_state.value))
                await command("finish")
                source_id = next(key for key, value in ctx.service._sources.items()
                                 if value["source_type"] == "assistant")
                await produce(ctx, app.write_output, "```\n")
                await produce(ctx, app.flush_output)
                await asyncio.sleep(.3)
                retained = await asyncio.to_thread(ctx.service.store.read_source,
                    source_id, 0, ctx.service.policy.read_page_bytes)
                text = "".join(row["text"] for row in retained.records)
                exact_source = all(text.count(f"print({index})\n") == 1 for index in range(108))
                assert exact_source
                assert panel.scroll_state.value == "pinned" and panel.scroll_y == panel.max_scroll_y
                save(directory / "result.json", dict(
                    exact_source=exact_source, anchored_frames_passed=not bad_frames,
                    follow=panel.scroll_state.value, scroll=panel.scroll_y,
                    maximum=panel.max_scroll_y, size=list(app.size), paints=len(recorder.frames),
                    events=len(recorder.events), anchored_resize_passed=True, pinned_resize_passed=True,
                    initial_size=[cols, rows], effects=effects))
                await command("exit")
            except Exception:
                logging.exception("Synthetic terminal acceptance failed")
                raise
            finally:
                if recorder is not None:
                    recorder.close()
                app.exit()

        app._startup_fn = lambda: app.call_from_thread(app.run_worker, probe())
        try:
            with patch("hermes_cli.tui.widgets._stream_effect._stream_effect_cfg",
                       return_value={"stream_effect": "flash" if effects else "none"}):
                app.run()
        finally:
            db.close()
            save(directory / "child-cleanup.json", dict(database_closed=True))


def parent(directory, *, cols=80, rows=24, effects=False):
    directory.mkdir(parents=True, exist_ok=True)
    executable = Path(sys.executable).absolute()
    script = Path(__file__).absolute()
    root = script.parents[2]
    invocation = " ".join(shlex.quote(str(value)) for value in (
        executable, script, "--child", "--output", directory.absolute(),
        "--cols", cols, "--rows", rows, *(["--effects"] if effects else [])))
    invocation = "env TERM=xterm-256color PYTHONPATH=" + shlex.quote(str(root)) + " " + invocation
    with TmuxDriver(invocation, cols=cols, rows=rows) as driver:
        subprocess.run(["tmux", "pipe-pane", "-O", "-t", driver.session,
                        "cat > " + shlex.quote(str(directory.absolute() / "terminal.bytes"))], check=True)
        assert driver.wait_for(lambda _screen: (directory / "ready.json").exists(), timeout=15)
        save(directory / "ready-screen.json", driver.capture())
        for _ in range(6):
            driver.send_keys("\x1b[<64;40;8M", literal=True)
        time.sleep(.3)
        save(directory / "command.json", "grow")
        assert driver.wait_for(lambda _screen: (directory / "grown.json").exists(), timeout=10)
        save(directory / "anchored-screen.json", driver.capture())
        driver.resize(90, 28)
        save(directory / "command.json", "anchored-resized")
        assert driver.wait_for(lambda _screen: (directory / "anchored-resized.json").exists(), timeout=5)
        save(directory / "anchored-resized-screen.json", driver.capture())
        driver.send_keys("End")
        save(directory / "command.json", "rejoin")
        assert driver.wait_for(lambda _screen: (directory / "rejoined.json").exists(), timeout=5)
        driver.resize(100, 32)
        save(directory / "command.json", "resized")
        assert driver.wait_for(lambda _screen: (directory / "resized.json").exists(), timeout=5)
        driver.resize(cols, rows)
        save(directory / "command.json", "restored")
        assert driver.wait_for(lambda screen: (directory / "restored.json").exists()
                               and screen.count("print(107)") == 1, timeout=5)
        save(directory / "rejoined-screen.json", driver.capture())
        save(directory / "command.json", "finish")
        assert driver.wait_for(lambda _screen: (directory / "result.json").exists(), timeout=10)
        save(directory / "command.json", "exit")
        deadline = time.monotonic() + 10
        while not (directory / "child-cleanup.json").exists() and time.monotonic() < deadline:
            time.sleep(.05)
        assert (directory / "child-cleanup.json").exists()
    save(directory / "cleanup.json", dict(session_removed=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cols", type=int, default=80)
    parser.add_argument("--rows", type=int, default=24)
    parser.add_argument("--effects", action="store_true")
    arguments = parser.parse_args()
    (child if arguments.child else parent)(arguments.output, cols=arguments.cols,
                                          rows=arguments.rows, effects=arguments.effects)
