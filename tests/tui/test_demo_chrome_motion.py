"""The CHROME preview must show production widgets without touching the user's profile."""
import fcntl
import hashlib
import asyncio
import json
import os
import pty
import re
import select
import struct
import shlex
import shutil
import subprocess
import sys
import termios
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from textual.timer import Timer
from textual.widgets import Input, Select, Static

from scripts import demo_stream_effects as demo
from hermes_cli.tui.animation import AnimationClock

ROOT = Path(__file__).resolve().parents[2]
SENTINEL = "SYNTHETIC-SENTINEL-7f3a"


@pytest.fixture
def chrome_profile(monkeypatch):
    """Isolated profile and restored skin globals; the preview process owns both in production."""
    from hermes_cli import skin_engine
    monkeypatch.setattr(skin_engine, "_active_skin", skin_engine._active_skin)
    monkeypatch.setattr(skin_engine, "_active_skin_name", skin_engine._active_skin_name)
    profile = demo.ChromeProfile()
    try:
        yield profile
    finally:
        profile.close()


@pytest.fixture
def no_excluded_owners(monkeypatch, chrome_profile):
    """Constructing an agent, CLI, provider, archive, or HermesApp fails the preview.

    The agent and CLI modules load credential files on import, so the guard
    patches them only when already loaded and otherwise requires no import.
    """
    from hermes_cli import runtime_provider
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.services.transcript import ArchiveWriter
    from hermes_cli.tui.transcript.store import TranscriptStore

    def refuse(*_args, **_kwargs):
        raise AssertionError("CHROME preview constructed an excluded owner")
    owners = [HermesApp, ArchiveWriter, TranscriptStore]
    unloaded = []
    for name, attr in (("cli", "HermesCLI"), ("run_agent", "AIAgent")):
        if name in sys.modules:
            owners.append(getattr(sys.modules[name], attr))
        else:
            unloaded.append(name)
    for owner in owners:
        monkeypatch.setattr(owner, "__init__", refuse)
    monkeypatch.setattr(runtime_provider, "resolve_runtime_provider", refuse)
    yield
    assert not [name for name in unloaded if name in sys.modules]


@asynccontextmanager
async def mounted(app_class, effects=("none",), source="chrome preview text", tps=120):
    app = app_class(list(effects), source, tps)
    async with app.run_test(size=(160, 48)) as pilot:
        await pilot.pause()
        yield app, pilot
    assert not app.motion._active
    assert not app._anim_clock._subscribers


@pytest.mark.asyncio
async def test_cmd_real_widgets_share_one_clock(no_excluded_owners):
    """A copied preview engine or a private timer would show motion the product does not run."""
    async with mounted(demo.ChromeMotionDemo) as (app, pilot):
        clock = app._anim_clock
        nameplate = app.query_one(demo.AssistantNameplate)
        rule = app.query_one("#chrome-rule", demo.TitledRule)
        status = app.query_one(demo.StatusBar)
        assert isinstance(clock, AnimationClock)
        assert isinstance(app.motion, demo.MotionService)
        assert isinstance(app.hooks, demo.AgentLifecycleHooks)
        assert isinstance(app._svc_spinner, demo.SpinnerService)
        assert isinstance(app._theme_manager, demo.ThemeManager)
        assert app._spinner_frames  # Production theme resolution selected the frame set.
        assert nameplate.region.area == 0 and rule._nameplate is nameplate
        assert nameplate.render().plain.strip() in rule.render().plain
        assert not isinstance(nameplate._timer, Timer)
        assert nameplate._timer in clock._handles.values()

        app.agent_running = True
        app.status_phase = demo.Phase.REASONING
        app._svc_spinner.sync_frame_status()
        nameplate.transition_to_active()
        await pilot.pause(.5)
        handles = app._frame_status_handles
        assert len(handles) == 4 and all(h in clock._handles.values() for h in handles)
        assert status._pulse_timer in clock._handles.values()
        overlay = app.query_one("#spinner-overlay")
        assert overlay.display and str(overlay.render()).strip()[0] in app._spinner_frames
        assert app.query_one("#input-area", Input).placeholder == ""
        owners = {meta.owner() for meta in clock._metadata.values() if meta.owner is not None}
        assert {nameplate, status} <= owners

        app.agent_running = False
        app._svc_spinner.sync_frame_status()
        await pilot.pause(.3)
        assert not app._frame_status_handles


@pytest.mark.asyncio
async def test_cmd_realtime_mode_preserves_stream_only_pause_controls(chrome_profile, monkeypatch):
    """Pausing only STREAM while CHROME advances would misrepresent the shared timeline."""
    assert demo.parse_args(["--chrome"])[0].chrome and not demo.parse_args([])[0].chrome
    with pytest.raises(SystemExit):
        demo.parse_args(["--chrome", "--pause"])
    async with mounted(demo.ChromeMotionDemo) as (app, pilot):
        assert app.check_action("pause", ()) is None
        await pilot.press("space")
        assert not app.paused
        assert app.query_one("#in-scale").disabled and app.query_one("#sl-scale").disabled
        app.commit("scale", "4")
        assert app.scale == 1.0
        assert app.REALTIME_REASON in str(app.query_one("#chrome-time").render())
        for timer in app._timers_owned:
            timer.stop()
        wall = [100.0]
        monkeypatch.setattr(demo, "time", SimpleNamespace(monotonic=lambda: wall[0]))
        app._last, before = wall[0], app.now
        wall[0] += .5
        app.frame()
        assert app.now == pytest.approx(before + .5)
    async with mounted(demo.StreamEffectsDemo) as (app, pilot):
        assert not app.query("#chrome-time") and not app.query(demo.StatusBar)
        assert app.check_action("pause", ()) is True
        await pilot.press("space")
        assert app.paused
        assert not app.query_one("#in-scale").disabled


def _digest(home: Path) -> dict[str, str]:
    return {str(p.relative_to(home)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(home.rglob("*")) if p.is_file()}


def _drain(master: int, output: bytearray, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        ready, _, _ = select.select([master], [], [], .1)
        if ready:
            try:
                output.extend(os.read(master, 65536))
            except OSError:
                return  # The child closed its side of the PTY.


@pytest.mark.asyncio
async def test_cmd_profile_isolation_preserves_external_files(tmp_path, monkeypatch):
    """A preview that reads or writes the user's profile could leak or damage credentials."""
    external = tmp_path / "external-home"
    external.mkdir()
    (external / "config.yaml").write_text(f"display:\n  nameplate_name: {SENTINEL}\n", encoding="utf-8")
    (external / ".env").write_text(f"OPENROUTER_API_KEY={SENTINEL}\n", encoding="utf-8")
    before = _digest(external)
    scratch = tmp_path / "tmp"
    scratch.mkdir()

    monkeypatch.setenv("HERMES_HOME", str(external))
    monkeypatch.setenv("HERMES_SKIN", "sentinel-skin")
    from hermes_cli.config import get_config_path, get_env_path, read_raw_config
    from hermes_constants import get_hermes_home, set_hermes_home_override, reset_hermes_home_override
    profile = demo.ChromeProfile()
    try:
        assert get_hermes_home() == profile.home != external
        assert get_config_path().parent == get_env_path().parent == profile.home
        assert read_raw_config() == {"display": {"nameplate_effects": True, "running_indicator_pulse": True}}
        assert "HERMES_SKIN" not in os.environ
    finally:
        profile.close()
    assert not profile.home.exists() and os.environ["HERMES_HOME"] == str(external)
    token = set_hermes_home_override(external)
    try:
        with pytest.raises(RuntimeError):
            demo.ChromeProfile()
    finally:
        reset_hermes_home_override(token)

    env = {**os.environ, "TMPDIR": str(scratch), "TERM": "xterm-256color"}
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 48, 160, 0, 0))
    process = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts" / "demo_stream_effects.py"), "--chrome", "--effects", "none"],
        stdin=slave, stdout=slave, stderr=slave, cwd=ROOT, env=env, start_new_session=True)
    os.close(slave)
    output = bytearray()
    try:
        homes = []
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and b"clock scale are off" not in output:
            _drain(master, output, .5)
            homes = homes or list(scratch.glob("hermes-chrome-demo-*"))
        assert b"clock scale are off" in output, output[-2000:]
        assert len(homes) == 1 and (homes[0] / "config.yaml").read_text() == demo.ChromeProfile.SETTINGS
        os.write(master, b"\x11")  # ctrl+q
        deadline = time.monotonic() + 30
        while process.poll() is None and time.monotonic() < deadline:
            _drain(master, output, .2)
        assert process.wait(timeout=1) == 0, output[-2000:]
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(master)
    assert not list(scratch.iterdir())
    assert _digest(external) == before
    assert SENTINEL.encode() not in output


def _rules(css: str, selector: str) -> set[str]:
    body = re.search(rf"(?m)^\s*{re.escape(selector)}\s*\{{([^}}]*)\}}", css).group(1)
    return {part.strip() for part in body.split(";") if part.strip()}


@pytest.mark.parametrize("selector", ["AssistantNameplate", "#input-row", "#spinner-overlay",
                                     "#status-clipboard-warning", "#status-clipboard-warning.--active"])
def test_cmd_chrome_arrangement_matches_production_css(selector):
    """The preview copies hermes.tcss layout rules; drift would misplace the spinner or show the nameplate."""
    production = (ROOT / "hermes_cli" / "tui" / "hermes.tcss").read_text(encoding="utf-8")
    assert _rules(demo.ChromeMotionDemo.CSS, selector) <= _rules(production, selector)


async def scene(pilot, phase, wait=None):
    """Select a scene through the mounted selector, as a user does."""
    pilot.app.query_one("#scene", Select).value = phase
    await pilot.pause(wait)


async def wait_for(pilot, condition, seconds):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        await pilot.pause(.1)
    assert condition()


def at(app, instant):
    app.now = instant
    app.step()


def spans(text):
    return [(span.start, span.end, str(span.style)) for span in text.spans]


@pytest.mark.asyncio
async def test_cmd_phase_scenes_drive_production_handoffs(no_excluded_owners):
    """Competing spinner and streaming indicators, or arrivals outside Streaming, would misstate the product."""
    async with mounted(demo.ChromeMotionDemo, source="chrome preview text " * 40, tps=20) as (app, pilot):
        calls = []
        app.hooks.register("on_error_set", lambda **ctx: calls.append(("set", ctx["error"])),
                           owner=app, name="test_error_set")
        app.hooks.register("on_error_clear", lambda **_: calls.append(("clear", None)),
                           owner=app, name="test_error_clear")
        app.set_focus(None)
        overlay = app.query_one("#spinner-overlay", Static)
        area = app.query_one("#input-area", Input)
        status = app.query_one(demo.StatusBar)
        nameplate = app.query_one(demo.AssistantNameplate)
        rule = app.query_one("#chrome-rule", demo.TitledRule)

        generation = app.generation
        assert app.scene == demo.Phase.IDLE and not app.agent_running and not app._run_ready
        for key in "rbasg":
            await pilot.press(key)
        await pilot.pause(.3)
        assert not app._run_ready and app.generation == generation and app.index == 0
        assert app.query_one("#cb-none").disabled and app.query_one("#in-tps").disabled
        assert app.query_one("#mode", Select).disabled and not app.query_one("#reduced-motion").disabled

        await scene(pilot, demo.Phase.REASONING, .5)
        assert (app.status_phase, app.agent_running, app.status_streaming) == (demo.Phase.REASONING, True, False)
        assert overlay.display and str(overlay.render()).strip()[0] in app._spinner_frames
        assert status._pulse_timer is not None and "thinking" in str(status.render())
        assert area.placeholder == "" and not app._run_ready

        await scene(pilot, demo.Phase.TOOL_EXEC, .5)
        assert app.status_phase == demo.Phase.TOOL_EXEC and app.spinner_label == app.TOOL_LABEL
        assert overlay.display and app.TOOL_LABEL in str(overlay.render())
        assert "tools" in str(status.render()) and not app._run_ready

        await scene(pilot, demo.Phase.STREAMING, .5)
        assert app.scene == demo.Phase.STREAMING and app.status_streaming and app.agent_running
        assert app._run_ready and app.generation == generation + 1 and app.index > 0
        assert not overlay.display and status._pulse_timer is None
        assert status._streaming_anim_timer is not None
        assert not app.query_one("#cb-none").disabled

        await scene(pilot, demo.Phase.ERROR, .3)
        assert (app.status_phase, app.agent_running, app.status_streaming) == (demo.Phase.ERROR, False, False)
        assert not app._run_ready and not overlay.display and not app._frame_status_handles
        assert app.ERROR_TEXT in str(status.render()) and nameplate.has_class("--error")
        index = app.index
        for key in "rb":
            await pilot.press(key)
        await pilot.pause(.3)
        assert app.index == index and not app._run_ready and app.generation == generation + 1

        await scene(pilot, demo.Phase.IDLE, .3)
        assert app.status_phase == demo.Phase.IDLE and app.status_error == ""
        assert not nameplate.has_class("--error") and area.placeholder == app.IDLE_PLACEHOLDER
        assert calls == [("set", app.ERROR_TEXT), ("clear", None)]
        assert nameplate.render().plain.strip() in rule.render().plain
        assert app.IDLE_BEAT_NOTE in str(app.query_one("#scene-note").render())

        # Turn end stops the status ticks, so only the host turn boundary can restore the input row.
        await scene(pilot, demo.Phase.REASONING, .5)
        assert overlay.display and area.placeholder == ""
        await scene(pilot, demo.Phase.IDLE, .3)
        assert not overlay.display and area.placeholder == app.IDLE_PLACEHOLDER


@pytest.mark.asyncio
async def test_cmd_scene_replacement_rejects_old_stream_callbacks(no_excluded_owners):
    """A retired run's callbacks must not paint into the next run, and the turn end must keep SDE finishing."""
    async with mounted(demo.ChromeMotionDemo, ("decrypt",), "replacement source") as (app, pilot):
        for timer in app._timers_owned:
            timer.stop()
        app.typewriter_enabled, app.typewriter_speed = True, 5
        app.typewriter_burst_threshold = 4096
        app.loop = True
        await scene(pilot, demo.Phase.STREAMING)
        generation = app.generation
        pane = app.panes[0]
        at(app, app.now + 1)
        old = pane.presentation
        assert pane.pending_count > 0

        await scene(pilot, demo.Phase.TOOL_EXEC)
        assert not app._run_ready and app.generation == generation
        await scene(pilot, demo.Phase.STREAMING)
        assert app._run_ready and app.generation == generation + 1 and pane.presentation is not old
        old._pacer._on_reveal("old")
        at(app, app.now + .01)
        assert pane.buf == "" and "old" not in str(pane.body.content)

        start = app.now
        for frame in range(1, 3000):
            at(app, start + frame / 30)
            if app._finish_idle:
                break
        assert app.scene == demo.Phase.IDLE and not app.agent_running and app._run_ready
        assert app.generation == generation + 1 and pane.state != "complete"
        assert not app.query_one("#cb-decrypt").disabled
        while pane.state != "complete":
            at(app, app.now + 1 / 30)
        assert pane.buf == "replacement source" and app.generation == generation + 1
        at(app, app.done_at + 2.6)
        assert app.generation == generation + 2 and app.scene == demo.Phase.STREAMING and app.agent_running

        app.set_enabled(["shimmer"])
        await pilot.pause()
        generation, pane = app.generation, app.panes[0]
        start = app.now
        for frame in range(1, 3000):
            at(app, start + frame / 30)
            if app._finish_idle:
                break
        assert app.scene == demo.Phase.IDLE and pane.state == "previewing"
        samples = []
        for offset in (10, 10.5):
            at(app, start + offset)
            samples.append(spans(pane.body.content))
        assert app.generation == generation and pane.state == "previewing" and samples[0] != samples[1]


@pytest.mark.asyncio
async def test_cmd_glitch_action_uses_nameplate_lifecycle(no_excluded_owners, chrome_profile, monkeypatch):
    """A copied glitch would show an effect the product never runs, or run it where production denies it."""
    calls = []
    for name in ("glitch", "glitch_idle"):
        def spy(self, _original=getattr(demo.AssistantNameplate, name), _name=name):
            _original(self)
            calls.append((_name, self._state))  # The glitch lasts a few frames; read it on return.
        monkeypatch.setattr(demo.AssistantNameplate, name, spy)

    async with mounted(demo.ChromeMotionDemo) as (app, pilot):
        app.set_focus(None)
        await wait_for(pilot, app._glitch_ready, 15)
        await pilot.press("n")
        assert calls == [("glitch_idle", demo._NPState.GLITCH)]
        await scene(pilot, demo.Phase.REASONING)
        await wait_for(pilot, app._glitch_ready, 15)
        await pilot.press("n")
        assert calls[1:] == [("glitch", demo._NPState.GLITCH)]
        await scene(pilot, demo.Phase.TOOL_EXEC)
        assert app.check_action("nameplate_glitch", ()) is None
        await pilot.press("n")
        assert len(calls) == 2

    config = chrome_profile.home / "config.yaml"
    config.write_text(demo.ChromeProfile.SETTINGS + "  nameplate_glitch: false\n", encoding="utf-8")
    async with mounted(demo.ChromeMotionDemo) as (app, pilot):
        app.set_focus(None)
        nameplate = app.query_one(demo.AssistantNameplate)
        await wait_for(pilot, lambda: nameplate._state == demo._NPState.IDLE, 15)
        assert app.check_action("nameplate_glitch", ()) is None
        await pilot.press("n")
        assert len(calls) == 2


@pytest.mark.asyncio
async def test_cmd_layout_and_controls_follow_scene_keys(chrome_profile):
    """The terminal procedure needs reachable controls and stable ordering at both widths."""
    for size, width in (((160, 48), 64), ((100, 30), 36)):
        app = demo.ChromeMotionDemo(["none"], "preview", 30)
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            assert app.focused is None
            assert app.query_one("#sidebar").region.width == width
            assert [child.id for child in app.query_one("#main").children] == [
                "scene", "scene-note", "chrome-widgets", "chrome-time", "policy-summary",
                "chrome-failure", "status", "grid"]
            assert [child.id for child in app.query_one("#chrome-widgets").children] == [
                "nameplate", "chrome-rule", "input-row", "status-bar"]
            sidebar = app.query_one("#sidebar")
            assert str(sidebar.children[0].render()) == "Motion policy"
            assert sidebar.children[1].query_one("#in-budget")
            assert not app.query_one("#in-budget").disabled
            await pilot.press("i")
            assert app.focused is app.query_one("#input-area")
            await pilot.press("f2")
            await pilot.pause()
            assert app.scene == demo.Phase.REASONING
            await pilot.press("escape", "m")
            await pilot.pause()
            assert app.motion._reduced_motion
            await pilot.press("u", "ctrl+a", "ctrl+k", "2", "enter")
            await pilot.pause()
            assert app.motion._budget == 2
            assert app.query_one("#in-budget", Input).value == "2"
            notices = []
            original = app.notify
            app.notify = lambda message, **kw: notices.append(message)
            await pilot.press("ctrl+a", "ctrl+k", "x", "enter")
            await pilot.pause()
            assert app.motion._budget == 2 and notices == ["Budget must be an integer"]
            app.notify = original
            await pilot.press("escape", "h")
            await pilot.pause()
            assert isinstance(app.screen, demo.HiddenPreview)
            await pilot.press("f3")
            assert app.scene == demo.Phase.REASONING
            await pilot.press("h")
            await pilot.pause()
            assert app.focused is None
            await pilot.press("f1")
            await pilot.pause()
            assert app.scene == demo.Phase.IDLE


@pytest.mark.asyncio
async def test_cmd_policy_failures_are_reported_without_bypass(chrome_profile, record_property):
    """A policy failure must remain visible, and synthetic records must not fabricate compliance."""
    async with mounted(demo.ChromeMotionDemo, source="accepted stream " * 100, tps=60) as (app, pilot):
        report = app.policy_report
        assert type(app.motion) is demo.MotionService
        assert type(app._anim_clock) is demo.AnimationClock
        matrix = []
        for _, phase in app.SCENES:
            app.select_scene(phase)
            await pilot.pause(.2)
            for budget, reduced in ((3, True), (3, False), (1, False), (1, True)):
                app.commit("budget", str(budget))
                app.motion.set_reduced_motion(reduced)
                for _ in range(4):
                    app.now += .5
                    app._anim_clock.frame()
                    report.sample()
                report.end_case()
                fields = {name: report.fields(name) for name in report.rows}
                assert all(len(values) == 9 for values in fields.values())
                assert app.motion._budget == budget and app.status_phase == phase
                assert app.status_error == (app.ERROR_TEXT if phase == demo.Phase.ERROR else "")
                assert fields["cad"][7] == "unv"
                if phase == demo.Phase.STREAMING:
                    # Policy denial cannot discard accepted text or change scene admission.
                    app.step()
                    assert app.accepted_raw > 0
                    assert app.panes[0].buf
                    ssh = fields["ssh"]
                    assert ssh[1:5] == ("n/d", "UNGATED", "unv", "n/a")
                    assert ssh[7:] == ("VIOL", "D-8")
                    assert any(key[:2] == ("ssh", "V1") for key in report.violations)
                matrix.append((phase.name, budget, reduced, fields))
        record_property("policy_matrix", json.dumps(matrix))
        record_property("violations", json.dumps([[list(key), value] for key, value in report.violations.items()]))
        assert len(matrix) == 20
        assert report.rows["np"]["seen"] and report.rows["spin"]["seen"]
        assert all(len(row["samples"]) <= 4 for row in report.rows.values())
        assert all("eligibility" in sample for row in report.rows.values() for sample in row["samples"])
        assert all(len(row["samples"]) == 4 for row in report.rows.values())
        app.motion.set_reduced_motion(False)
        app.select_scene(demo.Phase.IDLE)
        # Synthetic records use the production update function, isolated from mounted state.
        synthetic = object.__new__(demo.PolicyReport)
        synthetic.app, synthetic.sequence = app, 0
        synthetic.rows, synthetic.violations = {}, {}

        def feed(event, **fields):
            record = synthetic.record(event, **fields)
            synthetic.update(record)
            return record

        def query(caller, result=True, channel=demo.Channel.SHIMMER,
                  owner_type="AssistantNameplate", zero=False, active=(), event="should_animate"):
            return feed(event, caller=caller, owner_type=owner_type, result=result,
                        channel=channel, tier=demo.Tier.EXPRESSIVE, zero=zero, active=active)

        query("AssistantNameplate.on_mount")
        feed("register", caller="AssistantNameplate.on_mount", owner_type="AssistantNameplate",
             channel=demo.Channel.SHIMMER)
        feed("subscribe", caller="AssistantNameplate.on_mount", callback="AssistantNameplate._advance",
             owner_type="AssistantNameplate", sid=-1, kind="decoration")
        assert not synthetic.violations
        query("SpinnerService.tick_spinner", owner_type="SpinnerService")
        query("SpinnerService.tick_spinner", owner_type="SpinnerService")
        assert any(key[:2] == ("spin", "V2") for key in synthetic.violations)
        query("AssistantNameplate._tick_active_idle", result=False, active=(demo.Channel.SHIMMER,))
        assert any(key[:2] == ("np", "V3") for key in synthetic.violations)
        query("AssistantNameplate.on_reduced_motion_changed", result=False, zero=True,
              event="should_animate_widget")
        assert any(key[:2] == ("np", "V4") for key in synthetic.violations)
        feed("subscribe", caller="StatusBar._start_stream_anim", callback="StatusBar._stream_tick_cb",
             owner_type="StatusBar", sid=-2, kind="decoration")
        assert synthetic.fields("ssh")[1:5] == ("n/d", "UNGATED", "unv", "n/a")
        assert any(key[:2] == ("ssh", "V1") for key in synthetic.violations)

        # A denied repeat query updates the gate without starting another timer.
        query("ThinkingWidget._sync_label_timer", owner_type="ThinkingWidget")
        feed("subscribe", caller="ThinkingWidget._sync_label_timer", callback="ThinkingWidget._tick_label",
             owner_type="ThinkingWidget", sid=-3, kind="decoration")
        starts = synthetic.rows["think"]["starts"]
        query("ThinkingWidget._sync_label_timer", result=False, owner_type="ThinkingWidget")
        assert synthetic.rows["think"]["gate"] == "deny"
        assert synthetic.rows["think"]["starts"] == starts
        assert not any(key[:2] == ("think", "V1") for key in synthetic.violations)

        # Sampling uses actual live eligibility, not an assumed hidden-owner denial.
        area = app.query_one("#input-area")
        handle = app._anim_clock.subscribe(1, lambda: None, owner=area)
        synthetic.rows["np"]["ids"] = {handle._sub_id}
        synthetic.rows["np"]["samples"].clear()
        nameplate = app.query_one(demo.AssistantNameplate)
        from rich.text import Text
        original_render = nameplate.render
        nameplate.render = lambda: Text("same", style="red")
        app._anim_clock._metadata[handle._sub_id].eligible = True
        synthetic.sample()
        nameplate.render = lambda: Text("same", style="blue")
        synthetic.sample()
        assert any(key[:2] == ("np", "V5") for key in synthetic.violations)
        v5 = next(key for key in synthetic.violations if key[:2] == ("np", "V5"))
        last_v5 = synthetic.violations[v5][1]
        query("AssistantNameplate._tick_active_idle", result=True)
        nameplate.render = lambda: Text("same", style="green")
        query("AssistantNameplate._tick_active_idle", result=False)
        synthetic.sample()
        assert synthetic.violations[v5][1] == last_v5
        nameplate.render = original_render
        app.action_hide_preview()
        await pilot.pause()
        app._anim_clock._metadata[handle._sub_id].eligible = True
        synthetic.sample()
        assert any(key[:2] == ("np", "V6") for key in synthetic.violations)
        count = len(synthetic.violations)
        synthetic.sample()
        assert len(synthetic.violations) == count
        handle.stop()
        await pilot.press("h")
        synthetic.end_case()
        assert {(key[0], key[1]) for key in synthetic.violations} == {
            ("spin", "V2"), ("np", "V3"), ("np", "V4"), ("ssh", "V1"),
            ("think", "V2"), ("np", "V2"), ("np", "V5"), ("np", "V6")}
        active = set(app.motion._active)
        assert app.motion.should_animate(ch=demo.Channel.SPINNER, tier=demo.Tier.ESSENTIAL)
        assert app.motion._active == active


@pytest.mark.asyncio
async def test_cmd_retirement_releases_owned_resources(chrome_profile, capsys, record_property, monkeypatch):
    """Replacement must reject retained owners instead of hiding their resource leaks."""
    app = demo.ChromeMotionDemo(["none"], "retirement text", 30)
    async with app.run_test(size=(160, 48)) as pilot:
        await pilot.pause()
        baseline = await app.idle_counts()
        assert baseline is not None
        demo_baseline = app.demo_counts()
        app.select_scene(demo.Phase.REASONING)
        await pilot.pause(.1)
        old_nameplate = app.query_one(demo.AssistantNameplate)
        old_callbacks = [callback for _, callback in app._anim_clock._subscribers.values()
                         if getattr(callback, "__self__", None) is old_nameplate]
        assert old_callbacks
        await pilot.press("p")
        await pilot.pause()
        assert app.query_one(demo.AssistantNameplate) is not old_nameplate
        replacement_text = app.query_one(demo.AssistantNameplate).render().plain
        for callback in old_callbacks:
            callback()
        assert app.query_one(demo.AssistantNameplate).render().plain == replacement_text
        await pilot.press("h")
        await pilot.pause()
        app.policy_report.sample()
        for sid, metadata in app._anim_clock._metadata.items():
            if metadata.kind == "decoration":
                name = next(name for name, row in app.policy_report.rows.items() if sid in row["ids"])
                observed = any(key[:2] == (name, "V6") for key in app.policy_report.violations)
                assert observed == metadata.eligible
        await pilot.press("h")
        await pilot.resize_terminal(80, 24)
        original_select = app._select_scene
        failed = False

        def fail_once(phase):
            nonlocal failed
            if not failed:
                failed = True
                raise RuntimeError("synthetic retirement failure")
            original_select(phase)

        monkeypatch.setattr(app, "_select_scene", fail_once)
        await pilot.press("f3")
        assert "RuntimeError" in str(app.query_one("#chrome-failure").render())
        await pilot.press("f2")
        assert not str(app.query_one("#chrome-failure").render())
        await pilot.press("u", "ctrl+a", "ctrl+k", "2", "enter", "escape")
        assert app.motion._budget == 2
        app.select_scene(demo.Phase.STREAMING)
        await pilot.pause(.2)
        assert app.required_ledger is not None
        await pilot.press("f1")
        assert await app.idle_counts() == baseline
        assert app.demo_counts() == demo_baseline
        record_property("demo_counts", json.dumps(demo_baseline))
        await pilot.press("q")
    app.print_quit_snapshot()
    lines = capsys.readouterr().err.splitlines()
    expected = {key: count for key, count in app.quit_snapshot.items() if count > app.mount_baseline[key]}
    assert len(lines) == len(expected)
    record_property("quit_snapshot", json.dumps([[list(key), count, app.mount_baseline[key]]
                                                for key, count in app.quit_snapshot.items()]))
    record_property("idle_counts", json.dumps([[list(key), count] for key, count in baseline.items()]))

    app = demo.ChromeMotionDemo(["none"], "refused replacement", 30)
    async with app.run_test() as pilot:
        await pilot.pause()
        owner = app.query_one("#input-area")
        handle = app._anim_clock.subscribe(1, lambda: None, owner=owner)
        await pilot.press("p")
        await pilot.pause()
        assert app._replacement_failed and not app.query("#chrome-widgets")
        assert "retired owners" in str(app.query_one("#chrome-failure").render())
        assert all(widget.disabled for widget in app.query("Input, Select, Checkbox, Slider"))
        assert not app.check_action("nameplate_glitch", ())
        assert handle._sub_id in app._anim_clock._metadata  # A real leak remains visible.
        await pilot.press("q")
    assert app.return_code == 0
    app.print_quit_snapshot()
    assert "Input /" in capsys.readouterr().err


@pytest.mark.asyncio
async def test_cmd_failure_is_visible_and_logged(chrome_profile, monkeypatch, caplog):
    """A host error must preserve required labels and allow a later user scene to recover."""
    async with mounted(demo.ChromeMotionDemo) as (app, pilot):
        await pilot.resize_terminal(80, 24)
        select_scene = app._select_scene
        calls = []

        def fail_once(phase):
            calls.append(phase)
            if len(calls) == 1:
                raise RuntimeError("synthetic host failure")
            select_scene(phase)

        monkeypatch.setattr(app, "_select_scene", fail_once)
        await pilot.press("f3")
        await pilot.pause()
        assert calls == [demo.Phase.TOOL_EXEC, demo.Phase.IDLE]
        assert "RuntimeError" in str(app.query_one("#chrome-failure").render())
        assert app.scene == demo.Phase.IDLE
        assert any(record.exc_info for record in caplog.records if "preview host failed" in record.message)
        await pilot.press("f2")
        await pilot.pause()
        assert app.scene == demo.Phase.REASONING
        assert not str(app.query_one("#chrome-failure").render())
        await pilot.press("u", "ctrl+a", "ctrl+k", "2", "enter", "escape")
        assert app.motion._budget == 2

        original_frame = app._host_frame

        def fail_frame():
            raise ValueError("synthetic repeated failure")

        monkeypatch.setattr(app, "_host_frame", fail_frame)
        app.frame()
        app.frame()
        assert app._failure_count >= 2 and not app._timers_owned
        monkeypatch.setattr(app, "_host_frame", original_frame)
        await pilot.press("f2")
        await pilot.pause()
        assert app._timers_owned and not app._failure_count and app.scene == demo.Phase.REASONING


@pytest.mark.asyncio
@pytest.mark.timeout(120)
async def test_cmd_terminal_scene_matrix(chrome_profile, tmp_path, record_property):
    """A real terminal must show phase handoffs and restore input settings on quit."""
    if shutil.which("tmux") is None:
        pytest.skip("tmux is not installed; CMD-3-AC3 remains unverified")
    socket = str(tmp_path / "tmux.sock")
    captures = {}

    def tmux(*arguments):
        result = subprocess.run(["tmux", "-S", socket, *arguments], capture_output=True,
                                text=True, timeout=10)
        assert result.returncode == 0, result.stderr
        return result.stdout

    def capture(label):
        value = tmux("capture-pane", "-e", "-p", "-t", "preview")
        captures[label] = value
        return value

    def plain(value):
        return re.sub(r"\x1b\[[0-9;:]*m", "", value)

    tmux("new-session", "-d", "-s", "preview", "-x", "80", "-y", "24",
         "bash --noprofile --norc")
    tmux("set-option", "-t", "preview", "remain-on-exit", "on")
    before, after, exit_file = (tmp_path / name for name in ("before", "after", "exit"))
    command = (f"stty -g > {shlex.quote(str(before))}; "
               f"{shlex.quote(sys.executable)} {shlex.quote(str(ROOT / 'scripts/demo_stream_effects.py'))} "
               f"--chrome --effects shimmer; demo_result=$?; stty -g > {shlex.quote(str(after))}; "
               f"printf '%s' \"$demo_result\" > {shlex.quote(str(exit_file))}; exit")
    tmux("send-keys", "-t", "preview", "-l", command)
    tmux("send-keys", "-t", "preview", "Enter")
    try:
        deadline = time.monotonic() + 20
        while "Motion policy" not in capture("startup") and time.monotonic() < deadline:
            await asyncio.sleep(.1)
        assert "Motion policy" in captures["startup"]
        app = demo.ChromeMotionDemo(["shimmer"], demo.PRESETS["Uplink log"], 30)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()

            async def key(value, label):
                tmux("send-keys", "-t", "preview", value)
                await pilot.press({"Escape": "escape", "Enter": "enter"}.get(value, value.lower()))
                await asyncio.sleep(.5 if value == "Escape" else .7)
                return capture(label)

            for width, height in ((80, 24), (160, 48)):
                tmux("resize-window", "-t", "preview", "-x", str(width), "-y", str(height))
                await pilot.resize_terminal(width, height)
                for step, (index, label) in enumerate(((1, "Idle"), (2, "Reasoning"), (3, "Tool"),
                                                      (4, "Streaming"), (5, "Error"), (1, "Idle"))):
                    rendered = await key(f"F{index}", f"{width}-{step}-{label}")
                    await pilot.pause(.2)
                    lines = plain(rendered).splitlines()
                    input_y = app.query_one("#input-row").region.y
                    status_y = app.query_one("#status-bar").region.y
                    assert label in plain(rendered)
                    nameplate = app.query_one(demo.AssistantNameplate)
                    title_line = lines[app.query_one("#chrome-rule").region.y]
                    # Production can hold its active label through the five-second minimum.
                    assert any(label in title_line for label in (nameplate._target_name, nameplate._active_label))
                    input_line = lines[input_y]
                    frames = sum(input_line.count(frame) for frame in set(app._spinner_frames))
                    if label in ("Reasoning", "Tool"):
                        assert frames == 1
                        assert ("thinking" if label == "Reasoning" else "tools") in lines[status_y]
                        if label == "Tool":
                            assert input_line.count(app.TOOL_LABEL) == 1
                    else:
                        assert frames == 0
                        if label == "Idle":
                            assert "Demo" in lines[status_y] and "Type here" in input_line
                        if label == "Error":
                            assert app.ERROR_TEXT in lines[status_y]
                    if label == "Reasoning":
                        await asyncio.sleep(1)
                        later = capture(f"{width}-Reasoning-later")
                        title_y = app.query_one("#chrome-rule").region.y
                        assert rendered.splitlines()[title_y] != later.splitlines()[title_y]
                await wait_for(pilot, lambda: app.query_one(demo.AssistantNameplate)._state == demo._NPState.IDLE, 10)
                await asyncio.sleep(.5)
                title_y = app.query_one("#chrome-rule").region.y
                previous = capture(f"{width}-before-glitch").splitlines()[title_y]
                tmux("send-keys", "-t", "preview", "n")
                await pilot.press("n")
                frames = []
                for index in range(4):
                    await asyncio.sleep(.05)
                    frames.append(capture(f"{width}-glitch-{index}").splitlines()[title_y])
                assert any(frame != previous for frame in frames)
            # Resize both hosts in the same order before comparing the final policy case.
            for width, height in ((80, 24), (160, 48)):
                tmux("resize-window", "-t", "preview", "-x", str(width), "-y", str(height))
                await pilot.resize_terminal(width, height)
                await asyncio.sleep(.2)
                capture(f"resize-{width}")
            for index, value in enumerate(("F2", "m", "u", "1", "Enter", "Escape")):
                await key(value, f"case-c-{index}")
            assert app.motion._budget == 1 and app.motion._reduced_motion
            await pilot.pause(.6)
            rendered = capture("case-c-final")
            assert "budget 1" in plain(rendered) and "reduced True" in plain(rendered)
            sidebar = " ".join(line[:64].strip() for line in plain(rendered).splitlines())
            expected = {name: app.policy_report.fields(name) for name in demo.PolicyReport.ROWS}
            record_property("terminal_expected_policy", json.dumps(expected))
            record_property("terminal_policy_sidebar", sidebar)
            # The retained rows are shown with the same start/gate/reg/compliance/drift values.
            for values in expected.values():
                rendered_row = " ".join(values)
                assert rendered_row in sidebar, (rendered_row, sidebar)
            await key("i", "input-focus")
            tmux("send-keys", "-t", "preview", "-l", "demo input")
            await pilot.press(*"demo input")
            await asyncio.sleep(.2)
            row = plain(capture("typed-input")).splitlines()[app.query_one("#input-row").region.y]
            assert "demo input" in row
            await key("Escape", "input-escape")
            await key("q", "quit")
        deadline = time.monotonic() + 10
        while not exit_file.exists() and time.monotonic() < deadline:
            await asyncio.sleep(.1)
        assert exit_file.read_text() == "0"
        assert before.read_text() == after.read_text()
    finally:
        record_property("terminal_captures", json.dumps(captures))
        tmux("kill-server")
