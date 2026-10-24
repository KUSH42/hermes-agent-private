"""THQ-D14 regression draft; copy into the owning window test file after baseline."""
import asyncio
from types import MethodType

import pytest

from tests.tui.test_transcript_window import WindowApp, WindowPanel, WindowStore, setup_window


@pytest.mark.asyncio
@pytest.mark.parametrize("intent", ["reading", "pinned"])
async def test_regression_thq_d14_pass_end_reflows_once_and_preserves_viewport(monkeypatch, intent):
    """THQ-D14: merge pass-end layouts without moving the reader or painting a stale live edge."""
    from hermes_cli.tui.widgets.output_panel import OutputPanel

    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(200)
        window, _service = await setup_window(app, store)
        panel = app.query_one(WindowPanel)
        # Use the production follow methods; the small window fixture has no scroll-state watchers.
        for name in ("_at_live_edge", "_follow_pinned", "scroll_end_if_pinned"):
            monkeypatch.setattr(panel, name, MethodType(getattr(OutputPanel, name), panel), raising=False)
        monkeypatch.setattr(panel, "_follow_generation", 1, raising=False)
        monkeypatch.setattr(panel, "_startup_hold", False, raising=False)
        monkeypatch.setattr(panel, "_user_scroll_token", None, raising=False)
        if intent == "reading":
            # Keep this descriptor page fixed while capturing an ordinary reading anchor.
            window.cursor, window.direction = store.count + 1, "backward"
            reader = list(window.views.values())[len(window.views) // 2]
            panel.scroll_to(y=reader.virtual_region.y, animate=False, immediate=True)
        else:
            panel.scroll_state = "pinned"
            panel.scroll_end(animate=False, immediate=True)
        await pilot.pause()
        assert not window._requested_anchor
        if intent == "reading":
            anchor = window.capture_anchor()
            assert anchor is not None and anchor.entry_id in window.views
            reader = window.views[anchor.entry_id]
            row = reader.region.y
        else:
            assert window.at_live_edge and panel.scroll_y == panel.max_scroll_y
        top_before, maximum_before = window.top.aggregate_height, panel.max_scroll_y
        assert top_before > 0
        extent = store.history_extent
        store.history_extent = lambda: {**extent(), "logical_rows": extent()["logical_rows"] * 3}
        phase, counts, paints = [False], dict(full=0, visible=0), []
        original_range = window.top.set_range
        compositor = app.screen._compositor
        original_full, original_visible = compositor.reflow, compositor.reflow_visible
        original_callback = panel.call_after_refresh

        def set_range(*args, **kwargs):
            phase[0] = True
            return original_range(*args, **kwargs)

        def full(*args, **kwargs):
            if phase[0]:
                counts["full"] += 1
            return original_full(*args, **kwargs)

        def visible(*args, **kwargs):
            if phase[0]:
                counts["visible"] += 1
            return original_visible(*args, **kwargs)

        def after_refresh(callback, *args, **kwargs):
            # restore_anchor waits on Event.set; observe that paint before waking the pass.
            if phase[0] and isinstance(getattr(callback, "__self__", None), asyncio.Event):
                def painted():
                    paints.append(dict(counts=counts.copy(), top=window.top.aggregate_height,
                                       maximum=panel.max_scroll_y, scroll=panel.scroll_y,
                                       row=reader.region.y if intent == "reading" else None))
                    phase[0] = False
                    callback(*args, **kwargs)
                return original_callback(painted)
            return original_callback(callback, *args, **kwargs)

        try:
            with monkeypatch.context() as observe:
                observe.setattr(window.top, "set_range", set_range)
                observe.setattr(compositor, "reflow", full)
                observe.setattr(compositor, "reflow_visible", visible)
                observe.setattr(panel, "call_after_refresh", after_refresh)
                await window.reconcile()
            assert len(paints) == 1, paints
            paint = paints[0]
            assert paint["top"] > top_before
            if intent == "reading":
                assert paint["row"] == row, paint
            else:
                assert paint["maximum"] > maximum_before
                assert paint["scroll"] == paint["maximum"], paint
            assert paint["counts"] == dict(full=1, visible=1), paint
        finally:
            window.close()
