"""Reasoning replacement must preserve the source row in every published frame."""
from __future__ import annotations

from unittest.mock import Mock

import pytest

from tests.tui.test_session_rendering import capture_reasoning
from tests.tui.test_transcript_rollout import make_app, ready


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (160, 48)])
async def test_reasoning_replacement_keeps_reading_source_at_each_paint(tmp_path, monkeypatch, size):
    """A final anchor restore cannot repair displaced source rows that already painted."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    monkeypatch.setenv('HERMES_TYPEWRITER', '0')
    db, store, _root, _source, _expected = capture_reasoning(tmp_path, count=20)
    app = make_app(db, store.session_id)
    try:
        async with app.run_test(size=size) as pilot:
            await ready(app)
            panel = app._output_panel
            window = panel.history_window
            # Keep one reconciliation caller while optional geometry work completes.
            monkeypatch.setattr(window, 'schedule', Mock())
            if window.task is not None:
                await window.task
            panel._scroll_by_user(panel.max_scroll_y - 4, animate=False)
            await pilot.pause(.1)
            if window.task is not None:
                await window.task
            selected = set(window.page_entry_ids)
            rows = [strip.text for strip in app.screen._compositor.render_strips()]
            marker = next(row[row.index('Synthetic fragment'):].split('λ')[0].strip()
                          for row in rows if 'Synthetic fragment' in row)
            expected_row = next(i for i, row in enumerate(rows) if marker in row)
            old_regions = tuple(window.reasoning.regions.values())
            for region in old_regions:
                region.signature = None
            compositor = app.screen._compositor_refresh
            painted_rows = []

            def painted(*args, **kwargs):
                result = compositor(*args, **kwargs)
                rows = [strip.text for strip in app.screen._compositor.render_strips()]
                painted_rows.append([i for i, row in enumerate(rows) if marker in row])
                return result

            with monkeypatch.context() as patch:
                patch.setattr(app.screen, '_compositor_refresh', painted)
                await window.reconcile()
            assert set(window.page_entry_ids) == selected
            assert all(region not in old_regions for region in window.reasoning.regions.values())
            assert painted_rows, 'The replacement must publish an observed compositor frame'
            assert all(rows == [expected_row] for rows in painted_rows), painted_rows
    finally:
        db.close()
