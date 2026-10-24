#!/usr/bin/env python3
"""Textual showcase for the stream effects in hermes_cli/stream_effects.py.

This text-presentation preview uses production input, pacing, cursor, and
effects. Arrivals/s and revealed clusters/s are independent. Pause and clock
scale affect all STREAM deadlines. Continuous previews need explicit restart;
finite effects finish with canonical source text before a loop hold.
The sidebar edits every terminal.stream_effect option; values go through
normalize_stream_effect_config, so rejections show the real warning.

--chrome adds the production nameplate, spinner, and status bar. It runs in
real time under a temporary Hermes profile; pause and clock scale are off.
A scene selector sets the agent phase. STREAM runs only in the Streaming
scene and in the Idle state that a finished reveal enters; n glitches the
nameplate in Idle or Reasoning.

Usage examples:
  python scripts/demo_stream_effects.py
  python scripts/demo_stream_effects.py --effects glitch_morph,nier,zalgo,generator
  python scripts/demo_stream_effects.py --text-file README.md --tps 60
  python scripts/demo_stream_effects.py --chrome

Keys: space pause, r restart, b burst arrival, a all effects, g glitch set,
s solo target, c copy target YAML, q quit. Click a pane to make it the target.
Each number has an input and a slider: drag or click the slider, or focus it
and use left/right (shift for steps of 10).
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import inspect
import logging
import math
import os
import re
import sys
import tempfile
import time
from collections import Counter, deque
from contextlib import contextmanager
from pathlib import Path
from types import MethodType

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def parse_args(argv: list[str] | None = None) -> tuple[argparse.Namespace, argparse.ArgumentParser]:
    """Parse flags before Hermes imports, so --chrome can isolate the profile first."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--effects", help="comma list of terminal.stream_effect names "
                                          "(default: glitch set, decrypt, cascade)")
    parser.add_argument("--text-file", type=Path, help="stream this file instead of the preset")
    parser.add_argument("--tps", type=float, default=30.0, help="token arrivals per second")
    parser.add_argument("--chrome", action="store_true",
                        help="add production CHROME widgets; runs in real time")
    args = parser.parse_args(argv)
    if not math.isfinite(args.tps) or args.tps <= 0:
        parser.error("--tps must be a positive finite number")
    return args, parser


class ChromeProfile:
    """Temporary Hermes profile for --chrome; the user's profile is never read."""

    _ENV = ("HERMES_HOME", "HERMES_SKIN", "HERMES_DETERMINISTIC")
    # Preview-only options. Product defaults stay with hermes_cli.config.
    SETTINGS = "display:\n  nameplate_effects: true\n  running_indicator_pulse: true\n"

    def __init__(self) -> None:
        from hermes_constants import get_hermes_home_override
        if get_hermes_home_override() is not None:
            raise RuntimeError("CHROME preview refuses an existing Hermes home override")
        self._saved = {key: os.environ.get(key) for key in self._ENV}
        self._dir = tempfile.TemporaryDirectory(prefix="hermes-chrome-demo-")
        self.home = Path(self._dir.name)
        (self.home / "config.yaml").write_text(self.SETTINGS, encoding="utf-8")
        os.environ["HERMES_HOME"] = str(self.home)
        os.environ.pop("HERMES_SKIN", None)
        os.environ.pop("HERMES_DETERMINISTIC", None)

    def close(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._dir.cleanup()


if __name__ == "__main__":
    _ARGS, _PARSER = parse_args()
    _PROFILE = ChromeProfile() if _ARGS.chrome else None

from rich.cells import split_graphemes
from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.reactive import reactive
from textual.screen import ModalScreen, Screen
from textual.widget import Widget
from textual.widgets import Checkbox, Footer, Input, Label, Select, Static

from hermes_cli import stream_effects as se_mod
from hermes_cli.stream_effects import (
    STREAM_EFFECT_SCHEMA,
    VALID_EFFECTS,
    normalize_stream_effect_config,
)

from hermes_cli.tui.agent_phase import Phase
from hermes_cli.tui.animation import AnimationClock, FRAME_POLICY
from hermes_cli.tui.ansi import StreamPresentationInput
from hermes_cli.tui.frame_screen import _HermesScreen
from hermes_cli.tui.services.lifecycle_hooks import AgentLifecycleHooks
from hermes_cli.tui.services.motion import Channel, MotionService, Tier
from hermes_cli.tui.services.spinner import SpinnerService
from hermes_cli.tui.services.theme import ThemeService
from hermes_cli.tui.stream_presentation import StreamPresentation
from hermes_cli.tui.theme_manager import ThemeManager
from hermes_cli.tui.transcript.resources import CapacityError, ResidentLedger, utf8_size
from hermes_cli.tui.widgets.nameplate import AssistantNameplate, _NPState
from hermes_cli.tui.widgets.renderers import TitledRule
from hermes_cli.tui.widgets.status_bar import StatusBar
from hermes_cli.tui.widgets.utils import (
    _typewriter_burst_threshold, _typewriter_cursor_enabled,
    _typewriter_delay_s, _typewriter_enabled,
)

_log = logging.getLogger(__name__)

_FINITE = se_mod._FINITE_EFFECTS
_CONTINUOUS = se_mod._CONTINUOUS_EFFECTS
_GLITCH_SET = ("glitch_morph", "nier", "zalgo", "generator")
_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_POLICY_KEYS = ("nominal_hz", "max_duration_s", "active_clusters")
# Typed numbers above this overflow the clock tick math within seconds.
_INPUT_MAX = 1e6
# Slider (low, high, log scale) for numbers outside STREAM_EFFECT_SCHEMA.
# The inputs still accept any positive value.
_DEMO_RANGES = {
    "speed": (0.05, 20.0, True),
    "tps": (1.0, 2000.0, True),
    "scale": (0.01, 10.0, True),
    "nominal_hz": (1, 240, False),
    "max_duration_s": (0.1, 60.0, True),
    "active_clusters": (1, 8192, True),
}

PRESETS = {
    "Uplink log": (
        "[00:00:00.000] uplink: handshake with relay node 7 ... OK\n"
        "[00:00:00.412] memory: 2,048 fragments recovered, 13 corrupted\n"
        "[00:00:01.006] unit status: combat ready. emotions: suppressed.\n\n"
        "The machines in the factory sing a hymn they do not understand,\n"
        "and the hymn is about building more machines. Signal is weak.\n"
        "Signal is enough."
    ),
    "Agent reply": (
        "Found the bug. `advance_tui()` keeps records until `age >= steps`,\n"
        "so the render path only pays for the active tail:\n\n"
        "    for record in self._records:\n"
        "        self._sample_record(record, now)\n\n"
        "Run `pytest tests/tui/test_stream_effects.py`. 3 passed in 0.41s."
    ),
    "Unicode stress": (
        "ASCII cells scramble; other clusters only change color.\n"
        "naïve café — Straße — 東京タワー — 👩‍💻 + 🧪 = ✅\n"
        "Zalgo marks stack on ASCII only: H E R M E S\n"
        "Tabs\tand   spaces   are   never   animated."
    ),
}


class _WarningCapture(logging.Handler):
    """Collect normalize_stream_effect_config warnings for the sidebar."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message not in self.messages:
            self.messages.append(message)


def tokenize(text: str, mode: str, rng) -> list[str]:
    """Split text into LLM-like pieces, single grapheme clusters, or lines.

    Rich's split_graphemes owns cluster boundaries, as in the TUI stream path,
    so no token ends inside a cluster such as an emoji ZWJ sequence.
    """
    if mode == "line":
        return text.splitlines(keepends=True)
    clusters = [text[start:end] for start, end, _ in split_graphemes(text)[0]]
    if mode == "char":
        return clusters
    pieces: list[str] = []
    piece, left = "", rng.randint(1, 4)
    for cluster in clusters:
        blank = cluster.isspace()
        if blank and piece and not piece.isspace():
            pieces.append(piece)  # Whitespace starts the next word's piece.
            piece, left = "", rng.randint(1, 4)
        piece += cluster
        if not blank:
            left -= 1
            # Rich attaches controls such as a newline to the cluster before them.
            if left == 0 or cluster[-1].isspace():
                pieces.append(piece)
                piece, left = "", rng.randint(1, 4)
    if piece:
        pieces.append(piece)
    return pieces


class Slider(Widget, can_focus=True):
    """One-line number slider: click or drag, arrows step, shift+arrows step 10."""

    ALLOW_SELECT = False  # A drag moves the knob; it must not select the bar glyphs.
    COMPONENT_CLASSES = {"slider--fill", "slider--knob", "slider--track"}
    DEFAULT_CSS = """
    Slider { height: 1; width: 1fr; }
    Slider:focus { background: $boost; }
    Slider > .slider--fill { color: $accent; }
    Slider > .slider--knob { color: $text; text-style: bold; }
    Slider > .slider--track { color: $panel-lighten-2; }
    """
    BINDINGS = [
        Binding("left", "step(-1)", show=False),
        Binding("right", "step(1)", show=False),
        Binding("shift+left", "step(-10)", show=False),
        Binding("shift+right", "step(10)", show=False),
    ]

    class Changed(Message):
        def __init__(self, slider: Slider, value: float) -> None:
            super().__init__()
            self.slider = slider
            self.value = value

        @property
        def control(self) -> Slider:
            return self.slider

    def __init__(self, low: float, high: float, value: float, *,
                 integer: bool, log: bool = False, id: str | None = None) -> None:
        super().__init__(id=id)
        self.low, self.high, self.integer, self.log_scale = low, high, integer, log
        self.value = self._clamp(value)

    def _clamp(self, value: float) -> float:
        value = min(self.high, max(self.low, value))
        return round(value) if self.integer else value

    def _fraction(self, value: float) -> float:
        if self.log_scale:
            return math.log(value / self.low) / math.log(self.high / self.low)
        return (value - self.low) / (self.high - self.low)

    def _value_at(self, fraction: float) -> float:
        fraction = min(1.0, max(0.0, fraction))
        if self.log_scale:
            return self._clamp(self.low * (self.high / self.low) ** fraction)
        return self._clamp(self.low + fraction * (self.high - self.low))

    def set_value(self, value: float) -> None:
        """Move the knob without posting Changed."""
        self.value = self._clamp(value)
        self.refresh()

    def _change(self, value: float, *, force: bool = False) -> None:
        value = self._clamp(value)
        if value != self.value or force:
            self.value = value
            self.refresh()
            self.post_message(self.Changed(self, value))

    def render(self) -> Text:
        width = max(2, self.size.width)
        knob = round(self._fraction(self.value) * (width - 1))
        return Text.assemble(
            ("━" * knob, self.get_component_rich_style("slider--fill")),
            ("●", self.get_component_rich_style("slider--knob")),
            ("─" * (width - 1 - knob), self.get_component_rich_style("slider--track")),
        )

    def action_step(self, steps: int) -> None:
        if self.integer and not self.log_scale:
            self._change(self.value + steps)
        else:
            value = self._value_at(self._fraction(self.value) + steps / 100)
            if self.integer and value == self.value:
                value += 1 if steps > 0 else -1  # Low log-scale integers round back to the same value.
            self._change(value)

    def _drag_to(self, x: int, *, force: bool = False) -> None:
        self._change(self._value_at(x / max(1, self.size.width - 1)), force=force)

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self.capture_mouse()
        # A click on the knob's own value still commits it, e.g. after a config rejection.
        self._drag_to(event.x, force=True)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if self.app.mouse_captured is self:
            self._drag_to(event.x)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        self.release_mouse()


class EffectPane(VerticalScroll):
    """One renderer and its live line."""

    DEFAULT_CSS = """
    EffectPane { height: 1fr; min-height: 6; border: round $panel-lighten-2; padding: 0 1; }
    EffectPane.target { border: round $accent; }
    EffectPane > Static { width: 1fr; height: auto; }
    """

    def __init__(self, effect: str) -> None:
        super().__init__()
        self.effect = effect
        kind = "finite" if effect in _FINITE else "continuous" if effect in _CONTINUOUS else "static"
        self.border_title = f"{effect} · {kind}"
        self.body = Static()
        self.presentation = None
        self.input = None
        self.subscription = None
        self.ledger = ResidentLedger()
        self.charge = None
        self.canonical = Text()
        self.revealed_clusters = 0
        self.state = "complete"
        self.promoted = False
        self.ended = False
        self.finish_frame = None
        self.dirty = True
        self.reason = ""

    @property
    def buf(self) -> str:
        return self.canonical.plain

    @property
    def pending_count(self) -> int:
        return self.presentation.pending_count if self.presentation is not None else 0

    def compose(self) -> ComposeResult:
        yield self.body

    def start(self) -> None:
        self.retire()
        self.canonical = Text()
        self.revealed_clusters = 0
        self.state, self.reason = "receiving", ""
        self.promoted = self.ended = False
        self.finish_frame = None
        self.dirty = True
        app = self.app
        try:
            self.charge = self.ledger.reserve("demo-units")
            self.input = StreamPresentationInput(self.ledger)
            self.presentation = StreamPresentation(
                {**app.raw, "enabled": self.effect}, paced=app.typewriter_enabled,
                cps=app.typewriter_speed, cursor=app.typewriter_cursor,
                app=app, owner=self, clock=app.clock,
                before_reveal=self.allowed, on_reveal=self.reveal,
                on_failure=lambda error: self.promote("presentation failure"))
        except CapacityError:
            _log.debug("Demo optional input has no capacity", exc_info=True)
            self.promote("optional capacity")

    def allowed(self) -> bool:
        if self.app.motion_allowed(self):
            return True
        self.promote("motion denied")
        return False

    def reveal(self, units) -> None:
        for unit in units:
            self.canonical.append_text(unit.text)
            self.revealed_clusters += bool(unit.text.plain)
        self.dirty = True

    def feed(self, raw: str, *, end: bool = False) -> None:
        self.ended |= end
        if self.promoted:
            self.canonical = self.app.required_text()
            self.dirty = True
            return
        if not self.allowed():
            return
        try:
            self.charge.resize(self.charge.payload_bytes + utf8_size(raw))
            units = self.input.feed(raw)
            if end:
                units.extend(self.input.finish())
                self.input.close()
            if self.pending_count + len(units) > self.app.typewriter_burst_threshold:
                self.promote("burst threshold")
                return
            self.presentation.feed(units)
        except CapacityError:
            # Required input survives even when feed consumed units before refusal.
            _log.debug("Demo optional assembly refused capacity", exc_info=True)
            self.promote("optional capacity")
            return
        if not self.promoted and self.subscription is None:
            self.subscription = self.app._anim_clock.subscribe(
                1, self.sample, owner=self, kind="projection", visible=lambda: self.is_mounted)

    def sample(self) -> None:
        if not self.promoted and self.presentation is not None and self.allowed():
            self.dirty |= self.presentation.advance(self.app.now)

    def promote(self, reason: str) -> None:
        self.retire()
        self.promoted = True
        self.reason = reason
        self.state = "complete"
        self.canonical = self.app.required_text()
        self.dirty = True

    def retire(self) -> None:
        if self.subscription is not None:
            self.subscription.stop()
            self.subscription = None
        if self.presentation is not None:
            self.presentation.close()
        if self.input is not None:
            self.input.close()
        if self.charge is not None:
            self.charge.release()

    def paint(self, now: float, accent: str, text: str, force: bool) -> None:
        app = self.app
        presentation = self.presentation
        if not self.promoted and self.state != "complete":
            if not self.allowed():
                presentation = None
            elif not self.ended:
                self.state = "receiving"
            elif self.pending_count:
                self.state = "revealing"
            else:
                presentation.set_open(False)
                if self.finish_frame is None:
                    self.finish_frame = app.frame_index
                    presentation.begin_finish(now)
                if self.effect == "flash" and app.frame_index == self.finish_frame:
                    self.state = "finalizing"
                elif presentation.continuous and self.buf:
                    self.state = "previewing"
                elif presentation.needs_frame:
                    self.state = "finishing" if self.effect == "gradient_tail" else "settling"
                else:
                    self.state = "complete"
                    self.retire()
                    self.dirty = True
        if self.dirty or force:
            content = self.canonical.copy()
            content.style = text
            if self.state != "complete" and presentation is not None:
                content = presentation.render(self.buf, accent, text)
                content = presentation.append_cursor(content)
            self.body.update(content)
            self.dirty = False
        self.border_subtitle = (
            f"{self.revealed_clusters} revealed clusters · {self.pending_count} pending · "
            f"{self.state}" + (f" · {self.reason}" if self.reason else ""))

    def on_unmount(self) -> None:
        self.retire()

    def on_click(self) -> None:
        self.app.set_target(self.effect)


class StreamEffectsDemo(App):
    CSS = """
    Screen { layout: horizontal; }
    #sidebar { width: 64; border-right: solid $panel-lighten-2; padding: 0 1; }
    #sidebar Label.section { color: $accent; text-style: bold; margin-top: 1; }
    #sidebar Checkbox { border: none; padding: 0; height: 1; }
    #sidebar .row { height: 1; }
    #sidebar .row Label { width: 16; }
    #sidebar .row Input { width: 10; height: 1; border: none; padding: 0 1; background: $boost; }
    #sidebar .row Input:focus { background: $accent 30%; }
    #sidebar .row Slider { margin-left: 1; }
    #sidebar .hint { color: $text-muted; }
    #warn { color: $error; }
    #yaml { border: round $panel-lighten-2; padding: 0 1; }
    #main { width: 1fr; }
    #status { height: 1; padding: 0 1; background: $panel; }
    #grid { grid-size: 3; grid-gutter: 0 1; height: 1fr; }
    #grid.cols-1 { grid-size: 1; }
    #grid.cols-2 { grid-size: 2; }
    """

    BINDINGS = [
        Binding("space", "pause", "Pause"),
        Binding("r", "restart", "Restart"),
        Binding("b", "burst", "Burst"),
        Binding("a", "all", "All"),
        Binding("g", "glitch", "Glitch set"),
        Binding("s", "solo", "Solo target"),
        Binding("c", "copy_yaml", "Copy YAML"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, effects: list[str], text: str, tps: float) -> None:
        super().__init__()
        self.enabled = [name for name in VALID_EFFECTS if name in effects]
        self.target = "generator" if "generator" in self.enabled else self.enabled[0]
        self.source = text
        self.capture = _WarningCapture()
        logger = logging.getLogger(se_mod.__name__)
        self._logger_propagate = logger.propagate
        self._original_effect_policy = se_mod.STREAM_EFFECT_POLICY
        logger.addHandler(self.capture)
        logger.propagate = False  # Rejection warnings show in the sidebar, not on the TUI's stderr.
        self.raw: dict[str, str] = {key: str(field.default) for key, field in STREAM_EFFECT_SCHEMA.items()}
        self.cfg: dict = {}
        self.speed = 1.0
        self.tps = tps
        self.scale = 1.0
        self.accent = "#ffd700"
        self.text_hex = "#d8d1b8"
        self.mode = "word"
        self.loop = True
        self.paused = False
        self.now = 0.0
        self._anim_clock = AnimationClock(clock=self.clock, app=self)
        self.motion = MotionService(self)
        self._reduced_motion = False
        self._registered = False
        self._timers_owned = []
        self.frame_index = 0
        self.generation = 0
        self._run_ready = False
        self.accepted_raw = 0
        self.required_ledger = None
        self.required_source = self.required_workspace = None
        self.typewriter_enabled = _typewriter_enabled()
        delay = _typewriter_delay_s()
        self.typewriter_speed = int(round(1 / delay)) if delay > 0 else 0
        self.typewriter_burst_threshold = _typewriter_burst_threshold()
        self.typewriter_cursor = _typewriter_cursor_enabled()
        self.tokens: list[str] = []
        self.index = 0
        self.next_at = 0.0
        self.done_at: float | None = None
        self.burst = False
        self._last = time.monotonic()
        self._debounce: dict = {}
        self.repaint = False  # A color change repaints settled and paused panes.
        import random
        self.rng = random.Random()

    # -- layout --------------------------------------------------------------

    def _row(self, key: str, label: str, value: str, kind: str, bounds: tuple | None = None) -> Horizontal:
        widgets = [Label(label), Input(value, id=f"in-{key}", type=kind)]
        if bounds is None and key in _DEMO_RANGES:
            bounds = _DEMO_RANGES[key]
        if bounds is not None:
            low, high, log = bounds
            widgets.append(Slider(low, high, float(value), integer=kind == "integer", log=log, id=f"sl-{key}"))
        return Horizontal(*widgets, classes="row")

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="sidebar"):
            yield from self.compose_policy()
            yield Label("Effects", classes="section")
            for name in VALID_EFFECTS:
                yield Checkbox(name, name in self.enabled, id=f"cb-{name}")
            yield Label("Effect parameters", classes="section")
            for key, field in STREAM_EFFECT_SCHEMA.items():
                kind = "integer" if field.value_type is int else "number"
                yield self._row(key, key, str(field.default), kind,
                                (field.minimum, field.maximum, field.value_type is float))
                yield Static(f"{', '.join(field.effects)} · {field.minimum:g}–{field.maximum:g}", classes="hint")
            yield Static("", id="warn")
            yield Label("Text-presentation preview", classes="section")
            yield Checkbox("Typewriter reveal", self.typewriter_enabled, id="typewriter-enabled")
            yield self._row("typewriter-speed", "clusters/s", str(self.typewriter_speed), "number",
                            (0, 240, False))
            yield self._row("typewriter-threshold", "burst threshold", str(self.typewriter_burst_threshold),
                            "integer", (1, 4096, False))
            yield Checkbox("Cursor during reveal", self.typewriter_cursor, id="typewriter-cursor")
            yield Checkbox("Reduced motion (experiment)", False, id="reduced-motion")
            yield Label("Arrivals", classes="section")
            yield self._row("speed", "speed", "1.0", "number")
            yield Static("terminal-mode arrival delay; no TUI reveal-rate effect", classes="hint")
            yield self._row("tps", "arrivals/s", f"{self.tps:g}", "number")
            yield self._row("scale", "clock scale", "1.0", "number")
            yield Select([("LLM-like pieces", "word"), ("one char", "char"), ("one line", "line")],
                         value="word", allow_blank=False, id="mode")
            yield Select([(name, name) for name in PRESETS], prompt="Text preset", id="preset")
            yield Checkbox("Loop after settle", True, id="loop")
            yield Label("Colors", classes="section")
            yield self._row("accent", "accent", self.accent, "text")
            yield self._row("text", "text", self.text_hex, "text")
            yield Static("The widget reads $accent and $text CSS vars; "
                         "the config `color` key is not read by the TUI path.", classes="hint")
            yield Label("Policy experiments (not exported)", classes="section")
            policy = se_mod.STREAM_EFFECT_POLICY
            yield self._row("nominal_hz", "nominal_hz", str(policy.nominal_hz), "integer")
            yield self._row("max_duration_s", "max_duration_s", str(policy.max_duration_s), "number")
            yield self._row("active_clusters", "active_clusters", str(policy.active_clusters), "integer")
            yield Static("Frozen in STREAM_EFFECT_POLICY; the demo replaces it.", classes="hint")
            yield Label("Config for target", classes="section")
            yield Static("", id="yaml")
        with Vertical(id="main"):
            yield from self.compose_chrome()
            yield Static("", id="status")
            yield Grid(id="grid")
        yield Footer()

    def compose_policy(self) -> ComposeResult:
        return iter(())

    def compose_chrome(self) -> ComposeResult:
        """Widgets above the STREAM status line; only CHROME mode adds any."""
        return iter(())

    def on_mount(self) -> None:
        self.title = "Hermes stream effects"
        self.apply_config()
        self._timers_owned.append(self.set_interval(1 / FRAME_POLICY.hz, self.frame))

    def on_unmount(self) -> None:
        for timer in self._timers_owned:
            timer.stop()
        for timer in self._debounce.values():
            timer.stop()
        self._debounce.clear()
        for pane in getattr(self, "panes", []):
            pane.retire()
        self.release_group()
        self._anim_clock.dispose()
        self.release_required()
        logging.getLogger(se_mod.__name__).removeHandler(self.capture)
        logging.getLogger(se_mod.__name__).propagate = self._logger_propagate
        se_mod.STREAM_EFFECT_POLICY = self._original_effect_policy

    def release_group(self) -> None:
        if self._registered:
            self.motion.unregister(Channel.CURSOR)
            self._registered = False

    def motion_allowed(self, pane) -> bool:
        if self.motion._reduced_motion or not pane.is_mounted or not pane.display or not pane.visible:
            return False
        if not self._registered:
            if not self.motion.should_animate(Channel.CURSOR, Tier.EXPRESSIVE):
                return False
            self.motion.register(Channel.CURSOR)
            self._registered = True
        return True

    def release_required(self) -> None:
        for reservation in (self.required_source, self.required_workspace):
            if reservation is not None:
                reservation.release()

    def accept_source(self, source: str) -> bool:
        ledger = ResidentLedger()
        source_charge = workspace = assembler = None
        try:
            size = utf8_size(source)
            source_charge = ledger.reserve("demo-required-source", size)
            workspace = ledger.reserve("demo-required-canonical", size)
            # A separate required ledger leaves decoder headroom unavailable to panes.
            with ledger.reserve("demo-required-decoder", ledger.policy.descriptor_metadata_bytes):
                assembler = StreamPresentationInput(ledger)
                assembler.feed(source)
                assembler.finish()
        except CapacityError:
            _log.debug("Demo source validation refused capacity", exc_info=True)
            if source_charge is not None:
                source_charge.release()
            if workspace is not None:
                workspace.release()
            self.notify("Source exceeds presentation capacity; previous source retained", severity="error")
            return False
        finally:
            if assembler is not None:
                assembler.close()
        self.release_required()
        self.required_ledger, self.required_source, self.required_workspace = ledger, source_charge, workspace
        self.source = source
        return True

    def required_text(self) -> Text:
        assembler = StreamPresentationInput(self.required_ledger)
        try:
            result = Text()
            for unit in assembler.feed(self.source[:self.accepted_raw]) + assembler.finish():
                result.append_text(unit.text)
            return result
        finally:
            assembler.close()

    # -- config --------------------------------------------------------------

    def apply_config(self) -> None:
        """Validate the raw inputs once and rebuild every pane."""
        self.capture.messages.clear()
        self.cfg = normalize_stream_effect_config({**self.raw, "enabled": self.target})
        self.query_one("#warn", Static).update("\n".join(self.capture.messages))
        for key, field in STREAM_EFFECT_SCHEMA.items():
            # The knob shows the value in effect, which is the default after a rejection.
            self.query_one(f"#sl-{key}", Slider).set_value(self.cfg[field.internal_key])
        self.rebuild()

    def rebuild(self) -> None:
        self._run_ready = False
        grid = self.query_one("#grid", Grid)
        for pane in getattr(self, "panes", []):
            pane.retire()
        self.release_group()
        grid.remove_children()
        count = len(self.enabled)
        grid.set_class(count == 1, "cols-1")
        grid.set_class(count in (2, 4), "cols-2")
        self.panes = [EffectPane(name) for name in self.enabled]
        for pane in self.panes:
            pane.set_class(pane.effect == self.target, "target")
        grid.mount_all(self.panes)
        self.capture.messages.clear()  # Pane construction repeats the warnings shown above.
        self.call_after_refresh(self.restart)
        self.render_yaml()

    def clock(self) -> float:
        return self.now

    def render_yaml(self) -> None:
        lines = ["terminal:", "  stream_effect:", f"    enabled: {self.target}", f"    speed: {self.speed:g}"]
        for key, field in STREAM_EFFECT_SCHEMA.items():
            if self.target in field.effects:
                lines.append(f"    {key}: {self.cfg.get(field.internal_key, field.default):g}")
        lines.extend(["  typewriter:", f"    enabled: {str(self.typewriter_enabled).lower()}",
                      f"    speed: {self.typewriter_speed}",
                      f"    burst_threshold: {self.typewriter_burst_threshold}",
                      f"    cursor: {str(self.typewriter_cursor).lower()}"])
        self.yaml_text = "\n".join(lines)
        self.query_one("#yaml", Static).update(self.yaml_text)

    def set_target(self, name: str) -> None:
        self.target = name
        for pane in self.panes:
            pane.set_class(pane.effect == name, "target")
        self.cfg = normalize_stream_effect_config({**self.raw, "enabled": name})
        self.render_yaml()

    def set_enabled(self, names) -> None:
        self.enabled = [name for name in VALID_EFFECTS if name in names] or [self.target]
        if self.target not in self.enabled:
            self.target = self.enabled[0]
        with self.prevent(Checkbox.Changed):
            for name in VALID_EFFECTS:
                self.query_one(f"#cb-{name}", Checkbox).value = name in self.enabled
        self.apply_config()

    @on(Checkbox.Changed)
    def _checkbox(self, event: Checkbox.Changed) -> None:
        cb_id = event.checkbox.id or ""
        if cb_id == "reduced-motion":
            self.motion.set_reduced_motion(event.value)
            for pane in self.panes:
                if pane.state != "complete":
                    pane.allowed()
            self.release_group()
            self.repaint = True
            return
        if cb_id in ("typewriter-enabled", "typewriter-cursor"):
            setattr(self, cb_id.replace("-", "_"), event.value)
            self.restart()
            self.render_yaml()
            return
        if cb_id == "loop":
            self.loop = event.value
            return
        name = cb_id.removeprefix("cb-")
        names = set(self.enabled)
        names.add(name) if event.value else names.discard(name)
        self.set_enabled(names)

    @on(Input.Submitted)
    @on(Input.Blurred)
    def _input(self, event) -> None:
        key = (event.input.id or "").removeprefix("in-")
        self.commit(key, event.input.value.strip())

    @on(Slider.Changed)
    def _slider(self, event: Slider.Changed) -> None:
        key = (event.slider.id or "").removeprefix("sl-")
        text = str(int(event.value)) if event.slider.integer else f"{round(event.value, 3):g}"
        self.query_one(f"#in-{key}", Input).value = text
        # The click that sent this blurred the row's Input, and that blur reset the knob.
        event.slider.set_value(event.value)
        self.commit(key, text, from_slider=True)

    def _apply_later(self, callback) -> None:
        """Run callback once a slider drag pauses, not on every knob move."""
        name = callback.__name__  # One timer per callback, so a restart never cancels a config apply.
        if name in self._debounce:
            self._debounce[name].stop()
        self._debounce[name] = self.set_timer(0.2, callback)

    def _positive(self, key: str, value: str, integer: bool) -> float | None:
        """Parse a positive finite number, or notify and return None."""
        try:
            number = int(value) if integer else float(value)
        except ValueError:
            # Text that is not a number is a user typing error; the notify reports it.
            self.notify(f"{key}: {value!r} is not a number", severity="error", markup=False)
            return None
        if not 0 < number <= _INPUT_MAX:  # Also rejects nan and inf; huge ints compare without overflow.
            self.notify(f"{key} must be above 0 and at most {_INPUT_MAX:g}", severity="error")
            return None
        return number

    def commit(self, key: str, value: str, *, from_slider: bool = False) -> None:
        """Apply one sidebar value typed in an input or set by a slider."""
        if key in ("typewriter-speed", "typewriter-threshold"):
            try:
                number = float(value) if key == "typewriter-speed" else int(value)
                valid = math.isfinite(number) and number >= (0 if key == "typewriter-speed" else 1)
            except (ValueError, OverflowError):
                # Invalid user input retains the accepted setting and displays a notice.
                valid = False
            if not valid:
                self.notify(f"{key}: invalid reveal setting", severity="error")
                return
            attr = "typewriter_speed" if key == "typewriter-speed" else "typewriter_burst_threshold"
            resolved = int(round(number))
            if getattr(self, attr) != resolved:
                setattr(self, attr, resolved)
                self.restart()
                self.render_yaml()
            return
        if key in STREAM_EFFECT_SCHEMA:
            if self.raw[key] != value:
                self.raw[key] = value
                self._apply_later(self.apply_config) if from_slider else self.apply_config()
            return
        if key in ("accent", "text"):
            if not _HEX.fullmatch(value):
                self.notify(f"{key}: {value!r} is not a #rrggbb color", severity="error", markup=False)
            elif key == "accent":
                self.accent = value
            else:
                self.text_hex = value
            self.repaint = True
            return
        number = self._positive(key, value, integer=key in ("nominal_hz", "active_clusters"))
        if number is None:
            return
        if not from_slider:
            self.query_one(f"#sl-{key}", Slider).set_value(number)
        if key in _POLICY_KEYS:
            if getattr(se_mod.STREAM_EFFECT_POLICY, key) == number:
                return  # A blur without an edit must not restart the stream.
            se_mod.STREAM_EFFECT_POLICY = dataclasses.replace(se_mod.STREAM_EFFECT_POLICY, **{key: number})
            self._apply_later(self.restart) if from_slider else self.restart()
        else:
            setattr(self, key, number)
            # The next arrival keeps the old gap otherwise; a 20 s gap would stall the stream.
            self.next_at = min(self.next_at, self.now + 1 / self.tps)
            self.render_yaml()

    @on(Select.Changed)
    def _select(self, event: Select.Changed) -> None:
        if event.select.id == "mode":
            self.mode = str(event.value)
        elif event.select.id == "preset" and event.value in PRESETS:
            if not self.accept_source(PRESETS[event.value]):
                return
        self.restart()

    # -- stream --------------------------------------------------------------

    def restart(self) -> None:
        self._run_ready = False
        if any(not pane.is_mounted for pane in getattr(self, "panes", [])):
            self.call_after_refresh(self.restart)
            return
        if self.required_ledger is None and not self.accept_source(self.source):
            return
        for pane in getattr(self, "panes", []):
            pane.retire()
        self.release_group()
        self.generation += 1
        self.tokens = tokenize(self.source, self.mode, self.rng)
        self.index = self.accepted_raw = 0
        self.next_at = self.now + 0.25
        self.done_at = None
        self.burst = False
        for pane in getattr(self, "panes", []):
            pane.start()
        self._run_ready = True
        self.repaint = True

    def frame(self) -> None:
        current = time.monotonic()
        delta = current - self._last
        self._last = current
        if not self.paused:
            self.now += delta * self.scale
            self.step()
        elif self.repaint:
            for pane in self.panes:
                pane.paint(self.now, self.accent, self.text_hex, True)
            self.repaint = False

    def step(self) -> None:
        """Admit required arrivals before all shared-clock projection callbacks."""
        if not self._run_ready or self.required_ledger is None:
            return
        self.frame_index += 1
        arrived = False
        while self.index < len(self.tokens) and (self.burst or self.now >= self.next_at):
            raw = "".join(self.tokens[self.index:]) if self.burst else self.tokens[self.index]
            self.index = len(self.tokens) if self.burst else self.index + 1
            self.accepted_raw += len(raw)
            self.next_at += 1 / self.tps
            for pane in self.panes:
                pane.feed(raw)
            arrived = True
        self.burst = False
        if self.index == len(self.tokens):
            for pane in self.panes:
                if not pane.ended:
                    pane.feed("", end=True)
        self._anim_clock.frame()
        repaint, self.repaint = self.repaint, False
        for pane in self.panes:
            pane.paint(self.now, self.accent, self.text_hex, arrived or repaint)
            if arrived:
                pane.scroll_end(animate=False)
        complete = all(pane.state == "complete" for pane in self.panes)
        if complete:
            self.release_group()
        if complete and self.index == len(self.tokens):
            if self.done_at is None:
                self.done_at = self.now
            elif self.source and self.loop and self.now - self.done_at > 2.5:
                self.restart()
        state = ", ".join(dict.fromkeys(pane.state for pane in self.panes))
        hint = " · continuous preview: explicit restart" if any(p.state == "previewing" for p in self.panes) else ""
        self.query_one("#status", Static).update(
            f"arrivals {self.index}/{len(self.tokens)} · arrived {self.accepted_raw} raw units · "
            f"clock {self.now:.2f}s · {state}{hint}")

    # -- actions -------------------------------------------------------------

    def action_pause(self) -> None:
        self.paused = not self.paused
        self._last = time.monotonic()

    def action_restart(self) -> None:
        self.restart()

    def action_burst(self) -> None:
        if self.index >= len(self.tokens):
            self.restart()
            self.next_at = self.now
        self.burst = True

    def action_all(self) -> None:
        self.set_enabled(VALID_EFFECTS)

    def action_glitch(self) -> None:
        if self.target not in _GLITCH_SET:
            self.target = "glitch_morph"
        self.set_enabled(_GLITCH_SET)

    def action_solo(self) -> None:
        self.set_enabled([self.target])

    def action_copy_yaml(self) -> None:
        self.copy_to_clipboard(self.yaml_text)
        self.notify("Target YAML copied (OSC 52)")


class PolicyReport:
    """Bounded observations of production calls; CMR-1 owns the report rules."""

    ROWS = ("np", "spin", "cad", "pulse", "ssh", "strm")
    START_GATES = ("AssistantNameplate.on_mount", "AssistantNameplate.on_reduced_motion_changed",
                   "PulseMixin._pulse_start", "StreamEffectsDemo.motion_allowed",
                   "ThinkingWidget._resolve_mode", "ThinkingWidget._sync_label_timer")

    def __init__(self, app) -> None:
        self.app = app
        self.sequence = 0
        self.active = set()
        self.rows = {}
        self.violations = {}
        self._nested_widget_gate = False
        self._originals = []
        for row in self.ROWS:
            self.row(row)
        for name in ("should_animate", "should_animate_widget", "register", "unregister"):
            self._wrap(app.motion, name)
        self._wrap(app._anim_clock, "subscribe")
        self._wrap(app, "motion_allowed")

    def row(self, name):
        if name not in self.rows:
            self.rows[name] = dict(channel=None, tier=None, gate="unv", starts=0,
                                   ungated=False, start_gate=False, pending=None,
                                   ids=set(), samples=deque(maxlen=4), drifts=set(),
                                   seen=False, output="unv", gate_revision=0)
        return self.rows[name]

    @staticmethod
    def caller():
        frame = inspect.currentframe()
        try:
            while frame is not None:
                name = frame.f_code.co_qualname
                if (frame.f_code.co_filename != MotionService.should_animate.__code__.co_filename
                        and not name.startswith("PolicyReport.")
                        and not frame.f_code.co_name.startswith("<")):
                    owner = frame.f_locals.get("self")
                    return name, type(owner).__name__ if owner is not None else "none"
                frame = frame.f_back
        finally:
            del frame
        return "unknown", "none"

    def _wrap(self, instance, name):
        original = getattr(instance, name)
        self._originals.append((instance, name, name in instance.__dict__, original))

        def record(*args, **kwargs):
            if name == "should_animate" and self._nested_widget_gate:
                return original(*args, **kwargs)
            caller, owner_type = self.caller()
            active = tuple(sorted(self.app.motion._active))
            before = self.sequence
            zero = False
            if name == "should_animate_widget":
                widget = args[0] if args else kwargs["widget"]
                zero = widget.region.area == 0
                self._nested_widget_gate = True
            try:
                result = original(*args, **kwargs)
            finally:
                if name == "should_animate_widget":
                    self._nested_widget_gate = False
            fields = dict(caller=caller, owner_type=owner_type, active=active, zero=zero)
            if name.startswith("should_animate"):
                offset = 1 if name == "should_animate_widget" else 0
                channel = args[offset] if len(args) > offset else kwargs["ch"]
                tier = args[offset + 1] if len(args) > offset + 1 else kwargs["tier"]
                fields.update(channel=channel, tier=tier, result=result)
            elif name in ("register", "unregister"):
                fields.update(channel=args[0] if args else kwargs["ch"])
            elif name == "subscribe":
                callback = args[1] if len(args) > 1 else kwargs["callback"]
                owner = kwargs.get("owner") or getattr(callback, "__self__", None)
                # The clock infers only widget owners, not service instances.
                if "owner" not in kwargs and not hasattr(owner, "is_mounted"):
                    owner = None
                fields.update(sid=result._sub_id, callback=callback.__qualname__,
                              owner_type=type(owner).__name__ if owner is not None else "none",
                              kind=kwargs.get("kind", "decoration"))
            else:
                fields.update(result=result, called_gate=self.sequence != before)
            self.update(self.record(name, **fields))
            return result

        setattr(instance, name, record)

    def record(self, event, **fields):
        self.sequence += 1
        return dict(event=event, seq=self.sequence, time=self.app.clock(), scene=self.app.scene.name,
                    reduced=self.app.motion._reduced_motion, budget=self.app.motion._budget,
                    active=tuple(sorted(self.app.motion._active)), group_registered=self.app._registered) | fields

    def classify(self, record):
        caller, callback = record.get("caller", ""), record.get("callback", "")
        owner = record.get("owner_type", "none")
        if record["event"] == "unregister":
            return {("AssistantNameplate", Channel.SHIMMER): "np",
                    ("StatusBar", Channel.PULSE): "pulse",
                    ("ChromeMotionDemo", Channel.CURSOR): "strm",
                    ("StreamEffectsDemo", Channel.CURSOR): "strm"}.get(
                        (owner, record.get("channel")), "unlisted:" + caller)
        if caller == "SpinnerService.sync_frame_status":
            return "cad"
        if record["event"] == "subscribe":
            if callback == "AssistantNameplate._advance":
                return "np"
            if callback == "PulseMixin._pulse_step" and owner == "StatusBar":
                return "pulse"
            if callback == "StatusBar._stream_tick_cb":
                return "ssh"
            if callback == "EffectPane.sample":
                return "strm"
            if owner == "ThinkingWidget":
                return "think"
            return "unlisted:" + callback
        if caller.startswith("AssistantNameplate."):
            return "np"
        if caller == "SpinnerService.tick_spinner":
            return "spin"
        if caller == "PulseMixin._pulse_start" and owner == "StatusBar":
            return "pulse"
        if caller.startswith("StatusBar._start_stream_anim"):
            return "ssh"
        if caller.startswith("ThinkingWidget."):
            return "think"
        if record["event"] == "motion_allowed" or caller == "StreamEffectsDemo.motion_allowed":
            return "strm"
        return "unlisted:" + caller

    def violation(self, name, rule, record, drift=None):
        key = (name, rule, record["scene"], record["reduced"], record["budget"])
        previous = self.violations.setdefault(key, [record["seq"], record["seq"]])
        previous[1] = record["seq"]
        if drift is not None:
            self.row(name)["drifts"].add(drift)

    def finish_query(self, name):
        row = self.row(name)
        pending, row["pending"] = row["pending"], None
        if pending is not None:
            self.violation(name, "V2", pending, "D-9")

    def update(self, record):
        """Use the same transition function for production and synthetic records."""
        name = self.classify(record)
        row = self.row(name)
        event = record["event"]
        self.active = set(record["active"])
        if event.startswith("should_animate"):
            self.finish_query(name)
            gate = "allow" if record["result"] else "deny"
            if row["gate"] != gate:
                row["gate_revision"] += 1
            row.update(channel=record["channel"], tier=record["tier"], seen=True,
                       gate=gate)
            row["start_gate"] = record["result"] and record["caller"] in self.START_GATES
            if record["result"] and record["tier"] != Tier.ESSENTIAL:
                row["pending"] = record
            if (not record["result"] and not record["reduced"] and not record["zero"]
                    and record["channel"] in record["active"]
                    and len(record["active"]) - 1 < record["budget"]):
                self.violation(name, "V3", record, "D-9")
            if event == "should_animate_widget" and record["zero"] and name == "np" and not record["result"]:
                self.violation(name, "V4", record, "D-9")
        elif event == "register":
            self.active.add(record["channel"])
            pending = row["pending"]
            if pending is not None and pending["channel"] == record["channel"]:
                row["pending"] = None
        elif event == "unregister":
            self.active.discard(record["channel"])
            self.finish_query(name)
        elif event == "subscribe":
            self.finish_query(name)
            row["ids"].add(record["sid"])
            row["starts"] += 1
            gated = row["start_gate"] or (name == "strm" and record["group_registered"])
            if not gated:
                row["ungated"] = True
                if name != "cad":
                    self.violation(name, "V1", record, "D-8" if name == "ssh" else None)
            row["start_gate"] = False
        elif event == "motion_allowed":
            if not record["result"] and not record["called_gate"]:
                row["gate"] = "demo-deny"

    def end_case(self):
        for name in self.rows:
            self.finish_query(name)

    def sample(self):
        clock = self.app._anim_clock
        for name, row in self.rows.items():
            row["ids"].intersection_update(clock._metadata)
            ids = row["ids"]
            if name == "spin":
                ids = {sid for sid, callback in clock._sub_names.items()
                       if callback == "SpinnerService.tick_spinner"}
            row["live"] = len(ids)
            eligible = any(clock._metadata[sid].eligible for sid in ids)
            record = self.record("sample")
            if isinstance(self.app.screen, HiddenPreview) and any(
                    clock._metadata[sid].kind == "decoration" and clock._metadata[sid].eligible for sid in ids):
                self.violation(name, "V6", record)
            target = {"np": "#nameplate", "spin": "#spinner-overlay", "pulse": "#status-bar",
                      "ssh": "#status-bar", "think": "ThinkingWidget"}.get(name)
            rendered = None
            if target and self.app.query(target):
                rendered = self.app.query_one(target).render()
            elif name == "strm" and getattr(self.app, "panes", None):
                rendered = next((pane for pane in self.app.panes if pane.effect == self.app.target),
                                self.app.panes[0]).body.content
            plain = getattr(rendered, "plain", str(rendered)) if rendered is not None else ""
            spans = tuple(str(span) for span in getattr(rendered, "spans", ()))
            value = (plain, spans, str(getattr(rendered, "style", "")))
            previous = row["samples"][-1] if row["samples"] else None
            if (eligible and row["gate"] == "deny" and previous is not None
                    and previous["scene"] == record["scene"] and previous["denied"]
                    and previous["gate_revision"] == row["gate_revision"]
                    and previous["value"][0] == plain and previous["value"][1:] != value[1:]):
                self.violation(name, "V5", record)
            row["samples"].append(dict(value=value, scene=record["scene"],
                                       eligible=eligible, denied=row["gate"] == "deny",
                                       gate_revision=row["gate_revision"],
                                       eligibility=tuple((sid, clock._metadata[sid].eligible) for sid in sorted(ids))))
            row["output"] = ("idle" if not ids else "unv" if len(row["samples"]) < 4 else
                             "sta" if all(s["value"] == row["samples"][0]["value"]
                                          for s in row["samples"]) else "chg")

    def fields(self, name):
        row = self.row(name)
        channel = row["channel"]
        violation = any(key[0] == name for key in self.violations)
        return (name, "n/d" if channel is None else f"{channel.value}/{row['tier'].name.lower()}",
                "UNGATED" if row["ungated"] else "gated" if row["starts"] else "unv",
                row["gate"], "n/a" if channel is None else "yes" if channel in self.active else "no",
                str(0 if name == "spin" else row.get("live", 0)), row["output"],
                "unv" if name == "cad" else "VIOL" if violation else "obs" if row["seen"] else "unv",
                ",".join(sorted(row["drifts"])) or "none")

    def render(self):
        # A retained report only: rendering calls no policy or widget method.
        return "\n".join(" ".join(self.fields(name)) for name in self.rows)

    def close(self):
        self.end_case()
        for instance, name, existed, original in reversed(self._originals):
            if existed:
                setattr(instance, name, original)
            else:
                delattr(instance, name)
        self._originals.clear()


class HiddenPreview(ModalScreen):
    """An opaque screen leaves production visibility policy in control."""

    DEFAULT_CSS = "HiddenPreview { background: $background; align: center middle; }"
    BINDINGS = [Binding("h", "restore", "Restore preview")]
    AUTO_FOCUS = None

    def compose(self) -> ComposeResult:
        yield Static("Preview hidden; press h to restore")

    def action_restore(self) -> None:
        self.app.pop_screen()
        self.app.set_focus(None)


class ChromeMotionDemo(StreamEffectsDemo):
    """STREAM panes beside production CHROME widgets on one app, policy, and clock.

    The reactive fields are the synthetic host state that the CHROME widgets
    watch. Their values are demo fixtures, not product defaults.
    """

    REALTIME_REASON = "CHROME preview uses real time."
    IDLE_PLACEHOLDER = "Type here; the spinner replaces this hint while running"
    # Scene names, tool label, and error text are synthetic; Phase owns the values.
    SCENES = (("Idle", Phase.IDLE), ("Reasoning", Phase.REASONING), ("Tool", Phase.TOOL_EXEC),
              ("Streaming", Phase.STREAMING), ("Error", Phase.ERROR))
    TOOL_LABEL = "demo_tool"
    ERROR_TEXT = "Demo error: synthetic failure"
    IDLE_BEAT_NOTE = "Idle beats are an optional production effect (motion design-voice drift)."
    # Controls that rebuild or restart no STREAM run stay enabled in every scene.
    _SCENE_FREE = frozenset({"in-budget", "reduced-motion", "loop", "in-accent", "in-text", "in-scale", "sl-scale"})
    _RESTARTING_ACTIONS = frozenset({"restart", "burst", "all", "glitch", "solo"})

    AUTO_FOCUS = None
    BINDINGS = [
        Binding("n", "nameplate_glitch", "Nameplate glitch"),
        Binding("i", "focus_preview", "Input"),
        Binding("u", "focus_budget", "Budget"),
        Binding("m", "reduced_motion", "Reduced motion"),
        Binding("escape", "unfocus_preview", show=False),
        Binding("h", "hide_preview", "Hide preview"),
        Binding("p", "replace_preview", "Replace preview"),
        *[Binding(f"f{index}", f"scene_key({index - 1})", name)
          for index, (name, _) in enumerate(SCENES, 1)],
    ]

    CSS = StreamEffectsDemo.CSS + """
    /* Arrangement of hermes.tcss #input-row, #spinner-overlay, and AssistantNameplate. */
    AssistantNameplate { display: none; }
    #input-row { height: auto; padding: 0 1; }
    #input-area { width: 1fr; height: 1; border: none; padding: 0; }
    #spinner-overlay { display: none; height: 1; width: auto; color: $text-muted; }
    #status-clipboard-warning { color: $warning; background: transparent; display: none; }
    #status-clipboard-warning.--active { display: block; }
    #chrome-time, #scene-note { height: 1; padding: 0 1; color: $text-muted; }
    #scene { width: 30; }
    #chrome-widgets { height: auto; }
    #policy-summary, #chrome-failure { height: auto; padding: 0 1; }
    Screen.narrow #sidebar { width: 36; }
    """

    agent_running = reactive(False)
    command_running = reactive(False)
    status_phase = reactive(Phase.IDLE)
    status_streaming = reactive(False)
    status_error = reactive("", repaint=False)
    spinner_label = reactive("")
    fps_hud_visible = reactive(False)
    status_model = reactive("Demo")
    status_reasoning_effort = reactive("")
    status_context_tokens = reactive(0)
    status_context_max = reactive(0)
    status_compaction_progress = reactive(0.0)
    status_compaction_enabled = reactive(False)
    status_tok_s = reactive(0.0)
    browse_mode = reactive(False)
    browse_index = reactive(0)
    _browse_total = reactive(0)
    status_output_dropped = reactive(False)
    status_active_file = reactive("")
    tool_readiness = reactive("")
    context_pct = reactive(0.0)
    yolo_mode = reactive(False)
    session_label = reactive("")
    status_verbose = reactive(False)
    status_active_file_offscreen = reactive(False)
    session_count = reactive(1)
    status_cwd = reactive("")
    status_attachment_count_hidden = reactive(0)

    def __init__(self, effects: list[str], text: str, tps: float) -> None:
        # The STREAM base constructs the shared clock and MotionService.
        super().__init__(effects, text, tps)
        self.scene = Phase.IDLE
        self._finish_idle = False
        from hermes_cli.config import read_raw_config
        from hermes_cli.tui.app import HermesApp
        self._cfg = read_raw_config()
        self._animations_enabled = True
        self._css_variables_cache = None
        self._theme_manager = ThemeManager(self)
        if not self._theme_manager.load_skin("hermes"):
            raise RuntimeError("CHROME preview could not load the bundled hermes skin")
        self.hooks = AgentLifecycleHooks(self)
        self._svc_theme = ThemeService(self)
        self._svc_spinner = SpinnerService(self)
        self._frame_status_handles = []
        self._cached_input_area = None
        self._cached_spinner_overlay = None
        self._spinner_frames = ()
        self._spinner_idx = 0
        self._shimmer_tick = 0
        self._tool_start_time = 0.0
        self.approval_state = self.clarify_state = self.sudo_state = self.secret_state = None
        self._event_loop_probe = self._worker_watcher = self._frame_probe = None
        self._spinner_perf_alarm = self._duration_perf_alarm = None
        self._output_queue = asyncio.Queue()
        self._response_metrics_active = False
        # Production method on this host; its early return avoids OutputPanel access.
        self._refresh_live_response_metrics = MethodType(HermesApp._refresh_live_response_metrics, self)
        # The production screen calls this after each layout.
        self._sync_frame_status = MethodType(HermesApp._sync_frame_status, self)
        self.policy_report = PolicyReport(self)
        self._report_frames = 0
        self._failure_count = 0
        self._replacement_failed = False
        self._replacing = False
        self._removed_widgets = []
        self.mount_baseline = self.resource_counts()
        self.idle_baseline = None
        self.quit_snapshot = Counter()

    def get_default_screen(self) -> Screen:
        # Production layout notifications make decoration subscribed before layout eligible.
        return _HermesScreen(id="_default")

    def get_css_variables(self) -> dict[str, str]:
        manager = getattr(self, "_theme_manager", None)
        if manager is None:  # App.__init__ reads variables before the manager exists.
            return super().get_css_variables()
        if self._css_variables_cache is None:
            self._css_variables_cache = {**super().get_css_variables(), **manager.css_variables}
        return self._css_variables_cache

    def compose_policy(self) -> ComposeResult:
        yield Label("Motion policy", classes="section")
        yield self._row("budget", "Budget", str(self.motion._budget), "text")
        yield Static("", id="policy-rows", markup=False)

    def chrome_widgets(self) -> Vertical:
        display = self._cfg.get("display", {})
        # Production owns the constructor default when no override exists.
        glitch = {"glitch_enabled": bool(display["nameplate_glitch"])} if "nameplate_glitch" in display else {}
        area = Input(placeholder=self.IDLE_PLACEHOLDER, id="input-area")
        area._idle_placeholder = self.IDLE_PLACEHOLDER
        return Vertical(
            AssistantNameplate(id="nameplate", effects_enabled=bool(display.get("nameplate_effects", True)),
                               **glitch),
            TitledRule(id="chrome-rule"),
            Horizontal(area, Static("", id="spinner-overlay"), id="input-row"),
            StatusBar(id="status-bar"), id="chrome-widgets")

    def compose_chrome(self) -> ComposeResult:
        yield Select([(name, phase) for name, phase in self.SCENES], value=Phase.IDLE,
                     allow_blank=False, id="scene")
        yield Static(self.IDLE_BEAT_NOTE, id="scene-note")
        yield self.chrome_widgets()
        yield Static(f"Pause and clock scale are off: {self.REALTIME_REASON}", id="chrome-time")
        yield Static("", id="policy-summary")
        yield Static("", id="chrome-failure")

    def on_resize(self, event: events.Resize) -> None:
        self.default_screen.set_class(event.size.width < 120, "narrow")

    def action_focus_preview(self) -> None:
        self.query_one("#input-area", Input).focus()

    def action_focus_budget(self) -> None:
        self.query_one("#in-budget", Input).focus()

    def action_unfocus_preview(self) -> None:
        if self.focused in (self.query_one("#input-area"), self.query_one("#in-budget")):
            self.set_focus(None)

    def action_reduced_motion(self) -> None:
        self.query_one("#reduced-motion", Checkbox).toggle()

    def action_scene_key(self, index: int) -> None:
        self.select_scene(self.SCENES[index][1])

    def action_hide_preview(self) -> None:
        with self.host_guard():
            self.push_screen(HiddenPreview())

    def on_mount(self) -> None:
        # Textual also runs StreamEffectsDemo.on_mount after this handler.
        for widget in self.query("#in-scale, #sl-scale"):
            widget.disabled = True
        self._svc_theme._refresh_branding()
        self._svc_spinner.sync_frame_status()
        self._sync_scene_controls()
        self.run_worker(self._capture_idle_baseline(), name="demo-idle-baseline")

    def on_unmount(self) -> None:
        # Textual runs StreamEffectsDemo.on_unmount after this handler.
        self.quit_snapshot = self.resource_counts()
        self.policy_report.close()
        handles, self._frame_status_handles = self._frame_status_handles, []
        for handle in handles:
            handle.stop()
        self._svc_theme.teardown()
        self.hooks.shutdown()

    def frame(self) -> None:
        with self.host_guard():
            self._host_frame()

    def _host_frame(self) -> None:
        super().frame()
        if not self.is_running:
            return
        self._report_frames += 1
        if self._report_frames % 15 == 0:
            self.policy_report.sample()
            self.query_one("#policy-rows", Static).update(self.policy_report.render())
            self.query_one("#policy-summary", Static).update(
                f"{self.scene.name} · reduced {self.motion._reduced_motion} · "
                f"budget {self.motion._budget} · violations {len(self.policy_report.violations)}")

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if self._replacement_failed or self._replacing:
            return action == "quit"
        if action == "pause":
            return None  # Shown disabled; REALTIME_REASON explains why.
        if action in self._RESTARTING_ACTIONS and not self.stream_eligible:
            return None
        if action == "nameplate_glitch" and not self._glitch_ready():
            return None
        return super().check_action(action, parameters)

    def commit(self, key: str, value: str, *, from_slider: bool = False) -> None:
        if key == "budget":
            with self.host_guard():
                self._commit_budget(value)
            return
        if key == "input-area":
            return
        if key == "scale":
            self.notify(self.REALTIME_REASON, severity="warning")
            return
        super().commit(key, value, from_slider=from_slider)

    def restart(self) -> None:
        if not self.stream_eligible:
            self.retire_stream()  # Other scenes admit no arrivals.
            return
        super().restart()
        if self._run_ready and self.scene != Phase.STREAMING:
            self._finish_idle = False
            self._set_host(Phase.STREAMING)  # An SDE restart from the finish Idle.

    def step(self) -> None:
        if not self.is_running:
            return  # Shutdown removes the screen before App.on_unmount stops the frame timer.
        if self._run_ready and self.required_ledger is not None:
            super().step()
            if self.scene == Phase.STREAMING and self._reveal_finished():
                # The turn ends; SDE-2 keeps the run for finishing, loop hold, or preview.
                self._finish_idle = True
                self._set_host(Phase.IDLE)
        else:
            self._anim_clock.frame()  # CHROME subscribers advance between STREAM runs.

    def _reveal_finished(self) -> bool:
        return self.index == len(self.tokens) and all(
            pane.state not in ("receiving", "revealing") for pane in self.panes)

    # -- scenes (CMD-2) -------------------------------------------------------

    @property
    def stream_eligible(self) -> bool:
        """STREAM runs only in Streaming or in the Idle that a finished reveal entered."""
        return self.scene == Phase.STREAMING or self._finish_idle

    @on(Select.Changed, "#scene")
    def _scene_selected(self, event: Select.Changed) -> None:
        event.prevent_default()  # The STREAM Select handler restarts on every change.
        self.select_scene(event.value)

    def select_scene(self, phase: Phase) -> None:
        """Apply an explicit scene; leaving Streaming retires the STREAM run first."""
        if self._replacement_failed:
            return
        if self._failure_count:
            if self._failure_count > 1:
                self._start_driver()
            self._failure_count = 0
            self.query_one("#chrome-failure", Static).update("")
        with self.host_guard():
            self._select_scene(phase)

    def _select_scene(self, phase: Phase) -> None:
        self.policy_report.end_case()
        if phase == Phase.STREAMING:
            self._finish_idle = False
            self._set_host(phase)
            self.restart()
        else:
            self.retire_stream()
            self._set_host(phase)

    def retire_stream(self) -> None:
        """Close the run through the SDE pane owner; closed panes ignore old callbacks."""
        self._run_ready = False
        self._finish_idle = False
        self.release_group()
        for pane in getattr(self, "panes", []):
            pane.retire()
            if pane.state != "complete":
                pane.state, pane.reason, pane.dirty = "complete", "scene retired", True
            if pane.is_mounted:
                pane.paint(self.now, self.accent, self.text_hex, True)
        self.release_required()
        self.required_ledger = self.required_source = self.required_workspace = None

    def _set_host(self, phase: Phase) -> None:
        """Set scene state in the order production watchers and hooks see it."""
        running = phase in (Phase.REASONING, Phase.TOOL_EXEC, Phase.STREAMING)
        was_running = self.agent_running
        self.scene = phase
        if phase != Phase.ERROR and self.status_error:
            self.status_error = ""
            self.hooks.fire("on_error_clear")
        self.spinner_label = self.TOOL_LABEL if phase == Phase.TOOL_EXEC else ""
        if phase != Phase.STREAMING:
            self.status_streaming = False  # Streaming ends before the turn ends.
        self.agent_running = running
        self.status_phase = phase
        if phase == Phase.STREAMING:
            self.status_streaming = True
        if running != was_running:
            self._svc_spinner.sync_frame_status()
            self._turn_boundary(running)
        if phase == Phase.ERROR and not self.status_error:
            self.status_error = self.ERROR_TEXT
            self.hooks.fire("on_error_set", error=self.ERROR_TEXT)
        with self.prevent(Select.Changed):
            self.query_one("#scene", Select).value = phase
        self._sync_scene_controls()

    def _turn_boundary(self, running: bool) -> None:
        nameplate = self.query_one("#nameplate", AssistantNameplate)
        if not running:
            nameplate.transition_to_idle()
            # HermesApp.watch_agent_running restores the idle input row at turn end.
            self.query_one("#spinner-overlay", Static).display = False
            area = self.query_one("#input-area", Input)
            area.placeholder = area._idle_placeholder
        elif self.spinner_label:
            nameplate.transition_to_active(label=self.spinner_label)
        else:
            nameplate.transition_to_active()

    def _sync_scene_controls(self) -> None:
        eligible = self.stream_eligible
        for widget in self.query("#sidebar Checkbox, #sidebar Input, #sidebar Slider, #sidebar Select"):
            if widget.id not in self._SCENE_FREE:
                widget.disabled = not eligible
        self.refresh_bindings()

    def _glitch_ready(self) -> bool:
        """Production glitch preconditions, read from the nameplate without changing it."""
        nameplate = self.query_one("#nameplate", AssistantNameplate)
        if not nameplate._glitch_enabled:
            return False
        if self.scene == Phase.IDLE:
            return nameplate._state == _NPState.IDLE
        return self.scene == Phase.REASONING and nameplate._state == _NPState.ACTIVE_IDLE

    def action_nameplate_glitch(self) -> None:
        nameplate = self.query_one("#nameplate", AssistantNameplate)
        if self.scene == Phase.IDLE:
            nameplate.glitch_idle()
        elif self.scene == Phase.REASONING:
            nameplate.glitch()

    def _commit_budget(self, value: str) -> None:
        try:
            budget = int(value)
        except ValueError:
            # Invalid user input changes no policy state; the notice explains the rejection.
            self.notify("Budget must be an integer", severity="error")
            return
        self.motion.set_budget(budget)
        self.query_one("#in-budget", Input).value = str(self.motion._budget)

    @contextmanager
    def host_guard(self):
        try:
            yield
        except Exception as error:
            _log.exception("CHROME preview host failed")
            self._failure_count += 1
            self.query_one("#chrome-failure", Static).update(
                f"Preview failed: {type(error).__name__}; see log for traceback.")
            if self._failure_count == 1:
                try:
                    self._select_scene(Phase.IDLE)
                except Exception:
                    _log.exception("CHROME preview could not enter Idle after failure")
                    self._failure_count += 1
            if self._failure_count > 1:
                self._stop_driver()

    def _stop_driver(self):
        for timer in self._timers_owned:
            timer.stop()
        self._timers_owned.clear()

    def _start_driver(self):
        self._last = time.monotonic()
        self._timers_owned.append(self.set_interval(1 / FRAME_POLICY.hz, self.frame))

    def resource_counts(self):
        """Read owners without disposing handles or changing production accounting."""
        counts = Counter()
        for sid, metadata in self._anim_clock._metadata.items():
            owner = metadata.owner() if metadata.owner is not None else None
            counts[("handle", type(owner).__name__ if owner is not None else "none",
                    self._anim_clock._sub_names[sid])] += 1
        for transition, registrations in self.hooks._registrations.items():
            for registration in registrations:
                counts[("hook", transition, registration.name)] += 1
        for channel in self.motion._active:
            counts[("channel", channel.value)] += 1
        return counts

    def demo_counts(self):
        return dict(driver=sum(timer._task is not None for timer in self._timers_owned),
                    debounce=sum(timer._task is not None for timer in self._debounce.values()),
                    required_bytes=self.required_ledger.payload_bytes if self.required_ledger is not None else 0,
                    pane_bytes=sum(getattr(getattr(pane, "ledger", None), "payload_bytes", 0)
                                   for pane in getattr(self, "panes", [])))

    async def idle_counts(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self._replacement_failed or not self.is_running:
                return None
            if self._replacing or not self.query("#nameplate"):
                await asyncio.sleep(.05)
                continue
            nameplate = self.query_one("#nameplate", AssistantNameplate)
            if (self.scene == Phase.IDLE and nameplate._timer is None
                    and nameplate._idle_beat_type.name == "NONE"):
                return self.resource_counts()
            await asyncio.sleep(.05)
        return None

    async def _capture_idle_baseline(self):
        with self.host_guard():
            self.idle_baseline = await self.idle_counts()

    async def action_replace_preview(self):
        with self.host_guard():
            self._replacing = True
            try:
                await self._replace_preview()
            finally:
                self._replacing = False

    async def _replace_preview(self):
        self._select_scene(Phase.IDLE)
        container = self.query_one("#chrome-widgets", Vertical)
        self._removed_widgets = [container, *container.query(Widget)]
        await container.remove()
        self._cached_input_area = self._cached_spinner_overlay = None
        identities = {id(widget) for widget in self._removed_widgets}
        leaks = Counter()
        for sid, metadata in self._anim_clock._metadata.items():
            owner = metadata.owner() if metadata.owner is not None else None
            if owner is not None and id(owner) in identities:
                leaks[(type(owner).__name__, self._anim_clock._sub_names[sid])] += 1
        for transition, registrations in self.hooks._registrations.items():
            for registration in registrations:
                if registration._owner_id in identities:
                    leaks[(transition, registration.name)] += 1
        if leaks:
            self._replacement_failed = True
            self.query_one("#chrome-failure", Static).update(f"Preview failed: retired owners {dict(leaks)}")
            for control in self.query("Input, Select, Checkbox, Slider"):
                control.disabled = True
            self.refresh_bindings()
            return
        self._removed_widgets.clear()
        await self.query_one("#main").mount(self.chrome_widgets(), before="#chrome-time")
        self._svc_theme._refresh_branding()
        self._svc_spinner.sync_frame_status()
        self.set_focus(None)

    async def action_quit(self):
        if not self._replacement_failed:
            self._select_scene(Phase.IDLE)
        self._stop_driver()
        for timer in self._debounce.values():
            timer.stop()
        self._debounce.clear()
        self.retire_stream()
        self.release_required()
        await App.action_quit(self)

    def print_quit_snapshot(self):
        for key, count in sorted(self.quit_snapshot.items()):
            baseline = self.mount_baseline[key]
            if count > baseline:
                print(f"CHROME quit {' / '.join(key)}: {count}; mount baseline {baseline}", file=sys.stderr)


def main(args: argparse.Namespace, parser: argparse.ArgumentParser, profile: ChromeProfile | None) -> None:
    try:
        requested = args.effects if args.effects is not None else ",".join(_GLITCH_SET + ("decrypt", "cascade"))
        effects = [name.strip() for name in requested.split(",") if name.strip()]
        unknown = [name for name in effects if name not in VALID_EFFECTS]
        if unknown or not effects:
            parser.error(f"unknown effects: {', '.join(unknown) or '(none)'}; valid: {', '.join(VALID_EFFECTS)}")
        text = args.text_file.read_text(encoding="utf-8") if args.text_file else PRESETS["Uplink log"]
        app = (ChromeMotionDemo if args.chrome else StreamEffectsDemo)(effects, text, args.tps)
        app.run()
        if args.chrome:
            app.print_quit_snapshot()
    finally:
        if profile is not None:
            profile.close()


if __name__ == "__main__":
    main(_ARGS, _PARSER, _PROFILE)
