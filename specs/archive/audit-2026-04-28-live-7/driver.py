"""Live audit driver for hermes-agent TUI.

Boots HermesApp via Pilot, exercises canonical flows, captures
screenshots and logs to /home/xush/.hermes/audit-2026-04-28-live/.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import traceback
from pathlib import Path
from unittest.mock import MagicMock

# Activate keystroke log BEFORE importing the TUI module
os.environ["HERMES_KEYSTROKE_LOG"] = "1"
os.environ.pop("HERMES_CI", None)

# Initialize file logging at DEBUG before app boots
sys.path.insert(0, "/home/xush/.hermes/hermes-agent")

from hermes_logging import setup_logging  # noqa: E402

setup_logging(log_level="DEBUG", force=True)
# Also force root to DEBUG for thoroughness
logging.getLogger().setLevel(logging.DEBUG)

from hermes_cli.tui.app import HermesApp  # noqa: E402

ARTIFACTS = Path("/home/xush/.hermes/audit-2026-04-28-live-6")
ARTIFACTS.mkdir(parents=True, exist_ok=True)

FINDINGS: list[tuple[str, str, str]] = []  # (flow, step, status)


def snap(app, label: str) -> None:
    try:
        text = app.export_screenshot(simplify=True)
    except Exception as e:
        text = f"[snapshot error: {e!r}]"
    p = ARTIFACTS / f"snap_{label}.txt"
    p.write_text(text)


async def flow_cold_start(app, pilot) -> None:
    """Flow 1: Cold start, capture initial state."""
    label = "01_cold_start"
    try:
        await pilot.pause()
        snap(app, label)
        focused = app.focused.__class__.__name__ if app.focused else None
        FINDINGS.append((label, f"focused={focused}", "OK"))
        FINDINGS.append((label, f"size={app.size}", "OK"))
        FINDINGS.append((label, f"status_phase={getattr(app, 'status_phase', None)}", "OK"))
        FINDINGS.append((label, f"status_cwd={getattr(app, 'status_cwd', None)}", "OK"))
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_type_prompt(app, pilot) -> None:
    """Flow 2: Type into input, observe ghost/legend behavior, then ESC."""
    label = "02_type_prompt"
    try:
        # Focus input
        from hermes_cli.tui.input.widget import HermesInput
        inp = app.query_one(HermesInput)
        inp.focus()
        await pilot.pause()
        await pilot.press("h", "e", "l", "l", "o")
        await pilot.pause()
        FINDINGS.append((label, f"input_text={inp.text!r}", "OK"))
        snap(app, label + "_typed")
        # Slash command surface
        await pilot.press("escape")
        await pilot.pause()
        # Clear via ctrl+a then backspace? just type slash
        for _ in range(5):
            await pilot.press("backspace")
        await pilot.press("/")
        await pilot.pause()
        snap(app, label + "_slash")
        FINDINGS.append((label, f"slash_text={inp.text!r}", "OK"))
        await pilot.press("escape")
        for _ in range(5):
            await pilot.press("backspace")
        await pilot.pause()
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_overlays(app, pilot) -> None:
    """Flow 3: Open and close each canonical overlay; verify focus restoration."""
    label = "03_overlays"
    try:
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        # F1 = help (KeymapOverlay or ToolPanelHelp)
        await pilot.press("f1")
        await pilot.pause()
        snap(app, label + "_f1")
        await pilot.press("escape")
        await pilot.pause()
        # ctrl+r history search
        await pilot.press("ctrl+r")
        await pilot.pause()
        snap(app, label + "_ctrl_r")
        await pilot.press("escape")
        await pilot.pause()
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_density_kind_toggles(app, pilot) -> None:
    """Flow 4: With no tool blocks, density/kind toggles are a no-op but
    we exercise the bindings to surface missing state errors."""
    label = "04_keys_no_block"
    try:
        # These keys are bound on ToolPanel only; pressing here should be inert
        for k in ["d", "t", "shift+d", "f"]:
            await pilot.press(k)
        await pilot.pause()
        FINDINGS.append((label, "no crash", "OK"))
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_resize(app, pilot) -> None:
    """Flow 5: Resize and observe layout."""
    label = "05_resize"
    try:
        # Pilot doesn't expose resize directly but we can inject Resize
        from textual.events import Resize
        from textual.geometry import Size
        for w, h in [(80, 24), (160, 48), (60, 20), (120, 36)]:
            app.post_message(Resize(Size(w, h), Size(w, h)))
            await pilot.pause()
            FINDINGS.append((label, f"resize_to_{w}x{h}", "OK"))
        snap(app, label)
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_focus_traversal(app, pilot) -> None:
    """Flow 6: Tab / Shift-Tab focus traversal."""
    label = "06_focus_traversal"
    try:
        focuses = []
        for _ in range(8):
            focuses.append(app.focused.__class__.__name__ if app.focused else None)
            await pilot.press("tab")
            await pilot.pause()
        FINDINGS.append((label, f"focus_chain={focuses}", "OK"))
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_streaming_simulation(app, pilot) -> None:
    """Flow 7: Simulate a streaming response by injecting bytes via IOService."""
    label = "07_streaming"
    try:
        # Push some text directly to the IO queue
        if hasattr(app, "_svc_io"):
            for chunk in ["Hello, ", "world. ", "Here is some prose.\n\n",
                          "```python\n", "def foo():\n", "    return 42\n", "```\n",
                          "And more text.\n"]:
                app._svc_io.write_output(chunk)
                await pilot.pause()
            await pilot.pause(delay=0.3)
            snap(app, label)
            FINDINGS.append((label, "streamed prose+code fence", "OK"))
        else:
            FINDINGS.append((label, "no _svc_io", "SKIP"))
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_tool_call_simulated(app, pilot) -> None:
    """Flow 8: Simulate a tool call using the service layer directly."""
    label = "08_tool_call"
    try:
        if hasattr(app, "_svc_tools"):
            svc = app._svc_tools
            # Open a generation block
            svc.open_tool_generation(0, "execute_code")
            await pilot.pause()
            svc.start_tool_call("tc1", "execute_code", {"code": "print(1+1)"})
            await pilot.pause()
            for line in ["2\n"]:
                svc.append_tool_output("tc1", line)
                await pilot.pause()
            svc.complete_tool_call(
                "tc1", "execute_code", {"code": "print(1+1)"}, "2\n",
                is_error=False, summary="ran",
            )
            await pilot.pause()
            snap(app, label + "_success")
            FINDINGS.append((label, "tool_call success", "OK"))

            # Error path
            svc.open_tool_generation(1, "execute_code")
            svc.start_tool_call("tc2", "execute_code", {"code": "raise ValueError('boom')"})
            await pilot.pause()
            svc.append_tool_output("tc2", "Traceback...\nValueError: boom\n")
            svc.complete_tool_call(
                "tc2", "execute_code", {"code": "..."}, "ValueError: boom",
                is_error=True, summary="failed",
            )
            await pilot.pause()
            snap(app, label + "_error")
            FINDINGS.append((label, "tool_call error", "OK"))
        else:
            FINDINGS.append((label, "no _svc_tools", "SKIP"))
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_r3_verification(app, pilot) -> None:
    """R4 Flow: Verify R3-H1, R3-M1, R3-L1 fixes are live.

    R3-H1: panel.id set at construction; FeedbackService channel registered as
    'tool-header::tool-tc1'; _flash_header succeeds (no suppressed DEBUG).
    R3-M1: keystroke JSONL block_id derived from panel.id (not 'unknown').
    R3-L1: kitty/sixel probe latch consulted at all sites; no teardown traces.
    """
    label = "11_r3_verification"
    try:
        from hermes_cli.tui.tool_panel import ToolPanel
        panels = list(app.query(ToolPanel))
        FINDINGS.append((label, f"panel_count={len(panels)}", "OK"))
        if panels:
            p0 = panels[0]
            FINDINGS.append((label, f"panel0.id={p0.id!r}", "OK"))
            # Channel state probe
            chans = sorted(getattr(app.feedback, "_channels", {}).keys())
            FINDINGS.append((label, f"feedback_channels={chans}", "OK"))
            expected = f"tool-header::{p0.id}" if p0.id else "tool-header::None"
            FINDINGS.append(
                (label,
                 f"expected_chan={expected!r} present={expected in chans}",
                 "OK" if expected in chans else "FAIL")
            )
            # Force a header flash and check the log channel resolves
            try:
                p0.focus()
                await pilot.pause()
                # Trigger _flash_header via 'h' (toggle help/affordance) and 'd'
                await pilot.press("h")
                await pilot.pause(delay=0.05)
                await pilot.press("d")
                await pilot.pause(delay=0.05)
                FINDINGS.append((label, "flash_actions_pressed", "OK"))
            except Exception:
                FINDINGS.append((label, "flash_press_fail", traceback.format_exc()))
        # R3-M1: snapshot first JSONL row block_id field
        import json
        jsonl = Path("/home/xush/.hermes/keystroke.jsonl")
        if jsonl.exists():
            try:
                lines = [json.loads(l) for l in jsonl.read_text().splitlines() if l.strip()]
                bids = sorted({row.get("block_id", "?") for row in lines})
                FINDINGS.append((label, f"jsonl_rows={len(lines)} block_ids={bids}", "OK"))
            except Exception:
                FINDINGS.append((label, "jsonl_parse_fail", traceback.format_exc()))
        else:
            FINDINGS.append((label, "no_jsonl", "SKIP"))
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_session_interrupt(app, pilot) -> None:
    """Flow 9: ESC during streaming. R3: agent_running on for ≥1.5s so
    ThinkingWidget tick timer fires repeatedly — exercises R2-H1 fix."""
    label = "09_interrupt"
    try:
        if hasattr(app, "agent_running"):
            app.agent_running = True
            # Let thinking widget animate for ~1.5s (timer cadence ~80-120ms,
            # so >10 ticks). R2-H1 manifested as 6 tracebacks here.
            for _ in range(15):
                await pilot.pause(delay=0.1)
            FINDINGS.append((label, f"agent_running_held_1.5s={app.agent_running}", "OK"))
            await pilot.press("escape")
            await pilot.pause()
            FINDINGS.append((label, f"agent_running_after_esc={app.agent_running}", "OK"))
        else:
            FINDINGS.append((label, "no agent_running", "SKIP"))
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def flow_tool_panel_keys(app, pilot) -> None:
    """Flow 10: After tool blocks are mounted, focus a ToolPanel and exercise
    density/kind/collapse keys to populate keystroke.jsonl."""
    label = "10_tool_panel_keys"
    try:
        from hermes_cli.tui.tool_panel import ToolPanel
        panels = list(app.query(ToolPanel))
        FINDINGS.append((label, f"tool_panels_found={len(panels)}", "OK"))
        if panels:
            panel = panels[0]
            panel.focus()
            await pilot.pause()
            for k in ["d", "d", "shift+d", "t", "t", "f", "h", "k", "p", "c"]:
                await pilot.press(k)
                await pilot.pause(delay=0.03)
            FINDINGS.append((label, "exercised tool-panel keys", "OK"))
    except Exception:
        FINDINGS.append((label, "EXCEPTION", traceback.format_exc()))


async def main():
    cli = MagicMock()
    cli.config = {"display": {}, "tui": {}}
    app = HermesApp(cli=cli)
    try:
        async with app.run_test(size=(120, 36)) as pilot:
            await flow_cold_start(app, pilot)
            await flow_type_prompt(app, pilot)
            await flow_overlays(app, pilot)
            await flow_density_kind_toggles(app, pilot)
            await flow_resize(app, pilot)
            await flow_focus_traversal(app, pilot)
            await flow_streaming_simulation(app, pilot)
            await flow_tool_call_simulated(app, pilot)
            await flow_tool_panel_keys(app, pilot)
            await flow_r3_verification(app, pilot)
            await flow_session_interrupt(app, pilot)
            snap(app, "99_final")
    except Exception:
        FINDINGS.append(("HARNESS", "FATAL", traceback.format_exc()))

    # Write findings
    out = ARTIFACTS / "flow_results.txt"
    with out.open("w") as fh:
        for flow, step, status in FINDINGS:
            fh.write(f"=== {flow} | {step}\n{status}\n\n")
    print(f"Wrote {out}")
    print(f"Findings: {len(FINDINGS)}")


if __name__ == "__main__":
    asyncio.run(main())
