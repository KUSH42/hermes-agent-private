"""Observe placement in the real Textual process without changing admission."""
import json
import logging
import os
from pathlib import Path
import sys
import threading
import time

CONTROL = os.environ.get('PTC_CONTROL')


def observe():
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            app = getattr(sys.modules.get('cli'), '_hermes_app', None)
            if app is not None and app._event_loop is not None and app._svc_transcript.ready:
                break
            time.sleep(.05)
        else:
            raise RuntimeError('Synthetic terminal app did not become ready')
        control = Path(CONTROL)
        seen = set()
        def snapshot():
            history = app._svc_transcript
            def node(widget):
                return {'type': type(widget).__name__, 'turn': getattr(widget, '_history_turn_id', None),
                        'entries': getattr(widget, '_history_entries', {}),
                        'children': [node(child) for child in widget.children]}
            return {'running': app.agent_running, 'turn': history.turn_id,
                    'entry_turns': history._entry_turn,
                    'entries': {key: {'kind': value['kind'], 'metadata': value['metadata']}
                                for key, value in history._entries.items()},
                    'tree': node(app._output_panel)}
        while app._event_loop is not None:
            for request in control.glob('*.request'):
                if request.name not in seen:
                    result = app.call_from_thread(snapshot)
                    request.with_suffix('.json').write_text(json.dumps(result, indent=2) + '\n')
                    seen.add(request.name)
            time.sleep(.05)
    except Exception:
        logging.getLogger(__name__).exception('Synthetic placement observation failed')


if CONTROL:
    threading.Thread(target=observe, daemon=True).start()
