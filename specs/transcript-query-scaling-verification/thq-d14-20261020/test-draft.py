

@pytest.mark.asyncio
async def test_regression_thq_d14_pass_end_lays_out_once_and_keeps_reader_row():
    """THQ-D14: the pass end ran 4 full layouts without a yield; the largest frame gap missed 33 ms.

    One layout must still restore the reader's row after the range spacer above it grows.
    """
    from dataclasses import replace
    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(200)
        window, _service = await setup_window(app, store)
        # One slice holds the whole pass, so the count does not depend on machine speed.
        window.policy = replace(store.policy, reconcile_slice_ms=60_000)
        panel = app.query_one(WindowPanel)
        panel.scroll_to(y=panel.max_scroll_y // 2, animate=False, immediate=True)
        await pilot.pause()
        anchor = window.capture_anchor()
        reader = window.views[anchor.entry_id]
        row = reader.region.y
        # More rows per unloaded entry: the top spacer grows above the reader.
        extent = store.history_extent
        store.history_extent = lambda: {**extent(), "logical_rows": extent()["logical_rows"] * 3}
        screen, layouts, ended = app.screen, [], []
        original_layout, original_end = screen._refresh_layout, window._end_paint_slice
        def counted(*args, scroll=False, **kwargs):
            if not scroll and ended:
                layouts.append(1)
            return original_layout(*args, scroll=scroll, **kwargs)
        async def end(*args, **kwargs):
            await original_end(*args, **kwargs)
            ended.append(1)
        screen._refresh_layout = counted
        window._end_paint_slice = end
        try:
            await window.reconcile()
        finally:
            del screen._refresh_layout
        assert window.top.size.height > 0
        assert len(layouts) == 1, layouts
        assert reader.region.y == row
        window.close()
