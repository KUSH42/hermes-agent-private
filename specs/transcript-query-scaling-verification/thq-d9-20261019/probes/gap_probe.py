"""Pytest plugin: sample the main thread and attribute event-loop blocks longer than one frame."""
import collections
import json
import os
import sys
import threading
import time

LIMIT = 0.033
PERIOD = 0.001
OUT = os.environ["GAP_PROBE_OUT"]


def _idle(frame):
    # The loop is idle while the main thread waits in the selector.
    while frame is not None:
        if frame.f_code.co_name == "select" and frame.f_code.co_filename.endswith("selectors.py"):
            return True
        frame = frame.f_back
    return False


def _stack(frame):
    out = []
    while frame is not None:
        name = frame.f_code.co_filename
        if "hermes_cli" in name or "/textual/" in name or "/rich/" in name or "/pygments/" in name:
            short = name.split("site-packages/")[-1].split("hermes-agent/")[-1]
            out.append(f"{short}:{frame.f_lineno}:{frame.f_code.co_name}")
        frame = frame.f_back
    return tuple(out)


def _run(main_id, stop, episodes):
    start, samples = None, []
    while not stop.is_set():
        frame = sys._current_frames().get(main_id)
        now = time.perf_counter()
        if frame is None or _idle(frame):
            if start is not None and now - start > LIMIT:
                episodes.append((start, (now - start) * 1000, samples))
            start, samples = None, []
        else:
            if start is None:
                start = now
            samples.append(_stack(frame))
        del frame
        time.sleep(PERIOD)


def pytest_runtest_call(item):
    stop, episodes = threading.Event(), []
    thread = threading.Thread(target=_run, args=(threading.main_thread().ident, stop, episodes), daemon=True)
    thread.start()
    item._gap_probe = (stop, thread, episodes)


def pytest_runtest_teardown(item):
    stop, thread, episodes = item._gap_probe
    stop.set()
    thread.join()
    leaf = collections.Counter()
    hermes = collections.Counter()
    chain = collections.Counter()
    for _start, _ms, samples in episodes:
        for stack in samples:
            if not stack:
                continue
            leaf[stack[0]] += 1
            own = [f for f in stack if f.startswith("hermes_cli")]
            if own:
                hermes[own[0]] += 1
                chain[" < ".join(own[:4])] += 1
    durations = sorted(ms for _s, ms, _x in episodes)
    with open(OUT, "w") as handle:
        json.dump(dict(episodes=len(episodes), durations_ms=durations,
                       top_leaf=leaf.most_common(40), top_hermes=hermes.most_common(40),
                       top_chain=chain.most_common(40),
                       longest=[dict(ms=ms, stacks=collections.Counter(" < ".join(s[:6]) for s in samples).most_common(8))
                                for _s, ms, samples in sorted(episodes, key=lambda e: -e[1])[:15]]),
                  handle, indent=1)
