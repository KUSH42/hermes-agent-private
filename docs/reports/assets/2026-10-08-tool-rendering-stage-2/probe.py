"""Record lifecycle UI actions with synthetic callbacks and runtime stubs."""
import asyncio
import importlib.util
import json
from pathlib import Path
import threading
from unittest.mock import MagicMock, patch

# Reuse stage 1's isolated environment, callback CLI, and headless helpers.
OUT = Path(__file__).parent
spec = importlib.util.spec_from_file_location(
    "stage1_probe", OUT.parent / "2026-10-08-tool-rendering-stage-1/probe.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
from hermes_cli.tui.overlays.interrupt import InterruptOverlay


def view_record(view):
    if view is None:
        return None
    panel = view.panel
    body = getattr(panel, "_body_pane", None)
    summary = getattr(panel, "_result_summary_v4", None)
    return {
        "phase": view.state.value, "args": view.args,
        "retry_count": view.retry_count, "retry_of": view.retry_of is not None,
        "awaiting": view.awaiting_user_input,
        "previewable": view.previewable_renderer,
        "renderer": type(getattr(body, "_renderer", None)).__name__,
        "stderr_tail": view.stderr_tail, "payload": view.payload,
        "lines": list(getattr(view.block, "_all_plain", [])),
        "panel_mounted": bool(panel and panel.is_mounted),
        "panel_summary_error": getattr(summary, "is_error", None),
        "panel_bound_id": getattr(getattr(panel, "_view_state", None), "tool_call_id", None),
    }


async def run_case(label):
    cfg = {"display": {"layout": "v1", "tool_visible_cap": 30,
                       "tool_line_byte_cap": 2000}}
    metadata = MagicMock(config=cfg, _cfg=cfg, model="synthetic",
                         provider="synthetic", session_id="synthetic", session_db=None)
    app = base.HermesApp(cli=metadata)
    inst = base.callback_cli("normal")
    inst._approval_lock = threading.Lock()
    inst._write_session_allowlist = set()
    dispatch = []
    ui_starts = []
    retry_requests = []
    session_retries = []
    transitions = []
    callbacks = {}
    snapshots = []
    original_start = app.tools.start_tool_call
    original_retry = app.tools.retry_tool_call
    original_state = app.tools._set_view_state
    original_session_retry = app._svc_commands.initiate_retry

    def record_start(*args, **kwargs):
        ui_starts.append({"args": args, "kwargs": kwargs})
        return original_start(*args, **kwargs)

    def runtime_stub(*args, **kwargs):
        dispatch.append({"args": args, "kwargs": kwargs})
        return {"final_response": "synthetic", "messages": []}

    def record_retry(ident):
        retry_requests.append(ident)
        return original_retry(ident)

    def record_state(view, state):
        transitions.append({"before": view.state.value, "requested": state.value})
        return original_state(view, state)

    def record_session_retry():
        session_retries.append("initiate_retry")
        return original_session_retry()

    metadata.agent.run_conversation.side_effect = runtime_stub
    inst.agent = metadata.agent
    app.tools.start_tool_call = record_start
    app.tools.retry_tool_call = record_retry
    app.tools._set_view_state = record_state
    app._svc_commands.initiate_retry = record_session_retry
    tid = "synthetic-" + label
    tool = "write_file" if label.startswith("approval") else "terminal"
    args = ({"path": "/synthetic/proposed.py", "content": "value = 7\n"}
            if tool == "write_file" else {"command": "synthetic-command"})

    async def snapshot(step, extra=None):
        await base.pause(pilot)
        live = app.tools.live_by_id(tid)
        hist = app.tools.history_by_id(tid)
        item = {"step": step, "live": view_record(live),
                "history": [view_record(v) for v in hist],
                "dispatch": list(dispatch), "ui_starts": list(ui_starts),
                "retry_requests": list(retry_requests), "transitions": list(transitions)}
        item["session_retries"] = list(session_retries)
        if extra:
            item.update(extra)
        snapshots.append(item)

    def approve():
        token = base.cli_module._current_tool_id_var.set(tid)
        try:
            return inst._write_approval_callback(args["path"], args["content"])
        finally:
            base.cli_module._current_tool_id_var.reset(token)

    with patch.object(base.cli_module, "_hermes_app", app), \
         patch.object(base.cli_module, "CLI_CONFIG", {"write_allowlist": []}), \
         patch.dict(base.os.environ, {"HERMES_YOLO_MODE": ""}), \
         patch("agent.display.capture_local_edit_snapshot", return_value=None), \
         patch("tools.terminal_tool.register_streaming_callback",
               side_effect=lambda ident, fn: callbacks.__setitem__(ident, fn)), \
         patch("tools.terminal_tool.unregister_streaming_callback"), \
         patch("model_tools.handle_function_call", side_effect=runtime_stub):
        async with app.run_test(size=(100, 40)) as pilot:
            await base.pause(pilot)
            app.motion.set_reduced_motion(True)
            app.agent_running = True
            if label == "approval-generated":
                app.open_tool_generation(0, tool)
                await base.pause(pilot)
                app.append_generation_args_delta(0, tool, json.dumps(args), json.dumps(args))
                await base.pause(pilot)
            await asyncio.to_thread(inst._on_tool_start, tid, tool, args)
            await snapshot("started")

            if label.startswith("approval"):
                task = asyncio.create_task(asyncio.to_thread(approve))
                for _ in range(100):
                    await pilot.pause(0.01)
                    if app.approval_state is not None and app.tools.live_awaiting_view() is not None:
                        break
                overlay = app.query_one(InterruptOverlay)
                await snapshot("approval-open", {
                    "overlay_kind": str(overlay.current_kind),
                    "overlay_display": overlay.display,
                    "screen_text": base.visible_text(app, app.screen),
                })
                svg = app.export_screenshot()
                (OUT / (label + ".svg")).write_text(
                    "\n".join(line if line.strip() else "" for line in svg.splitlines()) + "\n")
                overlay.action_open_proposed()
                await snapshot("preview-handler", {"screen_type": type(app.screen).__name__})
                await pilot.press("o")
                await snapshot("preview-key", {"screen_type": type(app.screen).__name__,
                                               "screen_text": base.visible_text(app, app.screen)})
                overlay.dismiss_current("deny")
                answer = await asyncio.wait_for(task, 5)
                await snapshot("approval-resolved", {"callback_answer": answer})
            else:
                first_callback = callbacks[tid]
                await asyncio.to_thread(first_callback, "original evidence")
                await snapshot("streamed")
                if label == "error-retry":
                    raw = json.dumps({"output": "synthetic-command: command not found",
                                      "exit_code": 127, "success": False,
                                      "error": "synthetic-command: command not found"})
                    await asyncio.to_thread(inst._on_tool_complete, tid, tool, args, raw)
                    await snapshot("error-complete")
                    prior = app.tools.history_by_id(tid)[-1]
                    prior.panel.focus()
                    await pilot.press("r")
                    await snapshot("retry-key", {"focused": type(app.focused).__name__})
                    prior.panel.action_retry()
                    await snapshot("retry-handler")
                    app.tools.retry_tool_call(tid)
                    await snapshot("retry-service-diagnostic")
                    await asyncio.to_thread(first_callback, "late after error")
                    await snapshot("late-after-error")
                else:
                    prior = app.tools.live_by_id(tid)
                    await asyncio.to_thread(inst._on_tool_start, tid, tool, args)
                    await snapshot("reused-id", {"prior": view_record(prior),
                                               "distinct_view": app.tools.live_by_id(tid) is not prior})
                    await asyncio.to_thread(first_callback, "late from original attempt")
                    await snapshot("old-callback-after-reuse", {"prior": view_record(prior)})
                    raw = json.dumps({"output": "late completion from original attempt", "exit_code": 0})
                    await asyncio.to_thread(inst._on_tool_complete, tid, tool, args, raw)
                    await snapshot("old-completion-after-reuse")
                    await asyncio.to_thread(callbacks[tid], "new attempt after stale completion")
                    await snapshot("new-output-after-stale-completion")
            return {"case": label, "snapshots": snapshots,
                    "runtime_dispatch": dispatch,
                    "metadata_calls": [str(c) for c in metadata.mock_calls]}


async def main():
    records = []
    for label in ("error-retry", "id-reuse", "approval-direct", "approval-generated"):
        record = await run_case(label)
        records.append(record)
        print(json.dumps({"case": label, "steps": [s["step"] for s in record["snapshots"]],
                          "runtime_dispatch": record["runtime_dispatch"]}))
    (OUT / "traces.json").write_text(json.dumps(records, indent=2, default=str) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
