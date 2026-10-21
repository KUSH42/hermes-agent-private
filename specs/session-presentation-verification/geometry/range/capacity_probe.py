"""Observe one approved capacity-removal case without changing its schedule."""
from contextlib import contextmanager
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time
import traceback
from unittest.mock import patch

import pytest


BOUNDARY_FILE = "capacity-removal.json"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    recorder_type = item.module.FrameRecorder
    install = recorder_type._install_hooks

    def observed_install(recorder):
        install(recorder)
        ctx = recorder.ctx
        panel, app = ctx.app._output_panel, ctx.app
        compositor = panel.screen._compositor
        records = []
        active = False
        paints_after_clear = 0
        clear_count = 0

        def stack():
            root = Path.cwd()
            return [dict(file=str(Path(frame.filename).relative_to(root))
                         if Path(frame.filename).is_relative_to(root)
                         else Path(frame.filename).name,
                         line=frame.lineno, function=frame.name)
                    for frame in traceback.StackSummary.extract(
                        traceback.walk_stack(sys._getframe(1)), limit=14,
                        lookup_lines=False)]

        def controls():
            return [widget for widget in panel.children
                    if type(widget).__name__ == "CapacityStatus"]

        def geometry(mapping, widget):
            value = mapping.get(widget) if mapping is not None else None
            return None if value is None else dict(
                region=list(value.region), clip=list(value.clip),
                virtual=list(value.virtual_size), container=list(value.container_size))

        def record(kind, **detail):
            widgets = [panel, *controls()]
            for view in ctx.window.views.values():
                widgets.append(view)
                widgets.extend(child for child in view.children
                               if getattr(child, "_history_segment", None) is not None)
            records.append(dict(
                sequence=len(records), kind=kind, monotonic=time.monotonic(),
                frame=len(recorder.frames), phase=recorder.phase,
                batch=app._batch_count, scroll=panel.scroll_y,
                maximum=panel.max_scroll_y, virtual=panel.virtual_size.height,
                layout_required=panel.screen._layout_required,
                scroll_required=panel.screen._scroll_required,
                notices=[dict(identity=id(widget), display=widget.display)
                         for widget in controls()],
                maps=[dict(identity=id(widget), kind=type(widget).__name__,
                           display=widget.display,
                           full=geometry(compositor._full_map, widget),
                           visible=geometry(compositor._visible_map, widget))
                      for widget in widgets], **detail))

        def wrap(owner, name, callback):
            recorder.hooks.enter_context(patch.object(owner, name, callback))

        show = ctx.service.show_capacity

        def show_capacity(*args, **kwargs):
            nonlocal active
            active = True
            record("capacity-show-begin", stack=stack())
            result = show(*args, **kwargs)
            record("capacity-show-end")
            return result

        wrap(ctx.service, "show_capacity", show_capacity)
        clear = ctx.service.clear_capacity

        def clear_capacity(*args, **kwargs):
            nonlocal active, paints_after_clear, clear_count
            visible = any(widget.display for widget in controls())
            if visible:
                active = True
                paints_after_clear = 0
                clear_count += 1
                record("capacity-clear-begin", stack=stack())
            result = clear(*args, **kwargs)
            if visible:
                record("capacity-clear-end")
            return result

        wrap(ctx.service, "clear_capacity", clear_capacity)
        validate = panel.validate_scroll_y

        def validate_scroll_y(value):
            result = validate(value)
            if active and result != value:
                record("scroll-clamp", requested=value, clamped=result, stack=stack())
            return result

        wrap(panel, "validate_scroll_y", validate_scroll_y)

        def trace_reflow(name):
            original = getattr(compositor, name)

            def traced(*args, **kwargs):
                observing = active
                if observing:
                    record(name + "-begin")
                result = original(*args, **kwargs)
                if observing:
                    record(name + "-end")
                return result

            wrap(compositor, name, traced)

        trace_reflow("reflow")
        trace_reflow("reflow_visible")
        display = app._display

        def displayed(*args, **kwargs):
            nonlocal active, paints_after_clear
            observing = active
            if observing:
                record("paint-enter")
            result = display(*args, **kwargs)
            if observing:
                frame = recorder.frames[-1]
                record("paint-exit", painted_frame=frame["frame"],
                       missing=[value["marker"] for value in frame["eligible_code"]
                                if not value["present"]])
                if clear_count:
                    paints_after_clear += 1
                    if paints_after_clear == 3:
                        active = False
            return result

        app._display = displayed
        close = recorder.close

        def closed():
            close()
            bad = [frame for frame in recorder.frames
                   if any(not value["present"] for value in frame["eligible_code"])]
            result = dict(
                recorded_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                node=item.nodeid, visible_clear_count=clear_count,
                frames=len(recorder.frames), bad_frames=len(bad),
                bad_frame_details=[dict(frame=frame["frame"], phase=frame["phase"],
                    scroll=frame["scroll"], maximum=frame["maximum"],
                    missing=[value["marker"] for value in frame["eligible_code"]
                             if not value["present"]],
                    first_code=next((re.search(r"print\(\d+\)", row)[0]
                                     for row in frame["rows"] if re.search(r"print\(\d+\)", row)), None))
                    for frame in bad], records=records)
            path = recorder.path.parent.parent / BOUNDARY_FILE
            path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            print("CAPACITY_DIAGNOSTIC " + json.dumps({key: value for key, value in result.items()
                                                     if key != "records"}), flush=True)

        recorder.close = closed

    with patch.object(recorder_type, "_install_hooks", observed_install):
        yield


@contextmanager
def plugin_environment(*plugins):
    """Load this observer only in the single canonical-wrapper child process."""
    parent = str(Path(__file__).resolve().parent)
    changes = dict(PYTHONPATH=parent + os.pathsep + os.environ.get("PYTHONPATH", ""),
                   PYTEST_PLUGINS=",".join(filter(None, (
                       os.environ.get("PYTEST_PLUGINS"), "capacity_probe", *plugins))),
                   PYTHONDONTWRITEBYTECODE="1")
    with patch.dict(os.environ, changes):
        yield


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-rows", action="store_true",
                        help="Check expected source rows after the mounted case returns")
    parser.add_argument("--output", help="Write evidence to a fresh geometry subdirectory")
    arguments = parser.parse_args()
    runner_path = Path(__file__).resolve().parents[1] / "run.py"
    spec = importlib.util.spec_from_file_location("geometry_evidence_runner", runner_path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.SOURCES += (
        str(Path(__file__).resolve().relative_to(runner.REPO)),
        "hermes_cli/tui/services/transcript.py",
        *(f"venv/lib/python3.11/site-packages/textual/{name}.py"
          for name in ("widget", "screen", "_compositor")),
    )
    if arguments.source_rows:
        runner.SOURCES += (str(Path(__file__).with_name("source_row_probe.py")
                               .resolve().relative_to(runner.REPO)),)
    output = arguments.output or ("range-capacity-source-rows" if arguments.source_rows
                                  else "range-capacity-removal-diagnostic")
    sys.argv = [str(runner_path), output,
                "tests/tui/test_transcript_frame_continuity.py::"
                "test_investigation_flows_retain_painted_frame_traces[True-size0-delays]"]
    with plugin_environment(*("source_row_probe",) if arguments.source_rows else ()):
        sys.exit(runner.main())
