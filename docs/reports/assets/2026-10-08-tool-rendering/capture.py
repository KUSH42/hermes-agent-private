"""Replay the assessment fixtures without a tool runtime or provider."""
import asyncio
import json
import logging
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

_assessment_home = tempfile.TemporaryDirectory(prefix="hermes-assessment-")
os.environ["HERMES_HOME"] = _assessment_home.name
os.environ["HERMES_DETERMINISTIC"] = "1"
for key in list(os.environ):
    if key.endswith(("_API_KEY", "_TOKEN", "_SECRET", "_PASSWORD")):
        os.environ.pop(key)
logging.basicConfig(level=logging.CRITICAL)

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.body_renderers._frame import BodyFrame
from hermes_cli.tui.tool_category import spec_for
from hermes_cli.tui.tool_result_parse import (
    ParseContext, ToolComplete, ToolStart, parse,
)

OUT = Path(__file__).parent
READ = json.dumps({
    "content": "1|def sample():\n2|    return 1", "total_lines": 2,
    "file_size": 27, "truncated": False, "is_binary": False,
    "is_image": False,
})
SEARCH = json.dumps({
    "total_count": 55,
    "matches": [{"path": "sample.py", "line": 1, "content": "needle"}],
    "truncated": True,
}) + (
    "\n\n[Hint: Results truncated. Use offset=50 to see more, or narrow "
    "with a more specific pattern or file_glob.]"
)
CASES = [
    ("file", "read_file", {"path": "sample.py"}, READ, False),
    ("search", "search_files", {"pattern": "needle"}, SEARCH, False),
    ("json", "example_json", {}, json.dumps({"alpha": 1, "beta": [2, 3]}), False),
    ("shell", "terminal", {"command": "printf ready"}, "ready", False),
    ("diff", "terminal", {"command": "git diff"},
     "--- a/sample.py\n+++ b/sample.py\n@@ -1 +1 @@\n-old\n+new", False),
    ("fallback", "example_text", {}, "plain synthetic text", False),
    ("empty", "search_files", {"pattern": "absent"}, '{"total_count": 0}', False),
    ("error", "terminal", {"command": "missing-command"}, "command not found", True),
]


async def pause(pilot):
    for _ in range(3):
        await pilot.pause()


def save_capture(app, filename):
    svg = app.export_screenshot()
    lines = [line if line.strip() else "" for line in svg.splitlines()]
    (OUT / filename).write_text("\n".join(lines) + "\n")


async def capture(size, name, ascii_mode=False):
    os.environ["HERMES_NO_UNICODE"] = "1" if ascii_mode else "0"
    cfg = {
        "display": {"layout": "v1", "tool_visible_cap": 30,
                    "tool_line_byte_cap": 2000},
        "tui": {"json": {"collapse_threshold": 200}},
    }
    cli = MagicMock(config=cfg, _cfg=cfg, model="synthetic",
                    provider="synthetic", session_id="synthetic", session_db=None)
    app = HermesApp(cli=cli)
    async with app.run_test(size=size) as pilot:
        await pause(pilot)
        app.motion.set_reduced_motion(True)
        app.agent_running = True
        for label, tool, args, raw, error in CASES:
            tid = "synthetic-" + label
            app.tools.start_tool_call(tid, tool, args)
            await pause(pilot)
            live = label in ("shell", "diff")
            if live:
                for line in raw.splitlines():
                    app.tools.append_tool_output(tid, line)
                await pause(pilot)
                if label == "shell" and name == "wide":
                    save_capture(app, "live-shell.svg")
            summary = parse(ParseContext(
                ToolComplete(tool, raw, is_error=error),
                ToolStart(tool, args, cwd="/synthetic"), spec_for(tool),
            ))
            app.tools.complete_tool_call(
                tid, tool, args, raw, is_error=error, summary=summary,
                result_lines=None if live else raw.splitlines(), duration="10ms",
            )
            await pause(pilot)
            view = app.tools.history_by_id(tid)[-1]
            panel = view.panel
            renderer = getattr(getattr(panel, "_body_pane", None), "_renderer", None)
            frames = list(panel.query(BodyFrame))
            print(json.dumps({
                "capture": name, "case": label, "phase": view.state.value,
                "kind": getattr(getattr(view, "kind", None), "kind", None),
                "density": view.density.value,
                "renderer": type(renderer).__name__ if renderer else None,
                "frame_body_types": [type(frame._body).__name__ for frame in frames],
            }, default=str))
        save_capture(app, name + ".svg")
        app.query_one("#output-panel").scroll_home(animate=False)
        await pause(pilot)
        save_capture(app, name + "-top.svg")
        if name == "wide":
            app.tools.start_tool_call("synthetic-cancel", "terminal", {})
            await pause(pilot)
            app.tools.append_tool_output("synthetic-cancel", "partial synthetic output")
            await pause(pilot)
            app.tools.cancel_tool_call(tool_call_id="synthetic-cancel")
            await pause(pilot)
            view = app.tools.history_by_id("synthetic-cancel")[-1]
            print("cancel", view.state.value, "kind", view.kind,
                  "density", view.density.value)
            save_capture(app, "cancel.svg")
            app.tools.start_tool_call("synthetic-approval", "write_file", {
                "path": "sample.py", "content": "proposed synthetic content\n",
            })
            await pause(pilot)
            app.tools.mark_awaiting_user_input("synthetic-approval", True)
            await pause(pilot)
            view = app.tools.live_by_id("synthetic-approval")
            print("approval", view.state.value, "awaiting", view.awaiting_user_input,
                  "previewable", view.previewable_renderer)
            save_capture(app, "approval-pending.svg")
            app.tools.mark_tool_denied("synthetic-approval")
            print("denial", view.denied, view.awaiting_user_input)
            app.tools.cancel_tool_call(tool_call_id="synthetic-approval")


if __name__ == "__main__":
    asyncio.run(capture((100, 40), "wide"))
    asyncio.run(capture((40, 24), "narrow-ascii", ascii_mode=True))
