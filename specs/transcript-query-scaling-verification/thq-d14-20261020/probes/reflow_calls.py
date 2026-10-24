"""Record reflow callers during the THQ-D14 pinned regression's measured phase."""
import json
import os
from pathlib import Path
import sys


def pytest_runtest_call(item):
    from textual._compositor import Compositor
    from textual.widget import Widget
    from textual.screen import Screen
    original_layout = Screen._on_layout
    original_later = Screen.call_later
    original_refresh = Widget.refresh
    original_check = Widget._check_refresh
    original = Compositor.reflow
    rows = []

    def reflow(self, *args, **kwargs):
        frame, sites, measured = sys._getframe(1), [], False
        while frame is not None:
            phase = frame.f_locals.get("phase")
            if isinstance(phase, list) and phase == [True]:
                measured = True
            sites.append(f"{Path(frame.f_code.co_filename).name}:{frame.f_lineno}:{frame.f_code.co_name}")
            frame = frame.f_back
        if measured:
            from textual._context import active_app
            screen = active_app.get().screen
            rows.append(dict(stack=sites, required=screen._layout_required,
                             widgets={repr(key): [repr(value) for value in values]
                                      for key, values in screen._layout_widgets.items()}))
        return original(self, *args, **kwargs)

    def request(kind, widget):
        import traceback
        rows.append(dict(event=kind, direction=widget.direction,
                         stack=[f"{Path(site.filename).name}:{site.lineno}:{site.name}"
                                for site in traceback.extract_stack(limit=14)]))

    def refresh(self, *args, **kwargs):
        if type(self).__name__ == "RangeSpacer" and kwargs.get("layout"):
            request("refresh", self)
        return original_refresh(self, *args, **kwargs)

    def check(self):
        if type(self).__name__ == "RangeSpacer" and self._layout_required:
            request("check", self)
        return original_check(self)

    async def layout(self, message):
        if type(message.widget).__name__ == "RangeSpacer":
            rows.append(dict(event="layout-message", direction=message.widget.direction))
        return await original_layout(self, message)

    def later(self, callback, *args, **kwargs):
        if getattr(callback, "__name__", "") == "settle":
            def settled():
                rows.append(dict(event="settle", required=self._layout_required,
                                 widgets={repr(key): [repr(value) for value in values]
                                          for key, values in self._layout_widgets.items()}))
                callback(*args, **kwargs)
            return original_later(self, settled)
        return original_later(self, callback, *args, **kwargs)

    Screen._on_layout = layout
    Screen.call_later = later
    Widget.refresh = refresh
    Widget._check_refresh = check
    Compositor.reflow = reflow
    item._reflow_calls = (original, rows, original_refresh, original_check, original_layout, original_later)


def pytest_runtest_teardown(item):
    from textual._compositor import Compositor
    from textual.widget import Widget
    from textual.screen import Screen
    original, rows, original_refresh, original_check, original_layout, original_later = item._reflow_calls
    Screen._on_layout = original_layout
    Screen.call_later = original_later
    Widget.refresh = original_refresh
    Widget._check_refresh = original_check
    Compositor.reflow = original
    Path(os.environ["REFLOW_CALLS_OUT"]).write_text(json.dumps(rows, indent=2) + "\n")
