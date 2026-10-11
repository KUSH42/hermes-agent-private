"""C1b publication keeps optional frames bounded and off the event loop."""
from dataclasses import replace
import builtins
import random
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from hermes_cli.tui.anim_engines import AnimParams, ENGINES
from hermes_cli.tui.animation_workers import (
    ENGINE_ADAPTERS, Result, WORKER_POLICY, WorkerEngine, validate_result,
)
from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer, resolve_frame_rows
from tests.tui.test_animation_worker_isolation import (
    ADAPTERS, FrozenController, overlay, sample, snapshot,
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
