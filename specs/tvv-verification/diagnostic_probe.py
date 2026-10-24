"""Record viewport geometry and app context without changing runtime behavior."""
from __future__ import annotations

import argparse
import asyncio
from contextvars import Context
import json
import logging
from pathlib import Path
import tempfile
import time
import traceback

import pytest
from textual._context import active_app

from hermes_cli.tui.transcript.replay import HistoricalEntry
from tests.tui.test_transcript_frame_continuity import mounted, scenario, write
from tests.tui.test_transcript_panel_integration import settle

_log = logging.getLogger(__name__)


def chain(task):
    current = task.get_coro() if task else None
    result = []
    while current is not None and len(result) < 20:
        result.append(getattr(current, "__qualname__", type(current).__name__))
        current = getattr(current, "cr_await", getattr(current, "gi_yieldfrom", None))
    return result


async def probe(flow, output, temporary):
    events = []
    result = {"flow": flow, "runtime_changed": False,
              "forced": flow == "context-missing"}
    with pytest.MonkeyPatch.context() as patches:
        patches.setenv("TVV_TRACE_DIR", str(output))
        try:
            context_flow = flow.startswith("context")
            async with mounted(temporary, patches, size=(160, 48) if context_flow else (80, 24),
                               effects=context_flow, name=flow) as ctx:
                window, panel = ctx.window, ctx.app._output_panel

                def geometry():
                    def node(widget):
                        descriptor = getattr(widget, "descriptor", {})
                        return dict(kind=type(widget).__name__, identity=id(widget),
                                    entry=descriptor.get("entry_id"), revision=descriptor.get("current_revision"),
                                    y=widget.region.y, height=widget.size.height,
                                    virtual_y=widget.virtual_region.y, display=widget.display)
                    return dict(scroll=panel.scroll_y, maximum=panel.max_scroll_y,
                                virtual=panel.virtual_size.height, follow=panel.scroll_state.value,
                                user_rows=window._user_scroll_rows,
                                children=[node(widget) for widget in panel.children],
                                views=[dict(node(view), segments=len(view.segments),
                                            first=view.segments[0]["segment_seq"] if view.segments else None)
                                       for view in window.views.values()])

                def record(name, **values):
                    events.append(dict(event=name, monotonic=time.monotonic(),
                                       frame=len(ctx.recorder.frames),
                                       active_app=active_app.get(None) is ctx.app,
                                       **values))

                schedule = window.schedule

                def observe_schedule():
                    record("schedule", caller=traceback.format_stack(limit=8))
                    return schedule()

                patches.setattr(window, "schedule", observe_schedule)

                for name in ("_drop", "_mount_ordered", "restore_anchor", "_replace_region"):
                    original = getattr(window, name)

                    async def observe(*args, _name=name, _original=original, **kwargs):
                        record(_name + ":enter", geometry=geometry())
                        try:
                            if (flow == "context-missing" and _name == "_mount_ordered"
                                    and isinstance(args[1], HistoricalEntry)):
                                async def context_free_mount():
                                    record("forced-mount-context")
                                    return await _original(*args, **kwargs)
                                return await Context().run(asyncio.create_task, context_free_mount())
                            return await _original(*args, **kwargs)
                        finally:
                            record(_name + ":exit", geometry=geometry())

                    patches.setattr(window, name, observe)

                compose = HistoricalEntry.compose

                def observe_compose(view):
                    record("compose", entry=view.descriptor["entry_id"],
                           revision=view.descriptor["current_revision"],
                           projection=view.descriptor["metadata"].get("projection_kind"),
                           attached=view.is_attached)
                    yield from compose(view)

                patches.setattr(HistoricalEntry, "compose", observe_compose)
                display = ctx.app._display

                def observe_display(*args, **kwargs):
                    display(*args, **kwargs)
                    record("paint", geometry=geometry())

                patches.setattr(ctx.app, "_display", observe_display)

                async def exercise():
                    if context_flow:
                        await scenario(ctx, "paging")
                        return
                    channel = flow.removeprefix("anchored-")
                    if channel == "reasoning":
                        from tests.tui.test_transcript_panel_integration import produce
                        await produce(ctx, ctx.app.open_reasoning)
                    await write(ctx, channel, "```python\n" + "".join(f"print({i})\n" for i in range(120)))
                    await settle(ctx)
                    panel._scroll_by_user(panel.max_scroll_y - 10, animate=False)
                    await ctx.pilot.pause(.1)
                    visible = ctx.recorder.frames[-1]["rows"]
                    marker = next(row.strip() for row in visible if "print(" in row)
                    expected = next(i for i, row in enumerate(visible) if marker in row)
                    result.update(marker=marker, expected_row=expected,
                                  starting_follow=panel.scroll_state.value,
                                  start_frame=len(ctx.recorder.frames))
                    record("reader-start", geometry=geometry())
                    for number in range(120, 128):
                        await write(ctx, channel, f"print({number})\n")
                    result["bad_frames"] = [dict(frame=f["frame"], rows=[i for i, row in enumerate(f["rows"]) if marker in row])
                                            for f in ctx.recorder.frames[result["start_frame"]:]
                                            if [i for i, row in enumerate(f["rows"]) if marker in row] != [expected]]

                task = asyncio.create_task(exercise())
                done, _ = await asyncio.wait({task}, timeout=12)
                if not done:
                    result.update(timeout=True, phase=ctx.recorder.phase,
                                  exercise=chain(task), window=chain(window.task))
                    task.cancel()
                    # The probe records cancellation as evidence; runtime tasks keep their own cleanup.
                    await asyncio.gather(task, return_exceptions=True)
                else:
                    await task
                    result["completed"] = True
        except Exception as error:
            _log.exception("Diagnostic flow failed")
            result.update(error=type(error).__name__, traceback=traceback.format_exc())
        finally:
            output.joinpath(flow + ".events.json").write_text(json.dumps(events, indent=2) + "\n")
            output.joinpath(flow + ".result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "traceback"}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flow", choices=("anchored-assistant", "anchored-reasoning", "context", "context-missing"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="tvv-diagnostic-") as temporary:
        asyncio.run(probe(args.flow, args.output, Path(temporary)))
