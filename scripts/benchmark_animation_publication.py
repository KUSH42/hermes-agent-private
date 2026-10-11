"""Measure C1b's mounted apply step without worker computation or suspension.

Run with PYTHONPATH=. venv/bin/python scripts/benchmark_animation_publication.py.
This harness records overruns but keeps the subscription active for all 230 frames.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict, replace
import importlib.metadata
import json
import platform
from pathlib import Path
import time

from textual.app import App, ComposeResult

from hermes_cli.tui.animation import AnimationClock, FRAME_POLICY
from hermes_cli.tui.anim_engines import AnimParams
from hermes_cli.tui import animation_workers as workers
from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay, DrawbrailleOverlayCfg
from tests.tui.test_animation_worker_publication import maximum_rows


class BenchmarkController(workers.AnimationWorkerController):
    def request_spawn(self, slot):
        # Prepared results replace transport only in this measurement harness.
        self.states[slot] = 'live'


class BenchmarkApp(App):
    def __init__(self):
        super().__init__()
        self._anim_clock = AnimationClock(app=self)
        self.controller = BenchmarkController()

    def animation_workers(self):
        return self.controller

    def compose(self) -> ComposeResult:
        yield DrawbrailleOverlay(id='benchmark-overlay')


async def measure():
    original = workers.ENGINE_ADAPTERS
    workers.ENGINE_ADAPTERS = {
        key: replace(adapter, eligible=True) for key, adapter in original.items()
    }
    app = BenchmarkApp()
    timings = []
    overruns = 0
    try:
        async with app.run_test(size=(420, 70)):
            widget = app.query_one(DrawbrailleOverlay)
            widget._cfg = DrawbrailleOverlayCfg(enabled=True, animation='dna', fade_in_frames=0)
            widget._anim_params = AnimParams(400, 60, dt=0.1)
            widget._visibility_state = 'active'
            widget.add_class('-visible')
            widget._start_anim()
            rows = (maximum_rows(), maximum_rows(True))
            widget._tick()  # Produce the first sample command outside measurement.
            for index in range(230):
                owner = widget._worker_owner
                with app.controller.lock:
                    command = app.controller.queues[owner.process].pop()
                    while command is not None and command.kind != 'sample':
                        command = app.controller.queues[owner.process].pop()
                    assert command is not None and app.controller.dispatch(command)
                    app.controller.receive(workers.Result(command, rows[index % 2]))
                started = time.perf_counter_ns()
                widget._tick()
                elapsed = time.perf_counter_ns() - started
                assert not app.controller.conversions
                assert app.controller.retained_bytes <= workers.WORKER_POLICY.aggregate_bytes_max
                # Deliberately call the apply step directly: B cannot suspend the harness.
                overruns += elapsed > FRAME_POLICY.decoration_seconds * 1e9
                if index >= 30:
                    timings.append(elapsed)
            widget._stop_anim()
            widget._release_displayed_worker_text()
    finally:
        app.controller.close()
        workers.ENGINE_ADAPTERS = original
    ordered = sorted(timings)
    cpu = next((line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                if line.startswith('model name')), 'unknown')
    result = {
        'recorded_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'warmups':30, 'samples':200, 'nearest_rank':190,
        'p95_ns':ordered[189], 'maximum_ns':max(timings), 'overruns_including_warmups':overruns,
        'threshold_ns':FRAME_POLICY.decoration_seconds * 1e9 / 2,
        'accepted':ordered[189] <= FRAME_POLICY.decoration_seconds * 1e9 / 2,
        'worker_policy':asdict(workers.WORKER_POLICY), 'frame_policy':asdict(FRAME_POLICY),
        'python':platform.python_version(), 'textual':importlib.metadata.version('textual'),
        'rich':importlib.metadata.version('rich'), 'os':platform.platform(), 'cpu':cpu,
        'command':'PYTHONPATH=. venv/bin/python scripts/benchmark_animation_publication.py',
        'elapsed_ns':timings, 'live_cpu_latency':'unmeasured',
    }
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    asyncio.run(measure())
