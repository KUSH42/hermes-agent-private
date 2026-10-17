"""Verify timeout recovery through the supported Textual launcher in tmux."""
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
    name = f'clear-recovery-{os.getpid()}'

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
                       f'TERMINAL_CWD={home}', f'CLEAR_CONTROL={control}',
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
                result['session'] = 'synthetic-parent'
                (OUT / f'live-{stage}.json').write_text(json.dumps(result, indent=2) + '\n')
                (OUT / f'live-{stage}.term').write_text(pane())
                return result

            initial = snapshot('before')
            assert 'Synthetic clear recovery message' in pane()
            (control / 'inject').touch()
            tmux('send-keys', '-t', name, '-l', '/clear')
            wait_for(lambda: '/clear' in pane())
            tmux('send-keys', '-t', name, 'Enter')
            wait_for(lambda: 'Session reset failed. See log for details.' in pane())
            recovered = snapshot('recovered')
            assert recovered['timeouts'] == ['new']
            assert recovered['guard'] is False and recovered['focused'] is True
            assert all(value == 1.0 for value in recovered['opacity'])
            assert 'Session reset failed. See log for details.' in recovered['flashes']
            assert 'Synthetic clear recovery message' in pane()
            tmux('send-keys', '-t', name, '-l', 'synthetic recovery typing')
            wait_for(lambda: 'synthetic recovery typing' in pane())
            typed = snapshot('typed')
            assert typed['text'] == 'synthetic recovery typing'
            assert typed['focused'] and not typed['guard']
            logs = '\n'.join(path.read_text() for path in (home / 'logs').glob('*.log'))
            assert 'Clear session reset failed' in logs
            assert 'synthetic clear archive timeout' in logs
            assert 'WorkerFailed' not in logs
            result = dict(passed=True, recorded_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                          os=platform.platform(), terminal='xterm-256color', dimensions=[120, 40],
                          revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                          python=platform.python_version(), message_panel_count=len(recovered['opacity']),
                          checks=['app-open', 'transcript-preserved', 'opacity-restored', 'composer-focused',
                                  'guard-cleared', 'failure-flash', 'typing-visible', 'traceback-logged', 'no-WorkerFailed'])
            (OUT / 'live-result.json').write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result), flush=True)
    finally:
        subprocess.run(['tmux', 'kill-session', '-t', name], capture_output=True)


if __name__ == '__main__':
    main()
