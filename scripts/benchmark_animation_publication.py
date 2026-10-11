"""Measure prepared-mode publication with the named intervals of C1b amendment P-2.

Run with PYTHONPATH=. venv/bin/python scripts/benchmark_animation_publication.py.
The direct procedure is a diagnostic. Only the ordinary-subscriber procedure runs
the real controller thread, real spawn workers, and B's suspension.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict
import importlib.metadata
import json
import math
import multiprocessing
from multiprocessing.reduction import ForkingPickler
import platform
from pathlib import Path
import time
import tracemalloc

from textual.app import App, ComposeResult
from textual.geometry import Region

from hermes_cli.tui.animation import AnimationClock, FRAME_POLICY
from hermes_cli.tui import animation_workers as workers
from hermes_cli.tui import drawbraille_renderer as renderer
from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay, DrawbrailleOverlayCfg
from tests.tui.test_animation_worker_isolation import FrozenController, sample, snapshot
from tests.tui.test_animation_worker_publication import (
    DENSE_COLORS, GLYPHS, DenseFixtureEngine, dense_palette_rows, dense_run_count_ok,
    exact_policy_rows, ordinary_run_verdict,
)

WARMUPS, SAMPLES = 30, 200
THRESHOLD_NS = FRAME_POLICY.decoration_seconds * 1e9 / 2
ADAPTER_KEY = 'dna'
# (name, cells, color mode); exact-policy is hand-built and has no ordinary run.
FIXTURES = tuple((f'dense-{mode}', cells, mode) for mode in DENSE_COLORS
                 for cells in ((200, 60), (240, 80))) + (('exact-policy', (240, 80), 'multicolor'),)


def fixture_frames(name, cells, mode):
    """Two successive frames: the glyph and the palette both alternate."""
    build = (lambda palette, glyph: exact_policy_rows(*cells, palette, glyph)) if name == 'exact-policy' else (
        lambda palette, glyph: dense_palette_rows(*cells, mode, palette, glyph))
    return build(0, GLYPHS[0]), build(1, GLYPHS[1])


def fixture_adapters():
    adapters = dict(workers.ENGINE_ADAPTERS)
    adapters[ADAPTER_KEY] = workers.EngineAdapter(eligible=True, stateful=False, factory=DenseFixtureEngine)
    return adapters


def summary(values):
    """Nearest-rank statistics; p95 of n samples is sorted sample ceil(0.95 * n)."""
    if not values:
        return None
    ordered = sorted(values)
    return {'count': len(ordered), 'p50_ns': ordered[math.ceil(0.5 * len(ordered)) - 1],
            'p95_ns': ordered[math.ceil(0.95 * len(ordered)) - 1], 'maximum_ns': ordered[-1],
            'samples_ns': list(values)}


def timed(function, sink, keep=lambda: True):
    """Wrap a production call; record its duration when keep() is true at entry."""
    def call(*args, **kwargs):
        record = keep()
        started = time.perf_counter_ns()
        try:
            return function(*args, **kwargs)
        finally:
            if record:
                sink.append(time.perf_counter_ns() - started)
    return call


def measure_worker(connection, fixtures):
    """Measurement child: I1 and I2 for each fixture, with the ordinary-run snapshot."""
    adapters = fixture_adapters()
    report = {}
    for name, cells, mode in fixtures:
        color, color_b, multi, gradient = DENSE_COLORS[mode][0]
        owner = FrozenController(adapters=adapters).create(snapshot(
            engine_key=ADAPTER_KEY, color=color, color_b=color_b, multi_colors=multi,
            gradient=gradient, hue_shift_speed=0.3))
        engine = workers.WorkerEngine(owner.command, adapters, 'strips')
        frames = fixture_frames(name, cells, mode) if name == 'exact-policy' else ()
        prepare, pickle = [], []
        size = 0
        for tick in range(1, WARMUPS + SAMPLES + 1):
            command = sample(owner, tick, (tick - 1) / 15,
                             params={'width': cells[0] * 2, 'height': cells[1] * 4, 'dt': 1 / 15})
            if name == 'exact-policy':
                result = workers.Result(command, frames[tick % 2])
            else:
                started = time.perf_counter_ns()
                result = engine.sample(command)
                prepare.append(time.perf_counter_ns() - started)
            started = time.perf_counter_ns()
            size = len(ForkingPickler.dumps(('result', result)))
            pickle.append(time.perf_counter_ns() - started)
        report[f'{name}-{cells[0]}x{cells[1]}'] = {
            'I1': prepare[WARMUPS:], 'I2': pickle[WARMUPS:], 'I2_bytes': size}
    connection.send(report)
    connection.close()


class DirectController(workers.AnimationWorkerController):
    def request_spawn(self, slot):
        # Prepared results replace transport only in the direct diagnostic.
        self.states[slot] = 'live'


class TimedConnection:
    """Parent connection wrapper: I3 is each recv that returns a result message."""

    def __init__(self, connection, sink, keep):
        self.connection, self.sink, self.keep = connection, sink, keep

    def recv(self):
        record = self.keep()
        started = time.perf_counter_ns()
        message = self.connection.recv()
        if record and message[0] == 'result':
            self.sink.append(time.perf_counter_ns() - started)
        return message

    def __getattr__(self, name):
        return getattr(self.connection, name)


class TimedContext:
    def __init__(self, sink, keep):
        self.context = multiprocessing.get_context('spawn')
        self.sink, self.keep = sink, keep

    def Pipe(self):
        parent, child = self.context.Pipe()
        return TimedConnection(parent, self.sink, self.keep), child

    def Process(self, **kwargs):
        return self.context.Process(**kwargs)


class BenchmarkApp(App):
    def __init__(self, controller):
        super().__init__()
        self._anim_clock = AnimationClock(app=self)
        self.controller = controller

    def animation_workers(self):
        return self.controller

    def compose(self) -> ComposeResult:
        yield DrawbrailleOverlay(id='benchmark-overlay')


async def mount_overlay(app, pilot, cells, mode, hue_shift):
    """The overlay setup that both procedures share; the caller starts the animation."""
    widget = app.query_one(DrawbrailleOverlay)
    widget._cfg = DrawbrailleOverlayCfg(enabled=True, animation=ADAPTER_KEY, fade_in_frames=0,
                                        trail_decay=0, fps=15)
    widget.size_name = 'fill'
    widget.show_border = False
    widget._visibility_state = 'active'
    widget.add_class('-visible')
    color, color_b, multi, gradient = DENSE_COLORS[mode][0]
    widget._renderer._resolved_color = color
    widget._renderer._resolved_color_b = color_b
    widget._renderer._resolved_multi_colors = list(multi)
    widget.gradient = gradient
    widget.hue_shift_speed = hue_shift
    await pilot.pause()
    assert tuple(widget.size) == cells, (tuple(widget.size), cells)
    assert (widget._anim_params.width, widget._anim_params.height) == (cells[0] * 2, cells[1] * 4)
    return widget


def instrument(controller, intervals, keep=lambda: True):
    """Benchmark-only wrappers around the production calls of I4, I5, and I5t."""
    originals = workers.validate_palette_result, renderer.build_palette_strips
    workers.validate_palette_result = timed(originals[0], intervals['I4'], keep)
    renderer.build_palette_strips = timed(originals[1], intervals['I5'], keep)
    controller.receive_prepared = timed(controller.receive_prepared, intervals['I5t'], keep)
    applied = []
    swap = controller.swap

    def counted(owner, result):
        frame = swap(owner, result)
        applied.append(frame)
        return frame
    controller.swap = counted

    def restore():
        workers.validate_palette_result, renderer.build_palette_strips = originals
    return applied, restore


async def direct_apply(name, cells, mode, *, traced=False):
    """Procedure 1: a helper thread delivers each frame; the event loop times _tick and render_lines."""
    frames = fixture_frames(name, cells, mode)
    controller = DirectController(adapters=workers.ENGINE_ADAPTERS, publication='strips')
    intervals = {key: [] for key in ('I4', 'I5', 'I5t', 'I6', 'I6r')}
    applied, restore = instrument(controller, intervals)
    app = BenchmarkApp(controller)
    count = WARMUPS if traced else WARMUPS + SAMPLES
    peak = None
    try:
        async with app.run_test(size=cells) as pilot:
            widget = await mount_overlay(app, pilot, cells, mode, 0.0)
            widget._start_anim()
            widget._tick()  # Queue the first sample outside measurement.
            region = Region(0, 0, *cells)

            def deliver(rows):
                owner = widget._worker_owner
                with controller.lock:
                    command = controller.queues[owner.process].pop()
                    while command is not None and command.kind != 'sample':
                        command = controller.queues[owner.process].pop()
                    assert command is not None and controller.dispatch(command)
                controller.receive_prepared(workers.Result(command, rows))

            if traced:
                tracemalloc.start()
            for index in range(count):
                await asyncio.to_thread(deliver, frames[index % 2])
                started = time.perf_counter_ns()
                widget._tick()
                applied_at = time.perf_counter_ns()
                widget.render_lines(region)
                rendered_at = time.perf_counter_ns()
                intervals['I6'].append(applied_at - started)
                intervals['I6r'].append(rendered_at - applied_at)
                assert len(applied) == index + 1 and applied[-1] is not None, 'harness defect: no swap'
                assert controller.retained_bytes <= workers.WORKER_POLICY.aggregate_bytes_max
            if traced:
                peak = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
            widget._stop_anim()
    finally:
        controller.close()
        restore()
    if traced:
        return peak
    measured = {key: values[WARMUPS:] for key, values in intervals.items()}
    total = [apply + render for apply, render in zip(measured['I6'], measured['I6r'])]
    p95 = sorted(total)[math.ceil(0.95 * len(total)) - 1]
    return {'intervals': {key: summary(values) for key, values in measured.items()},
            'I6_plus_I6r': summary(total), 'accepted': p95 <= THRESHOLD_NS}


async def ordinary_subscriber(name, cells, mode):
    """Procedure 2: the overlay's own decoration subscription, with suspension enabled."""
    intervals = {key: [] for key in ('I3', 'I4', 'I5', 'I5t', 'I6', 'I6r')}
    applications, callbacks, run_counts = [], [], []
    warm = lambda: len(applications) >= WARMUPS  # noqa: E731
    controller = workers.AnimationWorkerController(
        adapters=workers.ENGINE_ADAPTERS, context=TimedContext(intervals['I3'], warm), publication='strips')
    applied, restore = instrument(controller, intervals, warm)
    app = BenchmarkApp(controller)
    suspensions = 0
    try:
        async with app.run_test(size=cells) as pilot:
            widget = await mount_overlay(app, pilot, cells, mode, 0.3)
            tick = widget._tick

            def timed_tick():
                before = len(applied)
                started = time.perf_counter_ns()
                tick()
                elapsed = time.perf_counter_ns() - started
                callbacks.append(elapsed)
                if len(applied) > before and applied[-1] is not None:
                    run_counts.append(workers.palette_charges(applied[-1].rows)[2])
                    applications.append(elapsed)
            # The subscription holds the bound method, so wrap before _start_anim.
            widget._tick = timed_tick
            widget.render_lines = timed(widget.render_lines, intervals['I6r'], warm)
            widget._start_anim()
            clock = app._anim_clock
            clock.visibility_changed()
            meta = clock._metadata[widget._anim_handle._sub_id]
            assert meta.eligible, 'harness defect: the decoration subscription is not eligible'
            timer = app.set_interval(1 / clock.policy.hz, clock.frame)
            deadline = time.monotonic() + 60
            while len(applications) < WARMUPS + SAMPLES and time.monotonic() < deadline:
                if meta.suspended:
                    suspensions = 1
                    break
                await asyncio.sleep(0.01)
            timer.stop()
            widget._stop_anim()
    finally:
        controller.close()
        if controller.thread is not None:
            controller.thread.join(8)
        restore()
    measured = applications[WARMUPS:WARMUPS + SAMPLES]
    p95 = sorted(measured)[math.ceil(0.95 * len(measured)) - 1] if len(measured) == SAMPLES else None
    accepted, reason = ordinary_run_verdict(len(applications), suspensions, p95, THRESHOLD_NS)
    minimum = min(run_counts) if run_counts else None
    if mode == 'multicolor' and reason != 'incomplete' and not dense_run_count_ok(minimum, *cells):
        accepted, reason = False, 'fixture'
    intervals['I6'] = measured
    return {'applications': len(applications), 'callbacks': len(callbacks), 'suspensions': suspensions,
            'minimum_runs': minimum, 'accepted': accepted, 'reason': reason,
            'I6_every_callback': summary(callbacks),
            'intervals': {key: summary(values) for key, values in intervals.items()}}


async def measure():
    context = multiprocessing.get_context('spawn')
    parent, child = context.Pipe()
    process = context.Process(target=measure_worker, args=(child, FIXTURES))
    process.start()
    child.close()
    worker = parent.recv()
    process.join()
    fixtures = {}
    original = workers.ENGINE_ADAPTERS
    # The overlay reads this name for eligibility; the copy exists only in this process and its children.
    workers.ENGINE_ADAPTERS = fixture_adapters()
    try:
        for name, cells, mode in FIXTURES:
            key = f'{name}-{cells[0]}x{cells[1]}'
            entry = {'cells': cells, 'pixel_geometry': (cells[0] * 2, cells[1] * 4),
                     'worker': {'I1': summary(worker[key]['I1']), 'I2': summary(worker[key]['I2']),
                                'I2_bytes': worker[key]['I2_bytes']},
                     'direct': await direct_apply(name, cells, mode),
                     'direct_traced_peak_bytes': await direct_apply(name, cells, mode, traced=True)}
            # The exact-policy result is a validation ceiling that no engine output reaches.
            entry['ordinary'] = None if name == 'exact-policy' else await ordinary_subscriber(name, cells, mode)
            entry['accepted'] = entry['direct']['accepted'] and (
                entry['ordinary'] is None or entry['ordinary']['accepted'])
            fixtures[key] = entry
    finally:
        workers.ENGINE_ADAPTERS = original
    cpu = next((line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                if line.startswith('model name')), 'unknown')
    print(json.dumps({
        'recorded_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'warmups': WARMUPS, 'samples': SAMPLES, 'threshold_ns': THRESHOLD_NS,
        'accepted': all(entry['accepted'] for entry in fixtures.values()),
        'fixtures': fixtures,
        'worker_policy': asdict(workers.WORKER_POLICY), 'frame_policy': asdict(FRAME_POLICY),
        'python': platform.python_version(), 'textual': importlib.metadata.version('textual'),
        'rich': importlib.metadata.version('rich'), 'os': platform.platform(), 'cpu': cpu,
        'command': 'PYTHONPATH=. venv/bin/python scripts/benchmark_animation_publication.py',
        'unmeasured': ['I7 paint', 'live CPU', 'input latency'],
    }, indent=2))


if __name__ == '__main__':
    asyncio.run(measure())
