"""Explicit diagnostic tests: missing checkpoints and unsafe reading publication must fail."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from hermes_cli.tui.transcript.navigation import ArchiveLocator
from tests.tui.test_session_rendering import capture_reasoning
from tests.tui.test_transcript_rollout import make_app, ready


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (160, 48)])
@pytest.mark.parametrize('intent', ['reading', 'reading-source', 'pinned', 'target'])
async def test_reasoning_publication_services_paint_before_next_slice(tmp_path, monkeypatch, size, intent):
    """Hidden preparation and compensated publication must paint before another slice can own the app batch."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    monkeypatch.setenv('HERMES_TYPEWRITER', '0')
    reading = intent in ('reading', 'reading-source')
    db, store, root, source, expected = capture_reasoning(tmp_path, count=20 if reading else 300)
    app = make_app(db, store.session_id)
    try:
        async with app.run_test(size=size) as pilot:
            await ready(app)
            window, panel = app._output_panel.history_window, app._output_panel
            if reading:
                # One caller owns reconciliation; optional corrections must not start a competing pass.
                monkeypatch.setattr(window, 'schedule', Mock())
                if window.task is not None:
                    await window.task
            if intent != 'pinned':
                panel._scroll_by_user(panel.max_scroll_y - 4, animate=False)
            await pilot.pause(.1)
            if window.task is not None:
                await window.task
            selected = set(window.page_entry_ids)
            rows = [strip.text for strip in app.screen._compositor.render_strips()]
            marker = next(row[row.index('Synthetic fragment'):].split('λ')[0].strip()
                          for row in rows if 'Synthetic fragment' in row)
            marker_row = next(i for i, row in enumerate(rows) if marker in row)
            for region in window.reasoning.regions.values():
                region.signature = None
            stage, reconcile = window.reasoning._stage, window.reasoning.reconcile
            geometry, begin = window._geometry_update, window._begin_paint_slice
            compositor = app.screen._compositor_refresh
            staged, trace = [], []
            phase = 'preparation'

            async def staged_region(*args, **kwargs):
                nonlocal phase
                result = await stage(*args, **kwargs)
                staged.append(result[0])
                phase = 'staged'
                app.screen._repaint_required = True
                trace.append(('staged',))
                return result

            @contextmanager
            def publication(*widgets):
                nonlocal phase
                committing = any(region in widgets for region in staged)
                if committing:
                    trace.append(('commit',))
                    phase = 'commit'
                with geometry(*widgets):
                    yield
                if committing:
                    phase = 'published'

            async def reconciled(*args, **kwargs):
                nonlocal phase
                result = await reconcile(*args, **kwargs)
                if result:
                    phase = 'after-reasoning'
                    trace.append(('after-reasoning',))
                    app.screen._repaint_required = True
                return result

            def painted(*args, **kwargs):
                result = compositor(*args, **kwargs)
                painted_rows = [strip.text for strip in app.screen._compositor.render_strips()]
                trace.append(('paint', phase, app._batch_count, panel.scroll_y, panel.max_scroll_y,
                              [i for i, row in enumerate(painted_rows) if marker in row]))
                return result

            def next_slice():
                trace.append(('next-slice',))
                return begin()

            with monkeypatch.context() as patch:
                patch.setattr(window.reasoning, '_stage', staged_region)
                patch.setattr(window.reasoning, 'reconcile', reconciled)
                patch.setattr(window, '_geometry_update', publication)
                patch.setattr(window, '_begin_paint_slice', next_slice)
                patch.setattr(app.screen, '_compositor_refresh', painted)
                if intent == 'target':
                    assert root not in window.views
                    result = await window.service.reveal(ArchiveLocator(store.session_id, root))
                    assert result.status == 'revealed'
                    assert window._anchor_view(window.anchor).descriptor['entry_id'] == root
                else:
                    await window.reconcile()
            commit = next(i for i, event in enumerate(trace) if event[0] == 'commit')
            before = [event for event in trace[:commit] if event[:2] == ('paint', 'staged')]
            after_start = next(i for i, event in enumerate(trace) if event[0] == 'after-reasoning')
            next_start = next(i for i in range(after_start + 1, len(trace)) if trace[i][0] == 'next-slice')
            after = [event for event in trace[after_start:next_start] if event[0] == 'paint']
            published = [event for event in trace[commit:next_start] if event[0] == 'paint']
            trace = [event for event in trace if event[:2] != ('paint', 'preparation')]
            detail = '\n'.join(str(event) for event in trace)
            if directory := os.environ.get('SPR_RANGE_WORK_DIR'):
                output = Path(directory)
                output.mkdir(parents=True, exist_ok=True)
                record = dict(intent=intent, size=size, marker=marker, expected_row=marker_row,
                              prepublication_paints=before, post_reconcile_paints=after,
                              published_paints=published, trace=trace,
                              selected_page_unchanged=set(window.page_entry_ids) == selected)
                (output / f'publication-{intent}-{size[0]}x{size[1]}.json').write_text(
                    json.dumps(record, indent=2) + '\n', encoding='utf-8')
            if intent != 'reading-source':
                assert before, detail
                assert after, ('Compensated reasoning must paint before the next slice', trace)
                assert any(event[2] == 0 for event in before), trace
                assert all(event[2] == 0 for event in after), trace
            assert all(event[5] == [marker_row] for event in before), (marker, marker_row, trace)
            if reading:
                assert set(window.page_entry_ids) == selected
                checked = published if intent == 'reading-source' else after
                assert checked, 'Source-row evidence needs an actual published paint'
                assert all(event[5] == [marker_row] for event in checked), detail
            elif intent == 'pinned':
                assert all(event[3] == event[4] for event in before + after), trace
            else:
                target_rows = [strip.text for strip in app.screen._compositor.render_strips()]
                assert any('Synthetic opening' in row for row in target_rows), target_rows
            page = await asyncio.to_thread(store.read_source, source, 0, window.policy.read_page_bytes)
            assert page.status == 'ok'
            assert ''.join(item['text'] for item in page.records) == expected
    finally:
        db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('invalid', ['request', 'pin', 'cancel'])
async def test_reasoning_prepublication_checkpoint_rejects_stale_request(tmp_path, monkeypatch, invalid):
    """A new yield must recheck request and interaction pins while retaining old views and releasing staged charges."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    monkeypatch.setenv('HERMES_TYPEWRITER', '0')
    db, store, _root, _source, _expected = capture_reasoning(tmp_path)
    app = make_app(db, store.session_id)
    try:
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause(.1)
            window = app._output_panel.history_window
            regions, views = dict(window.reasoning.regions), dict(window.views)
            old_charges = [charge for region in regions.values() for charge in region.owned]
            for region in regions.values():
                region.signature = None
            stage, checkpoint = window.reasoning._stage, window._paint_checkpoint
            staged, charges, reached = [], [], []

            async def staged_region(*args, **kwargs):
                result = await stage(*args, **kwargs)
                staged.append(result[0])
                charges.extend(result[0].owned)
                return result

            async def invalidated_checkpoint():
                if staged and not any(region.display for region in staged):
                    reached.append(invalid)
                    task = asyncio.current_task()
                    def invalidate():
                        if invalid == 'request':
                            window.request_id += 1
                        elif invalid == 'pin':
                            monkeypatch.setattr(window.service, 'pinned', lambda region: region in regions.values())
                        else:
                            task.cancel()
                    asyncio.get_running_loop().call_soon(invalidate)
                return await checkpoint()

            with monkeypatch.context() as patch:
                patch.setattr(window.reasoning, '_stage', staged_region)
                patch.setattr(window, '_paint_checkpoint', invalidated_checkpoint)
                if invalid == 'cancel':
                    with pytest.raises(asyncio.CancelledError):
                        await window.reconcile()
                else:
                    await window.reconcile()
            assert reached == [invalid], 'Staged reasoning must reach the prepublication checkpoint'
            assert window.reasoning.regions == regions
            assert dict(window.views) == views
            assert all(view.is_attached and view.display for view in views.values())
            assert all(not charge.released for charge in old_charges)
            assert charges and all(charge.released for charge in charges)
            assert all(not region.is_attached for region in staged)
            assert not app._batch_count and window._paint_slice is None
    finally:
        db.close()
