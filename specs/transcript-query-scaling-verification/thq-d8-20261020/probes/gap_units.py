"""Pytest plugin: name the event-loop work units that fill each frame gap above the accepted 33 ms.

Records every compositor paint and every event-loop callback (with the resume and suspend points of a
task step) during the timed movements. With GAP_SAMPLER=1, a thread also samples the main thread every
0.5 ms to name the code inside each long callback; the sampler slows the run.
"""
import asyncio
import asyncio.events
import gc
import json
import os
import sys
import threading
import time

OUT = os.environ["GAP_UNITS_OUT"]
SAMPLE = os.environ.get("GAP_SAMPLER") == "1"
DEEP = int(os.environ.get("GAP_DEEP", "0"))  # Innermost frames to keep in each sample.
LIMIT_MS = 33.0
PERIOD = 0.0005
STATE = dict(active=False, app=None)
HANDLES, PAINTS, MOVEMENTS, SAMPLES = [], [], [], []
COLLECTIONS, GC_START = [], [None]


def _on_collect(phase, info):
    # Time each cyclic collection during the timed movements.
    if phase == "start":
        GC_START[0] = time.monotonic() if STATE["active"] else None
    elif GC_START[0] is not None:
        COLLECTIONS.append((GC_START[0], time.monotonic(), info["generation"]))
        GC_START[0] = None


def _short(name):
    return name.split("site-packages/")[-1].split("hermes-agent/")[-1]


def _await_point(task):
    # The innermost hermes frame and the innermost frame of the task's awaited coroutine chain.
    hermes, inner, seen = None, None, 0
    coro = task.get_coro()
    while coro is not None and seen < 64:
        seen += 1
        frame = getattr(coro, "cr_frame", None) or getattr(coro, "gi_frame", None)
        if frame is not None:
            where = _short(frame.f_code.co_filename) + ":" + str(frame.f_lineno) + ":" + frame.f_code.co_name
            inner = where
            if "hermes_cli" in frame.f_code.co_filename:
                hermes = where
        nxt = getattr(coro, "cr_await", None) or getattr(coro, "gi_yieldfrom", None)
        if nxt is not None and hasattr(nxt, "get_coro"):
            nxt = nxt.get_coro()
        elif nxt is not None and not (hasattr(nxt, "cr_frame") or hasattr(nxt, "gi_frame")):
            nxt = None
        coro = nxt
    return hermes or inner


def _label(callback):
    owner = getattr(callback, "__self__", None)
    if isinstance(owner, asyncio.Task):
        return owner, "task:" + getattr(owner.get_coro(), "__qualname__", "?")
    func = getattr(callback, "__func__", callback)
    return None, "cb:" + getattr(func, "__qualname__", type(callback).__name__)


RESUME = {}
_original_run = asyncio.events.Handle._run


def _run(self):
    if not STATE["active"]:
        return _original_run(self)
    task, label = _label(self._callback)
    resumed = RESUME.get(id(task)) if task is not None else None
    started = time.monotonic()
    try:
        return _original_run(self)
    finally:
        ended = time.monotonic()
        suspended = None
        if task is not None and not task.done():
            try:
                suspended = _await_point(task)
            except (AttributeError, RuntimeError, ValueError):
                # A torn-down coroutine chain has no await point; the label still names the task.
                suspended = None
            RESUME[id(task)] = suspended
        app = STATE["app"]
        HANDLES.append((started, ended, label, resumed, suspended, getattr(app, "_batch_count", None)))


def _stack(frame):
    # Outermost and innermost hermes frames, and the innermost library category.
    outer = inner = None
    category = None
    start = frame
    while frame is not None:
        name, func = frame.f_code.co_filename, frame.f_code.co_name
        if category is None:
            if name.endswith("_compositor.py"):
                category = "textual:compositor"
            elif name.endswith("_arrange.py") or "/textual/layouts/" in name or func in ("_refresh_layout", "_arrange"):
                category = "textual:layout"
            elif name.endswith("_styles_cache.py"):
                category = "textual:styles_cache"
            elif "/textual/css/" in name:
                category = "textual:css"
            elif "/rich/" in name:
                category = "rich"
            elif "/textual/" in name:
                category = "textual:" + name.rsplit("/", 1)[-1] + ":" + func
        if "hermes_cli" in name:
            where = name.split("hermes_cli/")[-1] + ":" + func
            outer = where
            if inner is None:
                inner = where + ":" + str(frame.f_lineno)
        frame = frame.f_back
    if DEEP:
        # The callees directly below the innermost hermes frame, outermost first.
        chain, frame = [], start
        while frame is not None:
            chain.append(frame)
            frame = frame.f_back
        index = next((i for i, item in enumerate(chain) if "hermes_cli" in item.f_code.co_filename), len(chain))
        callees = chain[max(0, index - DEEP):index][::-1]
        category = (category or "other") + " :: " + " > ".join(
            item.f_code.co_filename.rsplit("/", 1)[-1] + ":" + item.f_code.co_name for item in callees)
    return category or "other", outer, inner


def _idle(frame):
    while frame is not None:
        if frame.f_code.co_name == "select" and frame.f_code.co_filename.endswith("selectors.py"):
            return True
        frame = frame.f_back
    return False


def _sampler(main_id, stop):
    while not stop.is_set():
        frame = sys._current_frames().get(main_id)
        now = time.monotonic()
        if STATE["active"] and frame is not None:
            try:
                SAMPLES.append((now, ("idle", None, None) if _idle(frame) else _stack(frame)))
            except (AttributeError, RuntimeError, ValueError):
                # A frame chain read from another thread can be torn down; count the sample as lost.
                SAMPLES.append((now, ("probe:lost", None, None)))
        del frame
        time.sleep(PERIOD)


def pytest_runtest_call(item):
    from textual.screen import Screen
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    module = item.module
    original_scroll = TranscriptWindowController.scroll_to_locator
    original_paint = module._painted_history_frame
    original_refresh = Screen._compositor_refresh
    pending = [None]

    async def scroll_to_locator(self, locator):
        STATE["app"] = self.panel.app
        STATE["active"] = True
        pending[0] = time.monotonic()
        return await original_scroll(self, locator)

    async def painted(app):
        await original_paint(app)
        if pending[0] is not None:
            MOVEMENTS.append((pending[0], time.monotonic()))
            pending[0] = None
            STATE["active"] = False

    def compositor_refresh(self):
        if STATE["active"]:
            PAINTS.append(time.monotonic())
        return original_refresh(self)

    TranscriptWindowController.scroll_to_locator = scroll_to_locator
    module._painted_history_frame = painted
    Screen._compositor_refresh = compositor_refresh
    asyncio.events.Handle._run = _run
    gc.callbacks.append(_on_collect)
    stop = threading.Event()
    thread = None
    if SAMPLE:
        thread = threading.Thread(target=_sampler, args=(threading.main_thread().ident, stop), daemon=True)
        thread.start()
    item._gap_units = (original_scroll, original_paint, original_refresh, stop, thread)


def _overlap(a, b, c, d):
    return max(0.0, min(b, d) - max(a, c))


def pytest_runtest_teardown(item):
    from textual.screen import Screen
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    original_scroll, original_paint, original_refresh, stop, thread = item._gap_units
    stop.set()
    if thread is not None:
        thread.join()
    asyncio.events.Handle._run = _original_run
    gc.callbacks.remove(_on_collect)
    Screen._compositor_refresh = original_refresh
    TranscriptWindowController.scroll_to_locator = original_scroll
    item.module._painted_history_frame = original_paint
    movements = MOVEMENTS[-200:]
    gaps = []
    for started, ended in movements:
        paints = [p for p in PAINTS if started <= p <= ended]
        for p1, p2 in zip(paints, paints[1:]):
            if (p2 - p1) * 1000 > LIMIT_MS:
                gaps.append((p1, p2))
    handles = sorted(HANDLES)
    samples = SAMPLES
    rows, units = [], {}
    h_index = s_index = 0
    for p1, p2 in gaps:
        while h_index < len(handles) and handles[h_index][1] < p1 - 1.0:
            h_index += 1
        inside = []
        for handle in handles[h_index:]:
            if handle[0] > p2:
                break
            share = _overlap(handle[0], handle[1], p1, p2)
            if share > 0:
                inside.append((share, handle))
        busy = sum(share for share, _ in inside)
        idle_batch = 0.0
        # Idle time with the app batch open: the gap between two handles inherits the batch count
        # that the earlier handle left.
        ordered = sorted(inside, key=lambda pair: pair[1][0])
        for (_, first), (_, second) in zip(ordered, ordered[1:]):
            if first[5]:
                idle_batch += _overlap(first[1], second[0], p1, p2)
        share, top = max(inside, default=(0.0, None))
        detail = {}
        if top is not None and samples:
            while s_index < len(samples) and samples[s_index][0] < p1:
                s_index += 1
            position = s_index
            while position < len(samples) and samples[position][0] <= p2:
                when, stack = samples[position]
                if top[0] <= when <= top[1]:
                    weight = when - samples[position - 1][0] if position else 0.0
                    detail[stack] = detail.get(stack, 0.0) + weight
                position += 1
        key = (top[2], top[3], top[4]) if top is not None else ("none", None, None)
        unit = units.setdefault(key, dict(label=key[0], resumed=key[1], suspended=key[2], gaps=0,
                                          blocked_ms=0.0, max_ms=0.0, stacks={}))
        unit["gaps"] += 1
        unit["blocked_ms"] += share * 1000
        unit["max_ms"] = max(unit["max_ms"], share * 1000)
        for stack, weight in detail.items():
            name = " | ".join(str(part) for part in stack)
            unit["stacks"][name] = unit["stacks"].get(name, 0.0) + weight * 1000
        collected = [(a, b, g) for a, b, g in COLLECTIONS if b >= p1 and a <= p2]
        gc_ms = sum(_overlap(a, b, p1, p2) for a, b, _ in collected) * 1000
        unit["gc_ms"] = unit.get("gc_ms", 0.0) + gc_ms
        rows.append(dict(gap_ms=(p2 - p1) * 1000, busy_ms=busy * 1000, gc_ms=gc_ms,
                         gc_generations=[g for _, _, g in collected], idle_ms=(p2 - p1 - busy) * 1000,
                         idle_batch_open_ms=idle_batch * 1000, handles=len(inside),
                         longest=dict(ms=share * 1000, label=key[0], resumed=key[1], suspended=key[2])))
    for unit in units.values():
        unit["stacks"] = sorted(unit["stacks"].items(), key=lambda kv: -kv[1])[:10]
    ranked = sorted(units.values(), key=lambda unit: -unit["blocked_ms"])
    gap_sizes = sorted(row["gap_ms"] for row in rows)
    timed = [(a, b, g) for a, b, g in COLLECTIONS if any(m0 <= a <= m1 for m0, m1 in movements)]
    by_generation = {}
    for a, b, g in timed:
        entry = by_generation.setdefault(str(g), dict(count=0, total_ms=0.0, max_ms=0.0))
        entry["count"] += 1
        entry["total_ms"] += (b - a) * 1000
        entry["max_ms"] = max(entry["max_ms"], (b - a) * 1000)
    summary = dict(collections=by_generation,
                   gap_gc_ms=sum(row["gc_ms"] for row in rows), gap_ms=sum(row["gap_ms"] for row in rows),
                   movements=len(movements), paints=sum(1 for p in PAINTS if any(a <= p <= b for a, b in movements)),
                   gaps_over_limit=len(rows), max_gap_ms=gap_sizes[-1] if gap_sizes else None,
                   sampler=SAMPLE, units=ranked,
                   largest=sorted(rows, key=lambda row: -row["gap_ms"])[:40])
    with open(OUT, "w") as handle:
        json.dump(summary, handle, indent=1)
