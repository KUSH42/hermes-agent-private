"""Observe slash confirmation and composer focus in a scratch profile."""
import json
import logging
import os
from pathlib import Path
import sys
import threading
import time

CONTROL = os.environ.get('SLASH_CONTROL')


def observe():
    try:
        control = Path(CONTROL)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            app = getattr(sys.modules.get('cli'), '_hermes_app', None)
            if app is not None and app._svc_transcript.ready:
                break
            time.sleep(.05)
        else:
            raise TimeoutError('Scratch Textual app did not become ready')

        def install():
            from hermes_cli.tui.input.widget import HermesInput
            from hermes_cli.tui.widgets import MessagePanel
            from hermes_cli.tui.overlays import InterruptOverlay

            def snapshot():
                composer = app.query_one(HermesInput)
                ov = app.query_one(InterruptOverlay)
                return dict(focused=app.focused is composer, text=composer.text,
                            kind=ov.current_kind, panels=len(app.query(MessagePanel)))
            return snapshot

        snapshot = app.call_from_thread(install)
        # Use the real producer admission path to create visible synthetic history.
        from hermes_cli.tui.services.transcript import producer_call_from_thread
        producer_call_from_thread(app, app.echo_user_message, 'Synthetic clear recovery message')
        producer_call_from_thread(app, app.write_output, 'Synthetic preserved response\n')
        producer_call_from_thread(app, app.flush_output)
        if not app._stream_ingress.wait_projection(time.monotonic() + 10):
            raise TimeoutError('Synthetic history projection did not complete')
        (control / 'ready').touch()
        seen = set()
        while app._event_loop is not None:
            for request in control.glob('*.request'):
                if request.name not in seen:
                    result = app.call_from_thread(snapshot)
                    request.with_suffix('.json').write_text(json.dumps(result, indent=2) + '\n')
                    seen.add(request.name)
            time.sleep(.05)
    except Exception:
        logging.getLogger(__name__).exception('Scratch slash confirmation probe failed')


if CONTROL:
    threading.Thread(target=observe, daemon=True).start()
