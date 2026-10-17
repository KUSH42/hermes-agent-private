"""Inject one scratch-profile archive timeout and observe recovery in the UI."""
import json
import logging
import os
from pathlib import Path
import sys
import threading
import time

CONTROL = os.environ.get('CLEAR_CONTROL')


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
            history = app._svc_transcript
            original = history.prepare_session_transition
            flash = app._flash_hint
            flashes = []
            timeouts = []

            async def prepare(kind):
                if (control / 'inject').exists():
                    (control / 'inject').unlink()
                    timeouts.append(kind)
                    raise TimeoutError('synthetic clear archive timeout')
                return await original(kind)

            def record_flash(*args, **kwargs):
                flashes.append(args[0])
                return flash(*args, **kwargs)

            history.prepare_session_transition = prepare
            app._flash_hint = record_flash

            def snapshot():
                composer = app.query_one(HermesInput)
                return dict(guard=app._clear_animation_in_progress,
                            focused=app.focused is composer, text=composer.text,
                            opacity=[p.styles.opacity for p in app.query(MessagePanel)],
                            flashes=flashes, timeouts=timeouts,
                            session=history.store.session_id,
                            messages=[str(w.render()) for w in app._output_panel.walk_children()
                                      if type(w).__name__ == 'Static'])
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
        logging.getLogger(__name__).exception('Scratch clear recovery probe failed')


if CONTROL:
    threading.Thread(target=observe, daemon=True).start()
