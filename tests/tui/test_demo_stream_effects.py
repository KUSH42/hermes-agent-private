"""Mounted STREAM previews must preserve accepted text and production pacing."""
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
import yaml
from rich.console import Console
from rich.text import Text
from textual.widgets import Checkbox, Static

from scripts import demo_stream_effects as demo
from hermes_cli.tui.ansi import StreamPresentationInput
from hermes_cli.tui.services.motion import Channel
from hermes_cli.tui.transcript.resources import CapacityError

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    import hermes_cli.config
    monkeypatch.setattr(hermes_cli.config, "read_raw_config", lambda: {
        "terminal": {"typewriter": {"enabled": True, "speed": 30,
                                    "burst_threshold": 4096, "cursor": True}}})
    monkeypatch.delenv("HERMES_TYPEWRITER", raising=False)


@asynccontextmanager
async def mounted(effects=("none",), source="abcdefghijklmnopqrstuvwxyz", tps=120):
    app = demo.StreamEffectsDemo(list(effects), source, tps)
    async with app.run_test(size=(160, 48)) as pilot:
        await pilot.pause()
        for timer in app._timers_owned:
            timer.stop()
        app.loop = False
        app.now = 0.0
        app.restart()
        yield app, pilot
    assert not app.motion._active
    assert not app._anim_clock._subscribers
    assert app.required_ledger.payload_bytes == 0
    assert all(p.ledger.payload_bytes == p.ledger.metadata == 0 for p in app.panes)


def at(app, instant):
    app.now = instant
    app.step()


def drain(app, start=.25, count=500, interval=1 / 30):
    for index in range(count):
        at(app, start + index * interval)
        if all(p.state in ("complete", "previewing") for p in app.panes):
            break


def canonical(raw):
    assembler = StreamPresentationInput()
    try:
        return Text.assemble(*(u.text for u in assembler.feed(raw) + assembler.finish()))
    finally:
        assembler.close()


def styled(text):
    console = Console(color_system="truecolor")
    return [(char, text.get_style_at_offset(console, index))
            for index, char in enumerate(text.plain)]


@pytest.mark.parametrize("cps", [30, 120])
@pytest.mark.parametrize("tps", [10, 240])
async def test_sde_arrival_rate_does_not_set_reveal_rate(cps, tps):
    """Independent rates must retain ordered shared-clock reveals in every pane."""
    async with mounted(("none", "decrypt", "shimmer"), "abcde" * 40, tps) as (app, pilot):
        app.typewriter_speed = cps
        app.restart()
        observations = []
        # Deferred work must observe arrivals admitted by the driver first.
        app._anim_clock.wake_projection("preceding-frame", lambda: observations.append((
            app.accepted_raw, tuple(p.input.consumed_bytes + len(p.input.pending_raw.encode("utf-8"))
                                    for p in app.panes))))
        at(app, .35)
        assert observations == [(app.accepted_raw, (app.accepted_raw,) * len(app.panes))]
        assert app.accepted_raw > 0
        assert len(app.motion._active) == 1
        for tick in range(1, 20):
            at(app, .35 + tick / 30)
            assert len({p.revealed_clusters for p in app.panes}) == 1
            assert len({p.canonical.plain for p in app.panes}) == 1
            assert all(app.source.startswith(p.buf) for p in app.panes)
        if tps == 240:
            assert app.panes[0].revealed_clusters == 1 + round(19 * cps / 30)
        app.query_one("#typewriter-enabled", Checkbox).value = False
        await pilot.pause()
        at(app, app.now + .5)
        assert all(p.pending_count == 0 for p in app.panes)


async def test_sde_final_input_keeps_clusters_and_ansi_complete():
    """Finalization must retain provisional Unicode and split ANSI source styles."""
    source = "\x1b[31me\u0301👩\u200d💻\n\x1b]8;;https://example.invalid\x1b\\link\x1b]8;;\x1b\\Z"
    async with mounted(source=source) as (app, _):
        app.tokens = list(source)
        app.tps = 200
        batches = []
        pane = app.panes[0]
        original = pane.reveal
        pane.presentation._on_reveal = lambda units: (batches.extend(u.text.plain for u in units), original(units))
        drain(app)
        assert pane.state == "complete"
        assert pane.pending_count == 0
        assert "e\u0301" in batches and "👩\u200d💻" in batches
        assert styled(pane.canonical) == styled(canonical(source))
        assert pane.buf.endswith("Z")


async def test_sde_pause_and_scale_share_one_virtual_clock(monkeypatch):
    """Paused wall time must create no overdue reveal or effect credit."""
    async with mounted(("gradient_tail",), "hello world" * 4) as (app, _):
        wall = [100.0]
        monkeypatch.setattr(demo, "time", SimpleNamespace(monotonic=lambda: wall[0]))
        app._last = wall[0]
        wall[0] += .3
        app.frame()
        pane = app.panes[0]
        before = (app.now, app.accepted_raw, pane.buf, pane.pending_count)
        app.action_pause()
        wall[0] += 1
        app.frame()
        assert before == (app.now, app.accepted_raw, pane.buf, pane.pending_count)
        app.action_pause()
        app.scale = 2
        wall[0] += .2
        app.frame()
        assert app.now == pytest.approx(before[0] + .4)
        assert pane.revealed_clusters < 20  # SEP-1 caps late-frame catch-up.


@pytest.mark.parametrize("control", ["osc", "sgr"])
async def test_sde_policy_and_rebuild_retire_optional_work(monkeypatch, control):
    """Denial and partial decoder refusal must retain all accepted source styles."""
    chunks = (["\x1b[31mred\n", "more \x1b]8;;https://example.invalid", "\x1b\\link", "\x1b]8;;\x1b\\!"]
              if control == "osc" else ["\x1b[31mred\n", "more \x1b[3", "2mgreen", "\x1b[0m!"])
    source = "".join(chunks)
    async with mounted(("none", "shimmer"), source) as (app, pilot):
        app.motion.set_budget(1)
        app.tokens = chunks
        app.tps = 1
        at(app, .25)
        pane = app.panes[0]
        original = pane.input.feed
        def refuse(raw):
            assert original(raw[:-2])  # Consume emitted units before refusing this feed.
            raise CapacityError("synthetic optional refusal")
        monkeypatch.setattr(pane.input, "feed", refuse)
        at(app, 1.25)
        assert pane.promoted and pane.reason == "optional capacity"
        assert pane.buf == "red\nmore "
        at(app, 2.25)
        assert styled(pane.canonical) == styled(canonical(source[:app.accepted_raw]))
        assert pane.ledger.payload_bytes == pane.ledger.metadata == 0
        assert app.motion._active == {Channel.CURSOR}
        app.query_one("#reduced-motion", Checkbox).value = True
        await pilot.pause()
        at(app, 3.25)
        assert all(p.promoted for p in app.panes)
        assert all(styled(p.canonical) == styled(canonical(source)) for p in app.panes)
        assert not app.motion._active
        app.query_one("#reduced-motion", Checkbox).value = False
        await pilot.pause()
        at(app, 4)
        assert all(p.promoted for p in app.panes)
        for _ in range(3):
            app.rebuild()
            await pilot.pause()
        assert all(p.ledger.payload_bytes == 0 for p in app.panes)


@pytest.mark.parametrize("effect", ["flash", "gradient_tail"])
@pytest.mark.parametrize("paced", [False, True])
@pytest.mark.parametrize("settle", [0, 12])
async def test_sde_input_only_effects_finish_with_source_styles(effect, paced, settle, monkeypatch):
    """Input-only effects must end with readable styled text after their finish phase."""
    source = "\x1b[31mred e\u0301\x1b[0m\n"
    async with mounted((effect,), source) as (app, _):
        app.typewriter_enabled = paced
        app.raw["settle_frames"] = str(settle)
        app.restart()
        app.action_burst()
        frames = []
        fade_paused = False
        for tick in range(120):
            at(app, .25 + tick / 30)
            pane = app.panes[0]
            frames.append((pane.state, pane.body.content.copy()))
            if pane.state == "finishing" and sum(state == "finishing" for state, _ in frames) == 4:
                wall = [100.0]
                monkeypatch.setattr(demo, "time", SimpleNamespace(monotonic=lambda: wall[0]))
                app._last = wall[0]
                app.action_pause()
                before = (app.now, styled(pane.body.content))
                wall[0] += 1
                app.frame()
                assert before == (app.now, styled(pane.body.content))
                app.action_pause()
                fade_paused = True
            if pane.state == "complete":
                break
        assert pane.state == "complete"
        assert styled(pane.body.content) == styled(Text.assemble(canonical(source), style=app.text_hex))
        if effect == "flash":
            assert any(state == "finalizing" for state, _ in frames)
        elif settle:
            assert fade_paused
            fading = [text for state, text in frames if state == "finishing"]
            assert len(fading) >= 3
            assert len({str(text.spans) for text in fading}) >= 3
        final = pane.body.content.copy()
        at(app, app.now + 10)
        assert styled(pane.body.content) == styled(final)
        assert not app.motion._active
        assert not app._anim_clock._subscribers


async def test_sde_finite_effects_settle_before_loop_hold():
    """Finite effects must retain demand and delay automatic repeat until canonical completion."""
    async with mounted(("decrypt",), "finite effect") as (app, _):
        app.loop = True
        app.action_burst()
        generation = app.generation
        drain(app)
        assert app.panes[0].state == "complete"
        assert app.generation == generation
        done = app.done_at
        at(app, done + 2.4)
        assert app.generation == generation
        at(app, done + 2.6)
        assert app.generation == generation + 1


@pytest.mark.parametrize("effects", [("shimmer",), ("breathe",), ("none", "shimmer", "breathe")])
async def test_sde_continuous_grid_requires_explicit_restart(effects):
    """Continuous and mixed previews must preserve the run across multiple cycles."""
    async with mounted(effects, "continuous preview") as (app, _):
        app.loop = True
        app.action_burst()
        drain(app)
        generation = app.generation
        for instant in (10, 20, 40, 80):
            at(app, instant)
            assert app.generation == generation
            assert all(p.state == "previewing" for p in app.panes if p.effect != "none")
        app.action_restart()
        assert app.generation == generation + 1


async def test_sde_run_retirement_cannot_paint_old_text():
    """Restart, empty input, burst promotion, and source rejection must release old work."""
    async with mounted(source="old source") as (app, _):
        at(app, .4)
        old = app.panes[0].presentation
        app.action_restart()
        old._pacer._on_reveal("old")
        assert app.panes[0].buf == ""
        app.typewriter_burst_threshold = 1
        app.action_burst()
        at(app, 1)
        assert app.panes[0].reason == "burst threshold"
        assert app.panes[0].buf == "old source"
        assert not app.accept_source("\x1b]" + "x" * 3000)
        assert app.source == "old source"
        assert app.accept_source("")
        app.restart()
        app.loop = True
        at(app, 2)
        generation = app.generation
        at(app, 100)
        assert app.generation == generation
        assert app.panes[0].state == "complete"
        assert app.panes[0].buf == ""


async def test_sde_export_resolves_to_preview_settings(monkeypatch):
    """Export must round-trip through production readers without demo-only values."""
    import hermes_cli.config
    async with mounted(("gradient_tail",)) as (app, _):
        app.commit("typewriter-speed", "30.5")
        app.commit("typewriter-threshold", "500")
        app.render_yaml()
        config = yaml.safe_load(app.yaml_text)
        assert set(config) == {"terminal"}
        assert set(config["terminal"]) == {"stream_effect", "typewriter"}
        monkeypatch.setattr(hermes_cli.config, "read_raw_config", lambda: config)
        assert demo._typewriter_enabled() == app.typewriter_enabled
        assert round(1 / demo._typewriter_delay_s()) == app.typewriter_speed == 30
        assert demo._typewriter_burst_threshold() == 500
        assert demo._typewriter_cursor_enabled() == app.typewriter_cursor
        normalized = demo.normalize_stream_effect_config(config["terminal"]["stream_effect"])
        assert normalized["stream_effect"] == app.target
        assert "settle_frames" in config["terminal"]["stream_effect"]


async def test_sde_invalid_reveal_controls_keep_last_valid_values():
    """Rejected rates must keep usable settings and resolved zero must reveal immediately."""
    async with mounted() as (app, _):
        for value, expected in [("0.25", 0), ("0.75", 1), ("30.5", 30)]:
            app.commit("typewriter-speed", value)
            assert app.typewriter_speed == expected
        for invalid in ("-1", "nan", "inf", "broken"):
            app.commit("typewriter-speed", invalid)
            assert app.typewriter_speed == 30
        for invalid in ("0", "-1", "1.5", "nan"):
            app.commit("typewriter-threshold", invalid)
            assert app.typewriter_burst_threshold == 4096
        app.commit("typewriter-speed", "0.25")
        app.action_burst()
        at(app, .3)
        assert app.panes[0].pending_count == 0
        assert app.panes[0].buf == app.source


async def test_sde_rebuild_waits_for_panes_before_admitting_arrivals(monkeypatch):
    """A frame during pane replacement must not feed uninitialized inputs."""
    async with mounted(("glitch_morph", "nier", "zalgo", "generator"),
                       source="abcde " * 80, tps=60) as (app, pilot):
        at(app, .3)
        old_panes = app.panes
        accepted = app.accepted_raw
        deferred = []
        call_after_refresh = app.call_after_refresh
        def defer_restart(callback, *args, **kwargs):
            if callback == app.restart:
                deferred.append(callback)
                return True
            return call_after_refresh(callback, *args, **kwargs)
        monkeypatch.setattr(app, "call_after_refresh", defer_restart)
        app.rebuild()
        await pilot.pause()
        assert all(p.is_mounted and p.charge is None for p in app.panes)
        at(app, .6)
        assert app.accepted_raw == accepted
        assert all(p.ledger.payload_bytes == 0 for p in old_panes)
        assert deferred
        deferred[-1]()
        at(app, app.now + .5)
        assert app.accepted_raw > 0
        assert all(p.input is not None and p.charge is not None for p in app.panes)
