"""Check archived startup skill output through the real Textual entry point."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import shlex
import sqlite3
import subprocess
import tempfile
import threading
import time

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent


def wait_for(predicate, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(.1)
    raise AssertionError('Terminal acceptance condition timed out')


def main():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return  # Synthetic evidence excludes HTTP request headers.

        def respond(self, value):
            body = json.dumps(value).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.respond({'data': [{'id': 'claude-synthetic', 'object': 'model'}]})

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if not request.get('stream'):
                self.respond({'id': 'synthetic', 'type': 'message', 'role': 'assistant',
                    'model': 'claude-synthetic', 'content': [{'type': 'text', 'text': 'Synthetic title'}],
                    'stop_reason': 'end_turn', 'stop_sequence': None,
                    'usage': {'input_tokens': 1, 'output_tokens': 1}})
                return
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Connection', 'close')
            self.end_headers()
            events = [
                ('message_start', {'message': {'id': 'synthetic', 'type': 'message', 'role': 'assistant',
                    'model': 'claude-synthetic', 'content': [], 'stop_reason': None,
                    'stop_sequence': None, 'usage': {'input_tokens': 10, 'output_tokens': 0}}}),
                ('content_block_start', {'index': 0, 'content_block': {'type': 'text', 'text': ''}}),
                ('content_block_delta', {'index': 0, 'delta': {'type': 'text_delta', 'text': 'Synthetic PTC answer\n'}}),
                ('content_block_stop', {'index': 0}),
                ('message_delta', {'delta': {'stop_reason': 'end_turn', 'stop_sequence': None}, 'usage': {'output_tokens': 4}}),
                ('message_stop', {}),
            ]
            for kind, fields in events:
                self.wfile.write((f'event: {kind}\ndata: {json.dumps(dict(type=kind, **fields))}\n\n').encode())
                self.wfile.flush()
            self.close_connection = True

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    name = f'ptc-{os.getpid()}'

    def tmux(*args):
        return subprocess.run(['tmux', *args], check=True, capture_output=True, text=True).stdout

    def pane():
        return tmux('capture-pane', '-p', '-t', name)

    def capture(stage):
        (control / f'{stage}.request').touch()
        path = control / f'{stage}.json'
        wait_for(path.exists)
        (OUT / f'{stage}.json').write_text(path.read_text())
        text = pane()
        (OUT / f'{stage}.term').write_text(text)
        assert '\x1b' not in text
        return text

    try:
        with tempfile.TemporaryDirectory(prefix='hermes-ptc-') as scratch:
            home = Path(scratch)
            control = home / 'control'
            control.mkdir()
            skill = home / 'skills' / 'ptc-synthetic'
            skill.mkdir(parents=True)
            (skill / 'SKILL.md').write_text('---\nname: ptc-synthetic\ndescription: Synthetic acceptance fixture\n---\nAnswer the synthetic prompt.\n')
            config = {'model': {'default': 'claude-synthetic', 'provider': 'anthropic',
                      'base_url': f'http://127.0.0.1:{server.server_port}', 'context_length': 100000},
                      'toolsets': [], 'display': {'skin': 'default', 'tool_progress': 'off'},
                      'agent': {'max_iterations': 2}}
            (home / 'config.yaml').write_text(yaml.safe_dump(config))
            command = ['env', 'TERM=xterm-256color', f'HERMES_HOME={home}',
                       'ANTHROPIC_API_KEY=synthetic-local-key', 'HERMES_REDUCED_MOTION=1',
                       f'TERMINAL_CWD={home}', f'PTC_CONTROL={control}',
                       f'PYTHONPATH={OUT / "live_probe"}:{ROOT}', str(ROOT / 'venv/bin/hermes'),
                       '--skills', 'ptc-synthetic']

            def launch(session=None):
                args = command + (['--resume', session] if session else [])
                tmux('new-session', '-d', '-s', name, '-x', '120', '-y', '40', '-c', scratch, shlex.join(args))
                wait_for(lambda: 'claude-synthetic' in pane() and 'Connecting' not in pane())
                wait_for(lambda: 'Activated skills:' in pane())
                time.sleep(2)

            launch()
            initial = capture('startup')
            assert 'ptc-synthetic' in initial
            tmux('send-keys', '-t', name, '-l', 'Synthetic PTC question')
            wait_for(lambda: 'Synthetic PTC question' in pane())
            tmux('send-keys', '-t', name, 'Enter')
            wait_for(lambda: 'Synthetic PTC answer' in pane())
            wait_for(lambda: '⌃C interrupt' not in pane() and '● streaming' not in pane())
            time.sleep(.5)
            completed = capture('first-turn')
            assert completed.index('Activated skills:') < completed.index('Synthetic PTC question') < completed.index('Synthetic PTC answer')
            with sqlite3.connect(home / 'state.db') as db:
                session = db.execute('SELECT id FROM sessions ORDER BY started_at DESC LIMIT 1').fetchone()[0]
            tmux('send-keys', '-t', name, 'C-c')
            time.sleep(1)
            subprocess.run(['tmux', 'kill-session', '-t', name], capture_output=True)
            launch(session)
            resumed = capture('resumed')
            assert resumed.count('Activated skills:') >= 2
            logs = '\n'.join(path.read_text() for path in (home / 'logs').glob('*.log'))
            assert 'Output dropped before archive capture started' not in logs
            (OUT / 'capture-log-check.txt').write_text('No "Output dropped before archive capture started" record in isolated logs.\n')
            result = {'passed': True, 'terminal': 'xterm-256color', 'size': [120, 40],
                      'os': platform.platform(), 'python': platform.python_version(),
                      'revision': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                      'created_at': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                      'checks': ['startup-visible', 'first-turn-order', 'resume-visible', 'no-raw-escapes', 'no-pre-capture-drop']}
            (OUT / 'live-result.json').write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result), flush=True)
    finally:
        subprocess.run(['tmux', 'kill-session', '-t', name], capture_output=True)
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
