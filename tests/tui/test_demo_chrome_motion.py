"""The CHROME preview must show production widgets without touching the user's profile."""
import fcntl
import hashlib
import os
import pty
import re
import select
import struct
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


@pytest.mark.parametrize("selector", ["AssistantNameplate", "#input-row", "#spinner-overlay"])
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
