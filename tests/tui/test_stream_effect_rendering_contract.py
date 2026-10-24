"""SER contracts preserve source, geometry, sampled state, and future work."""
from dataclasses import replace
import random

import pytest
from rich.cells import cell_len
from rich.console import Console
from rich.text import Text

from hermes_cli import stream_effects as se_mod
from hermes_cli.stream_effects import (
    _CONTINUOUS_EFFECTS, _FINITE_EFFECTS, STREAM_EFFECT_POLICY, VALID_EFFECTS,
    make_stream_effect,
)
from hermes_cli.tui.ansi import StreamPresentationInput
from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.resources import CapacityError, ResidentLedger


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def feed(effect, raw, pieces=None):
    assembler = StreamPresentationInput()
    units = []
    try:
        for piece in pieces or [raw]:
            units.extend(assembler.feed(piece))
        units.extend(assembler.finish())
        for unit in units:
            effect.register_token_tui(unit.text)
    finally:
        assembler.close()
    return units


def snapshot(effect, source):
    text = effect.render_tui(source, "#abcdef", "#123456")
    return text.plain, text.spans, text.style


@pytest.mark.parametrize("frames", [0, 12, 120])
def test_ser_gradient_finish_fades_through_intermediate_styles(frames):
    """Completion must fade through source colors instead of snapping to plain text."""
    from hermes_cli.tui.animation import lerp_color

    clock = Clock()
    effect = make_stream_effect({"enabled": "gradient_tail", "settle_frames": frames}, clock=clock)
    raw = "\x1b[1;4;38;2;32;64;96mAe\u0301 BC"
    source = Text.from_ansi(raw)
    source.style = "#123456"
    feed(effect, raw)
    console = Console(color_system="truecolor")
    initial = effect.render_tui(source.plain, "#abcdef", "#123456")
    initial_styles = style_runs(initial, console)
    canonical_styles = style_runs(source, console)
    effect.begin_finish_tui(clock.now)
    duration = min(frames / STREAM_EFFECT_POLICY.nominal_hz, STREAM_EFFECT_POLICY.max_duration_s)
    if frames:
        assert snapshot(effect, source.plain) == (initial.plain, initial.spans, initial.style)
        assert effect.needs_frame_tui()
        assert not effect.advance_tui(clock.now)
        assert effect.needs_frame_tui()
        for fraction in (.25, .5, .75):
            clock.now = duration * fraction
            assert effect.advance_tui(clock.now)
            rendered = effect.render_tui(source.plain, "#abcdef", "#123456")
            assert rendered.plain == source.plain
            for actual, start, end in zip(style_runs(rendered, console), initial_styles, canonical_styles):
                assert actual.color.get_truecolor().hex == lerp_color(
                    start.color.get_truecolor().hex, end.color.get_truecolor().hex, fraction)
                assert actual.bold == end.bold and actual.underline == end.underline
            assert effect.needs_frame_tui()
    clock.now = duration
    effect.advance_tui(clock.now)
    final = effect.render_tui(source.plain, "#abcdef", "#123456")
    assert final.plain == source.plain
    assert {span.style for span in final.spans} == {span.style for span in source.spans}
    assert style_runs(final, console) == canonical_styles
    assert not effect.needs_frame_tui()


def test_ser_gradient_finish_uses_elapsed_time_and_survives_lifecycle():
    """Late frames, retirement, and palette edits must preserve the finish deadline."""
    console = Console(color_system="truecolor")
    clock = Clock()

    def new(raw="\x1b[31me\u0301ABCDEF", **cfg):
        effect = make_stream_effect({"enabled": "gradient_tail", "length": 4,
                                     "settle_frames": 12, **cfg}, clock=clock)
        units = feed(effect, raw)
        plain = "".join(unit.text.plain for unit in units)
        effect.begin_finish_tui(0)
        return effect, plain

    regular, plain = new()
    irregular, _ = new()
    for instant in (.1, .2, .3, .4, .5):
        regular.advance_tui(instant)
    irregular.advance_tui(.5)
    assert snapshot(regular, plain) == snapshot(irregular, plain)
    repeated = snapshot(regular, plain)
    assert snapshot(regular, plain) == repeated
    regular.begin_finish_tui(.5)
    regular.register_token_tui("")
    before = regular.render_tui(plain, "#abcdef", "#123456")
    # Retire ANSI bytes, a multi-codepoint grapheme, and part of the active tail.
    regular.drop_prefix_tui(5)
    plain = plain[5:]
    after = regular.render_tui(plain, "#abcdef", "#123456")
    assert style_runs(after, console) == style_runs(before, console)[5:]
    palette = regular.render_tui(plain, "#fedcba", "#654321")
    assert palette.plain == plain
    assert palette.spans != after.spans
    assert snapshot(regular, plain) == (after.plain, after.spans, after.style)
    for effect in (regular, irregular):
        effect.advance_tui(1)
        assert not effect.needs_frame_tui()
        effect.begin_finish_tui(2)
        assert not effect.needs_frame_tui()
    regular.register_token_tui("X")
    regular.begin_finish_tui(2)
    assert regular.needs_frame_tui()
    regular.advance_tui(20)
    assert not regular.needs_frame_tui()
    for preserve in (False, True):
        for instant in (.5, 1):
            effect, _ = new()
            effect.advance_tui(instant)
            effect.clear_tui(preserve_phase=preserve)
            assert not effect.needs_frame_tui()
            assert effect.render_tui("", "#abcdef", "#123456").plain == ""
            effect.register_token_tui("new")
            effect.begin_finish_tui(2)
            assert effect.needs_frame_tui()
    effect, _ = new()
    effect.settle_tui()
    assert not effect.needs_frame_tui()
    for raw, cfg in (("", {}), ("abc", {"length": 0})):
        effect, _ = new(raw, **cfg)
        assert not effect.needs_frame_tui()
    effect, _ = new()
    effect.drop_prefix_tui(100)
    assert not effect.needs_frame_tui()
    for kind in set(VALID_EFFECTS) - {"gradient_tail"}:
        effect = make_stream_effect({"enabled": kind}, clock=clock)
        feed(effect, "abc")
        before = snapshot(effect, "abc"), effect.needs_frame_tui()
        effect.begin_finish_tui(0)
        assert (snapshot(effect, "abc"), effect.needs_frame_tui()) == before


@pytest.mark.parametrize("value, expected", [(0, 0), (6, 6), (120, 120), ("24", 24),
                                            (None, 12), (True, 12), (-1, 12), (121, 12), ("bad", 12)])
def test_ser_gradient_finish_receives_schema_duration(value, expected, monkeypatch):
    """The reader, factory, and constructor must share gradient duration normalization."""
    from hermes_cli.stream_effects import _EFFECT_MAP, STREAM_EFFECT_SCHEMA
    from hermes_cli.tui.widgets._stream_effect import _stream_effect_cfg

    monkeypatch.setattr("hermes_cli.config.read_raw_config", lambda: {
        "terminal": {"stream_effect": {"enabled": "gradient_tail", "settle_frames": value}}})
    cfg = _stream_effect_cfg()
    assert cfg[STREAM_EFFECT_SCHEMA["settle_frames"].internal_key] == expected
    assert "gradient_tail" in STREAM_EFFECT_SCHEMA["settle_frames"].effects
    for constructor in (make_stream_effect, _EFFECT_MAP["gradient_tail"]):
        clock = Clock()
        effect = constructor(cfg, clock=clock)
        feed(effect, "ABCD")
        effect.begin_finish_tui(clock.now)
        duration = min(expected / STREAM_EFFECT_POLICY.nominal_hz, STREAM_EFFECT_POLICY.max_duration_s)
        assert effect.needs_frame_tui() == bool(expected)
        effect.advance_tui(duration)
        assert not effect.needs_frame_tui()


@pytest.mark.parametrize("kind", VALID_EFFECTS)
def test_ser_same_sample_renders_identical_text_and_styles(kind):
    """Extra compositor paints must not choose a different glyph or color."""
    clock = Clock()
    effect = make_stream_effect({"stream_effect": kind}, clock=clock)
    feed(effect, "Hello world")
    for instant in (0, 0.1, 0.3, 1, 2.1):
        clock.now = instant
        effect.advance_tui(instant)
        before = snapshot(effect, "Hello world")
        for _ in range(3):
            assert snapshot(effect, "Hello world") == before
        assert not effect.tick_tui()


@pytest.mark.parametrize("kind", VALID_EFFECTS)
def test_ser_scramble_preserves_whitespace_and_cluster_width(kind):
    """Substitution must preserve whitespace and every non-ASCII cluster."""
    clock = Clock()
    effect = make_stream_effect({"stream_effect": kind}, clock=clock)
    raw = "a b\tc\n界 e\u0301 👩\u200d💻 ❤️"
    feed(effect, raw)
    for instant in (0, 0.2, 0.6, 1.5, 2.1):
        effect.advance_tui(instant)
        value = effect.render_tui(raw, "#abcdef", "#123456").plain
        assert cell_len(value) == cell_len(raw)
        assert [c for c in value if c.isspace()] == [c for c in raw if c.isspace()]
        for cluster in ("界", "e\u0301", "👩\u200d💻", "❤️"):
            assert cluster in value
    assert not effect.needs_frame_tui() or kind in {"shimmer", "breathe"}


@pytest.mark.parametrize("kind", VALID_EFFECTS)
def test_ser_cluster_boundaries_survive_fragmented_feeds(kind):
    """Split controls and joiners must never reveal partial escapes or clusters."""
    assembler = StreamPresentationInput()
    units = []
    pieces = ["\x1b[3", "1me", "\u0301", " ", "👩", "\u200d", "💻", "\x1b]8;;https://example.invalid", "\x1b", "\\L", "\x1b]8;;\x07", "\n", "tail", "\x1b["]
    for index, piece in enumerate(pieces):
        emitted = assembler.feed(piece)
        if index in (0, 1, 2, 4, 5, 6, 7, 8):
            assert not emitted or all(u.text.plain not in {"e", "👩", "\u200d", "💻"} for u in emitted)
        units.extend(emitted)
    units.extend(assembler.finish())
    assert "".join(u.raw for u in units) == "".join(pieces)
    visible = Text().join(u.text for u in units)
    assert visible.plain == "e\u0301 👩\u200d💻L\ntail"
    assert any(u.text.plain == "e\u0301" for u in units)
    assert any(u.text.plain == "👩\u200d💻" for u in units)
    assert visible.get_style_at_offset(Console(), 0).color.name == "color(1)"
    assert visible.get_style_at_offset(Console(), 6).link == "https://example.invalid"
    effect = make_stream_effect({"stream_effect": kind}, clock=lambda: 0)
    for unit in units:
        effect.register_token_tui(unit.text)
    effect.settle_tui()
    assert effect.render_tui(visible.plain, "#abcdef", "#123456").plain == visible.plain
    assembler.close()
    ledger = ResidentLedger(replace(POLICY, resident_payload_bytes=POLICY.projection_workspace_bytes(1)))
    occupied = ledger.reserve("occupied", ledger.available_bytes - 64)
    refused = StreamPresentationInput(ledger)
    with pytest.raises(CapacityError):
        refused.feed("\x1b]" + "x" * 10)
    refused.close()
    occupied.release()
    assert ledger.payload_bytes == ledger.metadata == 0


@pytest.mark.parametrize("kind", VALID_EFFECTS)
def test_ser_wrap_geometry_and_copy_use_canonical_source(kind):
    """Animated text must occupy the same rows before following source text."""
    raw = "Hello 界 e\u0301 👩\u200d💻 " * 8
    effect = make_stream_effect({"stream_effect": kind}, clock=lambda: 0)
    units = feed(effect, raw)
    for width in (20, 80):
        rendered = effect.render_tui(raw, "#abcdef", "#123456")
        console = Console(width=width)
        assert len(rendered.wrap(console, width)) == len(Text(raw).wrap(console, width))
    assert "".join(unit.raw for unit in units) == raw


@pytest.mark.parametrize("kind", ["cascade", "generator"])
def test_ser_idle_arrival_has_bounded_relative_reveal(kind):
    """Idle ticks must not consume the reveal time of later arrivals."""
    clock = Clock()
    effect = make_stream_effect({"stream_effect": kind}, clock=clock)
    clock.now = 100 / STREAM_EFFECT_POLICY.nominal_hz
    effect.advance_tui(clock.now)
    effect.register_token_tui("hello")
    assert effect.render_tui("hello", "#abcdef", "#123456").plain != "hello"
    assert effect.needs_frame_tui()
    effect.advance_tui(clock.now + STREAM_EFFECT_POLICY.max_duration_s)
    assert effect.render_tui("hello", "#abcdef", "#123456").plain == "hello"
    assert not effect.needs_frame_tui()


@pytest.mark.parametrize("kind", VALID_EFFECTS)
def test_ser_equal_elapsed_time_survives_jitter(kind):
    """Equal elapsed time must reach identical states through different schedules."""
    values = []
    for schedule in ([0.1, 0.2, 0.3, 0.5], [0.03, 0.41, 0.5]):
        random.seed(7)
        effect = make_stream_effect({"stream_effect": kind}, clock=lambda: 0)
        effect.register_token_tui("abcdef")
        for instant in schedule:
            effect.advance_tui(instant)
        values.append(snapshot(effect, "abcdef"))
    assert values[0] == values[1]


def test_ser_pending_generator_survives_unchanged_advance():
    """Future stagger deadlines must survive an unchanged intermediate frame."""
    effect = make_stream_effect({"stream_effect": "generator", "gen_stagger": 12,
                                 "gen_min_steps": 1, "gen_max_steps": 1}, clock=lambda: 0)
    effect.register_token_tui("ab")
    assert effect.advance_tui(1 / 12)
    assert not effect.advance_tui(2 / 12)
    assert effect.needs_frame_tui()
    effect.advance_tui(2)
    assert not effect.needs_frame_tui()


SER_CORPUS = "the quick brown fox jumps over a lazy dog, then returns home. "


def ser_text(size):
    return (SER_CORPUS * (size // len(SER_CORPUS) + 1))[:size]


def style_runs(text, console):
    return [text.get_style_at_offset(console, index) for index in range(len(text))]


@pytest.mark.parametrize("kind", sorted(_FINITE_EFFECTS))
@pytest.mark.parametrize("size", [80, 1024, 8192])
@pytest.mark.parametrize("shape", ["one", "chars"])
def test_ser_settled_effects_release_character_and_token_metadata(kind, size, shape):
    """Settled history must cost one plain run, not one record or span per token."""
    clock = Clock()
    effect = make_stream_effect({"stream_effect": kind}, clock=clock)
    raw = ser_text(size)
    for token in [raw] if shape == "one" else raw:
        effect.register_token_tui(token)
        assert len(effect._records) <= STREAM_EFFECT_POLICY.active_clusters
    clock.now = STREAM_EFFECT_POLICY.max_duration_s + 1
    effect.advance_tui(clock.now)
    rendered = effect.render_tui(raw, "#abcdef", "#123456")
    assert rendered.plain == raw
    assert effect._records == [] and not effect.needs_frame_tui()
    assert len(rendered.spans) <= 1
    styled = "".join(f"\x1b[3{index % 7 + 1}m{char}" for index, char in enumerate("colors")) + \
        "\x1b[0m \x1b]8;;https://example.invalid\x1b\\li\x1b]8;;\x1b\\nk"
    styled_effect = make_stream_effect({"stream_effect": kind}, clock=clock)
    units = feed(styled_effect, styled, list(styled))
    styled_effect.advance_tui(clock.now + STREAM_EFFECT_POLICY.max_duration_s + 1)
    expected = Text().join(unit.text for unit in units)
    expected.style = "#123456"
    assert expected.get_style_at_offset(Console(), 8).link == "https://example.invalid"
    settled = styled_effect.render_tui(expected.plain, "#abcdef", "#123456")
    console = Console()
    assert settled.plain == expected.plain
    assert style_runs(settled, console) == style_runs(expected, console)
    assert settled.spans == styled_effect._source.spans


def test_ser_active_tail_bounds_large_arrivals_without_text_loss():
    """A burst may animate only its tail; the settled prefix must show source text."""
    bound = STREAM_EFFECT_POLICY.active_clusters
    raw = ser_text(8192)
    for kind in sorted(_FINITE_EFFECTS):
        clock = Clock()
        effect = make_stream_effect({"stream_effect": kind}, clock=clock)
        for start in range(0, len(raw), 1000):
            effect.register_token_tui(raw[start:start + 1000])
            records = effect._records
            assert 0 < len(records) <= bound
            prefix = records[0].start
            assert prefix >= min(start + 1000, len(raw)) - 2 * bound
            assert effect.render_tui(raw[:start + 1000], "#abcdef", "#123456").plain[:prefix] == raw[:prefix]
        effect.advance_tui(STREAM_EFFECT_POLICY.max_duration_s + 1)
        assert effect.render_tui(raw, "#abcdef", "#123456").plain == raw
        assert not effect.needs_frame_tui()


@pytest.mark.parametrize("kind", sorted(_CONTINUOUS_EFFECTS))
def test_ser_continuous_effects_bound_spans_and_retire(kind):
    """Moving and breathing overlays must not grow with history or report settlement."""
    clock = Clock()
    effect = make_stream_effect({"stream_effect": kind}, clock=clock)
    styled = Text()
    for index, char in enumerate(ser_text(8192)):
        token = Text(char, style=("red", "green", "bold blue")[index // 50 % 3])
        styled.append_text(token)
        effect.register_token_tui(token)
    source_spans = len(effect._source.spans)
    assert source_spans == len(range(0, 8192, 50))
    window = 2 * 8 + 1
    for instant in (0.1, 1.0, 5.0, 60.0):
        clock.now = instant
        effect.advance_tui(instant)
        rendered = effect.render_tui(styled.plain, "#abcdef", "#123456")
        assert rendered.plain == styled.plain
        extra = len(rendered.spans) - source_spans
        assert extra <= (window + 2 if kind == "shimmer" else 1)
        assert effect.needs_frame_tui()
    effect.clear_tui()
    assert not effect.needs_frame_tui()

@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["breathe", "shimmer", "flash", "gradient_tail", "generator"])
async def test_ser_consumers_follow_frame_demand_and_motion_policy(kind, monkeypatch):
    """Mounted owners must release finite work and keep continuous labels live."""
    from textual.app import App
    from hermes_cli.tui.animation import AnimationClock
    from hermes_cli.tui.frame_screen import _HermesScreen
    from hermes_cli.tui.services.motion import MotionService
    from hermes_cli.tui.theme_manager import _defaults_as_strs, is_runtime_css_var
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    from hermes_cli.tui.widgets.thinking import _LabelLine

    monkeypatch.setattr("hermes_cli.tui.widgets._stream_effect._stream_effect_cfg",
                        lambda: {"stream_effect": kind})
    monkeypatch.setattr("hermes_cli.tui.widgets._typewriter_enabled", lambda: False)
    monkeypatch.setattr("hermes_cli.tui.widgets.renderers._cursor_blink_enabled", lambda: False)

    class Host(App):
        def __init__(self):
            super().__init__()
            self.now = 0.0
            self._reduced_motion = False
            self._anim_clock = AnimationClock(app=self, clock=lambda: self.now)
            self.motion = MotionService(self)

        def get_default_screen(self):
            return _HermesScreen()

        def get_css_variables(self):
            return {**super().get_css_variables(), **{k: v for k, v in _defaults_as_strs().items() if not is_runtime_css_var(k)}}

        def _sync_frame_status(self):
            pass

        def compose(self):
            yield LiveLineWidget()
            yield _LabelLine(kind)

    async with Host().run_test() as pilot:
        app = pilot.app
        live = app.query_one(LiveLineWidget)
        label = app.query_one(_LabelLine)
        live._se_effect = make_stream_effect({"stream_effect": kind}, clock=lambda: app.now)
        label._effect = make_stream_effect({"stream_effect": kind}, clock=lambda: app.now)
        live.append("hello ")
        label.tick_label("hello", "#abcdef", "#123456")
        assert live._se_effect.needs_frame_tui() == (kind not in {"flash", "gradient_tail"})
        assert (live._se_timer is not None) == (kind not in {"flash", "gradient_tail"})
        initial = snapshot(live._se_effect, "hello")
        app.now = 0.25
        live._se_tick()
        if kind == "breathe":
            assert snapshot(live._se_effect, "hello") != initial
        label.tick_label("changed", "#abcdef", "#123456")
        if kind in {"breathe", "shimmer"}:
            assert label._effect._source.plain == "changed"
            assert label._effect._origin == 0.0
            assert label._effect.needs_frame_tui()
        app.now = 3.0
        label.tick_label("latest", "#abcdef", "#123456")
        label.tick_label("latest", "#abcdef", "#123456")
        assert label._effect._source.plain == "latest"
        if kind not in {"breathe", "shimmer"}:
            assert not label._effect.needs_frame_tui()
        live.flush()
        assert live._buf == "hello "
        assert live._se_timer is None
        from hermes_cli.tui.messages import ReducedMotionChanged
        app._reduced_motion = True
        live.on_reduced_motion_changed(ReducedMotionChanged(True))
        assert live._se_timer is None
        await live.remove()
        assert live._presentation_input is None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["breathe", "shimmer", "flash", "gradient_tail", "generator"])
async def test_ser_thinking_owner_releases_label_subscriptions(kind, monkeypatch):
    """The real thinking owner must stop label callbacks on denial and retirement."""
    from unittest.mock import MagicMock
    from textual.app import App
    from hermes_cli.tui.animation import AnimationClock
    from hermes_cli.tui.frame_screen import _HermesScreen
    from hermes_cli.tui.theme_manager import _defaults_as_strs, is_runtime_css_var
    from hermes_cli.tui.widgets.thinking import ThinkingWidget, ThinkingMode

    class Host(App):
        def __init__(self):
            super().__init__()
            self._reduced_motion = False
            self.now = 0.0
            self._anim_clock = AnimationClock(app=self, clock=lambda: self.now)
            self.hooks = MagicMock()

        def get_default_screen(self):
            return _HermesScreen()

        def get_css_variables(self):
            return {**super().get_css_variables(), **{k: v for k, v in _defaults_as_strs().items() if not is_runtime_css_var(k)}}

        def _sync_frame_status(self):
            pass

        def compose(self):
            yield ThinkingWidget()

    async with Host().run_test() as pilot:
        app = pilot.app
        owner = app.query_one(ThinkingWidget)
        owner.activate(mode=ThinkingMode.LINE)
        await pilot.pause()
        label = owner._label_line
        label._effect = make_stream_effect({"stream_effect": kind}, clock=lambda: app.now)
        owner._get_label_text = lambda _elapsed: "hello"
        owner._sync_label_timer()
        assert (owner._label_timer is not None) == (kind not in {"flash", "gradient_tail"})
        first = owner._label_timer
        owner._sync_label_timer()
        assert owner._label_timer is first
        app._reduced_motion = True
        owner._tick_state()
        assert owner._label_timer is None
        assert label._shown_text == "hello"
        app.now = 4.0
        app._reduced_motion = False
        owner._tick_state()
        owner._tick_label()
        if kind not in {"breathe", "shimmer"}:
            assert owner._label_timer is None
        owner.display = False
        owner._tick_state()
        assert owner._label_timer is None
        owner.deactivate()
        assert owner._label_timer is None or not owner._label_timer.eligible


def test_ser_shimmer_arrivals_preserve_forward_motion():
    """Appending source must preserve the current wave and existing text styles."""
    clock = Clock()
    effect = make_stream_effect({'enabled': 'shimmer'}, clock=clock)
    effect.register_token_tui(Text('A' * 20, style='bold'))
    for instant, token, position in [(4.0, '', 13.6), (4.01, 'B', 13.744),
                                     (4.08, 'CD', 14.752)]:
        clock.now = instant
        effect.advance_tui(instant)
        before = effect.render_tui(effect._source.plain, '#abcdef', '#123456')
        count = len(before)
        effect.register_token_tui(token)
        after = effect.render_tui(effect._source.plain, '#abcdef', '#123456')
        console = Console(color_system='truecolor')
        assert style_runs(before, console) == style_runs(after, console)[:count]
        assert effect._phase == pytest.approx(position, abs=1e-9)
        assert effect.needs_frame_tui()
    assert effect._source.plain == 'A' * 20 + 'BCD'
    saved = snapshot(effect, effect._source.plain)
    assert not effect.advance_tui(clock.now)
    assert snapshot(effect, effect._source.plain) == saved


def test_ser_shimmer_wrap_follows_extended_text():
    """Source growth must extend the current sweep and retain missed-cycle travel."""
    def replay(samples):
        clock = Clock()
        effect = make_stream_effect({'enabled': 'shimmer'}, clock=clock)
        effect.register_token_tui('A' * 20)
        for instant, token in [(4.01, 'B'), (4.08, 'CD')]:
            clock.now = instant
            effect.register_token_tui(token)
        for instant in samples:
            clock.now = instant
            effect.advance_tui(instant)
        return effect

    assert replay([5.2])._phase == pytest.approx(30.88, abs=1e-9)
    assert replay([5.25])._phase == pytest.approx(-7.4, abs=1e-9)
    direct = replay([100.0])
    sampled = replay([5.2, 5.25, 10, 20, 50, 100])
    assert sampled._phase == pytest.approx(direct._phase, abs=1e-9)
    assert snapshot(sampled, sampled._source.plain) == snapshot(direct, direct._source.plain)


@pytest.mark.parametrize('schedule', ['regular', 'irregular', 'arrivals'])
def test_ser_shimmer_arrival_history_survives_frame_jitter(schedule):
    """Frame sampling must not change arrival, wrap, clear, or prefix semantics."""
    def replay(kind):
        clock = Clock()
        effect = make_stream_effect({'enabled': 'shimmer'}, clock=clock)
        events = [(0.5, 'append', 'A' * 20), (2.5, 'append', 'B'),
                  (4.08, 'append', ''), (5.0, 'drop', 18),
                  (6.0, 'preserve', 'XYZ'), (6.0, 'append', 'Q'),
                  (6.1, 'append', ''), (7.0, 'reset', 'DONE')]
        frames = ([i / 30 for i in range(241)] if kind == 'regular' else
                  [0.03, 1.1, 2.2, 4.0, 4.99, 5.4, 6.08, 7.2] if kind == 'irregular' else [])
        observed = []
        for instant, action, value in events:
            for frame in frames:
                if clock.now < frame < instant:
                    clock.now = frame
                    effect.advance_tui(frame)
            clock.now = instant
            if action == 'drop':
                effect.drop_prefix_tui(value)
            elif action in ('preserve', 'reset'):
                effect.clear_tui(preserve_phase=action == 'preserve')
                assert not effect.needs_frame_tui()
                effect.register_token_tui(value)
            else:
                effect.register_token_tui(value)
            observed.append((effect._phase, snapshot(effect, effect._source.plain)))
        clock.now = 8
        effect.advance_tui(8)
        observed.append((effect._phase, snapshot(effect, effect._source.plain)))
        effect.settle_tui()
        assert effect.needs_frame_tui()
        effect.clear_tui()
        assert not effect.needs_frame_tui()
        return observed

    for (position, rendered), (expected, output) in zip(replay(schedule), replay('arrivals')):
        assert position == pytest.approx(expected, abs=1e-9)
        assert rendered == output
    clock = Clock()
    effect = make_stream_effect({'enabled': 'shimmer'}, clock=clock)
    effect.register_token_tui('A' * 20)
    clock.now = (20 + 2 * effect._window) / (
        STREAM_EFFECT_POLICY.nominal_hz * se_mod._SHIMMER_ADVANCE_PER_TICK)
    effect.register_token_tui('B')
    assert effect._phase == pytest.approx(-effect._window, abs=1e-9)
