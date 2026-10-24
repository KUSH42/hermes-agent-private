"""CMD-T2 observation: print production output for each CHROME scene and the AC2 generations.

Run from the repository root: venv/bin/python specs/chrome-motion-demo-verification/cmd-t2/observe_scenes.py
"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from scripts import demo_stream_effects as demo  # noqa: E402

profile = demo.ChromeProfile()


async def main():
    from textual.widgets import Select
    app = demo.ChromeMotionDemo(["none"], "chrome preview text", 120)
    async with app.run_test(size=(160, 48)) as pilot:
        await pilot.pause(.3)
        rule = app.query_one("#chrome-rule")
        status = app.query_one(demo.StatusBar)
        np = app.query_one(demo.AssistantNameplate)
        overlay = app.query_one("#spinner-overlay")
        for _ in range(40):
            if app._glitch_ready():
                break
            await pilot.pause(.1)
        print("startup np", np._state, "glitch ready", app._glitch_ready())
        for phase in (demo.Phase.REASONING, demo.Phase.TOOL_EXEC, demo.Phase.STREAMING,
                      demo.Phase.ERROR, demo.Phase.IDLE):
            app.query_one("#scene", Select).value = phase
            await pilot.pause(1.2)
            print("==", phase, "np", np._state, "run", app._run_ready, "gen", app.generation,
                  "idx", app.index, "finish", app._finish_idle, "scene", app.scene)
            print("  rule:", repr(rule.render().plain if hasattr(rule.render(), "plain") else str(rule.render())))
            print("  overlay:", overlay.display, repr(str(overlay.render())))
            print("  status:", repr(str(status.render())[:150]))
            print("  pulse", status._pulse_timer, "stream", status._streaming_anim_timer,
                  "handles", len(app._frame_status_handles), "placeholder", repr(app.query_one("#input-area").placeholder))
            print("  classes", np.classes, "cb-none disabled", app.query_one("#cb-none").disabled)

    # CMD-2-AC2: replacement and finite completion on a manually driven clock.
    app = demo.ChromeMotionDemo(["decrypt"], "replacement source", 120)
    async with app.run_test(size=(160, 48)) as pilot:
        await pilot.pause(.3)
        for timer in app._timers_owned:
            timer.stop()
        app.typewriter_enabled, app.typewriter_speed, app.typewriter_burst_threshold = True, 5, 4096
        app.loop = True

        def at(instant):
            app.now = instant
            app.step()

        async def select(phase):
            app.query_one("#scene", Select).value = phase
            await pilot.pause()
        pane = app.panes[0]
        await select(demo.Phase.STREAMING)
        print("AC2 streaming gen", app.generation)
        at(app.now + 1)
        old = pane.presentation
        print("AC2 pending before Tool", pane.pending_count, "buf", repr(pane.buf))
        await select(demo.Phase.TOOL_EXEC)
        print("AC2 tool run_ready", app._run_ready, "gen", app.generation)
        await select(demo.Phase.STREAMING)
        old._pacer._on_reveal("old")
        at(app.now + .01)
        print("AC2 replacement gen", app.generation, "buf after old callback", repr(pane.buf))
        start = app.now
        for frame in range(1, 3000):
            at(start + frame / 30)
            if app._finish_idle:
                break
        print("AC2 automatic Idle at", round(app.now - start, 2), "s gen", app.generation, "pane", pane.state,
              "scene", app.scene, "running", app.agent_running)
        while pane.state != "complete":
            at(app.now + 1 / 30)
        print("AC2 complete gen", app.generation, "buf", repr(pane.buf))
        at(app.done_at + 2.6)
        print("AC2 loop restart gen", app.generation, "scene", app.scene)
        app.set_enabled(["shimmer"])
        await pilot.pause()
        start, gen = app.now, app.generation
        pane = app.panes[0]
        for frame in range(1, 3000):
            at(start + frame / 30)
            if app._finish_idle:
                break
        for offset in (10, 10.5):
            at(start + offset)
            print("AC2 continuous t+%s gen" % offset, app.generation, "(start", gen, ")", pane.state,
                  "spans", [(s.start, s.end, str(s.style)) for s in pane.body.content.spans][:3])
    profile.close()

asyncio.run(main())
