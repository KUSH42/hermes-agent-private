"""Record real CLI callbacks without invoking a tool runtime or provider."""
import asyncio
from dataclasses import asdict
import json
import logging
import os
from pathlib import Path
import tempfile
from unittest.mock import MagicMock, patch

_probe_home = tempfile.TemporaryDirectory(prefix="hermes-boundary-")
os.environ["HERMES_HOME"] = _probe_home.name
os.environ["HERMES_DETERMINISTIC"] = "1"
for key in list(os.environ):
    if key.endswith(("_API_KEY", "_TOKEN", "_SECRET", "_PASSWORD",
                     "_CREDENTIALS", "_ACCESS_KEY", "_PRIVATE_KEY")):
        os.environ.pop(key)
logging.basicConfig(level=logging.CRITICAL)

import cli as cli_module
from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.body_renderers import pick_renderer
from hermes_cli.tui.tool_payload import ToolPayload
from tools.file_operations import ReadResult, SearchMatch, SearchResult

OUT = Path(__file__).parent
READ = json.dumps(ReadResult(
    content="1|def sample():\n2|    return 1", total_lines=2, file_size=27,
).to_dict(), ensure_ascii=False)
TRUNCATED = json.dumps(SearchResult(
    matches=[SearchMatch(path="sample.py", line_number=1, content="needle")],
    total_count=55, truncated=True,
).to_dict(), ensure_ascii=False) + (
    "\n\n[Hint: Results truncated. Use offset=50 to see more, or narrow "
    "with a more specific pattern or file_glob.]"
)
CASES = [
    ("read-normal", "read_file", {"path": "/synthetic/sample.py"}, READ, "normal", True),
    ("read-verbose", "read_file", {"path": "/synthetic/sample.py"}, READ, "verbose", True),
    ("truncated", "search_files", {"pattern": "needle", "offset": 0, "limit": 50}, TRUNCATED, "normal", True),
    ("files", "search_files", {"pattern": "needle", "output_mode": "files"},
     json.dumps(SearchResult(files=["sample.py"], total_count=1).to_dict()), "normal", True),
    ("count", "search_files", {"pattern": "needle", "output_mode": "count"},
     json.dumps(SearchResult(counts={"sample.py": 2}, total_count=2).to_dict()), "normal", True),
    ("empty", "search_files", {"pattern": "absent"},
     json.dumps(SearchResult().to_dict()), "normal", True),
    # Exercise the separate static preview gate without claiming a normal start.
    ("read-static-preview", "read_file", {"path": "/synthetic/sample.py"}, READ, "verbose", False),
]


def callback_cli(mode):
    inst = cli_module.HermesCLI.__new__(cli_module.HermesCLI)
    inst._pending_edit_snapshots = {}
    inst._pending_gen_index = {}
    inst._stream_start_times = {}
    inst._active_stream_tool_ids = set()
    inst._pending_patch_paths = {}
    inst._stream_callback_tokens = {}
    inst._stream_lines_emitted = {}
    inst.tool_progress_mode = mode
    inst._code_highlight_enabled = True
    return inst


async def pause(pilot):
    for _ in range(3):
        await pilot.pause()


def visible_text(app, widget):
    region = widget.region.intersection(app.screen.region)
    strips = app.screen._compositor.render_strips()
    return [strip.crop(region.x, region.right).text.rstrip()
            for strip in strips[region.y:region.bottom]]


async def run_case(case):
    label, tool, args, raw, mode, started = case
    cfg = {"display": {"layout": "v1", "tool_visible_cap": 30,
                       "tool_line_byte_cap": 2000},
           "tui": {"json": {"collapse_threshold": 200}}}
    metadata = MagicMock(config=cfg, _cfg=cfg, model="synthetic",
                         provider="synthetic", session_id="synthetic", session_db=None)
    app = HermesApp(cli=metadata)
    inst = callback_cli(mode)
    completions = []
    previews = []
    original_complete = app.complete_tool_call
    from agent.display import render_read_file_preview
    original_preview = render_read_file_preview

    def record_complete(*a, **kw):
        completions.append({"callback_args": a, "result_lines": kw.get("result_lines"),
                            "summary": asdict(kw["summary"]), "is_error": kw["is_error"]})
        return original_complete(*a, **kw)

    def record_preview(*a, **kw):
        lines = []
        target = kw["print_fn"]

        def record_line(line):
            lines.append(line)
            target(line)

        result = original_preview(*a, **dict(kw, print_fn=record_line))
        previews.append({"path": a[0], "generated_lines": lines,
                         "mount_method_exists": hasattr(app, "mount_tool_block")})
        return result

    app.complete_tool_call = record_complete
    with patch.object(cli_module, "_hermes_app", app), \
         patch("agent.display.capture_local_edit_snapshot", return_value=None), \
         patch("agent.display.render_read_file_preview", side_effect=record_preview):
        async with app.run_test(size=(100, 40)) as pilot:
            await pause(pilot)
            app.motion.set_reduced_motion(True)
            app.agent_running = True
            tid = "synthetic-" + label
            if started:
                await asyncio.to_thread(inst._on_tool_start, tid, tool, args)
                await pause(pilot)
            await asyncio.to_thread(inst._on_tool_complete, tid, tool, args, raw)
            await pause(pilot)
            record = {"case": label, "mode": mode, "highlight": True,
                      "start_callback": started, "completion": completions,
                      "static_previews": previews}
            if started:
                view = app.tools.history_by_id(tid)[-1]
                panel = view.panel
                body = panel._body_pane
                panel.scroll_visible(animate=False)
                await pause(pilot)
                output_raw = getattr(view.block, "_renderer_output_raw", None)
                if output_raw is None:
                    output_raw = "\n".join(getattr(view.block, "_all_plain", []))
                payload = ToolPayload(tool, view.category, args, None, output_raw)
                selected = pick_renderer(view.kind, payload, phase=view.state,
                                         density=view.density)
                record.update({
                    "phase": view.state.value, "kind": asdict(view.kind),
                    "density": view.density.value, "classifier_input": output_raw,
                    "selected_renderer": selected.__name__,
                    "mounted_renderer": type(body._renderer).__name__,
                    "body_widgets": [type(w).__name__ for w in body.walk_children()],
                    "body_visible": body.display,
                    "body_region": str(body.region),
                    "visible_body_text": visible_text(app, body),
                    "screen_text": visible_text(app, app.screen),
                })
            else:
                record["screen_text"] = visible_text(app, app.screen)
            svg = app.export_screenshot()
            lines = [line if line.strip() else "" for line in svg.splitlines()]
            (OUT / (label + ".svg")).write_text("\n".join(lines) + "\n")
            return record


async def main():
    records = []
    for case in CASES:
        record = await run_case(case)
        records.append(record)
        print(json.dumps({key: record.get(key) for key in (
            "case", "phase", "kind", "selected_renderer", "mounted_renderer",
            "visible_body_text", "static_previews")}, default=str))
    (OUT / "traces.json").write_text(json.dumps(records, indent=2, default=str) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
