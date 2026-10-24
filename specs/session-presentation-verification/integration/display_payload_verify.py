"""Prove which scroll geometry a real Textual display payload contains."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static

from display_payload import marker_rows, observe_display_payloads

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rendering'))
from run import limits


class ScrollControl(App):
    def compose(self) -> ComposeResult:
        with VerticalScroll(id='viewport'):
            yield Static('\n'.join(f'print({index})' for index in range(80)), id='source')


async def verify(out):
    out.mkdir(exist_ok=False)
    resources, boundary = limits()
    assert marker_rows(['\x1b[3;1H\x1b[31mprint\x1b[0m(7)']) == {'print(7)': [2]}
    assert marker_rows(['\x1b[3;1Hprint(', '\x1b[3;7H7)']) == {}
    app = ScrollControl()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        panel = app.query_one('#viewport')
        source = app.query_one('#source')
        writes = []
        driver = SimpleNamespace(is_headless=False, is_inline=False,
                                 write=writes.append, flush=lambda: None)
        recorder = SimpleNamespace(original=app._display,
            ctx=SimpleNamespace(app=SimpleNamespace(_output_panel=panel,
                _driver=driver, _batch_count=0), window=SimpleNamespace(_user_scroll_rows=0)),
            frames=[], phase='control', path=out / 'control.jsonl')
        observations = []

        def deliver(name, payload):
            before = len(writes)
            recorder.original(app.screen, payload)
            observations.append(dict(name=name, scroll=panel.scroll_y,
                source_y=source.region.y, writes=writes[before:]))

        with patch.object(app, '_driver', driver), observe_display_payloads(recorder):
            update = app.screen._compositor.render_update(full=True)
            deliver('ignored-null', None)
            with app.batch_update():
                recorder.ctx.app._batch_count = app._batch_count
                deliver('ignored-batch', update)
            recorder.ctx.app._batch_count = 0
            deliver('initial', update)
            old_y = source.region.y
            panel.scroll_y = 6
            assert source.region.y == old_y
            deliver('preceding-geometry', app.screen._compositor.render_update(full=True))
            app.screen._refresh_layout(scroll=True)
            deliver('completed-scroll-layout', app.screen._compositor.render_update(full=True))
            recorder.ctx.app._display = recorder.original

        assert recorder.ctx.app._display is recorder.original

        (out / 'observations.json').write_text(json.dumps(observations, indent=2) + '\n', encoding='utf-8')
        assert not observations[0]['writes'] and not observations[1]['writes']
        assert marker_rows(observations[2]['writes']) == marker_rows(observations[3]['writes'])
        assert observations[3]['scroll'] == observations[4]['scroll'] == 6
        assert observations[3]['source_y'] - observations[4]['source_y'] == 6
        assert 'print(0)' in ''.join(observations[3]['writes'])
        assert 'print(0)' not in ''.join(observations[4]['writes'])
        assert 'print(6)' in ''.join(observations[4]['writes'])
        (out / 'result.json').write_text(json.dumps(dict(passed=True,
            observations=observations, resources=resources,
            memory_events=(boundary / 'memory.events').read_text()), indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    asyncio.run(verify(Path(sys.argv[1])))
