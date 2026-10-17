"""Verify slash confirmation focus through the supported Textual launcher in tmux."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import tempfile
import time

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent


def wait_for(predicate, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(.1)
    raise TimeoutError('Clear terminal acceptance condition timed out')


def main():
    name = f'slash-confirm-{os.getpid()}'

    def tmux(*args):
        return subprocess.run(['tmux', *args], check=True, capture_output=True, text=True).stdout

    def pane():
        return tmux('capture-pane', '-p', '-t', name)

    try:
        with tempfile.TemporaryDirectory(prefix='hermes-clear-') as scratch:
            home = Path(scratch)
            control = home / 'control'
            control.mkdir()
            config = {'model': {'default': 'synthetic-clear', 'provider': 'anthropic',
                                'base_url': 'http://127.0.0.1:9', 'context_length': 100000},
                      'toolsets': [], 'display': {'skin': 'default', 'tool_progress': 'off'}}
            (home / 'config.yaml').write_text(yaml.safe_dump(config))
            command = ['env', 'TERM=xterm-256color', f'HERMES_HOME={home}',
                       'ANTHROPIC_API_KEY=synthetic-local-key', 'HERMES_REDUCED_MOTION=1',
                       f'TERMINAL_CWD={home}', f'SLASH_CONTROL={control}',
                       f'PYTHONPATH={OUT / "live_probe"}:{ROOT}', str(ROOT / 'venv/bin/hermes')]
            tmux('new-session', '-d', '-s', name, '-x', '120', '-y', '40', '-c', scratch, shlex.join(command))
            wait_for(lambda: (control / 'ready').exists())
            time.sleep(2)

            def snapshot(stage):
                (control / f'{stage}.request').touch()
                path = control / f'{stage}.json'
                wait_for(path.exists)
                result = json.loads(path.read_text())
                # Keep scratch paths and generated session identities out of evidence.
                result.pop('session', None)
                (OUT / f'live-{stage}.json').write_text(json.dumps(result, indent=2) + '\n')
                (OUT / f'live-{stage}.term').write_text(pane())
                return result

            initial = snapshot('before')
            assert initial['panels'] > 0
            tmux('send-keys', '-t', name, '-l', '/clear')
            wait_for(lambda: '/clear' in pane())
            tmux('send-keys', '-t', name, 'Enter')
            wait_for(lambda: 'destroys conversation state' in pane())
            opened = snapshot('opened')
            assert opened['kind'] == 'slash-confirm'
            tmux('send-keys', '-t', name, 'Escape')
            wait_for(lambda: '/clear cancelled' in pane())
            recovered = snapshot('cancelled')
            assert recovered['focused'] and recovered['kind'] is None
            tmux('send-keys', '-t', name, '-l', 'synthetic focus typing')
            wait_for(lambda: 'synthetic focus typing' in pane())
            typed = snapshot('typed')
            assert typed['text'] == 'synthetic focus typing' and typed['focused']
            result = dict(passed=True, recorded_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                          os=platform.platform(), terminal='xterm-256color', dimensions=[120, 40],
                          revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                          python=platform.python_version(), message_panel_count=recovered['panels'],
                          checks=['real-terminal-modal', 'escape-cancels', 'composer-focused', 'typing-visible'])
            (OUT / 'live-result.json').write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result), flush=True)
    finally:
        subprocess.run(['tmux', 'kill-session', '-t', name], capture_output=True)


if __name__ == '__main__':
    main()
