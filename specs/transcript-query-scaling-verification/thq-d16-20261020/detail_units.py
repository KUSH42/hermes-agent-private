"""Add batch holds and layout spans to the existing callback probe."""

import json
import os
from pathlib import Path
import sys
import time

import gap_units as base


EVENTS = []
ORIGINALS = []
BATCHES = {}


def _caller():
    frame = sys._getframe(2)
    while frame is not None:
        if frame.f_code.co_filename.endswith("transcript/window.py"):
            return f"{frame.f_code.co_name}:{frame.f_lineno}"
        frame = frame.f_back
    return None


def pytest_runtest_call(item):
    from textual.app import App
    from textual.screen import Screen

    base.pytest_runtest_call(item)
    for owner, name in ((App, "_begin_batch"), (App, "_end_batch"),
                        (Screen, "_refresh_layout"), (Screen, "_compositor_refresh"),
                        (Screen, "_on_timer_update")):
        original = getattr(owner, name)
        ORIGINALS.append((owner, name, original))

        def wrapped(self, *args, _original=original, _name=name, **kwargs):
            active = base.STATE["active"]
            if _name == "_begin_batch" and self._batch_count == 0 and active:
                BATCHES[id(self)] = (time.monotonic(), _caller())
            if not active and _name != "_end_batch":
                return _original(self, *args, **kwargs)
            started = time.monotonic()
            caller = _caller() if _name == "_refresh_layout" else None
            count = getattr(getattr(self, "app", self), "_batch_count", None)
            try:
                return _original(self, *args, **kwargs)
            finally:
                ended = time.monotonic()
                if _name == "_end_batch" and self._batch_count == 0:
                    batch = BATCHES.pop(id(self), None)
                    if batch is not None:
                        EVENTS.append((batch[0], ended, "batch", batch[1], None))
                if active and _name not in ("_begin_batch", "_end_batch"):
                    detail = dict(caller=caller, scroll=kwargs.get("scroll", False))
                    EVENTS.append((started, ended, _name, detail, count))

        setattr(owner, name, wrapped)


def pytest_runtest_teardown(item):
    for owner, name, original in reversed(ORIGINALS):
        setattr(owner, name, original)
    movements = base.MOVEMENTS[-200:]
    gaps = []
    for started, ended in movements:
        paints = [p for p in base.PAINTS if started <= p <= ended]
        for p1, p2 in zip(paints, paints[1:]):
            if (p2 - p1) * 1000 > base.LIMIT_MS:
                gaps.append((p1, p2))
    largest = []
    for p1, p2 in sorted(gaps, key=lambda span: span[1] - span[0], reverse=True)[:20]:
        spans = [dict(start_ms=(a - p1) * 1000, end_ms=(b - p1) * 1000,
                      duration_ms=(b - a) * 1000, kind=kind, detail=detail, batch=count)
                 for a, b, kind, detail, count in EVENTS if b >= p1 and a <= p2]
        handles = [dict(start_ms=(a - p1) * 1000, end_ms=(b - p1) * 1000,
                        duration_ms=(b - a) * 1000, label=label, resumed=resumed,
                        suspended=suspended, batch=count)
                   for a, b, label, resumed, suspended, count in base.HANDLES
                   if b >= p1 and a <= p2]
        longest = sorted(handles, key=lambda value: value["duration_ms"], reverse=True)[:12]
        largest.append(dict(gap_ms=(p2 - p1) * 1000, events=spans, longest_handles=longest))
    batches = sorted((b - a) * 1000 for a, b, kind, _, _ in EVENTS if kind == "batch")
    detail = dict(largest=largest, batch_count=len(batches),
                  batch_max_ms=batches[-1] if batches else None,
                  batches_over_limit=sum(value > base.LIMIT_MS for value in batches))
    output = Path(os.environ["GAP_UNITS_OUT"]).with_name("details.json")
    output.write_text(json.dumps(detail, indent=1) + "\n")
    base.pytest_runtest_teardown(item)
