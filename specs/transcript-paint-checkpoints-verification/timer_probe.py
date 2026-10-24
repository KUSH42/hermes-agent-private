"""Trace screen timer deadlines and dirty delivery without changing scheduling."""
import json
import os
from pathlib import Path
import sys
import time

EVENTS, PAINTS, ORIGINALS = [], [], []
ACTIVE = False


def pytest_runtest_call(item):
    from textual.screen import Screen
    import textual.timer as timers
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    from tests.tui import test_transcript_resources as benchmark

    def replace(owner, name, value):
        ORIGINALS.append((owner, name, getattr(owner, name)))
        setattr(owner, name, value)

    original_sleep = timers.sleep

    async def sleep(delay):
        frame = sys._getframe(1)
        timer = frame.f_locals.get("self")
        screen_timer = getattr(timer, "name", None) == "screen_update"
        detail = dict(delay_ms=delay * 1000, count=frame.f_locals.get("count"),
                      deadline=frame.f_locals.get("next_timer"))
        if ACTIVE and screen_timer:
            EVENTS.append((time.monotonic(), "sleep", detail))
        await original_sleep(delay)
        if ACTIVE and screen_timer:
            EVENTS.append((time.monotonic(), "wake", detail))

    replace(timers, "sleep", sleep)
    for name in ("_on_timer_update", "_compositor_refresh", "_on_update"):
        original = getattr(Screen, name)
        if name == "_on_update":
            async def updated(screen, message, _original=original):
                if ACTIVE:
                    EVENTS.append((time.monotonic(), "dirty", dict(widget=type(message.widget).__name__)))
                return await _original(screen, message)
            replace(Screen, name, updated)
        else:
            def called(screen, *args, _original=original, _name=name, **kwargs):
                if ACTIVE:
                    stamp = time.monotonic()
                    EVENTS.append((stamp, _name, dict(batch=screen.app._batch_count,
                        dirty=len(screen._dirty_widgets), layout=screen._layout_required,
                        scroll=screen._scroll_required, repaint=screen._repaint_required)))
                    if _name == "_compositor_refresh":
                        PAINTS.append(stamp)
                return _original(screen, *args, **kwargs)
            replace(Screen, name, called)

    original_scroll = TranscriptWindowController.scroll_to_locator
    original_painted = benchmark._painted_history_frame

    async def scroll(window, *args, **kwargs):
        global ACTIVE
        ACTIVE = True
        EVENTS.append((time.monotonic(), "movement", {}))
        return await original_scroll(window, *args, **kwargs)

    async def painted(*args, **kwargs):
        global ACTIVE
        try:
            return await original_painted(*args, **kwargs)
        finally:
            ACTIVE = False

    replace(TranscriptWindowController, "scroll_to_locator", scroll)
    replace(benchmark, "_painted_history_frame", painted)


def pytest_runtest_teardown(item):
    global ACTIVE
    ACTIVE = False
    for owner, name, original in reversed(ORIGINALS):
        setattr(owner, name, original)
    gaps = [(b-a, a, b) for a, b in zip(PAINTS, PAINTS[1:])
            if not any(kind == "movement" and a < stamp <= b
                       for stamp, kind, detail in EVENTS)]
    largest = []
    for gap, start, end in sorted(gaps, reverse=True)[:12]:
        largest.append(dict(gap_ms=gap * 1000, events=[dict(
            offset_ms=(stamp-start)*1000, kind=kind, detail=detail)
            for stamp, kind, detail in EVENTS if start <= stamp <= end + .0001]))
    Path(os.environ["TIMER_PROBE_OUT"]).write_text(
        json.dumps(largest, indent=2) + "\n", encoding="utf-8")
