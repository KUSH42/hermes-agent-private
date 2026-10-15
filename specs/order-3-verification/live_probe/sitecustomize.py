"""Observe the real terminal app without changing delivery or rendering."""
import json
import logging
import os
from pathlib import Path
import sys
import threading
import time

CONTROL = os.environ.get('ORDER3_CONTROL')


def observe():
    try:
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            module = sys.modules.get('cli')
            app = getattr(module, '_hermes_app', None)
            history = getattr(app, '_svc_transcript', None)
            if app is not None and app._event_loop is not None and history is not None and history.ready:
                break
            time.sleep(.05)
        else:
            raise RuntimeError('Terminal app did not become ready')
        control = Path(CONTROL)
        (control / 'ready.json').write_text(json.dumps({'session': app.cli.session_id}))
        seen = set()

        def snapshot():
            window = app._output_panel.history_window
            return {'size': [app.size.width, app.size.height],
                    'running': app.agent_running,
                    'tail': getattr(window.tail.render(), 'plain', str(window.tail.render())),
                    'tail_visible': window.tail.is_attached and window.tail.display,
                    'views': [{'entry': key, 'attached': view.is_attached,
                               'text': [part['text'] for part in view.segments]}
                              for key, view in window.views.items()]}

        while app._event_loop is not None:
            for request in control.glob('*.request'):
                if request.name in seen:
                    continue
                result = app.call_from_thread(snapshot)
                request.with_suffix('.json').write_text(json.dumps(result, indent=2) + '\n')
                seen.add(request.name)
            time.sleep(.05)
    except Exception:
        logging.getLogger(__name__).exception('Order-3 terminal observation failed')


if CONTROL:
    threading.Thread(target=observe, daemon=True).start()
