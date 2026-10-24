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
from textual.widgets import Input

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
async def mounted(app_class, effects=("none",), source="chrome preview text"):
    app = app_class(list(effects), source, 120)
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
