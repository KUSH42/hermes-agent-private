"""Pytest plugin: count the objects that generation 2 collections scan during the history benchmark.

Diagnostic only. With GC_FREEZE=setup, it calls gc.freeze() after the window starts, which
stands in for one freeze after the app mounts.
"""
import gc
import json
import os
import time


def pytest_runtest_call(item):
    import tests.tui.test_transcript_window as window_tests
    record = dict(freeze=os.environ.get("GC_FREEZE"), collections=[])
    original = window_tests.setup_window
    started = {}

    async def setup_window(app, store):
        result = await original(app, store)
        record["after_setup"] = dict(gen2=len(gc.get_objects(2)), tracked=len(gc.get_objects()))
        if record["freeze"] == "setup":
            gc.freeze()
            record["frozen"] = gc.get_freeze_count()
        return result

    def callback(phase, info):
        if info["generation"] != 2:
            return
        if phase == "start":
            started["at"] = time.perf_counter()
            started["gen2"] = len(gc.get_objects(2))
        else:
            record["collections"].append(dict(gen2_before=started["gen2"], collected=info["collected"],
                                              ms=(time.perf_counter() - started["at"]) * 1000))

    window_tests.setup_window = setup_window
    gc.callbacks.append(callback)
    item._gc_objects = (window_tests, original, callback, record)


def pytest_runtest_teardown(item):
    window_tests, original, callback, record = item._gc_objects
    window_tests.setup_window = original
    gc.callbacks.remove(callback)
    gc.unfreeze()
    record["end"] = dict(gen2=len(gc.get_objects(2)), tracked=len(gc.get_objects()))
    path = os.path.join(os.environ["HERMES_HISTORY_BENCHMARK_RESULTS"], "gc-objects.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
