"""Pytest plugin: count Screen._refresh_layout calls by caller chain, with wall time."""
import collections, json, os, sys, time
from textual.screen import Screen
OUT = os.environ["CALLERS_OUT"]
counts, cost = collections.Counter(), collections.Counter()
_layout = Screen._refresh_layout
def _chain():
    out, frame = [], sys._getframe(2)
    while frame is not None and len(out) < 4:
        name = frame.f_code.co_filename
        if "hermes_cli" in name or "/textual/" in name:
            short = name.split("site-packages/")[-1].split("hermes-agent/")[-1]
            out.append(f"{short}:{frame.f_lineno}:{frame.f_code.co_name}")
        frame = frame.f_back
    return " < ".join(out)
def wrapped(self, *args, **kwargs):
    key = ("scroll " if kwargs.get("scroll") or (args and args[1:2] == (True,)) else "") + _chain()
    start = time.perf_counter()
    try:
        return _layout(self, *args, **kwargs)
    finally:
        counts[key] += 1
        cost[key] += time.perf_counter() - start
Screen._refresh_layout = wrapped
def pytest_runtest_teardown(item):
    with open(OUT, "w") as handle:
        json.dump(dict(total=sum(counts.values()), total_s=round(sum(cost.values()), 2),
                       rows=[dict(n=n, s=round(cost[k], 2), chain=k) for k, n in counts.most_common(30)]), handle, indent=1)
