"""Attribute benchmark paint gaps; instrumented results cannot prove acceptance."""
import asyncio
from contextlib import ExitStack
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import wraps
import gc
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from unittest.mock import patch

from scalar_trace import observer_buffers
from timer_state import caller_snapshot, timer_snapshot


def pytest_runtest_call(item):
    from textual.screen import Screen
    from hermes_cli.tui.transcript import window as module

    window = module.TranscriptWindowController
    buffers = observer_buffers()
    stack, spans, paints, stats, collections = ExitStack(), buffers['spans'], buffers['paints'], {}, {}
    owner = ContextVar('gap_owner', default='textual')
    base = time.monotonic()
    loop_thread = threading.get_ident()
    state = dict(movement=0, cells=None, screen=None, handle=None)
    pipeline = buffers['pipeline'] if os.environ.get('SPR_GAP_PIPELINE') == '1' else None

    def snapshot():
        screen = state['screen']
        if screen is None:
            return {}
        return dict(batch=state['app']._batch_count, layout=screen._layout_required,
                    scroll=screen._scroll_required, repaint=screen._repaint_required,
                    dirty=len(screen._dirty_widgets), callbacks=len(screen._callbacks),
                    timer=timer_snapshot(screen._update_timer, base))

    def event(kind, started, cycle, **detail):
        if pipeline is not None and (cycle is not None or phase() is not None):
            pipeline.append(dict(kind=kind, start_ms=(started - base) * 1000,
                                 end_ms=(time.monotonic() - base) * 1000,
                                 cycle=cycle, movement=state['movement'],
                                 handle=state['handle'], **detail))

    def phase():
        cells = state['cells']
        return cells['measuring'].cell_contents if cells is not None else None

    def record(name, started, cpu, *, asynchronous=False, label=None):
        ended = time.monotonic()
        if phase() is None or threading.get_ident() != loop_thread:
            return
        duration = (ended - started) * 1000
        key = (label or owner.get()) + ':' + name
        count, total, maximum = stats.get(key, (0, 0.0, 0.0))
        stats[key] = (count + 1, total + duration, max(maximum, duration))
        if duration >= 0.25 or name.startswith('gc-'):
            spans.append(dict(kind=key, start_ms=(started - base) * 1000,
                              end_ms=(ended - base) * 1000,
                              cpu_ms=(time.thread_time() - cpu) * 1000,
                              asynchronous=asynchronous, handle=state['handle']))

    def synchronous(function, name):
        @wraps(function)
        def called(*args, **kwargs):
            started, cpu = time.monotonic(), time.thread_time()
            try:
                return function(*args, **kwargs)
            finally:
                record(name, started, cpu)
        return called

    def asynchronous(function, name):
        @wraps(function)
        async def called(*args, **kwargs):
            token = owner.set(name)
            started, cpu = time.monotonic(), time.thread_time()
            try:
                return await function(*args, **kwargs)
            finally:
                record('pass', started, cpu, asynchronous=True)
                owner.reset(token)
        return called

    def observe_paints(screen):
        original = screen._compositor_refresh
        cells = dict(zip(original.__code__.co_freevars, original.__closure__))
        assert {'measuring', 'frame_gaps', 'last'} <= cells.keys(), cells.keys()
        state.update(cells=cells, screen=screen, app=screen.app)

        @wraps(original)
        def painted():
            caller = caller_snapshot()
            cycle = phase()
            gaps = cells['frame_gaps'].cell_contents
            count = len(gaps[cycle]) if cycle is not None else 0
            started, cpu = time.monotonic(), time.thread_time()
            result = original()
            record('paint', started, cpu)
            if cycle is not None:
                stamp = cells['last'].cell_contents[0]
                gap = gaps[cycle][-1] if len(gaps[cycle]) > count else None
                paints.append(dict(cycle=cycle, movement=state['movement'],
                                   at_ms=(stamp - base) * 1000, gap_ms=gap,
                                   handle=state['handle'], caller=caller,
                                   screen=snapshot()))
            return result

        stack.enter_context(patch.object(screen, '_compositor_refresh', painted))

    original_scroll = window.scroll_to_locator

    @wraps(original_scroll)
    async def scroll(self, *args, **kwargs):
        if state['screen'] is None:
            observe_paints(self.panel.screen)
        state['movement'] += 1
        return await original_scroll(self, *args, **kwargs)

    stack.enter_context(patch.object(window, 'scroll_to_locator', scroll))
    for name in ('reconcile', 'restore_anchor', '_reconcile_slot_inputs', '_prepare_slot_block'):
        function = getattr(window, name, None)
        if function is not None:
            stack.enter_context(patch.object(window, name, asynchronous(function, name)))
    for name in ('capture_anchor', '_apply_slot_inputs', '_sync_slot_table', '_measure_geometry'):
        function = getattr(window, name, None)
        if function is not None:
            stack.enter_context(patch.object(window, name, synchronous(function, name)))
    stack.enter_context(patch.object(module, 'encoded_size', synchronous(module.encoded_size, 'encoded-size')))
    original_layout = Screen._refresh_layout

    @wraps(original_layout)
    def layout(screen, size=None, scroll=False):
        started, cpu, cycle = time.monotonic(), time.thread_time(), phase()
        caller, before = caller_snapshot(), snapshot()
        try:
            return original_layout(screen, size, scroll)
        finally:
            record('layout', started, cpu)
            event('layout-call', started, cycle, caller=caller, scroll_arg=scroll,
                  before=before, after=snapshot())

    stack.enter_context(patch.object(Screen, '_refresh_layout', layout))

    if pipeline is not None:
        from functools import partial
        from textual import _time
        from textual.app import App
        from textual.timer import Timer

        assert _time.get_time is time.monotonic

        def callback_name(callback):
            while isinstance(callback, partial):
                callback = callback.func
            return getattr(callback, '__qualname__', type(callback).__name__)

        def task_position(callback):
            task = getattr(callback, '__self__', None)
            coroutine = task.get_coro() if isinstance(task, asyncio.Task) else None
            leaf, line, depth = None, None, 0
            deadline = None
            while coroutine is not None:
                frame = getattr(coroutine, 'cr_frame', None)
                if frame is None:
                    frame = getattr(coroutine, 'gi_frame', None)
                if frame is not None:
                    leaf, line = frame.f_code.co_name, frame.f_lineno
                    depth += 1
                    if frame.f_code.co_name == 'frame_ticker':
                        deadline = frame.f_locals.get('deadline')
                coroutine = getattr(coroutine, 'cr_await', None) or getattr(coroutine, 'gi_yieldfrom', None)
            return dict(frame=leaf, line=line, depth=depth,
                        ticker_deadline_ms=(deadline - base) * 1000
                        if deadline is not None else None)

        original_handle = asyncio.Handle._run
        handle_serial = 0

        @wraps(original_handle)
        def handle_run(handle):
            nonlocal handle_serial
            cycle, started, cpu = phase(), time.monotonic(), time.thread_time()
            handle_serial += 1
            state['handle'] = handle_serial
            before = snapshot() if cycle is not None else None
            position = task_position(handle._callback) if cycle is not None else None
            try:
                return original_handle(handle)
            finally:
                if cycle is not None or phase() is not None:
                    event('handle', started, cycle, label=callback_name(handle._callback),
                          cpu_ms=(time.thread_time() - cpu) * 1000, before=before,
                          after=snapshot(), resumed=position, suspended=task_position(handle._callback),
                          scheduled_ms=(handle._when - base) * 1000
                          if isinstance(handle, asyncio.TimerHandle) else None)
                state['handle'] = None

        stack.enter_context(patch.object(asyncio.Handle, '_run', handle_run))
        original_tick = Timer._tick

        @wraps(original_tick)
        async def timer_tick(timer, *, next_timer, count):
            started, cycle = time.monotonic(), phase()
            before = snapshot()
            try:
                return await original_tick(timer, next_timer=next_timer, count=count)
            finally:
                event('timer', started, cycle, label=callback_name(timer._callback),
                      timer_id=id(timer),
                      deadline_ms=(next_timer - base) * 1000,
                      interval_ms=timer._interval * 1000, skip=timer._skip,
                      before=before, after=snapshot())

        stack.enter_context(patch.object(Timer, '_tick', timer_tick))

        for name in ('resume', 'pause'):
            original = getattr(Timer, name)

            def timer_state(timer, *args, _original=original, _name=name, **kwargs):
                started, cycle = time.monotonic(), phase()
                active = timer._active.is_set()
                try:
                    return _original(timer, *args, **kwargs)
                finally:
                    event('timer-' + _name, started, cycle,
                          timer_id=id(timer),
                          label=callback_name(timer._callback), active_before=active,
                          active_after=timer._active.is_set(), screen=snapshot())

            stack.enter_context(patch.object(Timer, name, timer_state))

        for cls, name in ((App, '_begin_batch'), (App, '_end_batch'),
                          (Screen, '_on_timer_update')):
            original = getattr(cls, name)

            def boundary(instance, *args, _original=original, _name=name, **kwargs):
                started, cycle = time.monotonic(), phase()
                before = snapshot()
                try:
                    return _original(instance, *args, **kwargs)
                finally:
                    event(_name, started, cycle, before=before, after=snapshot())

            stack.enter_context(patch.object(cls, name, boundary))

    def collection(event, info):
        if threading.get_ident() != loop_thread:
            return
        generation = info['generation']
        if event == 'start':
            collections[generation] = (time.monotonic(), time.thread_time(), owner.get())
        elif generation in collections:
            started, cpu, label = collections.pop(generation)
            record('gc-' + str(generation), started, cpu, label=label)

    gc.callbacks.append(collection)
    item._gap_attribution = (stack, collection, spans, paints, stats, state, module, pipeline)


def pytest_runtest_teardown(item):
    stack, collection, spans, paints, stats, state, module, pipeline = item._gap_attribution
    gc.callbacks.remove(collection)
    stack.close()
    buffers = dict(spans=spans, paints=paints)
    if pipeline is not None:
        buffers['pipeline'] = pipeline
    retention = {name: rows.report() for name, rows in buffers.items()}
    # Expand objects only after measurement and all observer callbacks end.
    spans, paints = list(spans), list(paints)
    pipeline = list(pipeline) if pipeline is not None else None
    largest = []
    for paint in sorted((row for row in paints if row['gap_ms'] is not None),
                        key=lambda row: row['gap_ms'], reverse=True)[:20]:
        end = paint['at_ms']
        start = end - paint['gap_ms']
        overlaps = [row for row in spans if row['start_ms'] < end and row['end_ms'] > start]
        intervals = sorted((max(start, row['start_ms']), min(end, row['end_ms']))
                           for row in overlaps if not row['asynchronous'])
        covered, until = 0.0, start
        for low, high in intervals:
            covered += max(0.0, high - max(until, low))
            until = max(until, high)
        largest.append(dict(**paint, synchronous_union_ms=covered,
                            unattributed_ms=paint['gap_ms'] - covered, spans=overlaps))
    result = dict(diagnostic_only=True,
                  recorded_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                  movements=state['movement'], paints=paints, spans=spans, stats=stats,
                  largest=largest, pipeline=pipeline, retention=retention,
                  probe_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  window_sha256=hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
                  benchmark_sha256=hashlib.sha256(Path(item.module.__file__).read_bytes()).hexdigest())
    Path(os.environ['SPR_GAP_PROBE_OUT']).write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    for rows in buffers.values():
        rows.require_complete()
