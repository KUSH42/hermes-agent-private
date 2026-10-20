"""Record unchanged-page drift before estimates can obscure its causal path."""
from dataclasses import asdict
import json
import os
from pathlib import Path

import pytest

from tests.tui.test_transcript_store import make_store, batch
from tests.tui.test_transcript_window import WindowApp, setup_window
from tests.tui.test_transcript_rollout import make_app, ready


@pytest.mark.asyncio
@pytest.mark.parametrize('host', ['window', 'hermes'])
@pytest.mark.parametrize('size', [(80, 24), (160, 48)])
async def test_record_scroll_and_source_before_range_changes(tmp_path, monkeypatch, host, size):
    """TG-AC3 must assign unchanged-page movement to the actual runtime owner."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    monkeypatch.setenv('HERMES_HOME', str(tmp_path / 'home'))
    db, store = make_store(tmp_path)
    for number in range(1, 301):
        records = batch(f'Synthetic reasoning fragment {number:03d}\n',
                        str(number), f'source-{number}', f'segment-{number}')
        records[0].update(kind='reasoning' if number == 1 else 'prose',
                          parent_entry_id=None if number == 1 else '1')
        records[1]['source_type'] = 'reasoning'
        records[-1]['metadata'].update(channel='reasoning', projection_kind='prose')
        store.append_batch('synthetic-capture', number, records)
    for _ in range(100):
        if store.prepare()['status'] == 'ready':
            break
    else:
        raise AssertionError('Synthetic archive did not prepare')
    app = WindowApp() if host == 'window' else make_app(db, store.session_id)
    observations = []
    try:
        async with app.run_test(size=size) as pilot:
            if host == 'window':
                window, _ = await setup_window(app, store)
            else:
                await ready(app)
                window = app._output_panel.history_window
            panel = window.panel
            await pilot.pause()
            window.cursor, window.direction = 301, 'backward'
            await window.reconcile()
            await pilot.pause()
            assert '1' not in window.page_entry_ids
            assert window.reasoning.regions
            reader = list(window.views.values())[len(window.views) // 2]
            position = reader.virtual_region.y + reader.parent.virtual_region.y
            if host == 'hermes':
                panel._scroll_by_user(position, animate=False)
            else:
                panel.scroll_to(y=position, animate=False, immediate=True)
            await pilot.pause()
            if window.task is not None:
                await window.task
            # Let the user movement's page request finish before the unchanged passes.
            await window.reconcile()
            await pilot.pause()
            if window.task is not None:
                await window.task
            assert not window._requested_anchor
            assert getattr(panel.scroll_state, 'value', panel.scroll_state) == 'anchored'

            def state():
                return dict(scroll=float(panel.scroll_y), maximum=panel.max_scroll_y,
                            virtual_height=panel.virtual_size.height,
                            top=window.top.aggregate_height, bottom=window.bottom.aggregate_height,
                            page=list(window.page_entry_ids), views=list(window.views),
                            profile_epoch=window._geometry_epoch,
                            scroll_state=str(panel.scroll_state))

            capture, restore = window.capture_anchor, window._restore_anchor_position
            def captured(*args, **kwargs):
                anchor = capture(*args, **kwargs)
                observations.append(dict(event='capture', anchor=asdict(anchor) if anchor else None,
                                         state=state()))
                return anchor
            def restored(anchor, **kwargs):
                before = state()
                result = restore(anchor, **kwargs)
                observations.append(dict(event='restore', anchor=asdict(anchor) if anchor else None,
                                         before=before, after=state()))
                return result
            monkeypatch.setattr(window, 'capture_anchor', captured)
            monkeypatch.setattr(window, '_restore_anchor_position', restored)
            for label, spacer in [('top', window.top), ('bottom', window.bottom)]:
                original = spacer.set_range
                def ranged(*args, _original=original, _label=label, **kwargs):
                    before = state()
                    result = _original(*args, **kwargs)
                    observations.append(dict(event='range', spacer=_label, arguments=list(args),
                                             before=before, after=state()))
                    return result
                monkeypatch.setattr(spacer, 'set_range', ranged)
            passes = []
            for number in range(3):
                before = state()
                anchor_before = capture(store=False)
                await window.reconcile()
                await pilot.pause()
                after = state()
                anchor_after = capture(store=False)
                passes.append(dict(number=number, before=before, after=after,
                                   anchor_before=asdict(anchor_before) if anchor_before else None,
                                   anchor_after=asdict(anchor_after) if anchor_after else None))
            out = Path(os.environ['SPR_SCROLL_OUT'])
            out.mkdir(parents=True, exist_ok=True)
            record = dict(host=host, terminal_size=size, entries=300, root='1',
                          passes=passes, observations=observations)
            (out / f'{host}-{size[0]}x{size[1]}.json').write_text(
                json.dumps(record, indent=2) + '\n', encoding='utf-8')
            for item in passes:
                assert item['anchor_before'] == item['anchor_after'], item
                before, after = item['before'], item['after']
                if (before['page'] == after['page'] and before['top'] == after['top']
                        and before['bottom'] == after['bottom']):
                    assert before['scroll'] == after['scroll'], item
                    assert before['virtual_height'] == after['virtual_height'], item
            if host == 'window':
                assert all(item['before']['page'] == item['after']['page'] for item in passes)
                window.close()
                if window._geometry_writer_task is not None:
                    await window._geometry_writer_task
    finally:
        db.close()
