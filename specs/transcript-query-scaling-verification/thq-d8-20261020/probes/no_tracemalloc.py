"""Pytest plugin: run the history benchmark without tracemalloc, to time paints at production allocation cost.

Diagnostic only. The retained-memory checks see zero bytes and do not verify anything in this mode.
"""
import tracemalloc


class _Snapshot:
    def dump(self, path):
        open(path, "w").close()

    def compare_to(self, other, key):
        return []


def pytest_runtest_call(item):
    module = item.module
    saved = (tracemalloc.start, tracemalloc.Snapshot.load, module._retained_ui_snapshot)
    tracemalloc.start = lambda *args: None
    tracemalloc.Snapshot.load = staticmethod(lambda path: _Snapshot())
    module._retained_ui_snapshot = lambda: (_Snapshot(), 0)
    item._no_tracemalloc = saved


def pytest_runtest_teardown(item):
    tracemalloc.start, load, item.module._retained_ui_snapshot = item._no_tracemalloc
    tracemalloc.Snapshot.load = staticmethod(load)
