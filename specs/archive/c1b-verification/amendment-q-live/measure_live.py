"""Live measurement for C1b amendment Q: I7 (paint) and 30 s CPU. Measurement-only wrapper."""
import asyncio, json, math, platform, sys, time, datetime
import psutil
sys.path.insert(0, 'scripts')
import benchmark_animation_publication as b
from hermes_cli.tui import animation_workers as workers
from textual.screen import Screen

DURATION = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0

def pct(v, q):
    v = sorted(v); return v[min(len(v)-1, math.ceil(q*len(v))-1)] if v else None

def summ(v):
    return {'n': len(v), 'p50_ms': pct(v,.5) and pct(v,.5)/1e6, 'p95_ms': pct(v,.95) and pct(v,.95)/1e6,
            'max_ms': max(v)/1e6 if v else None}

async def run(name, cells, mode, animate):
    i7, ticks = [], []
    diag = {'calls': 0, 'dirty_nonempty': 0, 'swaps': 0}
    orig = Screen._on_timer_update
    holder = {}
    def wrapped(self):
        w = holder.get('w')
        diag['calls'] += 1; diag['dirty_nonempty'] += bool(self._dirty_widgets)
        record = animate and w is not None and w in self._dirty_widgets
        s = time.perf_counter_ns(); orig(self)
        if record: i7.append(time.perf_counter_ns() - s)
    Screen._on_timer_update = wrapped
    controller = workers.AnimationWorkerController(adapters=workers.ENGINE_ADAPTERS, context=b.TimedContext([], lambda: False), publication='strips')
    _sw = controller.swap
    def _csw(o, r):
        diag['swaps'] += 1; return _sw(o, r)
    controller.swap = _csw
    app = b.BenchmarkApp(controller)
    proc = psutil.Process()
    try:
        async with app.run_test(size=cells) as pilot:
            w = await b.mount_overlay(app, pilot, cells, mode, 0.3)
            holder['w'] = w
            if animate:
                w._start_anim()
                clock = app._anim_clock; clock.visibility_changed()
                timer = app.set_interval(1 / clock.policy.hz, clock.frame)
                meta = clock._metadata[w._anim_handle._sub_id]
                dl = time.monotonic() + 60
                while diag['swaps'] < 30 and time.monotonic() < dl: await asyncio.sleep(0.05)
                diag['warmup_s'] = 60 - (dl - time.monotonic())
            await asyncio.sleep(0.2)
            i7.clear()
            kids = proc.children(recursive=True)
            c0 = proc.cpu_times(); k0 = {k.pid: k.cpu_times() for k in kids}; t0 = time.monotonic()
            await asyncio.sleep(DURATION)
            wall = time.monotonic() - t0
            c1 = proc.cpu_times()
            kids2 = proc.children(recursive=True)
            kcpu = 0.0
            for k in kids2:
                try:
                    t = k.cpu_times(); p = k0.get(k.pid)
                    kcpu += (t.user + t.system) - ((p.user + p.system) if p else 0)
                except psutil.NoSuchProcess: pass
            suspended = bool(animate and meta.suspended)
            if animate: timer.stop(); w._stop_anim()
    finally:
        Screen._on_timer_update = orig
        controller.close()
        if controller.thread is not None: controller.thread.join(8)
    ui = (c1.user + c1.system) - (c0.user + c0.system)
    return {'fixture': f'{name}-{cells[0]}x{cells[1]}', 'animate': animate, 'wall_s': wall,
            'ui_process_cpu_s': ui, 'ui_cpu_pct_of_one_core': 100*ui/wall,
            'worker_cpu_s': kcpu, 'worker_cpu_pct_of_one_core': 100*kcpu/wall,
            'suspended': suspended, 'diag': diag, 'I7': summ(i7)}

async def main():
    import multiprocessing.resource_tracker as rt; rt.ensure_running()
    workers.ENGINE_ADAPTERS = b.fixture_adapters()
    out = {'record_time': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'host': platform.processor() or platform.machine(), 'python': platform.python_version(),
           'duration_s': DURATION, 'driver': 'textual headless run_test (no tty)', 'runs': []}
    for name, cells, mode in [('dense-gradient', (200, 60), 'gradient'), ('dense-multicolor', (240, 80), 'multicolor')]:
        for animate in (False, True):
            r = await run(name, cells, mode, animate); out['runs'].append(r); print(json.dumps(r), flush=True)
    json.dump(out, open(sys.argv[1], 'w'), indent=1)
if __name__ == '__main__':
    asyncio.run(main())
