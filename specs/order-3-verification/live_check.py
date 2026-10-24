"""Verify raw preview, Markdown, tool order, resize, and process restart in tmux."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import tempfile
import threading
import time

import yaml

from hermes_state import SessionDB
from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.store import TranscriptStore
from tests.cli.test_stream_partial_flush_integrity import HEADING, TABLE, INLINE, source_text

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
BEFORE = HEADING + '\n' + HEADING.replace('Long synthetic', 'Second synthetic').replace('=====', '-----') + '\n' + TABLE + '\n' + INLINE + '\nSynthetic before tool'
AFTER = 'SYNTHETIC ORDER3 COMPLETE'


def wait_for(predicate, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(.1)
    raise AssertionError('Terminal acceptance condition timed out')


def archive(path, session):
    db = SessionDB(path)
    try:
        store = TranscriptStore(db, session)
        rows = store.page_entries(session, None, 'forward', 1000, POLICY.read_page_bytes)
        assert not rows.has_more
        result, source_ids = [], []
        for row in rows.records:
            if row['kind'] == 'user':
                continue
            parts = store.read_segments(row['entry_id'], row['current_revision'], None, POLICY.read_page_bytes)
            assert not parts.has_more
            result.append({'kind': row['kind'], 'entry': row['entry_id'], 'metadata': row['metadata'],
                           'text': [part['text'] for part in parts.records],
                           'annotations': [part['annotations'] for part in parts.records]})
            if row['kind'] != 'tool':
                for part in parts.records:
                    for span in part['source_ranges']:
                        if span['source_id'] not in source_ids:
                            source_ids.append(span['source_id'])
        return {'entries': result, 'sources': [source_text(store, source) for source in source_ids]}
    finally:
        db.close()


def main():
    first, release, finished = threading.Event(), threading.Event(), threading.Event()
    requests = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *args):
            return  # Synthetic evidence excludes HTTP headers.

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
            requests.append(len(requests) + 1)
            number = requests[-1]
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Connection', 'close')
            self.end_headers()

            def send(kind, **fields):
                self.wfile.write((f'event: {kind}\ndata: {json.dumps(dict(type=kind, **fields))}\n\n').encode())
                self.wfile.flush()

            send('message_start', message={'id': f'synthetic-{number}', 'type': 'message',
                'role': 'assistant', 'model': 'claude-synthetic', 'content': [], 'stop_reason': None,
                'stop_sequence': None, 'usage': {'input_tokens': 10, 'output_tokens': 0}})
            send('content_block_start', index=0, content_block={'type': 'text', 'text': ''})
            text = BEFORE if number == 1 else AFTER
            for start in range(0, len(text), 19):
                send('content_block_delta', index=0, delta={'type': 'text_delta', 'text': text[start:start + 19]})
                if number == 1 and start == 0:
                    first.set()
                    assert release.wait(30)
                time.sleep(.08)
            send('content_block_stop', index=0)
            if number == 1:
                send('content_block_start', index=1,
                     content_block={'type': 'tool_use', 'id': 'synthetic-call', 'name': 'terminal', 'input': {}})
                arguments = json.dumps({'command': 'printf SYNTHETIC_TOOL_RESULT'})
                send('content_block_delta', index=1,
                     delta={'type': 'input_json_delta', 'partial_json': arguments})
                send('content_block_stop', index=1)
            send('message_delta', delta={'stop_reason': 'tool_use' if number == 1 else 'end_turn',
                 'stop_sequence': None}, usage={'output_tokens': 40})
            send('message_stop')
            if number > 1:
                finished.set()
            self.close_connection = True

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    name = f'order3-{os.getpid()}'

    def tmux(*args):
        return subprocess.run(['tmux', *args], check=True, capture_output=True, text=True).stdout

    try:
        with tempfile.TemporaryDirectory(prefix='hermes-order3-') as scratch:
            home = Path(scratch)
            control = home / 'control'
            control.mkdir()
            config = {'model': {'default': 'claude-synthetic', 'provider': 'anthropic',
                      'base_url': f'http://127.0.0.1:{server.server_port}', 'context_length': 100000},
                      'toolsets': ['terminal'], 'display': {'skin': 'default', 'tool_progress': 'off'},
                      'terminal': {'backend': 'local'}, 'agent': {'max_iterations': 4}}
            (home / 'config.yaml').write_text(yaml.safe_dump(config))
            command = ['env', 'TERM=xterm-256color', f'HERMES_HOME={home}',
                       'ANTHROPIC_API_KEY=synthetic-local-key', 'HERMES_REDUCED_MOTION=1',
                       'HERMES_YOLO_MODE=1', f'TERMINAL_CWD={home}', f'ORDER3_CONTROL={control}',
                       f'PYTHONPATH={OUT / "live_probe"}:{ROOT}', str(ROOT / 'venv/bin/hermes')]

            def launch(resume=None):
                (control / 'ready.json').unlink(missing_ok=True)
                args = command + (['--resume', resume] if resume else [])
                tmux('new-session', '-d', '-s', name, '-x', '120', '-y', '40', '-c', scratch, shlex.join(args))
                wait_for(lambda: (control / 'ready.json').exists())
                wait_for(lambda: 'claude-synthetic' in tmux('capture-pane', '-p', '-t', name))
                time.sleep(.5)
                return json.loads((control / 'ready.json').read_text())['session']

            def capture(stage):
                (control / f'{stage}.request').touch()
                path = control / f'{stage}.json'
                wait_for(path.exists)
                data = json.loads(path.read_text())
                (OUT / f'{stage}.json').write_text(json.dumps(data, indent=2) + '\n')
                pane = tmux('capture-pane', '-p', '-t', name)
                (OUT / f'{stage}.term').write_text(pane)
                return data, pane

            session = launch()
            tmux('send-keys', '-t', name, '-l', 'Run the synthetic order-3 fixture.')
            tmux('send-keys', '-t', name, 'Enter')
            assert first.wait(30)
            time.sleep(.6)
            preview, pane = capture('preview')
            assert BEFORE[:19] in preview['tail'] and preview['tail_visible']
            assert BEFORE[:19] in pane
            release.set()
            wait_for(lambda: finished.is_set() and AFTER in tmux('capture-pane', '-p', '-t', name))
            time.sleep(1.2)
            complete, _ = capture('completed')
            assert not complete['running']
            saved = archive(home / 'state.db', session)
            assert saved['sources'] == [BEFORE, AFTER], saved['sources']
            items = saved['entries']
            tool_index = next(i for i, row in enumerate(items) if row['kind'] == 'tool')
            assert 0 < tool_index < len(items) - 1
            assert 'Synthetic before tool' in ''.join(items[tool_index - 1]['text'])
            assert items[-1]['text'] == [AFTER]
            headings = [row for row in items if row['text'] in [
                ['Long synthetic heading with final words'], ['Second synthetic heading with final words']]]
            assert len(headings) == 2
            assert all(any(span['role'] == 'bold' for spans in row['annotations'] for span in spans) for row in headings)
            assert any('alpha' in ''.join(row['text']) and 'beta' in ''.join(row['text']) for row in items)
            for width, height, stage in [(80, 24, 'narrow'), (120, 40, 'restored')]:
                tmux('resize-window', '-t', name, '-x', str(width), '-y', str(height))
                time.sleep(.8)
                view, _ = capture(stage)
                assert view['size'] == [width, height]
                assert archive(home / 'state.db', session) == saved
            tmux('send-keys', '-t', name, 'C-c')
            time.sleep(.5)
            subprocess.run(['tmux', 'kill-session', '-t', name], capture_output=True)
            assert launch(session) == session
            time.sleep(1)
            reload, pane = capture('cold-reload')
            assert AFTER in pane
            assert archive(home / 'state.db', session) == saved
            assert requests == [1, 2]
            (OUT / 'archive.json').write_text(json.dumps(saved, indent=2) + '\n')
            result = {'passed': True, 'terminal': 'xterm-256color', 'sizes': [[120, 40], [80, 24], [120, 40]],
                      'os': platform.platform(), 'python': platform.python_version(),
                      'revision': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                      'created_at': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                      'provider': 'isolated synthetic Anthropic Messages server', 'requests': requests,
                      'checks': ['preview-before-newline', 'source', 'headings', 'table', 'tool-order', 'resize', 'process-restart']}
            (OUT / 'live-result.json').write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps(result), flush=True)
    finally:
        release.set()
        subprocess.run(['tmux', 'kill-session', '-t', name], capture_output=True)
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
