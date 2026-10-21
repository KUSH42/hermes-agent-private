"""Attribute benchmark paint gaps; instrumented results cannot prove acceptance."""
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


def pytest_runtest_call(item):
    from textual.screen import Screen
    from hermes_cli.tui.transcript import window as module

    window = module.TranscriptWindowController
    stack, spans, paints, stats, collections = ExitStack(), [], [], {}, {}
    owner = ContextVar('gap_owner', default='textual')
    base = time.monotonic()
    loop_thread = threading.get_ident()
    state = dict(movement=0, cells=None, screen=None)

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
                              asynchronous=asynchronous))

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
        state.update(cells=cells, screen=screen)

        @wraps(original)
        def painted():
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
                                   at_ms=(stamp - base) * 1000, gap_ms=gap))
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
    stack.enter_context(patch.object(Screen, '_refresh_layout', synchronous(Screen._refresh_layout, 'layout')))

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
    item._gap_attribution = (stack, collection, spans, paints, stats, state, module)


def pytest_runtest_teardown(item):
    stack, collection, spans, paints, stats, state, module = item._gap_attribution
    gc.callbacks.remove(collection)
    stack.close()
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
                  largest=largest,
                  probe_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  window_sha256=hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
                  benchmark_sha256=hashlib.sha256(Path(item.module.__file__).read_bytes()).hexdigest())
    Path(os.environ['SPR_GAP_PROBE_OUT']).write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
