import inspect
from contextlib import contextmanager
import json
import time
from pathlib import Path

records = []
def pytest_configure(config):
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    from hermes_cli.tui.transcript.window import RangeSpacer
    for cls, method in ((RangeSpacer, "set_range"), (TranscriptWindowController, "_order_children")):
        original_sync = getattr(cls, method)
        def sync_wrapper(original, name):
            def measured(*args, **kwargs):
                started = time.monotonic()
                try:
                    return original(*args, **kwargs)
                finally:
                    duration = (time.monotonic() - started) * 1000
                    if duration >= 50:
                        records.append(dict(method=name, start=started, ms=duration))
            return measured
        setattr(cls, method, sync_wrapper(original_sync, method))
    geometry = TranscriptWindowController._geometry_update
    @contextmanager
    def measured_geometry(self, *args, **kwargs):
        started = time.monotonic()
        try:
            with geometry(self, *args, **kwargs):
                yield
        finally:
            duration = (time.monotonic() - started) * 1000
            if duration >= 50:
                records.append(dict(method="_geometry_update", start=started, ms=duration))
    TranscriptWindowController._geometry_update = measured_geometry
    for name in ("seek", "reconcile", "_admit_view", "_drop", "restore_anchor", "prepare_archive", "_read", "_prepare_turn", "prune_offscreen", "_clean_cold_turns", "_dispose", "retire_pending"):
        original = getattr(TranscriptWindowController, name)
        if not inspect.iscoroutinefunction(original):
            continue
        def wrap(original, name):
            async def measured(self, *args, **kwargs):
                started = time.monotonic()
                try:
                    return await original(self, *args, **kwargs)
                finally:
                    duration = (time.monotonic() - started) * 1000
                    if duration >= 50:
                        records.append(dict(method=name, start=started, ms=duration))
            return measured
        setattr(TranscriptWindowController, name, wrap(original, name))

def pytest_sessionfinish(session, exitstatus):
    Path("/tmp/thq-continuation-20261019/method-detail-times.json").write_text(json.dumps(records, indent=2))
