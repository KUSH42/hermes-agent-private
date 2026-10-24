"""Pytest plugin: time every screen layout during the timed history movements (THQ-D14).

Each `Screen._refresh_layout` call is keyed by its scroll flag and the two innermost
`transcript/window.py` frames that lead to it, so each pass-end layout has its own row.
"""
import json
import os
import sys
import time
from contextvars import ContextVar

OUT = os.environ["LAYOUT_UNITS_OUT"]
STATE = dict(active=False)
CALLS = []
# Pass-end call sites on 22c37d8f74d, unchanged through THQ-D13.
PASS_END_SITES = {"reconcile:1443", "reconcile:1476", "reconcile:1492"}
PASS = ContextVar("layout_units_pass", default=None)
PASSES = []


def _caller():
    frame, sites = sys._getframe(2), []
    while frame is not None and len(sites) < 2:
        if frame.f_code.co_filename.endswith("transcript/window.py"):
            sites.append(f"{frame.f_code.co_name}:{frame.f_lineno}")
        frame = frame.f_back
    return " < ".join(sites) or "textual"


def pytest_runtest_call(item):
    from textual.screen import Screen
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    module = item.module
    original_scroll = TranscriptWindowController.scroll_to_locator
    original_paint = module._painted_history_frame
    original_layout = Screen._refresh_layout
    original_reconcile = TranscriptWindowController.reconcile

    async def reconcile(self):
        record = dict(active_at_entry=STATE["active"], layouts=[], restored=False)
        token = PASS.set(record)
        try:
            return await original_reconcile(self)
        finally:
            PASS.reset(token)
            if record["active_at_entry"] and record["restored"]:
                PASSES.append(dict(layouts=record["layouts"],
                                   total_ms=sum(row["ms"] for row in record["layouts"])))

    async def scroll_to_locator(self, locator):
        STATE["active"] = True
        return await original_scroll(self, locator)

    async def painted(app):
        await original_paint(app)
        STATE["active"] = False

    def refresh_layout(self, size=None, scroll=False):
        record = PASS.get()
        if not STATE["active"] and (record is None or not record["active_at_entry"]):
            return original_layout(self, size, scroll)
        site = _caller()
        active = STATE["active"]
        started = time.perf_counter()
        try:
            return original_layout(self, size, scroll)
        finally:
            ms = (time.perf_counter() - started) * 1000
            if active:
                CALLS.append((site, bool(scroll), ms))
            if record is not None and PASS_END_SITES.intersection(site.split(" < ")):
                record["layouts"].append(dict(site=site, scroll=bool(scroll), ms=ms))
                if "reconcile:1492" in site.split(" < ") and scroll and active:
                    record["restored"] = True

    TranscriptWindowController.scroll_to_locator = scroll_to_locator
    module._painted_history_frame = painted
    Screen._refresh_layout = refresh_layout
    TranscriptWindowController.reconcile = reconcile
    item._layout_units = (original_scroll, original_paint, original_layout, original_reconcile)


def pytest_runtest_teardown(item):
    from textual.screen import Screen
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    original_scroll, original_paint, original_layout, original_reconcile = item._layout_units
    TranscriptWindowController.scroll_to_locator = original_scroll
    item.module._painted_history_frame = original_paint
    Screen._refresh_layout = original_layout
    TranscriptWindowController.reconcile = original_reconcile
    units = {}
    for site, scroll, ms in CALLS:
        unit = units.setdefault(f"{site} scroll={scroll}", [])
        unit.append(ms)
    rows = []
    for key, values in units.items():
        ordered = sorted(values)
        rows.append(dict(site=key, calls=len(values), total_ms=sum(values),
                         median_ms=ordered[len(ordered) // 2],
                         p95_ms=ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))],
                         max_ms=ordered[-1]))
    rows.sort(key=lambda row: -row["total_ms"])
    sums = sorted(record["total_ms"] for record in PASSES)
    pass_end = dict(calls=len(sums), passes=PASSES,
                    median_ms=sums[len(sums) // 2] if sums else None,
                    max_ms=sums[-1] if sums else None)
    with open(OUT, "w") as handle:
        json.dump(dict(calls=len(CALLS), units=rows, pass_end=pass_end), handle, indent=1)
