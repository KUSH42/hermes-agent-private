"""Measure layout callers without changing layout or navigation behavior."""
from collections import defaultdict
import gzip
import json
import os
from pathlib import Path
import sys
import time


records = []
active = None
totals = defaultdict(lambda: [0, 0.0])


def pytest_configure(config):
    from textual.screen import Screen
    from hermes_cli.tui.transcript.window import TranscriptWindowController

    layout = Screen._refresh_layout

    def measured_layout(self, *args, **kwargs):
        caller = sys._getframe(1)
        key = (Path(caller.f_code.co_filename).name,
               caller.f_code.co_name, caller.f_lineno, bool(kwargs.get("scroll")))
        started = time.monotonic()
        try:
            return layout(self, *args, **kwargs)
        finally:
            elapsed = (time.monotonic() - started) * 1000
            totals[key][0] += 1
            totals[key][1] += elapsed
            if active is not None:
                values = active["layout"].setdefault(str(key), [0, 0.0])
                values[0] += 1
                values[1] += elapsed

    Screen._refresh_layout = measured_layout
    seek = TranscriptWindowController.seek

    async def measured_seek(self, *args, **kwargs):
        global active
        record = dict(seek=len(records), views_before=len(self.views),
                      cached_before=len(self.cached_views), layout={})
        records.append(record)
        previous, active = active, record
        started = time.monotonic()
        try:
            return await seek(self, *args, **kwargs)
        finally:
            record.update(ms=(time.monotonic() - started) * 1000,
                          views_after=len(self.views), cached_after=len(self.cached_views))
            active = previous

    TranscriptWindowController.seek = measured_seek


def pytest_sessionfinish(session, exitstatus):
    path = Path(os.environ["THQ_LAYOUT_RESULTS"])
    with gzip.open(path, "wt") as output:
        json.dump(dict(exitstatus=int(exitstatus), seeks=records,
                       callers={str(key): value for key, value in totals.items()}), output)
