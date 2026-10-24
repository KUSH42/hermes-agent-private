"""C1b publication keeps optional frames bounded and off the event loop."""
from collections import deque
from dataclasses import replace
import builtins
import os
import random
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hermes_cli.tui.anim_engines import AnimParams, ENGINES
from hermes_cli.tui.animation_workers import (
    AnimationWorkerController, Command, ENGINE_ADAPTERS, EngineAdapter, Result, WORKER_POLICY,
    WorkerEngine, cell_geometry, display_bytes_max, display_runs_max, displayable,
    palette_charges, rows_bytes_max, validate_palette_result, validate_result,
)
from hermes_cli.tui.drawbraille_renderer import (
    DrawbrailleRenderer, build_palette_strips, compact_palette_rows, expand_palette_rows,
    resolve_frame_rows, rows_to_text,
)
from tests.tui.test_animation_worker_isolation import (
    ADAPTERS, FrozenController, overlay, sample, snapshot, stop, wait_for,
)

ROWS = (((chr(0x28ff), '#abcdef'),),)


def deliver(widget, controller, rows=ROWS, failure=(), **changes):
    """Dispatch through the real reservation and correspondence path."""
    owner = widget._worker_owner
    widget._worker_tick += 1
    command = sample(owner, widget._worker_tick, widget._anim_params.t,
                     params={'width': widget._anim_params.width, 'height': widget._anim_params.height},
                     config_revision=widget._worker_revision, **changes)
    assert controller.submit(owner, command)
    with controller.lock:
        assert controller.dispatch(command)
        controller.receive(Result(command, rows if not failure else (), failure))
    return command


def test_each_eligible_engine_matches_synchronous_output():
    """Every real adapter preserves colors and bounded skipped-tick simulation."""
    for key, factory in ENGINES.items():
        adapter = ENGINE_ADAPTERS[key]
        assert adapter.factory is factory
        assert adapter.stateful == bool(vars(factory()))
        adapters = {key: replace(adapter, eligible=True)}
        for multi, gradient in (((), False), ((), True), (('#abcdef', '#123456'), False)):
            controller = FrozenController(adapters=adapters)
            owner = controller.create(snapshot(engine_key=key, multi_colors=multi, gradient=gradient))
            worker = WorkerEngine(owner.command, adapters)
            engine = factory()
            renderer = DrawbrailleRenderer()
            renderer._resolved_color = '#abcdef'
            renderer._resolved_color_b = '#123456'
            renderer._resolved_multi_colors = list(multi)
            random.seed(810)
            expected = []
            previous = None
            for tick in (1, 2, 5, 20):
                params = AnimParams(40, 24, t=tick * 0.1, dt=0.1)
                steps = 1 if previous is None or not adapter.stateful else min(
                    WORKER_POLICY.catchup_steps, tick - previous)
                for index in range(steps):
                    frame = engine.next_frame(replace(params, t=params.t - (steps - 1 - index) * params.dt))
                text = renderer.render_resolved(frame, params.t + params.dt, gradient, 0.0, 0.5, True)
                expected.append((text.plain, resolve_frame_rows(
                    frame, params.t + params.dt, gradient, 0.0, 0.5, True,
                    '#abcdef', '#123456', multi)))
                previous = tick
            random.seed(810)
            for index, tick in enumerate((1, 2, 5, 20)):
                result = worker.sample(sample(owner, tick, tick * 0.1, alpha=0.5, fade_in_active=True,
                                             params={'width':40, 'height':24}))
                validate_result(result)
                assert result.rows == expected[index][1], key
                assert '\n'.join(''.join(run[0] for run in row) for row in result.rows) == expected[index][0]


def test_render_reads_prepared_frame_without_compute(monkeypatch):
    """Prepared publication performs no engine, renderer, or disk work."""
    widget, _, controller = overlay(monkeypatch)
    widget.update = Mock()
    deliver(widget, controller)
    monkeypatch.setattr(builtins, 'open', Mock(side_effect=AssertionError('no disk reads')))
    widget._orchestrator.get_engine = Mock(side_effect=AssertionError('no UI engine'))
    widget._renderer.render_frame = Mock(side_effect=AssertionError('no UI renderer'))
    widget._tick()
    assert widget.update.call_args.args[0].plain == chr(0x28ff)
    widget._orchestrator.get_engine.assert_not_called()
    widget._renderer.render_frame.assert_not_called()


def test_identical_frame_does_not_refresh(monkeypatch):
    """Value equality suppresses dirty publication across configuration revisions."""
    widget, _, controller = overlay(monkeypatch)
    widget.update = Mock()
    deliver(widget, controller)
    widget._tick()
    deliver(widget, controller, tuple(tuple(tuple(value for value in run) for run in row) for row in ROWS))
    widget._tick()
    assert widget.update.call_count == 1
    widget._worker_revision += 1
    deliver(widget, controller)
    widget._tick()
    assert widget.update.call_count == 1
    assert not controller.conversions


def test_resize_and_skin_revision_reject_stale_results(monkeypatch):
    """Dispatched samples remain valid with newer pending work; stale outcomes cannot count."""
    widget, _, controller = overlay(monkeypatch)
    widget.update = Mock()
    owner = widget._worker_owner
    first = deliver(widget, controller)
    second = sample(owner, tick=first.tick + 1)
    assert controller.submit(owner, second)
    widget._worker_tick = second.tick
    widget._tick()
    assert widget.update.call_count == 1
    for command in (first, replace(first, tick=1000), replace(first, tick=0)):
        with controller.lock:
            controller.receive(Result(command, ROWS, ('SyntheticFailure',)))
        widget._tick()
    assert widget._engine_failure_count == 0 and widget.update.call_count == 1
    deliver(widget, controller, failure=('SyntheticFailure',))
    widget._anim_params.width += 1
    widget._tick()
    assert widget._engine_failure_count == 0
    deliver(widget, controller)
    widget._renderer._resolved_color = '#fedcba'
    widget._tick()
    assert widget.update.call_count == 1


def test_prepared_cache_stays_within_memory_bound(monkeypatch):
    """Admission charges displayed Text even after row aliases and owners are cleared."""
    import hermes_cli.tui.animation_workers as module
    policy = replace(WORKER_POLICY, result_bytes_max=32, aggregate_bytes_max=96)
    monkeypatch.setattr(module, 'WORKER_POLICY', policy)
    widget, _, controller = overlay(monkeypatch)
    widget.update = Mock()
    deliver(widget, controller)
    widget._tick()
    owner = widget._worker_owner
    assert controller.retained_bytes == 38
    with controller.lock:
        controller.row_slots.pop(('cache', owner.command.owner_id))
    assert controller.retained_bytes == 19
    widget._engine_failure_count = 2
    # Rows fit, but displayed Text plus rows plus conversion do not fit.
    monkeypatch.setattr(module, 'WORKER_POLICY', replace(policy, aggregate_bytes_max=56))
    deliver(widget, controller)
    widget._tick()
    assert widget._engine_failure_count == 2 and widget.update.call_count == 1
    assert controller.retained_bytes == 19
    monkeypatch.setattr(module, 'WORKER_POLICY', policy)
    deliver(widget, controller)
    widget._update_heat_and_burst = Mock(return_value=True)
    widget._tick()
    assert widget._engine_failure_count == 0 and not controller.conversions
    assert controller.retained_bytes == 19
    widget._update_heat_and_burst = Mock(return_value=False)
    deliver(widget, controller)
    widget._renderer.start_fade_out(replace(widget._cfg, fade_out_frames=1))
    widget._do_hide = Mock(side_effect=widget._stop_anim)
    widget._tick()
    assert not controller.conversions and controller.retained_bytes == 19
    widget._release_displayed_worker_text()
    assert controller.retained_bytes == 0
    # A reservation that cannot fit skips sampling without releasing the owner.
    other = controller.create(snapshot())
    with controller.lock:
        assert controller.dispatch(sample(other))
        assert controller._usage() <= policy.aggregate_bytes_max
        controller.displayed[100] = 64
        assert not controller.dispatch(sample(other, tick=2))
    assert not other.released


def test_fade_duration_ignores_dropped_samples(monkeypatch):
    """Fade ownership lasts until completed hide, independently of worker outcomes."""
    widget, _, controller = overlay(monkeypatch, fade_out_frames=3)
    owner = widget._worker_owner
    widget._renderer.start_fade_out(widget._cfg)
    widget._do_hide = Mock(side_effect=widget._stop_anim)
    deliver(widget, controller, failure=('SyntheticFailure',))
    widget._tick()
    assert not owner.released
    widget._tick()
    assert not owner.released
    widget._tick()
    widget._do_hide.assert_called_once()
    assert owner.released and widget._worker_owner is None


def test_malformed_or_oversized_frame_cannot_reach_textual(monkeypatch):
    """The exact wire limits admit equality and reject unsafe text before construction."""
    owner = FrozenController(adapters=ADAPTERS).create(snapshot())
    command = sample(owner)
    assert validate_result(Result(command, ())) == 0
    assert validate_result(Result(command, ((),))) == 0
    exact = tuple(((chr(0x28ff) * 20, '#AaBbCc'),) for _ in range(12))
    assert validate_result(Result(command, exact)) == 12 * (60 + 16)
    invalid = [list(ROWS), (list(ROWS[0]),), ((('x', '#abcdef'),),), ((('', '#abcdef'),),),
               ((('\n', '#abcdef'),),), ((('\t', '#abcdef'),),), ((('é', '#abcdef'),),),
               (((' ', 'red'),),), (((' ', '#abc'),),), (((1, '#abcdef'),),),
               (((' ' * 21, '#abcdef'),),), tuple(() for _ in range(13))]
    for rows in invalid:
        with pytest.raises(ValueError):
            validate_result(Result(command, rows))
    with pytest.raises(ValueError):
        validate_result(Result(command, ROWS, ('SyntheticFailure',)))
    with pytest.raises(ValueError):
        validate_result(Result(sample(owner, params={'width':0}), ROWS))
    import hermes_cli.tui.animation_workers as module
    monkeypatch.setattr(module, 'WORKER_POLICY', replace(WORKER_POLICY, result_bytes_max=19, result_runs_max=1))
    assert validate_result(Result(command, ROWS)) == 19
    with pytest.raises(ValueError):
        validate_result(Result(command, (((chr(0x28ff) * 2, '#abcdef'),),)))
    with pytest.raises(ValueError):
        validate_result(Result(command, (((' ', '#abcdef'), (' ', '#abcdef')),)))
    widget, _, controller = overlay(monkeypatch)
    widget.update = Mock()
    deliver(widget, controller, ((('x', '#abcdef'),),))
    widget._tick()
    widget.update.assert_not_called()
    assert widget._engine_failure_count == 1


def maximum_rows(reverse=False):
    """Derive the approved 256 KiB/12,000-run fixture and assert both limits."""
    spaces = (WORKER_POLICY.result_runs_max * (16 + 6) - WORKER_POLICY.result_bytes_max) // 2
    colors = ('#abcdef', '#123456')
    rows = []
    for row in range(60):
        runs = []
        for column in range(200):
            text = ''.join(' ' if (row * 400 + column * 2 + i) < spaces else chr(0x28ff) for i in range(2))
            runs.append((text, colors[(column + reverse) % 2]))
        rows.append(tuple(runs))
    rows = tuple(rows)
    owner = FrozenController(adapters=ADAPTERS).create(snapshot())
    result = Result(sample(owner, params={'width':400, 'height':60}), rows)
    assert validate_result(result) == WORKER_POLICY.result_bytes_max
    assert sum(len(row) for row in rows) == WORKER_POLICY.result_runs_max
    return rows


def test_apply_step_makes_one_text_build_and_one_update(monkeypatch):
    """One conversion per changed frame preserves B's deterministic overrun gate."""
    from hermes_cli.tui import drawbraille_renderer as renderer
    from hermes_cli.tui.animation import AnimationClock, FRAME_POLICY
    widget, app, controller = overlay(monkeypatch)
    widget._anim_params.width, widget._anim_params.height = 400, 60
    widget.update = Mock()
    build = Mock(wraps=renderer.rows_to_text)
    monkeypatch.setattr(renderer, 'rows_to_text', build)
    for rows in (maximum_rows(), maximum_rows(True), maximum_rows(True)):
        deliver(widget, controller, rows)
        widget._tick()
    assert build.call_count == 2 and widget.update.call_count == 2
    clock_time = [0.0]
    clock = AnimationClock(clock=lambda: clock_time[0])
    elapsed = [FRAME_POLICY.decoration_seconds / 2]
    def apply():
        widget._tick()
        clock_time[0] += elapsed[0]
    handle = clock.subscribe(1, apply)
    deliver(widget, controller, maximum_rows())
    clock.frame(legacy=True)
    assert not clock._metadata[handle._sub_id].suspended
    elapsed[0] = FRAME_POLICY.decoration_seconds * 2
    deliver(widget, controller, maximum_rows(True))
    clock.frame(legacy=True)
    assert clock._metadata[handle._sub_id].suspended
    oversized = maximum_rows() + (((' ', '#abcdef'),),)
    with pytest.raises(ValueError):
        validate_result(Result(sample(widget._worker_owner, params={'height':61, 'width':400}), oversized))


# ── Publication amendment P: fixtures ────────────────────────────────────────

GLYPHS = (chr(0x28ff), chr(0x2836))
STOPS = ('#ff0000', '#00ff00', '#0000ff')
# mode -> palette -> (color, color_b, multi_colors, gradient)
DENSE_COLORS = {
    'single': (('#00d7ff', '#8800ff', (), False), ('#8800ff', '#00d7ff', (), False)),
    'gradient': (('#00d7ff', '#8800ff', (), True), ('#8800ff', '#00d7ff', (), True)),
    'multicolor': (('#00d7ff', '#8800ff', STOPS, False), ('#00d7ff', '#8800ff', STOPS[::-1], False)),
}
# (cells, mode) -> (rows charge, display charge, runs): the fixture table of amendment P-3.
DENSE_CHARGES = {
    ((200, 60), 'single'): (36976, 36960, 60), ((240, 80), 'single'): (58896, 58880, 80),
    ((200, 60), 'gradient'): (37920, 36960, 60), ((240, 80), 'gradient'): (60160, 58880, 80),
    ((200, 60), 'multicolor'): (40160, 228000, 12000), ((240, 80), 'multicolor'): (62720, 364800, 19200),
}
# C1a "Measurement method and limits": gradient, hue shift, alpha, fade-in, multicolor stops.
COLOR_CONFIGS = (
    (False, 0.0, 1.0, False, ()), (True, 0.0, 1.0, False, ()), (False, 0.3, 1.0, False, ()),
    (True, 0.3, 0.35, False, ()), (False, 0.3, 1.0, False, STOPS[:1]), (False, 0.3, 1.0, False, STOPS[:2]),
    (False, 0.3, 1.0, False, STOPS), (False, 0.3, 0.35, False, STOPS), (False, 0.3, 0.5, True, STOPS),
    (False, 0.3, 0.0, True, STOPS),
)
MATRIX_TICKS = (1, 2, 3, 4, 8, 16, 32, 64)
MATRIX_SEED = 20261011
RESIZE_CELLS = ((80, 24), (200, 60), (120, 40), (240, 80), (80, 24))
PALETTE = ((chr(0x28ff), ('#abcdef',)),)


def dense_frame_text(cw, ch, glyph):
    return '\n'.join(glyph * cw for _ in range(ch))


def dense_run_rows(cw, ch, mode, palette, glyph):
    """The synchronous reference: the unchanged resolver on a fully occupied canvas."""
    color, color_b, multi, gradient = DENSE_COLORS[mode][palette]
    return resolve_frame_rows(dense_frame_text(cw, ch, glyph), 1 / 15, gradient, 0.0, 1.0, False,
                              color, color_b, multi)


def dense_palette_rows(cw, ch, mode, palette, glyph):
    rows = compact_palette_rows(dense_run_rows(cw, ch, mode, palette, glyph))
    if ((cw, ch), mode) in DENSE_CHARGES:
        assert palette_charges(rows) == DENSE_CHARGES[(cw, ch), mode]
    return rows


def exact_policy_rows(cw, ch, palette, glyph):
    """Dense multicolor content in which every row holds its own foregrounds object."""
    rows = tuple((text, tuple(list(foregrounds)))
                 for text, foregrounds in dense_palette_rows(cw, ch, 'multicolor', palette, glyph))
    assert palette_charges(rows) == (rows_bytes_max(cw, ch), display_bytes_max(cw, ch),
                                     display_runs_max(cw, ch))
    return rows


class DenseFixtureEngine:
    """Module-level so that a spawn child can import it; the glyph follows the call count."""

    def __init__(self):
        self.calls = 0

    def next_frame(self, params):
        self.calls += 1
        cw, ch = cell_geometry(params.width, params.height)
        return dense_frame_text(cw, ch, GLYPHS[(self.calls + 1) % 2])


def ordinary_run_verdict(applications, suspensions, p95_ns, threshold_ns):
    """Own the ordinary-subscriber acceptance decision of amendment P-2."""
    if suspensions > 0 or applications < 230:
        return False, 'incomplete'
    if p95_ns > threshold_ns:
        return False, 'threshold'
    return True, 'passed'


def dense_run_count_ok(minimum, cw, ch):
    """A hue shift can merge the two cells at the fold of each row."""
    return minimum >= (cw - 1) * ch


def matrix_sequence(key, cells, vertical, trail, config, ticks=MATRIX_TICKS):
    """Return (run rows, prepared worker result) per tick for one real-engine sequence."""
    from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
    gradient, hue, alpha, fade_in, stops = config
    adapter = replace(ENGINE_ADAPTERS[key], eligible=True)
    adapters = {key: adapter}
    owner = FrozenController(adapters=adapters).create(snapshot(
        engine_key=key, trail_decay=trail, color='#00d7ff', color_b='#8800ff',
        multi_colors=stops, gradient=gradient, hue_shift_speed=hue))
    changes = {'width': cells[0] * 2, 'height': cells[1] * 4, 'dt': 1 / 15, 'vertical': vertical,
               'heat': 1.0, 'trail_decay': trail}
    commands = [sample(owner, tick, (tick - 1) / 15, params=changes, alpha=alpha, fade_in_active=fade_in)
                for tick in ticks]
    random.seed(MATRIX_SEED)
    engine = adapter.factory()
    orchestrator = AnimOrchestrator(SimpleNamespace())
    orchestrator._current_engine_instance = engine
    expected = []
    previous = None
    for command in commands:
        params = AnimParams(**dict(command.params))
        steps = 1 if previous is None or not adapter.stateful else min(
            WORKER_POLICY.catchup_steps, command.tick - previous)
        for index in range(steps):
            frame = engine.next_frame(replace(params, t=params.t - (steps - 1 - index) * params.dt))
        frame = orchestrator.apply_external_trail(frame, params, SimpleNamespace(trail_decay=trail))
        expected.append(resolve_frame_rows(frame, command.render_t, gradient, hue, alpha, fade_in,
                                           '#00d7ff', '#8800ff', stops))
        previous = command.tick
    random.seed(MATRIX_SEED)
    worker = WorkerEngine(owner.command, adapters, 'strips')
    return [(rows, worker.sample(command)) for rows, command in zip(expected, commands)]


COVERAGE_GROUPS = ('dense', *ENGINE_ADAPTERS)


def coverage_cases(group=None):
    """Yield (label, run rows, prepared worker result) for each required coverage case of P-3.

    A group is 'dense' or one adapter key. The suite limits one test to 30 seconds, so each
    coverage test runs once per group.
    """
    adapters = {'dense': EngineAdapter(True, False, DenseFixtureEngine)}
    for cw, ch in ((200, 60), (240, 80)) if group in (None, 'dense') else ():
        for mode, palettes in DENSE_COLORS.items():
            for palette, (color, color_b, multi, gradient) in enumerate(palettes):
                owner = FrozenController(adapters=adapters).create(snapshot(
                    engine_key='dense', color=color, color_b=color_b, multi_colors=multi, gradient=gradient))
                command = sample(owner, 1, 0.0, params={'width': cw * 2, 'height': ch * 4, 'dt': 1 / 15})
                result = WorkerEngine(owner.command, adapters, 'strips').sample(command)
                assert palette_charges(result.rows) == DENSE_CHARGES[(cw, ch), mode]
                yield f'dense-{mode}-{cw}x{ch}-{palette}', dense_run_rows(cw, ch, mode, palette, GLYPHS[0]), result
    for key in ENGINE_ADAPTERS if group is None else {group} & set(ENGINE_ADAPTERS):
        # Part A: both geometries, both orientations, both trail values, three-stop multicolor.
        for cells in ((80, 24), (12, 58)):
            for vertical in (False, True):
                for trail in (0.0, 0.8):
                    for index, (rows, result) in enumerate(matrix_sequence(key, cells, vertical, trail, COLOR_CONFIGS[6])):
                        yield f'{key}-A-{cells}-{vertical}-{trail}-{MATRIX_TICKS[index]}', rows, result
        # Part B: each color configuration at 80 x 24.
        for number, config in enumerate(COLOR_CONFIGS):
            for index, (rows, result) in enumerate(matrix_sequence(key, (80, 24), False, 0.8, config)):
                yield f'{key}-B-{number}-{MATRIX_TICKS[index]}', rows, result


def cell_colors(strips):
    """Return (text, per-cell foreground names) for each strip."""
    return [(strip.text, [segment.style.color.name for segment in strip for _ in segment.text])
            for strip in strips]


def text_colors(text):
    """Return (text, per-cell foreground names) for each line of a Rich Text."""
    colors = [None] * len(text.plain)
    for span in text.spans:
        colors[span.start:span.end] = [span.style.color.name] * (span.end - span.start)
    lines = []
    offset = 0
    for line in text.plain.split('\n'):
        lines.append((line, colors[offset:offset + len(line)]))
        offset += len(line) + 1
    return lines


def prepared_overlay(monkeypatch, controller=None, **cfg_values):
    controller = controller or FrozenController(adapters=ADAPTERS, publication='strips')
    widget, app, controller = overlay(monkeypatch, controller, **cfg_values)
    widget.update = Mock()
    widget.refresh = Mock()
    return widget, app, controller


def colored(color, glyph=chr(0x28ff)):
    return ((glyph, (color,)),)


def publish(controller, owner, tick, rows=PALETTE, failure=()):
    """Dispatch and receive one prepared result; return False when dispatch refuses it."""
    command = sample(owner, tick)
    with controller.lock:
        admitted = controller.dispatch(command)
    if admitted:
        controller.receive_prepared(Result(command, rows if not failure else (), failure))
    return admitted


def deliver_prepared(widget, controller, rows=PALETTE, failure=(), raw=None, **changes):
    """Dispatch under the mailbox lock; receive with the lock free, as the controller thread does."""
    owner = widget._worker_owner
    widget._worker_tick += 1
    command = sample(owner, widget._worker_tick, widget._anim_params.t,
                     params={'width': widget._anim_params.width, 'height': widget._anim_params.height},
                     config_revision=widget._worker_revision, **changes)
    assert controller.submit(owner, command)
    with controller.lock:
        assert controller.dispatch(command)
    controller.receive_prepared(raw(command) if raw else Result(command, rows if not failure else (), failure))
    return command


# ── Publication amendment P: tests ───────────────────────────────────────────

@pytest.mark.parametrize('group', COVERAGE_GROUPS)
def test_prepared_publication_preserves_required_foregrounds(group):
    """Exact output: a compact form that drops or merges a color fails against the unchanged resolver."""
    count = 0
    for label, rows, result in coverage_cases(group):
        count += 1
        assert result.rows == compact_palette_rows(rows), label
        assert expand_palette_rows(result.rows) == rows, label
        foregrounds = [row[1] for row in result.rows if row]
        assert len({id(value) for value in foregrounds}) == len(set(foregrounds)), label
        assert cell_colors(build_palette_strips(result.rows)) == text_colors(rows_to_text(rows)), label
    assert count == (12 if group == 'dense' else (2 * 2 * 2 + len(COLOR_CONFIGS)) * len(MATRIX_TICKS))
    equal_entries = ((chr(0x28ff) * 3, ('#abcdef',) * 3),)
    assert expand_palette_rows(equal_entries) == (((chr(0x28ff) * 3, '#abcdef'),),)
    assert equal_entries != ((chr(0x28ff) * 3, ('#abcdef',)),)
    assert compact_palette_rows(((), ((' ', '#abcdef'), (chr(0x28ff), '#123456')))) == (
        (), (' ' + chr(0x28ff), ('#abcdef', '#123456')))


@pytest.mark.parametrize('group', COVERAGE_GROUPS)
def test_result_limits_preserve_required_overlay_coverage(group):
    """Geometry limits must admit every required frame; a failing case blocks adapter enablement."""
    for label, _, result in coverage_cases(group):
        cw, ch = cell_geometry(*result.geometry)
        rows_charge, display_charge = validate_palette_result(result)
        assert rows_charge <= rows_bytes_max(cw, ch) and display_charge <= display_bytes_max(cw, ch), label
        assert palette_charges(result.rows)[2] <= display_runs_max(cw, ch), label
    # Retained-engine resize: one engine instance must fit each new canvas.
    for key in {group} & set(ENGINE_ADAPTERS):
        adapters = {key: replace(ENGINE_ADAPTERS[key], eligible=True)}
        owner = FrozenController(adapters=adapters).create(snapshot(
            engine_key=key, trail_decay=0.8, hue_shift_speed=0.3, multi_colors=STOPS))
        random.seed(MATRIX_SEED)
        worker = WorkerEngine(owner.command, adapters, 'strips')
        engine = worker.orchestrator._current_engine_instance
        for tick, (cw, ch) in enumerate(RESIZE_CELLS, start=1):
            result = worker.sample(sample(owner, tick, (tick - 1) / 15, params={
                'width': cw * 2, 'height': ch * 4, 'dt': 1 / 15, 'heat': 1.0, 'trail_decay': 0.8}))
            validate_palette_result(result)
            assert worker.orchestrator._current_engine_instance is engine, key


def test_maximum_fixture_reaches_both_result_limits():
    """The dispatch reservation must bound every valid result; the ceiling fixture proves equality."""
    owner = FrozenController(adapters=ADAPTERS).create(snapshot())
    command = sample(owner, params={'width': 480, 'height': 320})
    rows = exact_policy_rows(240, 80, 0, GLYPHS[0])
    assert palette_charges(rows) == (366080, 364800, 19200)
    charges = validate_palette_result(Result(command, rows))
    assert charges == (rows_bytes_max(240, 80), display_bytes_max(240, 80))
    assert sum(charges) == rows_bytes_max(240, 80) + display_bytes_max(240, 80)
    text, foregrounds = rows[0]
    for oversized in (rows + (rows[0],), ((text + GLYPHS[0], foregrounds + ('#000000',)),) + rows[1:],
                      ((text, foregrounds + ('#000000',)),) + rows[1:]):
        with pytest.raises(ValueError):
            validate_palette_result(Result(command, oversized))


def test_prepared_mode_is_isolated_from_production_defaults():
    """Design approval must not change production: rows mode stays the default everywhere."""
    from hermes_cli.tui.app import HermesApp
    assert AnimationWorkerController().publication == 'rows'
    assert HermesApp.animation_workers(SimpleNamespace()).publication == 'rows'
    owner = FrozenController(adapters=ADAPTERS).create(snapshot())
    assert WorkerEngine(owner.command, ADAPTERS).sample(sample(owner)).rows == (((chr(0x2801), '#abcdef'),),)
    assert WorkerEngine(owner.command, ADAPTERS, 'strips').sample(sample(owner)).rows == (
        (chr(0x2801), ('#abcdef',)),)
    with pytest.raises(ValueError):
        AnimationWorkerController(publication='text')


def test_palette_validation_rejects_each_malformed_shape(monkeypatch, caplog):
    """Malformed output must never reach Rich construction, and AW-3 counting must hold in prepared mode."""
    from hermes_cli.tui import drawbraille_renderer as renderer
    widget, _, controller = prepared_overlay(monkeypatch)
    deliver_prepared(widget, controller)
    widget._tick()
    frame = widget._worker_frame
    assert frame is not None and cell_geometry(20, 12) == (10, 3)
    build = Mock(wraps=renderer.build_palette_strips)
    monkeypatch.setattr(renderer, 'build_palette_strips', build)
    glyph = chr(0x28ff)
    malformed = [
        [(glyph, ('#abcdef',))],                                    # rows is not a tuple
        PALETTE * 4,                                                # more than ch rows
        ((glyph,),), ([glyph, ('#abcdef',)],), (glyph,),            # a row is not () or a 2-tuple
        (('', ('#abcdef',)),), (('x', ('#abcdef',)),), ((1, ('#abcdef',)),), (('\n', ('#abcdef',)),),
        ((glyph * 11, ('#abcdef',)),),                              # longer than cw
        ((glyph, ['#abcdef']),), ((glyph * 3, ('#abcdef',) * 2),), ((glyph, ()),),
        ((glyph, ('red',)),), ((glyph, (1,)),), ((glyph, ('#abc',)),),
    ]
    for rows in malformed:
        widget._engine_failure_count = 0
        command = deliver_prepared(widget, controller, rows)
        assert controller.results[command.owner_id].failure == ('ValidationError',), rows
        widget._tick()
        assert widget._engine_failure_count == 1 and widget._worker_frame is frame, rows
    build.assert_not_called()
    assert 'animation result validation failed' in caplog.text
    # A valid worker failure keeps its own payload; a failure that also holds rows does not.
    widget._engine_failure_count = 0
    command = deliver_prepared(widget, controller, failure=('SyntheticFailure',))
    assert controller.results[command.owner_id].failure == ('SyntheticFailure',)
    widget._tick()
    assert widget._engine_failure_count == 1
    command = deliver_prepared(widget, controller, raw=lambda c: Result(c, PALETTE, ('SyntheticFailure',)))
    assert controller.results[command.owner_id].failure == ('ValidationError',)
    widget._tick()
    assert widget._engine_failure_count == 2
    build.assert_not_called()
    # An unread failure that a newer outcome replaces is superseded, not counted.
    widget._engine_failure_count = 0
    deliver_prepared(widget, controller, failure=('SyntheticFailure',))
    deliver_prepared(widget, controller, colored('#123456'))
    widget._tick()
    assert widget._engine_failure_count == 0 and widget._worker_frame is not frame


def test_prepared_receipt_aliases_equal_rows_and_drops_abandoned_builds(monkeypatch, caplog):
    """The ledger and the stale-result rule must hold when Rich construction leaves the event loop."""
    from hermes_cli.tui import drawbraille_renderer as renderer
    widget, _, controller = prepared_overlay(monkeypatch)
    owner_id = widget._worker_owner.command.owner_id
    build = Mock(wraps=renderer.build_palette_strips)
    monkeypatch.setattr(renderer, 'build_palette_strips', build)
    deliver_prepared(widget, controller)
    widget._tick()
    first = widget._worker_frame
    assert build.call_count == 1 and widget.refresh.call_count == 1
    charge = first.rows_charge + first.display_charge
    assert controller.retained_bytes == charge
    # Rows equal to the displayed frame: no build, no refresh, counter reset.
    widget._engine_failure_count = 2
    deliver_prepared(widget, controller, colored('#abcdef'))
    assert controller.frames[('mail', owner_id)] is first
    widget._tick()
    assert (build.call_count, widget.refresh.call_count, widget._engine_failure_count) == (1, 1, 0)
    assert widget._worker_frame is first
    # Unequal rows: one build and one refresh.
    deliver_prepared(widget, controller, colored('#123456'))
    second = controller.frames[('mail', owner_id)]
    assert second is not first and build.call_count == 2
    # Rows equal to the unread mail entry frame: that frame again, no build; its swap refreshes once.
    deliver_prepared(widget, controller, colored('#123456'))
    assert controller.frames[('mail', owner_id)] is second and build.call_count == 2
    widget._tick()
    assert widget._worker_frame is second and widget.refresh.call_count == 2
    # With an unread mail entry of other rows, rows equal to the displayed frame are built again.
    deliver_prepared(widget, controller, colored('#abcdef'))
    deliver_prepared(widget, controller, colored('#123456'))
    assert controller.frames[('mail', owner_id)] is not second and build.call_count == 4
    widget._tick()
    assert widget.refresh.call_count == 3 and widget._worker_frame is not second
    # Rows equal to an accepted frame, with no mail entry: that frame, no build.
    deliver_prepared(widget, controller, colored('#fedcba'))
    result = widget._read_worker_mailbox(widget._worker_owner, widget._anim_params)
    accepted = controller.frames[('accepted', owner_id)]
    assert result.rows is accepted.rows and ('mail', owner_id) not in controller.frames
    built = build.call_count
    deliver_prepared(widget, controller, colored('#fedcba'))
    assert controller.frames[('mail', owner_id)] is accepted and build.call_count == built
    widget._tick()
    assert widget._worker_frame is accepted
    shown = accepted.rows_charge + accepted.display_charge
    assert controller.retained_bytes == shown
    # A second receipt of the same result returns at step 1.
    command = deliver_prepared(widget, controller, colored('#00ff00'))
    mail = controller.frames[('mail', owner_id)]
    built = build.call_count
    controller.receive_prepared(Result(command, colored('#0000ff')))
    assert controller.frames[('mail', owner_id)] is mail and build.call_count == built
    widget._tick()
    shown = mail.rows_charge + mail.display_charge
    # A result sampled for an earlier geometry is not read and causes no swap.
    refreshes = widget.refresh.call_count
    deliver_prepared(widget, controller, colored('#ff00ff'))
    widget._anim_params.width += 2
    widget._tick()
    assert widget._worker_frame is mail and widget.refresh.call_count == refreshes
    assert controller.retained_bytes == shown
    # A raising build is logged and counts one failure.
    monkeypatch.setattr(renderer, 'build_palette_strips', Mock(side_effect=RuntimeError('synthetic build')))
    deliver_prepared(widget, controller, colored('#ffff00'))
    assert 'animation strip build failed' in caplog.text and 'synthetic build' in caplog.text
    widget._tick()
    assert widget._engine_failure_count == 1 and widget._worker_frame is mail
    # A blocked build that the owner release or close() abandons publishes nothing.
    for abandon in ('release', 'close'):
        entered, proceed = threading.Event(), threading.Event()

        def blocked(rows, base_style=None):
            entered.set()
            assert proceed.wait(8)
            return build(rows, base_style)
        monkeypatch.setattr(renderer, 'build_palette_strips', blocked)
        owner = widget._worker_owner
        widget._worker_tick += 1
        command = sample(owner, widget._worker_tick, params={
            'width': widget._anim_params.width, 'height': widget._anim_params.height})
        assert controller.submit(owner, command)
        with controller.lock:
            assert controller.dispatch(command)
        assert controller.retained_bytes > shown
        thread = threading.Thread(target=controller.receive_prepared, args=(Result(command, colored('#00ffff')),))
        thread.start()
        assert entered.wait(8)
        if abandon == 'release':
            widget._stop_anim()
            assert owner.released
        else:
            controller.close()
        proceed.set()
        thread.join(8)
        assert not thread.is_alive()
        assert owner_id not in controller.results and owner_id not in controller.running
        assert ('mail', owner_id) not in controller.frames
        assert controller.retained_bytes == shown
        if abandon == 'release':
            # A result for an owner released before receipt leaves running at step 1.
            with controller.lock:
                controller.running[owner_id] = command
            controller.receive_prepared(Result(command, colored('#00ffff')))
            assert owner_id not in controller.running and owner_id not in controller.results
            widget._start_anim()
            owner_id = widget._worker_owner.command.owner_id


# ── Publication amendment P: mounted harness ─────────────────────────────────

def prepared_app(controller, clock=None, reference=False):
    """A minimal app: one overlay, the given controller, and a clock that starts no timer."""
    from textual.app import App
    from hermes_cli.tui.animation import AnimationClock
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay

    class PreparedApp(App):
        def __init__(self):
            super().__init__()
            self._anim_clock = clock or AnimationClock()

        def animation_workers(self):
            return controller

        def compose(self):
            yield DrawbrailleOverlay(id='overlay')
            if reference:
                yield DrawbrailleOverlay(id='reference')

    return PreparedApp()


async def start_mounted(app, pilot, monkeypatch, **cfg_values):
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlayCfg
    monkeypatch.setattr('hermes_cli.tui.animation_workers.ENGINE_ADAPTERS', ADAPTERS)
    widget = app.query_one('#overlay')
    widget._cfg = DrawbrailleOverlayCfg(enabled=True, animation='fake', fade_in_frames=0, **cfg_values)
    widget._visibility_state = 'active'
    widget.add_class('-visible')
    await pilot.pause()
    widget._start_anim()
    return widget


def take_sample(controller, owner):
    """Take the queued sample command and reserve it, as the controller thread does."""
    with controller.lock:
        command = controller.queues[owner.process].pop()
        while command is not None and command.kind != 'sample':
            command = controller.queues[owner.process].pop()
        assert command is not None and controller.dispatch(command)
    return command


def apply_frame(widget, controller, rows=PALETTE, failure=()):
    """One queued sample, one receipt with the lock free, and one tick."""
    owner = widget._worker_owner
    if not any(item is not None and item.kind == 'sample' and item.owner_id == owner.command.owner_id
               for item in controller.queues[owner.process].items):
        widget._tick()
    command = take_sample(controller, owner)
    controller.receive_prepared(Result(command, rows if not failure else (), failure))
    widget._tick()
    return command


def rendered_cells(widget):
    """Return (character, foreground, background) for each rendered cell of the content."""
    from textual.geometry import Region
    def name(color):
        return color.name if color is not None else None
    return [[(char, name(segment.style and segment.style.color), name(segment.style and segment.style.bgcolor))
             for segment in strip for char in segment.text]
            for strip in widget.render_lines(Region(0, 0, widget.size.width, widget.size.height))]


@pytest.mark.asyncio
async def test_prepared_strips_render_same_cells_as_static_text(monkeypatch):
    """render_line bypasses the Static visual, so the visible cells must match that path."""
    rows = ((chr(0x28ff) * 12, ('#abcdef',)), (),
            (chr(0x2836) + ' ' + chr(0x28ff), ('#123456', '#654321', '#fedcba')))
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    app = prepared_app(controller, reference=True)
    async with app.run_test(size=(80, 40)) as pilot:
        reference = app.query_one('#reference')
        reference.add_class('-visible')
        widget = await start_mounted(app, pilot, monkeypatch)
        assert widget.size == reference.size and widget.size.width > 12
        # Before the first frame both overlays show their Static content.
        assert rendered_cells(widget) == rendered_cells(reference)
        apply_frame(widget, controller, rows)
        assert widget._worker_frame is not None
        reference.update(rows_to_text(expand_palette_rows(rows)))
        await pilot.pause()
        actual, expected = rendered_cells(widget), rendered_cells(reference)
        assert len(actual) == len(expected) == widget.size.height
        for y, (line, wanted) in enumerate(zip(actual, expected)):
            inside = len(rows[y][0]) if y < len(rows) and rows[y] else 0
            assert line[:inside] == wanted[:inside], y
            # Outside the frame the foreground is not visible: compare character and background.
            assert [(cell[0], cell[2]) for cell in line] == [(cell[0], cell[2]) for cell in wanted], y
        assert actual[0][0] == (chr(0x28ff), '#abcdef', expected[0][0][2])
        # A widget narrower than the frame crops each line; the Static path would wrap it.
        widget.styles.width = 8
        await pilot.pause()
        assert widget.size.width == 8
        narrow = rendered_cells(widget)
        assert [cell[:2] for cell in narrow[0]] == [(chr(0x28ff), '#abcdef')] * 8
        assert [cell[0] for cell in narrow[1]] == [' '] * 8
        assert [cell[:2] for cell in narrow[2][:3]] == [
            (chr(0x2836), '#123456'), (' ', '#654321'), (chr(0x28ff), '#fedcba')]


@pytest.mark.asyncio
async def test_prepared_render_lines_bypasses_styles_cache_only_when_identity(monkeypatch, caplog):
    """The direct render_lines path must return what the styles cache returns, and yield to it otherwise."""
    from textual.filter import Monochrome
    from textual.geometry import Region
    from textual.widgets import Static
    from textual._styles_cache import StylesCache

    calls = []
    render_widget = StylesCache.render_widget
    monkeypatch.setattr(StylesCache, 'render_widget',
                        lambda self, widget, crop: calls.append(widget.id) or render_widget(self, widget, crop))
    rows = ((chr(0x28ff) * 12, ('#abcdef',)), (),
            (chr(0x2836) + ' ' + chr(0x28ff), ('#123456', '#654321', '#fedcba')))
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    app = prepared_app(controller)
    async with app.run_test(size=(40, 12)) as pilot:
        widget = await start_mounted(app, pilot, monkeypatch)
        apply_frame(widget, controller, rows)
        frame = widget._worker_frame
        assert frame is not None and widget._worker_direct_fill(widget.visual_style.rich_style) is not None
        width, height = widget.size

        def through_cache(crop):
            widget._styles_cache.clear()
            return Static.render_lines(widget, crop)

        def segments(lines):
            return [(line.cell_length, list(line)) for line in lines]

        for crop in (Region(0, 0, width, height), Region(1, 0, 3, 3), Region(0, 2, width, 4),
                     Region(0, height - 1, width, 2)):
            calls.clear()
            direct = widget.render_lines(crop)
            assert calls == []
            assert segments(direct) == segments(through_cache(crop)), crop
        # Rows that fill the content width are served as the prepared strip objects.
        apply_frame(widget, controller, ((chr(0x28ff) * width, ('#abcdef',)),))
        assert widget.render_lines(Region(0, 0, width, 1))[0] is widget._worker_frame.strips[0]
        # A swap inside a clock callback defers the repaint: every path keeps the served frame.
        served = widget._worker_frame
        app._anim_clock.in_callback = True
        try:
            apply_frame(widget, controller, ((chr(0x2836) * width, ('#123456',)),))
            # A region refresh inside the callback passes through but promotes nothing.
            widget.refresh(Region(0, 0, width, 1))
            assert widget.render_line(0) is served.strips[0]
            assert widget.render_lines(Region(1, 0, 3, 1))[0].text == chr(0x28ff) * 3
        finally:
            app._anim_clock.in_callback = False
        assert widget._worker_frame is not served
        assert widget.render_lines(Region(1, 0, 3, 1))[0].text == chr(0x28ff) * 3
        assert widget.render_line(0) is served.strips[0]
        widget.refresh()
        assert widget.render_lines(Region(0, 0, width, 1))[0] is widget._worker_frame.strips[0]
        assert widget.render_line(0) is widget._worker_frame.strips[0]
        # A style change inside the callback restyles the served frame for display only.
        def glyphs():
            return widget.render_lines(Region(1, 0, 3, 1))[0].text, widget.render_line(0).text[:3]
        shown = widget._worker_frame
        app._anim_clock.in_callback = True
        try:
            apply_frame(widget, controller, ((chr(0x2801) * width, ('#123456',)),))
            pending = widget._worker_frame
            widget.styles.background = '#202020'
            assert glyphs() == (chr(0x2836) * 3, chr(0x2836) * 3)
            assert widget._worker_frame is pending and pending.base_style != widget.visual_style.rich_style
            assert controller.frames[('displayed', widget._worker_owner.command.owner_id)] is pending
            assert list(widget.render_line(0))[0].style.bgcolor.name == '#202020'
            assert list(widget.render_lines(Region(1, 0, 3, 1))[0])[0].style.bgcolor.name == '#202020'
        finally:
            app._anim_clock.in_callback = False
        assert shown is not pending
        widget.refresh()
        assert glyphs() == (chr(0x2801) * 3, chr(0x2801) * 3)
        assert widget._worker_frame.base_style == widget.visual_style.rich_style
        assert list(widget.render_line(0))[0].style.bgcolor.name == '#202020'
        assert list(widget.render_lines(Region(1, 0, 3, 1))[0])[0].style.bgcolor.name == '#202020'
        # A raising display-only rebuild logs and shows Static content until the repaint.
        from hermes_cli.tui import drawbraille_renderer as renderer
        app._anim_clock.in_callback = True
        try:
            apply_frame(widget, controller, ((chr(0x2802) * width, ('#123456',)),))
            build = renderer.build_palette_strips
            monkeypatch.setattr(renderer, 'build_palette_strips', Mock(side_effect=RuntimeError('synthetic')))
            widget.styles.background = '#212121'
            shown_glyphs = glyphs()
            assert widget._worker_served is None
            assert not set(''.join(shown_glyphs)) & {chr(0x2801), chr(0x2802)}, shown_glyphs
            assert 'animation served frame restyle failed' in caplog.text
            monkeypatch.setattr(renderer, 'build_palette_strips', build)
        finally:
            app._anim_clock.in_callback = False
        widget.refresh()
        assert glyphs() == (chr(0x2802) * 3, chr(0x2802) * 3)
        # On the styles-cache path a failed rebuild drops every cached row of the served frame.
        apply_frame(widget, controller, tuple((chr(0x2804) * width, ('#123456',)) for _ in range(3)))
        widget.styles.tint = 'red 50%'
        widget.refresh()
        widget.render_lines(Region(0, 0, width, height))
        app._anim_clock.in_callback = True
        try:
            apply_frame(widget, controller, ((chr(0x2805) * width, ('#123456',)),))
            monkeypatch.setattr(renderer, 'build_palette_strips', Mock(side_effect=RuntimeError('synthetic')))
            widget.styles.background = '#232323'
            # The compositor's hit test calls render_line directly (_compositor.py:930).
            widget.render_line(1)
            widget.refresh(Region(0, 0, width, 1))
            texts = [line.text for line in widget.render_lines(Region(0, 0, width, height))]
            assert widget._worker_served is None
            assert not any(set(text) & {chr(0x2804), chr(0x2805)} for text in texts), texts
            monkeypatch.setattr(renderer, 'build_palette_strips', build)
        finally:
            app._anim_clock.in_callback = False
        widget.refresh()
        assert glyphs() == (chr(0x2805) * 3, chr(0x2805) * 3)
        # A failed controller restyle reached through render_line clears the cache the same way.
        apply_frame(widget, controller, tuple((chr(0x2804) * width, ('#123456',)) for _ in range(3)))
        widget.refresh()
        widget.render_lines(Region(0, 0, width, height))
        restyle = controller.restyle
        app._anim_clock.in_callback = True
        try:
            controller.restyle = Mock(return_value=False)
            widget.styles.background = '#242424'
            widget.render_line(1)
            widget.refresh(Region(0, 0, width, 1))
            texts = [line.text for line in widget.render_lines(Region(0, 0, width, height))]
            assert widget._worker_served is None and widget._worker_frame is None
            assert not any(chr(0x2804) in text for text in texts), texts
        finally:
            app._anim_clock.in_callback = False
            controller.restyle = restyle
        widget.styles.tint = 'red 0%'
        widget.refresh()
        assert not any(chr(0x2804) in text for text in glyphs())
        apply_frame(widget, controller, ((chr(0x2802) * width, ('#123456',)),))
        assert glyphs() == (chr(0x2802) * 3, chr(0x2802) * 3)
        # A release inside the callback keeps the served frame until the full repaint.
        app._anim_clock.in_callback = True
        try:
            widget._release_displayed_worker_text()
            assert widget._worker_frame is None
            calls.clear()
            assert glyphs() == (chr(0x2802) * 3, chr(0x2802) * 3)
            assert calls == []
        finally:
            app._anim_clock.in_callback = False
        widget.refresh()
        assert widget._worker_served is None and glyphs()[0] != chr(0x2802) * 3
        # A raising display-only rebuild while only a release is pending keeps Static content.
        apply_frame(widget, controller, ((chr(0x2802) * width, ('#123456',)),))
        app._anim_clock.in_callback = True
        try:
            widget._release_displayed_worker_text()
            monkeypatch.setattr(renderer, 'build_palette_strips', Mock(side_effect=RuntimeError('synthetic')))
            caplog.clear()
            widget.styles.background = '#252525'
            assert chr(0x2802) not in ''.join(glyphs())
            assert widget._worker_served is None
            assert 'animation served frame restyle failed' in caplog.text
            monkeypatch.setattr(renderer, 'build_palette_strips', build)
        finally:
            app._anim_clock.in_callback = False
        widget.refresh()
        assert widget._worker_served is None and chr(0x2802) not in ''.join(glyphs())
        apply_frame(widget, controller, ((chr(0x2801) * width, ('#123456',)),))
        # A release and a new swap inside the callback keep the served frame on both paths.
        app._anim_clock.in_callback = True
        try:
            widget._release_displayed_worker_text()
            apply_frame(widget, controller, ((chr(0x2803) * width, ('#123456',)),))
            assert glyphs() == (chr(0x2801) * 3, chr(0x2801) * 3)
            widget.styles.tint = 'red 50%'
            assert widget._worker_direct_fill(widget.visual_style.rich_style) is None
            assert glyphs() == (chr(0x2801) * 3, chr(0x2801) * 3)
            widget.styles.tint = 'red 0%'
        finally:
            app._anim_clock.in_callback = False
        widget.refresh()
        assert glyphs() == (chr(0x2803) * 3, chr(0x2803) * 3)
        widget.styles.clear_rule('background')
        await pilot.pause()

        # Each styles-cache effect, and any filter that is not an identity, uses the styles cache.
        cases = (
            ('padding', lambda: setattr(widget.styles, 'padding', (0, 1)),
             lambda: setattr(widget.styles, 'padding', 0)),
            ('border', lambda: setattr(widget.styles, 'border', ('round', 'red')),
             lambda: setattr(widget.styles, 'border', ('none', 'red'))),
            ('outline', lambda: setattr(widget.styles, 'outline', ('round', 'red')),
             lambda: setattr(widget.styles, 'outline', ('none', 'red'))),
            ('tint', lambda: setattr(widget.styles, 'tint', 'red 50%'),
             lambda: setattr(widget.styles, 'tint', 'red 0%')),
            ('opacity', lambda: setattr(widget.styles, 'opacity', 0.5),
             lambda: setattr(widget.styles, 'opacity', 1.0)),
            ('text-opacity', lambda: setattr(widget.styles, 'text_opacity', 0.5),
             lambda: setattr(widget.styles, 'text_opacity', 1.0)),
            ('hatch', lambda: setattr(widget.styles, 'hatch', ('/', 'red')),
             lambda: widget.styles.clear_rule('hatch')),
            ('dim', lambda: setattr(widget.styles, 'text_style', 'dim'),
             lambda: setattr(widget.styles, 'text_style', 'none')),
            ('ansi foreground', lambda: setattr(widget.styles, 'color', 'ansi_red'),
             lambda: widget.styles.clear_rule('color')),
            ('ansi background', lambda: setattr(widget.styles, 'background', 'ansi_red'),
             lambda: widget.styles.clear_rule('background')),
            ('ansi ancestor background', lambda: setattr(app.screen.styles, 'background', 'ansi_blue'),
             lambda: app.screen.styles.clear_rule('background')),
            ('monochrome filter', lambda: app._filters.append(Monochrome()),
             lambda: app._filters.pop()),
        )
        for name, apply, undo in cases:
            apply()
            await pilot.pause()
            calls.clear()
            crop = Region(0, 0, *widget.size)
            assert widget._worker_direct_fill(widget.visual_style.rich_style) is None, name
            served = widget.render_lines(crop)
            assert calls == [widget.id], name
            assert segments(served) == segments(through_cache(crop)), name
            undo()
            await pilot.pause()
            assert widget._worker_direct_fill(widget.visual_style.rich_style) is not None, name
        # With the effects removed the direct path serves the frame again.
        calls.clear()
        widget.render_lines(Region(0, 0, *widget.size))
        assert calls == []
        # Native ANSI color disables ANSIToTruecolor; no enabled filter is still an identity.
        app.ansi_color = True
        await pilot.pause()
        assert app.get_line_filters() == []
        assert widget._worker_direct_fill(widget.visual_style.rich_style) is not None
        crop = Region(0, 0, *widget.size)
        calls.clear()
        direct = widget.render_lines(crop)
        assert calls == []
        assert segments(direct) == segments(through_cache(crop))
        app.ansi_color = False
        await pilot.pause()
        # Frame rows below a shrunken content height are fill blanks, as the styles cache gives.
        apply_frame(widget, controller, ((chr(0x28ff) * width, ('#abcdef',)),) * 6)
        widget.styles.height = 3
        await pilot.pause()
        width, height = widget.size
        assert height < 6 and len(widget._worker_frame.strips) == 6
        calls.clear()
        crop = Region(0, height - 1, width, 3)
        direct = widget.render_lines(crop)
        assert calls == []
        assert segments(direct) == segments(through_cache(crop))


def test_strip_build_runs_off_event_loop_outside_mailbox_lock(monkeypatch):
    """The decoration budget and the mailbox read time depend on where Rich construction runs."""
    from hermes_cli.tui import animation_workers as module
    from hermes_cli.tui import drawbraille_renderer as renderer
    hold, built = threading.Event(), threading.Event()
    calls = []

    class Parent:
        def __init__(self):
            self.messages = deque()

        def poll(self, timeout=0):
            return bool(self.messages)

        def recv(self):
            message = self.messages.popleft()
            if message[0] == 'result':
                assert hold.wait(8)
            return message

        def send(self, wire):
            command = Command.from_wire(wire)
            if command.kind == 'sample':
                self.messages.extend((('begin', command), ('result', Result(command, PALETTE))))
            else:
                self.messages.append(('ack', command))

        def close(self):
            pass

    read_end, write_end = os.pipe()  # never readable: the fake process stays alive

    class Context:
        processes = []

        def Pipe(self):
            return Parent(), SimpleNamespace(close=Mock())

        def Process(self, **kwargs):
            self.processes.append(kwargs)
            return SimpleNamespace(start=Mock(), is_alive=lambda: False, terminate=Mock(),
                                   join=Mock(), sentinel=read_end)

    def spy(name, function):
        def call(*args, **kwargs):
            free = controller.lock.acquire(blocking=False)
            if free:
                controller.lock.release()
            calls.append((name, threading.current_thread().name, free))
            try:
                return function(*args, **kwargs)
            finally:
                if name == 'build':
                    built.set()
        return call

    context = Context()
    controller = AnimationWorkerController(adapters=ADAPTERS, context=context, publication='strips')
    monkeypatch.setattr(module, 'validate_palette_result', spy('validate', module.validate_palette_result))
    monkeypatch.setattr(renderer, 'build_palette_strips', spy('build', renderer.build_palette_strips))
    monkeypatch.setattr(renderer, 'rows_to_text', spy('text', renderer.rows_to_text))
    try:
        widget, _, _ = prepared_overlay(monkeypatch, controller)
        owner_id = widget._worker_owner.command.owner_id
        widget._tick()
        hold.set()
        # No controller call here: the test thread holds no lock while the build runs.
        assert built.wait(8)
        wait_for(lambda: ('mail', owner_id) in controller.frames)
        assert calls == [('validate', 'animation-controller', True), ('build', 'animation-controller', True)]
        widget._tick()
        assert widget._worker_frame is controller.frames[('displayed', owner_id)]
        widget.refresh.assert_called_once()
        widget.update.assert_not_called()
        assert {thread for _, thread, _ in calls} == {'animation-controller'}
        assert 'text' not in {name for name, _, _ in calls}
        assert context.processes[0]['args'][1:] == (ADAPTERS, 'strips')
        assert context.processes[0]['target'] is module._worker_main
    finally:
        stop(controller)
        os.close(read_end)
        os.close(write_end)
    # The mode reaches the worker: a direct call with "strips" sends palette rows.
    owner = FrozenController(adapters=ADAPTERS).create(snapshot())
    incoming = deque((owner.command.to_wire(), sample(owner).to_wire(), Command('stop').to_wire()))
    sent = []
    module._worker_main(SimpleNamespace(recv=incoming.popleft, send=sent.append, close=Mock()),
                        ADAPTERS, 'strips')
    assert sent[-1][0] == 'result' and sent[-1][1].rows == ((chr(0x2801), ('#abcdef',)),)


@pytest.mark.asyncio
async def test_rows_update_keeps_charge_when_static_update_raises(monkeypatch):
    """Rows mode keeps amendment P's update order: release only after Static holds the new Text."""
    from textual.widgets import Static
    controller = FrozenController(adapters=ADAPTERS, publication='rows')
    app = prepared_app(controller)
    async with app.run_test(size=(40, 12)) as pilot:
        widget = await start_mounted(app, pilot, monkeypatch)
        owner = widget._worker_owner
        widget._tick()
        command = take_sample(controller, owner)
        controller.receive(Result(command, ROWS))
        widget._tick()
        shown = widget._worker_display_owner
        assert shown == (controller, owner.command.owner_id)
        replaced = Mock(wraps=controller.replaced)
        monkeypatch.setattr(controller, 'replaced', replaced)
        monkeypatch.setattr(Static, 'update', Mock(side_effect=RuntimeError('synthetic')))
        with pytest.raises(RuntimeError):
            widget.update('x')
        assert replaced.call_count == 0 and widget._worker_display_owner == shown
        monkeypatch.undo()


@pytest.mark.asyncio
async def test_prepared_update_releases_first_when_static_update_raises(monkeypatch):
    """Prepared mode releases before Static.update; a raising update leaves one uncharged served frame."""
    from textual.widgets import Static
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    app = prepared_app(controller)
    async with app.run_test(size=(40, 12)) as pilot:
        widget = await start_mounted(app, pilot, monkeypatch)
        apply_frame(widget, controller)
        widget.refresh()
        served = widget._worker_served
        assert served is not None
        replaced = Mock(wraps=controller.replaced)
        controller.replaced = replaced
        update = Static.update
        Static.update = Mock(side_effect=RuntimeError('synthetic'))
        try:
            with pytest.raises(RuntimeError):
                widget.update('x')
        finally:
            Static.update = update
        assert replaced.call_count == 1
        assert widget._worker_frame is None and widget._worker_served is served
        widget.refresh()
        assert widget._worker_served is None


@pytest.mark.asyncio
async def test_prepared_unmount_drops_served_frame_and_styles_cache(monkeypatch):
    """A same-size remount calls no _set_dirty(), so unmount must drop the served frame and cached rows."""
    from textual.geometry import Region
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    app = prepared_app(controller)
    async with app.run_test(size=(40, 12)) as pilot:
        widget = await start_mounted(app, pilot, monkeypatch)
        apply_frame(widget, controller)
        widget.styles.tint = 'red 50%'
        widget.refresh()
        widget.render_lines(Region(0, 0, widget.size.width, widget.size.height))
        assert widget._worker_served is not None and widget._styles_cache._cache
        await widget.remove()
        assert widget._worker_served is None and not widget._styles_cache._cache


@pytest.mark.asyncio
async def test_prepared_frame_follows_overlay_lifecycle(monkeypatch, caplog):
    """Each lifecycle event must leave the frame slots and their charges as the amendment's table states."""
    from hermes_cli.tui import drawbraille_renderer as renderer
    build = Mock(wraps=renderer.build_palette_strips)
    monkeypatch.setattr(renderer, 'build_palette_strips', build)

    def charge(frame):
        return frame.rows_charge + frame.display_charge

    def background(widget):
        return rendered_cells(widget)[0][0][2]

    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    app = prepared_app(controller)
    async with app.run_test(size=(80, 30)) as pilot:
        widget = await start_mounted(app, pilot, monkeypatch)
        owner = widget._worker_owner
        owner_id = owner.command.owner_id
        assert owner.base_style == widget.visual_style.rich_style
        apply_frame(widget, controller)
        first = widget._worker_frame
        # The first swapped frame holds the overlay style: render_line builds nothing.
        assert first.base_style == widget.visual_style.rich_style and build.call_count == 1
        cells = rendered_cells(widget)
        assert build.call_count == 1 and cells[0][0][:2] == (chr(0x28ff), '#abcdef')
        # A y at or beyond the strip count gives a blank strip in the base style.
        blank = widget.render_line(5)
        assert blank.text == ' ' * widget.size.width and blank.cell_length == widget.size.width
        # Step-7 early return: the accepted frame is dropped, the displayed frame stays charged.
        widget._update_heat_and_burst = Mock(return_value=True)
        apply_frame(widget, controller, colored('#111111'))
        assert ('accepted', owner_id) not in controller.frames and widget._worker_frame is first
        assert controller.retained_bytes == charge(first)
        widget._update_heat_and_burst = Mock(return_value=False)
        # A changed base style: one rebuild outside _tick, a new background, then no rebuild.
        widget._tick()
        built = build.call_count
        widget.styles.background = '#102030'
        widget._tick()
        assert build.call_count == built
        assert background(widget) == '#102030' and build.call_count == built + 1
        restyled = widget._worker_frame
        assert restyled is not first and controller.frames[('displayed', owner_id)] is restyled
        assert background(widget) == '#102030' and build.call_count == built + 1
        assert controller.retained_bytes == charge(first)
        # The first frame built after a style change and one mailbox read needs no rebuild.
        apply_frame(widget, controller, colored('#222222'))
        built = build.call_count
        assert widget._worker_frame.base_style == widget.visual_style.rich_style
        assert background(widget) == '#102030' and build.call_count == built
        # A frame built with the old style and swapped after the change gets one rebuild.
        command = take_sample(controller, owner)
        controller.receive_prepared(Result(command, colored('#333333')))
        widget.styles.background = '#203040'
        built = build.call_count
        widget._tick()
        assert widget._worker_frame.base_style != widget.visual_style.rich_style
        assert background(widget) == '#203040' and build.call_count == built + 1
        assert background(widget) == '#203040' and build.call_count == built + 1
        # Equal rows under a changed base style are not the reference frame: one build.
        widget.styles.background = '#253545'
        widget._tick()
        stale = widget._worker_frame
        built = build.call_count
        apply_frame(widget, controller, stale.rows)
        assert build.call_count == built + 1 and widget._worker_frame is not stale
        assert widget._worker_frame.base_style == widget.visual_style.rich_style
        # Step-8 hide releases the owner: the accepted frame is dropped, the displayed frame stays.
        shown = widget._worker_frame
        widget._renderer.start_fade_out(replace(widget._cfg, fade_out_frames=1))
        widget._do_hide = Mock(side_effect=widget._stop_anim)
        apply_frame(widget, controller, colored('#444444'))
        widget._do_hide.assert_called_once()
        assert owner.released and widget._worker_owner is None
        assert ('accepted', owner_id) not in controller.frames and ('mail', owner_id) not in controller.frames
        assert widget._worker_frame is shown and controller.retained_bytes == charge(shown)
        # Re-show keeps the earlier frame until the first swap of the new owner.
        widget._renderer.cancel_fade_out()
        widget._start_anim()
        second_owner = widget._worker_owner
        second_id = second_owner.command.owner_id
        widget._tick()
        assert second_id != owner_id and widget._worker_frame is shown
        apply_frame(widget, controller, colored('#555555'))
        assert widget._worker_frame is controller.frames[('displayed', second_id)]
        assert ('displayed', owner_id) not in controller.frames
        shown = widget._worker_frame
        assert controller.retained_bytes == charge(shown)
        # The third counted failure keeps the last frame shown and charged.
        for _ in range(3):
            apply_frame(widget, controller, failure=('SyntheticFailure',))
        assert widget._failsafe_disable and second_owner.released
        assert widget._worker_frame is shown and controller.retained_bytes == charge(shown)
        # A frame that stays after _failsafe_disable still gets the rebuild on a style change.
        built = build.call_count
        widget.styles.background = '#304050'
        assert background(widget) == '#304050' and build.call_count == built + 1
        assert background(widget) == '#304050' and build.call_count == built + 1
        shown = widget._worker_frame
        # A raising rebuild logs its traceback and shows the Static content.
        monkeypatch.setattr(renderer, 'build_palette_strips', Mock(side_effect=RuntimeError('synthetic rebuild')))
        widget.styles.background = '#405060'
        assert rendered_cells(widget)[0][0][0] == ' '
        assert widget._worker_frame is None and controller.retained_bytes == 0
        assert 'animation frame restyle failed' in caplog.text and 'synthetic rebuild' in caplog.text
        monkeypatch.setattr(renderer, 'build_palette_strips', build)
        # After replaced() on the controller, restyle returns False and Static content shows.
        widget._failsafe_disable = False
        widget._engine_failure_count = 0
        widget._stop_anim()
        widget._start_anim()
        third_id = widget._worker_owner.command.owner_id
        apply_frame(widget, controller, colored('#666666'))
        assert widget._worker_frame is not None
        controller.replaced(third_id)
        widget.styles.background = '#506070'
        assert rendered_cells(widget)[0][0][0] == ' ' and widget._worker_frame is None
        # self.update(...) clears the frame, releases its charge, and shows the Static content.
        apply_frame(widget, controller, colored('#777777'))
        assert widget._worker_frame is not None and controller.retained_bytes > 0
        widget.update(chr(0x2836))
        assert widget._worker_frame is None and controller.retained_bytes == 0
        assert rendered_cells(widget)[0][0][0] == chr(0x2836)
        # Process death drops the mail entry and the reservation at once; the displayed frame stays.
        apply_frame(widget, controller, colored('#888888'))
        shown = widget._worker_frame
        dying = widget._worker_owner
        command = take_sample(controller, dying)
        controller.receive_prepared(Result(command, colored('#999999')))
        widget._worker_tick += 1
        reserved = sample(dying, widget._worker_tick, params={
            'width': widget._anim_params.width, 'height': widget._anim_params.height})
        with controller.lock:
            assert controller.dispatch(reserved)
        assert controller.retained_bytes > 2 * charge(shown)
        controller._dead(dying.process)
        assert ('mail', third_id) not in controller.frames and not controller.running
        assert controller.retained_bytes == charge(shown)
        widget._tick()
        assert widget._failsafe_disable and widget._worker_frame is shown
        # close() drops the mail entry and keeps the displayed frame charged until replaced().
        widget._failsafe_disable = False
        widget._stop_anim()
        widget._start_anim()
        apply_frame(widget, controller, colored('#aaaaaa'))
        shown = widget._worker_frame
        command = take_sample(controller, widget._worker_owner)
        controller.receive_prepared(Result(command, colored('#bbbbbb')))
        assert controller.retained_bytes == 2 * charge(shown)
        controller.close()
        assert controller.retained_bytes == charge(shown) and widget._worker_frame is shown
    # Unmount with no command in running releases the displayed charge.
    assert not controller.running and controller.retained_bytes == 0


@pytest.mark.asyncio
async def test_publication_budget_uses_ordinary_decoration_subscription(monkeypatch):
    """A direct diagnostic cannot replace ordinary acceptance: B must be able to suspend publication."""
    from hermes_cli.tui.animation import AnimationClock, FRAME_POLICY
    now = [0.0]
    clock = AnimationClock(clock=lambda: now[0])
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    swaps = []
    swap = controller.swap
    controller.swap = lambda owner, result: swaps.append(swap(owner, result)) or swaps[-1]
    app = prepared_app(controller, clock)
    async with app.run_test(size=(80, 30)) as pilot:
        widget = await start_mounted(app, pilot, monkeypatch)
        clock.visibility_changed()
        handle = widget._anim_handle
        assert clock._metadata[handle._sub_id].eligible
        # Prepared mode adds no second subscription: the overlay's own _tick publishes.
        assert list(clock._subscribers) == [handle._sub_id]
        assert clock._subscribers[handle._sub_id][1] == widget._tick

        def frames(count=4):
            for _ in range(count):
                now[0] += 1 / FRAME_POLICY.hz
                clock.frame()

        frames()
        owner = widget._worker_owner
        controller.receive_prepared(Result(take_sample(controller, owner), PALETTE))
        frames()
        shown = widget._worker_frame
        assert swaps == [shown] and shown is not None
        read = controller.read

        def slow_read(*args, **kwargs):
            now[0] += FRAME_POLICY.decoration_seconds * 2
            return read(*args, **kwargs)
        controller.read = slow_read
        frames(2)
        assert clock._metadata[handle._sub_id].suspended
        controller.read = read
        # A valid result with other rows arrives after the suspension: nothing applies it.
        controller.receive_prepared(Result(take_sample(controller, owner), colored('#123456')))
        assert ('mail', owner.command.owner_id) in controller.frames
        frames(8)
        assert swaps == [shown] and widget._worker_frame is shown
        suspensions = int(clock._metadata[handle._sub_id].suspended)
        assert ordinary_run_verdict(len(swaps), suspensions, None, 2_000_000) == (False, 'incomplete')
    assert ordinary_run_verdict(230, 1, 1_000_000, 2_000_000) == (False, 'incomplete')
    assert ordinary_run_verdict(230, 0, 2_000_001, 2_000_000) == (False, 'threshold')
    assert ordinary_run_verdict(230, 0, 2_000_000, 2_000_000) == (True, 'passed')
    assert ordinary_run_verdict(229, 0, None, 2_000_000) == (False, 'incomplete')
    assert dense_run_count_ok(199 * 60, 200, 60) and not dense_run_count_ok(199 * 60 - 1, 200, 60)


def test_geometry_charge_boundary_skips_samples_without_failure(monkeypatch, caplog):
    """Storage must stay bounded although the fill domain has no maximum terminal size."""
    import hermes_cli.tui.animation_workers as module
    cw, ch = cell_geometry(20, 12)
    frame_max = rows_bytes_max(cw, ch) + display_bytes_max(cw, ch)
    frames = [exact_policy_rows(cw, ch, palette, glyph) for palette in (0, 1) for glyph in GLYPHS]
    assert sum(palette_charges(frames[0])[:2]) == frame_max

    def policy(multiple):
        monkeypatch.setattr(module, 'WORKER_POLICY', replace(WORKER_POLICY, aggregate_bytes_max=multiple * frame_max))
        return multiple * frame_max

    def bounded(controller, limit):
        assert controller.retained_bytes <= limit
        return controller.retained_bytes

    limit = policy(2)
    assert displayable(cw, ch) and not displayable(cw, ch + 1)
    caplog.set_level('WARNING', logger='hermes_cli.tui.drawbraille_overlay')
    # A geometry at the boundary displays a frame.
    widget, _, controller = prepared_overlay(monkeypatch)
    owner = widget._worker_owner
    owner_id = owner.command.owner_id
    deliver_prepared(widget, controller, frames[0])
    widget._tick()
    shown = widget._worker_frame
    assert shown.rows is frames[0] and bounded(controller, limit) == frame_max
    # While the owner holds a displayed frame and an unread mail entry, no reservation fits.
    deliver_prepared(widget, controller, frames[1])
    assert bounded(controller, limit) == 2 * frame_max
    with controller.lock:
        assert not controller.dispatch(sample(owner, widget._worker_tick + 1))
    assert ('mail', owner_id) in controller.frames and not owner.released
    widget._tick()
    assert widget._worker_frame.rows is frames[1] and bounded(controller, limit) == frame_max
    deliver_prepared(widget, controller, frames[2])
    widget._tick()
    shown = widget._worker_frame
    assert shown.rows is frames[2] and widget._engine_failure_count == 0
    # A resize to a geometry one cell row above the boundary keeps the displayed frame.
    assert 'exceeds the worker storage bound' not in caplog.text
    widget._anim_params.height += 4
    tick = widget._worker_tick
    for _ in range(3):
        widget._tick()
    assert widget._worker_frame is shown and widget._worker_tick == tick
    assert widget._engine_failure_count == 0 and not owner.released
    assert caplog.text.count('exceeds the worker storage bound') == 1
    # From the first tick above the boundary, the overlay keeps its Static content.
    other, _, _ = prepared_overlay(monkeypatch, controller)
    other._anim_params.height += 4
    caplog.clear()
    for _ in range(3):
        other._tick()
    assert other._worker_tick == 0 and other.__dict__.get('_worker_frame') is None
    assert not any(item is not None and item.kind == 'sample'
                   and item.owner_id == other._worker_owner.command.owner_id
                   for item in controller.queues[other._worker_owner.process].items)
    other.update.assert_not_called()
    assert other._engine_failure_count == 0
    assert caplog.text.count('exceeds the worker storage bound') == 1
    # A new owner generation at the same geometry logs one more warning.
    other._stop_anim()
    other._start_anim()
    for _ in range(2):
        other._tick()
    assert caplog.text.count('exceeds the worker storage bound') == 2
    # A later resize to a displayable geometry resumes sampling.
    other._anim_params.height -= 4
    other._tick()
    assert other._worker_tick == 1

    # A dispatch evicts the unread mail entry of another owner, never its own.
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    one, two = controller.create(snapshot()), controller.create(snapshot())
    assert publish(controller, one, 1, frames[0]) and publish(controller, two, 1, frames[1])
    assert bounded(controller, limit) == 2 * frame_max
    with controller.lock:
        assert controller.dispatch(sample(one, 2))
    assert ('mail', one.command.owner_id) in controller.frames
    assert ('mail', two.command.owner_id) not in controller.frames
    assert two.command.owner_id not in controller.results and bounded(controller, limit) == 2 * frame_max

    # A mail entry whose frame a displayed slot holds is never evicted.
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    one, two = controller.create(snapshot()), controller.create(snapshot())
    assert publish(controller, two, 1, frames[0])
    assert controller.swap(two, controller.read(two)[1]) is not None
    assert publish(controller, two, 2, frames[0])
    two_id = two.command.owner_id
    assert controller.frames[('mail', two_id)] is controller.frames[('displayed', two_id)]
    assert publish(controller, one, 1, frames[1]) and bounded(controller, limit) == 2 * frame_max
    with controller.lock:
        assert not controller.dispatch(sample(one, 2))
    assert ('mail', two_id) in controller.frames and ('mail', one.command.owner_id) in controller.frames
    # A restyle of a displayed frame that the mail entry also holds changes no charge.
    old = controller.frames[('displayed', two_id)]
    new = replace(old, strips=build_palette_strips(old.rows))
    assert controller.restyle(two_id, old, new) and bounded(controller, limit) == 2 * frame_max
    assert controller.frames[('mail', two_id)] is new and controller.frames[('displayed', two_id)] is new
    assert not controller.restyle(two_id, old, new)

    # A failure mail entry has no charge and is never evicted; its owner still counts it.
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    widget, _, _ = prepared_overlay(monkeypatch, controller)
    failing, _, _ = prepared_overlay(monkeypatch, controller)
    deliver_prepared(widget, controller, frames[0])
    widget._tick()
    deliver_prepared(failing, controller, failure=('SyntheticFailure',))
    deliver_prepared(widget, controller, frames[1])
    assert bounded(controller, limit) == 2 * frame_max
    with controller.lock:
        assert not controller.dispatch(sample(widget._worker_owner, widget._worker_tick + 1))
    assert failing._worker_owner.command.owner_id in controller.results
    failing._tick()
    assert failing._engine_failure_count == 1

    # Eviction takes the invisible owner's entry first, although it is the newer one.
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    seen, hidden, third = (controller.create(snapshot()) for _ in range(3))
    controller.read(hidden, visible=False)
    assert publish(controller, seen, 1, frames[0]) and publish(controller, hidden, 1, frames[1])
    with controller.lock:
        assert controller.dispatch(sample(third, 1))
    assert ('mail', seen.command.owner_id) in controller.frames
    assert ('mail', hidden.command.owner_id) not in controller.frames
    assert bounded(controller, limit) == 2 * frame_max

    # With two visible owners, the entry with the older publication sequence goes first.
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    low, high, third = (controller.create(snapshot()) for _ in range(3))
    assert publish(controller, high, 1, frames[0]) and publish(controller, low, 1, frames[1])
    with controller.lock:
        assert controller.dispatch(sample(third, 1))
    assert ('mail', low.command.owner_id) in controller.frames
    assert ('mail', high.command.owner_id) not in controller.frames
    assert bounded(controller, limit) == 2 * frame_max

    # At 4 * F one owner holds a displayed frame, an accepted frame, a mail entry, and a reservation.
    limit = policy(4)
    controller = FrozenController(adapters=ADAPTERS, publication='strips')
    owner = controller.create(snapshot())
    owner_id = owner.command.owner_id
    assert publish(controller, owner, 1, frames[0])
    assert controller.swap(owner, controller.read(owner)[1]) is not None
    assert publish(controller, owner, 2, frames[1])
    assert controller.read(owner)[1].rows is frames[1]   # accepted: read without swap
    assert publish(controller, owner, 3, frames[2])
    with controller.lock:
        assert controller.dispatch(sample(owner, 4))
    assert {slot for slot, key in controller.frames if key == owner_id} == {'displayed', 'accepted', 'mail'}
    assert bounded(controller, limit) == 4 * frame_max
