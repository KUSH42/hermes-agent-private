"""Pytest plugin: trace screen idle, timer, and callback events inside each painting anchor restore."""
import json
import os
import time

OUT = os.environ["PAINT_WAIT_OUT"]


def pytest_runtest_call(item):
    from textual.screen import Screen
    from textual.app import App
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    waits, current = [], [None]

    def note(name, screen=None, app=None):
        if current[0] is None:
            return
        app = app or screen.app
        screen = screen or app.screen
        current[0]["events"].append((round((time.monotonic() - current[0]["start"]) * 1000, 2), name,
                                     app._batch_count, bool(screen._layout_required),
                                     len(screen._dirty_widgets), len(screen._callbacks)))

    originals = dict(idle=Screen._on_idle, timer=Screen._on_timer_update, invoke=Screen._invoke_and_clear_callbacks,
                     later=Screen._invoke_later, begin=App._begin_batch, end=App._end_batch,
                     restore=TranscriptWindowController.restore_anchor,
                     layout=Screen._refresh_layout, paint=Screen._compositor_refresh)

    async def on_idle(self, event):
        note("idle", self)
        return await originals["idle"](self, event)

    def on_timer_update(self):
        note("timer", self)
        try:
            return originals["timer"](self)
        finally:
            note("timer_end", self)

    def refresh_layout(self, *args, **kwargs):
        note("layout", self)
        try:
            return originals["layout"](self, *args, **kwargs)
        finally:
            note("layout_end", self)

    def compositor_refresh(self):
        note("paint", self)
        try:
            return originals["paint"](self)
        finally:
            note("paint_end", self)

    async def invoke_callbacks(self):
        note("invoke", self)
        return await originals["invoke"](self)

    def invoke_later(self, callback, sender):
        note("later", self)
        return originals["later"](self, callback, sender)

    def begin_batch(self):
        note("begin_batch", app=self)
        return originals["begin"](self)

    def end_batch(self):
        note("end_batch", app=self)
        return originals["end"](self)

    async def restore_anchor(self, anchor, **kwargs):
        record = None
        if kwargs.get("paint", True):
            record = dict(start=time.monotonic(), events=[], batch_at_start=self.panel.app._batch_count)
            current[0] = record
        try:
            return await originals["restore"](self, anchor, **kwargs)
        finally:
            if record is not None:
                record["ms"] = (time.monotonic() - record["start"]) * 1000
                current[0] = None
                waits.append(record)

    Screen._on_idle, Screen._on_timer_update = on_idle, on_timer_update
    Screen._invoke_and_clear_callbacks, Screen._invoke_later = invoke_callbacks, invoke_later
    App._begin_batch, App._end_batch = begin_batch, end_batch
    TranscriptWindowController.restore_anchor = restore_anchor
    Screen._refresh_layout, Screen._compositor_refresh = refresh_layout, compositor_refresh
    item._paint_wait = (waits, originals)


def pytest_runtest_teardown(item):
    from textual.screen import Screen
    from textual.app import App
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    waits, originals = item._paint_wait
    Screen._on_idle, Screen._on_timer_update = originals["idle"], originals["timer"]
    Screen._invoke_and_clear_callbacks, Screen._invoke_later = originals["invoke"], originals["later"]
    App._begin_batch, App._end_batch = originals["begin"], originals["end"]
    TranscriptWindowController.restore_anchor = originals["restore"]
    Screen._refresh_layout, Screen._compositor_refresh = originals["layout"], originals["paint"]
    for record in waits:
        del record["start"]
    longest = sorted(waits, key=lambda record: -record["ms"])
    with open(OUT, "w") as handle:
        json.dump(dict(count=len(waits), ms=sorted(record["ms"] for record in waits),
                       longest=longest[:6], median=longest[len(longest) // 2] if longest else None,
                       event_columns=["ms", "event", "batch_count", "layout_required", "dirty_widgets", "callbacks"]),
                  handle, indent=1)
