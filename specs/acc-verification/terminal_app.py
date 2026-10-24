"""Run the real Textual app with synthetic archive output in a terminal."""
import asyncio
import json
import logging
import os
from pathlib import Path
import threading
import time

from hermes_state import SessionDB
from hermes_cli.tui.services.transcript import producer_call_from_thread
from tests.tui.test_transcript_rollout import make_app

control = Path(os.environ['ACC_CONTROL'])
db = SessionDB(control / 'state.db')
db.ensure_session('synthetic-acc', source='cli')
app = make_app(db, 'synthetic-acc', skin=os.environ['ACC_SKIN'])
copied = []


async def seed():
    await asyncio.to_thread(producer_call_from_thread, app, app.echo_user_message, 'Synthetic ACC question')
    app.agent_running = True
    await asyncio.to_thread(producer_call_from_thread, app, app.write_output,
                            '```python\nfirst = 1\nsecond = 2\n```\n')
    await asyncio.to_thread(producer_call_from_thread, app, app.flush_output)
    assert await asyncio.to_thread(app._stream_ingress.drain, time.monotonic() + 5)
    assert await asyncio.to_thread(app._stream_ingress.wait_projection, time.monotonic() + 5)
    assert await asyncio.to_thread(app._svc_transcript.writer.drain, time.monotonic() + 5)
    window = app._output_panel.history_window
    if window.task is not None:
        await window.task
    app.agent_running = False
    app._svc_theme.copy_text_with_hint = copied.append
    for _ in range(100):
        buttons = app.query('.history-code-toggle')
        if buttons:
            buttons.first().focus()
            return
        await asyncio.sleep(.05)
    raise AssertionError('Code controls did not mount')


def snapshot():
    view = next(v for v in app._output_panel.history_window.views.values()
                if v.descriptor['metadata'].get('projection_kind') == 'code')
    def button(selector):
        widget = view.query_one(selector)
        return dict(label=str(widget.label), tooltip=str(widget.tooltip),
                    region=list(widget.region), focused=app.focused is widget)
    return dict(collapsed=view.collapsed, copy=button('.history-copy'),
                toggle=button('.history-code-toggle'), copied=list(copied),
                failed=app._svc_transcript.failed)


def observe():
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if (app._event_loop is not None and app._svc_transcript.ready
                    and app._output_panel.history_window is not None):
                break
            time.sleep(.05)
        else:
            raise AssertionError('Textual startup timed out')
        asyncio.run_coroutine_threadsafe(seed(), app._event_loop).result(15)
        time.sleep(.3)
        (control / 'ready.json').write_text(json.dumps(app.call_from_thread(snapshot)))
        seen = set()
        while not app._unmounting:
            for request in control.glob('*.request'):
                if request.name in seen:
                    continue
                (request.with_suffix('.json')).write_text(json.dumps(app.call_from_thread(snapshot)))
                seen.add(request.name)
            time.sleep(.05)
    except Exception:
        logging.getLogger(__name__).exception('ACC terminal observation failed')
        (control / 'error').write_text('ACC terminal observation failed')


threading.Thread(target=observe, daemon=True).start()
try:
    app.run()
finally:
    db.close()
