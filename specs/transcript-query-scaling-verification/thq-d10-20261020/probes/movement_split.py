"""Pytest plugin: split each timed history movement into main-thread busy time by category and idle time."""
import asyncio
import json
import os
import sys
import threading
import time

PERIOD = 0.0005
OUT = os.environ["MOVEMENT_SPLIT_OUT"]


def _idle(frame):
    # The loop is idle while the main thread waits in the selector.
    while frame is not None:
        if frame.f_code.co_name == "select" and frame.f_code.co_filename.endswith("selectors.py"):
            return True
        frame = frame.f_back
    return False


def _category(frame):
    # The innermost matching frame names the category.
    while frame is not None:
        name, func = frame.f_code.co_filename, frame.f_code.co_name
        if name.endswith("_compositor.py"):
            return "textual:compositor"
        if name.endswith("_arrange.py") or "/textual/layouts/" in name or func in ("_refresh_layout", "_arrange"):
            return "textual:layout"
        if name.endswith("_styles_cache.py"):
            return "textual:styles_cache"
        if "/textual/css/" in name:
            return "textual:css"
        if "/pygments/" in name:
            return "pygments"
        if "/rich/" in name:
            return "rich"
        if "hermes_cli" in name:
            return "hermes:" + name.split("hermes_cli/")[-1] + ":" + func
        frame = frame.f_back
    return "other"


def _top_hermes(frame):
    # The outermost hermes frame below the event loop names the caller phase.
    found = None
    while frame is not None:
        if "hermes_cli" in frame.f_code.co_filename:
            found = frame.f_code.co_filename.split("hermes_cli/")[-1] + ":" + frame.f_code.co_name
        frame = frame.f_back
    return found


def _worker_state(main_id, own_id):
    # While the loop is idle, record whether a worker thread runs store or SQLite code.
    for ident, frame in sys._current_frames().items():
        if ident in (main_id, own_id):
            continue
        while frame is not None:
            name = frame.f_code.co_filename
            if name.endswith("transcript/store.py") or "sqlite" in name:
                return "idle:worker-store"
            frame = frame.f_back
    return "idle:wait"


TRACKED = [None]


def _await_point(task):
    # Walk the awaited coroutine chain of the movement task to its innermost wait.
    hermes, inner, seen = None, None, 0
    coro = task.get_coro() if task is not None else None
    while coro is not None and seen < 64:
        seen += 1
        frame = getattr(coro, "cr_frame", None) or getattr(coro, "gi_frame", None)
        if frame is not None:
            name = frame.f_code.co_filename
            where = name.split("site-packages/")[-1].split("hermes-agent/")[-1] + ":" + str(frame.f_lineno) + ":" + frame.f_code.co_name
            inner = where
            if "hermes_cli" in name:
                hermes = where
        nxt = getattr(coro, "cr_await", None) or getattr(coro, "gi_yieldfrom", None)
        if nxt is not None and hasattr(nxt, "get_coro"):
            nxt = nxt.get_coro()
        elif nxt is not None and not (hasattr(nxt, "cr_frame") or hasattr(nxt, "gi_frame")):
            inner = (inner or "") + " -> " + type(nxt).__name__
            nxt = None
        coro = nxt
    return f"{hermes} | {inner}"


def _run(main_id, stop, samples):
    # The sampler gets the GIL at once while the loop waits in select, but only at the switch
    # interval while Python code runs, so each sample carries the time since the previous one.
    own_id = threading.get_ident()
    while not stop.is_set():
        frame = sys._current_frames().get(main_id)
        now = time.monotonic()
        try:
            if frame is None:
                pass
            elif _idle(frame):
                controller = TRACKED[0]
                task = getattr(controller, "task", None)
                samples.append((now, _worker_state(main_id, own_id),
                                _await_point(task if task is not None and not task.done() else None)))
            else:
                samples.append((now, _category(frame), _top_hermes(frame)))
        except (AttributeError, RuntimeError, ValueError):
            # A frame chain read from another thread can hold a torn-down frame; count the sample as lost.
            samples.append((now, "probe:lost", None))
        del frame
        time.sleep(PERIOD)


def pytest_runtest_call(item):
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    module = item.module
    movements, pending = [], [None]
    original_scroll = TranscriptWindowController.scroll_to_locator
    original_paint = module._painted_history_frame

    async def scroll_to_locator(self, locator):
        started = time.monotonic()
        TRACKED[0] = self  # The controller's reconcile task does the movement work.
        try:
            return await original_scroll(self, locator)
        finally:
            pending[0] = (started, time.monotonic())

    async def painted(app):
        await original_paint(app)
        if pending[0] is not None:
            movements.append((*pending[0], time.monotonic()))
            pending[0] = None

    calls = []
    original_restore = TranscriptWindowController.restore_anchor
    original_read = TranscriptWindowController._read

    async def restore_anchor(self, anchor, **kwargs):
        started = time.monotonic()
        try:
            return await original_restore(self, anchor, **kwargs)
        finally:
            calls.append(("restore_cache" if kwargs.get("mounted_cache") else "restore_wait", started, time.monotonic()))

    async def read(self, call, *args, **kwargs):
        started = time.monotonic()
        try:
            return await original_read(self, call, *args, **kwargs)
        finally:
            calls.append(("read:" + getattr(call, "__name__", "call"), started, time.monotonic()))

    TranscriptWindowController.restore_anchor = restore_anchor
    TranscriptWindowController._read = read
    item._movement_calls = (calls, original_restore, original_read)
    TranscriptWindowController.scroll_to_locator = scroll_to_locator
    module._painted_history_frame = painted
    stop, samples = threading.Event(), []
    thread = threading.Thread(target=_run, args=(threading.main_thread().ident, stop, samples), daemon=True)
    thread.start()
    item._movement_split = (stop, thread, samples, movements, original_scroll, original_paint)


def pytest_runtest_teardown(item):
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    stop, thread, samples, movements, original_scroll, original_paint = item._movement_split
    stop.set()
    thread.join()
    TranscriptWindowController.scroll_to_locator = original_scroll
    item.module._painted_history_frame = original_paint
    calls, original_restore, original_read = item._movement_calls
    TranscriptWindowController.restore_anchor = original_restore
    TranscriptWindowController._read = original_read
    # The benchmark times 200 movements after the setup seeks; keep the last 200.
    movements = movements[-200:]
    rows, index = [], 0
    for started, scrolled, painted in movements:
        while index < len(samples) and samples[index][0] < started:
            index += 1
        counts, callers, waits, phase = {}, {}, {}, dict(scroll=0, paint=0)
        position = index
        while position < len(samples) and samples[position][0] <= painted:
            when, category, caller = samples[position]
            weight = when - samples[position - 1][0] if position else 0.0
            counts[category] = counts.get(category, 0) + weight
            if caller is not None and category.startswith("idle"):
                waits[caller] = waits.get(caller, 0) + weight
            elif caller is not None:
                callers[caller] = callers.get(caller, 0) + weight
            phase["scroll" if when <= scrolled else "paint"] += weight
            position += 1
        total = sum(counts.values()) or 1
        count = position - index
        kinds = {}
        for kind, begin, end in calls:
            if started <= begin and end <= painted:
                entry = kinds.setdefault(kind, [0, 0.0])
                entry[0] += 1
                entry[1] += (end - begin) * 1000
        wall = (painted - started) * 1000
        rows.append(dict(wall_ms=wall, scroll_ms=(scrolled - started) * 1000,
                         paint_wait_ms=(painted - scrolled) * 1000, samples=count, sampled_ms=total * 1000,
                         share={key: value / total for key, value in sorted(counts.items(), key=lambda kv: -kv[1])},
                         callers=sorted(callers.items(), key=lambda kv: -kv[1])[:8],
                         waits=sorted(waits.items(), key=lambda kv: -kv[1])[:12], calls=kinds))
    with open(OUT, "w") as handle:
        json.dump(dict(movements=rows), handle, indent=1)
