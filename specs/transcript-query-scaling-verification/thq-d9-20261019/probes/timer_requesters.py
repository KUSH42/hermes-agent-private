"""Pytest plugin: classify timer-driven screen layouts by the widgets that requested them."""
import collections, json, os, sys, time
from textual.screen import Screen
OUT = os.environ["REQ_OUT"]
kinds, cost, state = collections.Counter(), collections.Counter(), {"explicit": 0.0}
_layout = Screen._refresh_layout
def wrapped(self, *args, **kwargs):
    timer = sys._getframe(1).f_code.co_name == "_on_timer_update"
    if not timer:
        start = time.perf_counter()
        try:
            return _layout(self, *args, **kwargs)
        finally:
            state["explicit"] = time.perf_counter()
    leaves = []
    for ancestor, widgets in self._layout_widgets.items():
        for w in widgets:
            if w not in self._layout_widgets:
                leaves.append(w)
    def shown(w):
        node = w
        while node is not None and hasattr(node, "display"):
            if not node.display:
                return False
            node = node.parent
        return True
    visible = [type(w).__name__ for w in leaves if shown(w)]
    hidden = sum(1 for w in leaves if not shown(w))
    since = time.perf_counter() - state["explicit"]
    key = (f"empty-layout-widgets" if not leaves else
           ("hidden-only" if not visible else "visible:" + ",".join(sorted(set(visible))[:4])))
    key += " after-explicit<5ms" if since < 0.005 else ""
    start = time.perf_counter()
    try:
        return _layout(self, *args, **kwargs)
    finally:
        kinds[key] += 1
        cost[key] += time.perf_counter() - start
Screen._refresh_layout = wrapped
def pytest_runtest_teardown(item):
    with open(OUT, "w") as handle:
        json.dump([dict(n=n, s=round(cost[k], 2), kind=k) for k, n in kinds.most_common(30)], handle, indent=1)
