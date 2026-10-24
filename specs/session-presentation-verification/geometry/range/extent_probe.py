"""Observe cached geometry around the explicit reading-source regressions."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path

import pytest

from hermes_cli.tui.transcript.window import TranscriptWindowController


@pytest.fixture(autouse=True)
def trace_reading_extent(monkeypatch, request):
    """Identify the first extent change without adding layouts or event-loop waits."""
    reconcile = TranscriptWindowController.reconcile
    traces = []

    async def observed(window, *args, **kwargs):
        if not any(region.signature is None for region in window.reasoning.regions.values()):
            return await reconcile(window, *args, **kwargs)
        panel, screen = window.panel, window.panel.screen
        trace = []
        traces.append(trace)

        def snapshot(event):
            mapping = screen._compositor._full_map

            def widget_record(widget):
                geometry = mapping.get(widget)
                descriptor = getattr(widget, 'descriptor', {})
                return dict(kind=type(widget).__name__, entry_seq=descriptor.get('entry_seq'),
                            display=widget.display, cached_size=list(widget._size),
                            region=list(geometry.region) if geometry else None,
                            virtual=list(geometry.virtual_size) if geometry else None,
                            segments=[dict(seq=segment['segment_seq'], text=segment['text'])
                                      for segment in getattr(widget, 'segments', ())])

            record = window._reading_anchor
            anchor = record[0] if record else window.anchor
            regions = list(panel.query('ReasoningRegion'))
            trace.append(dict(event=event, batch=panel.app._batch_count,
                              scroll=panel.scroll_y, maximum=panel.max_scroll_y,
                              panel=widget_record(panel),
                              anchor=(dict(viewport_row=anchor.viewport_row,
                                           source_byte_offset=anchor.source_byte_offset) if anchor else None),
                              chrome=[widget_record(widget) for widget in
                                      (window.top, window.earlier, window.bottom, window.later)],
                              regions=[dict(**widget_record(region),
                                            entries=[widget_record(view) for view, _ in region.entries.values()])
                                       for region in regions]))

        layout, restore = screen._refresh_layout, window._restore_anchor_position
        geometry = window._geometry_update

        def refreshed(*args, **kwargs):
            mode = 'scroll' if kwargs.get('scroll') else 'full'
            snapshot(mode + '-layout-before')
            result = layout(*args, **kwargs)
            snapshot(mode + '-layout-after')
            return result

        def restored(*args, **kwargs):
            snapshot('anchor-restore-before')
            result = restore(*args, **kwargs)
            snapshot('anchor-restore-after')
            return result

        @contextmanager
        def changed(*widgets):
            snapshot('geometry-before')
            with geometry(*widgets):
                yield
                snapshot('geometry-mutation')
            snapshot('geometry-after')

        with monkeypatch.context() as patch:
            patch.setattr(screen, '_refresh_layout', refreshed)
            patch.setattr(window, '_restore_anchor_position', restored)
            patch.setattr(window, '_geometry_update', changed)
            snapshot('reconcile-before')
            try:
                return await reconcile(window, *args, **kwargs)
            finally:
                snapshot('reconcile-after')

    monkeypatch.setattr(TranscriptWindowController, 'reconcile', observed)
    yield
    directory = Path(os.environ['SPR_RANGE_WORK_DIR'])
    directory.mkdir(parents=True, exist_ok=True)
    name = request.node.name.replace('[', '-').replace(']', '')
    (directory / (name + '-extent.json')).write_text(
        json.dumps(traces, indent=2) + '\n', encoding='utf-8')
