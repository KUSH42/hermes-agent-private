"""Observe actual display writes without re-rendering the supplied payload."""
from contextlib import contextmanager
import json
import re
from unittest.mock import patch


def marker_rows(writes):
    """Find synthetic ASCII markers in cursor-addressed printable runs only.

    This is not a terminal emulator. Split or unchanged markers need the
    preceding display record; absence here does not prove a missing marker.
    """
    rows = {}
    pattern = r'\x1b\[(\d+);\d+H([^\x1b]*(?:\x1b\[[0-9;]*m[^\x1b]*)*)'
    for match in re.finditer(pattern, ''.join(writes)):
        text = re.sub(r'\x1b\[[0-9;]*m', '', match[2])
        for marker in re.findall(r'print\(\d+\)', text):
            rows.setdefault(marker, []).append(int(match[1]) - 1)
    return rows


@contextmanager
def observe_display_payloads(recorder):
    """Retain driver writes and existing geometry at the display boundary."""
    original = recorder.original

    def display(screen, renderable):
        app = recorder.ctx.app
        panel, window = app._output_panel, recorder.ctx.window
        compositor = screen._compositor
        mapping = compositor._visible_map
        if mapping is None:
            mapping = compositor._full_map
        record = dict(frame=len(recorder.frames), phase=recorder.phase,
            payload_type=type(renderable).__name__, batch=app._batch_count,
            scroll=panel.scroll_y, user_rows=window._user_scroll_rows,
            full_map_invalidated=compositor._full_map_invalidated,
            cached_full_geometry=[dict(kind=type(widget).__name__, region=list(geometry.region))
                      for widget, geometry in compositor._full_map.items()
                      if type(widget).__name__ == 'PageControl'],
            geometry=[dict(kind=type(widget).__name__, region=list(geometry.region))
                      for widget, geometry in mapping.items()
                      if type(widget).__name__ == 'PageControl'], writes=[])
        driver = app._driver
        write = driver.write

        def capture(data):
            result = write(data)
            record['writes'].append(data)
            return result

        with patch.object(driver, 'write', capture):
            original(screen, renderable)
        # Only synthetic fixture output belongs in this diagnostic record.
        with recorder.path.with_suffix('.payloads.jsonl').open('a', encoding='utf-8') as output:
            output.write(json.dumps(record) + '\n')

    try:
        with patch.object(recorder, 'original', display):
            yield
    finally:
        # FrameRecorder.close restores its delegate before closing its hooks.
        if getattr(recorder.ctx.app, '_display', None) is display:
            recorder.ctx.app._display = original
