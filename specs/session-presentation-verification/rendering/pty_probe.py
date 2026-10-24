"""Exercise the production Textual application through a Linux pseudo-terminal."""
from __future__ import annotations

import asyncio
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import signal
import struct
import sys
import tempfile
import termios
import time
from types import SimpleNamespace
from unittest.mock import Mock

from run import REPO, ROOT, hashes, limits, timestamp


def save(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def child(out, skin):
    from hermes_cli.tui.services.transcript import TranscriptService
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    from hermes_cli.tui.transcript.policy import POLICY
    from hermes_cli.tui.transcript.replay import HistoricalEntry, HistoricalSegment, ReasoningRegion
    from tests.tui.test_transcript_store import make_store, batch
    from tests.tui.test_transcript_rollout import make_app, ready
    from tests.tui.test_transcript_capture import drain
    from tests.tui.test_transcript_panel_integration import produce, settle
    from textual.widgets import Button

    resources, _boundary = limits()
    assert os.isatty(0) and os.isatty(1)
    with tempfile.TemporaryDirectory() as directory:
        db, ancestor = make_store(Path(directory), session='synthetic-ancestor')
        records = batch('Synthetic inherited source\n', 'ancestor-root', 'ancestor-source')
        records[0]['kind'], records[1]['source_type'] = 'reasoning', 'reasoning'
        records[-1]['metadata'].update(channel='reasoning', projection_kind='prose')
        ancestor.append_batch('synthetic-capture', 1, records)
        cutoff = db.transcript_cutoff(ancestor.session_id)
        db.transcript_compression_split(ancestor.session_id, 'synthetic-session', cutoff, source='cli')
        ancestor.append_batch('synthetic-capture', 2, [dict(record='chunk', source_id='ancestor-source',
            chunk_seq=1, start_byte=len('Synthetic inherited source\n'), text='Excluded later ancestor bytes')])
        cli = SimpleNamespace(config={'display': {}}, agent=Mock(),
                              preflight_output_history=lambda: (db, 'synthetic-session'))
        capture = TranscriptService(SimpleNamespace(cli=cli, _event_loop=None, _unmounting=False, _svc_bash=Mock()))
        assert capture.preflight()
        capture.begin_turn('Synthetic terminal question')
        capture.reasoning('open', 'Synthetic terminal reasoning')
        root = capture._parsers[capture._reasoning_source].initial_entry
        chunks = ['**Synthetic opening**\n', '```python\nfirst = 1\nsecond = 2\n```\n']
        chunks += [f'Synthetic fragment {i:03d} λ\n' for i in range(300)]
        chunks += ['x' * (POLICY.descriptor_metadata_bytes + 512) + '\n', '**Synthetic recovery**\n']
        for text in chunks:
            capture.reasoning('append', text)
        capture.reasoning('close')
        capture.reasoning('open', 'Second synthetic root')
        capture.reasoning('append', 'Second independent reasoning source\n')
        capture.reasoning('close')
        capture.close_turn()
        drain(capture)
        capture.writer.finish(time.monotonic() + 5)
        capture.closed = True
        app = make_app(db, 'synthetic-session', skin)
        copied, frames, failures = [], [], []
        state = {'phase': 'starting', 'step': 0}
        seen = 0

        def snapshot(name):
            app.save_screenshot(filename=name + '.svg', path=str(out))
            save(out / 'state.json', dict(state, size=list(app.size), at=timestamp()))

        def frame():
            regions = [region for region in app.query(ReasoningRegion) if region.display]
            entries = [(view.descriptor.get('source_session_id'), view.descriptor.get('entry_id'))
                for region in regions for view in region.query(HistoricalEntry)]
            if len(entries) != len(set(entries)):
                failures.append('Duplicate entry in an eligible paint')
            frames.append(dict(at=timestamp(), size=list(app.size), phase=state['phase'],
                regions=[dict(title=region.title, collapsed=region.collapsed,
                              entries=len(region.entries)) for region in regions]))

        def long_region():
            return next(region for region in app._output_panel.history_window.reasoning.regions.values()
                        if region.root is not None and region.root['entry_id'] == root)

        async def settled():
            service = app._svc_transcript
            if service._ui_tail is not None:
                await service._ui_tail
            assert await asyncio.to_thread(service.writer.drain, time.monotonic() + 5)
            await asyncio.sleep(.15)
            window = app._output_panel.history_window
            if window.task is not None:
                await window.task

        async def start():
            try:
                await ready(app)
                app._svc_theme.copy_text_with_hint = copied.append
                window = app._output_panel.history_window
                assert root not in window.page_entry_ids
                button = long_region().query_one('.history-reasoning-toggle', Button)
                button.focus()
                button.scroll_visible(animate=False, immediate=True)
                original = app.screen._compositor_refresh
                def paint(*args, **kwargs):
                    result = original(*args, **kwargs)
                    frame()
                    return result
                app.screen._compositor_refresh = paint
                await settled()
                button = long_region().query_one('.history-reasoning-toggle', Button)
                button.focus()
                assert app.focused is button
                def command():
                    nonlocal seen
                    path = out / 'advance.json'
                    if path.exists():
                        step = json.loads(path.read_text(encoding='utf-8'))['step']
                        if step > seen:
                            seen = step
                            app.run_worker(advance(app), group='probe-actions', exclusive=True)
                app.set_interval(.05, command)
                state['phase'] = 'collapse'
                snapshot('00-resume')
            except Exception:
                import traceback
                (out / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
                app.exit(1)

        async def advance(self):
            try:
                await settled()
                window, service = app._output_panel.history_window, app._svc_transcript
                step = state['step']
                if step == 0:
                    assert long_region().collapsed
                    button = long_region().query_one('.history-reasoning-copy', Button)
                    button.focus()
                    state['phase'] = 'copy'
                    snapshot('01-collapsed')
                elif step == 1:
                    await asyncio.gather(*(worker.wait() for worker in app.workers if worker.group == 'history-copy'))
                    assert copied[-1] == ''.join(chunks)
                    long_region().query_one('.history-reasoning-toggle', Button).focus()
                    state['phase'] = 'expand'
                    snapshot('02-complete-copy')
                elif step == 2:
                    assert not long_region().collapsed and long_region().query(HistoricalSegment)
                    snapshot('03-expanded')
                    window.earlier.focus()
                    before = [(view.descriptor['entry_seq'], tuple(segment['segment_seq'] for segment in view.segments))
                              for view in window.views.values()]
                    await window.load_page('backward')
                    await settled()
                    assert before != [(view.descriptor['entry_seq'], tuple(segment['segment_seq'] for segment in view.segments))
                                      for view in window.views.values()]
                    snapshot('04-page-back')
                    window.later.focus()
                    await window.load_page('forward')
                    await settled()
                    snapshot('05-page-forward')
                    result = await service.reveal(ArchiveLocator('synthetic-session', root))
                    assert result.status == 'revealed', (result, dict(
                        payload=service.ledger.payload_bytes, metadata=service.ledger.metadata,
                        widgets=service.ledger.widgets, failed=window._failed,
                        capacity=window._capacity_hit, pending=window.pending,
                        focus=type(app.focused).__name__))
                    await settled()
                    assert root in window.page_entry_ids
                    assert long_region().title == 'Synthetic terminal reasoning'
                    snapshot('05-root-reentry')
                    rows = capture.store.page_entries('synthetic-session', None, 'forward', 10, POLICY.read_page_bytes).records
                    code = next(row for row in rows if row['metadata'].get('projection_kind') == 'code')
                    result = await service.reveal(ArchiveLocator('synthetic-session', code['entry_id']))
                    assert result.status == 'revealed'
                    await settled()
                    view = window.views[code['entry_id']]
                    button = view.query_one('.history-copy', Button)
                    button.focus()
                    button.scroll_visible(animate=False, immediate=True)
                    state['phase'] = 'code'
                    snapshot('06-code-action')
                elif step == 3:
                    await asyncio.gather(*(worker.wait() for worker in app.workers if worker.group == 'history-copy'))
                    assert copied[-1] == 'first = 1\nsecond = 2\n'
                    app.query_one('#input-area').focus()
                    await service.return_to_live()
                    await settled()
                    ctx = SimpleNamespace(app=app, pilot=SimpleNamespace(pause=asyncio.sleep), service=service, window=window)
                    await produce(ctx, app.echo_user_message, 'Synthetic fixed boundary')
                    app.agent_running = True
                    await produce(ctx, app.open_reasoning)
                    await produce(ctx, app.append_reasoning, 'Before fixed tool\n\n')
                    await produce(ctx, app.start_tool_call, 'synthetic-pty-tool', 'terminal',
                        {'command': 'printf synthetic'}, attempt='synthetic-pty-attempt')
                    await produce(ctx, app.append_reasoning, 'After fixed tool\n')
                    await produce(ctx, app.close_reasoning)
                    await settled()
                    tool_state = app._svc_tools._tool_views_by_id['synthetic-pty-tool']
                    tool = tool_state.panel or tool_state.block
                    runs = sorted((region for region in window.reasoning.regions.values()
                        if region.descriptor.get('turn_id') == service.turn_id), key=lambda region: region.descriptor['entry_seq'])
                    assert len(runs) == 2
                    siblings = list(tool.parent.children)
                    assert siblings.index(runs[0]) < siblings.index(tool) < siblings.index(runs[1])
                    snapshot('07-fixed-tool')
                    result = await service.reveal(ArchiveLocator('synthetic-ancestor', 'ancestor-root'))
                    assert result.status == 'revealed'
                    await settled()
                    inherited = next(region for region in window.reasoning.regions.values()
                                     if region.root['entry_id'] == 'ancestor-root')
                    assert not inherited.query('.history-reasoning-toggle')
                    inherited.query_one('.history-reasoning-copy', Button).press()
                    await asyncio.sleep(.15)
                    await asyncio.gather(*(worker.wait() for worker in app.workers if worker.group == 'history-copy'))
                    assert copied[-1] == 'Synthetic inherited source\n'
                    state['phase'] = 'resize'
                    snapshot('08-inherited-cutoff')
                elif step == 4:
                    snapshot('09-resized')
                    assert not failures, failures
                    save(out / 'result.json', dict(passed=True, at=timestamp(), resources=resources,
                        terminal=os.environ['TERM'], app=type(app).__module__ + '.' + type(app).__name__,
                        frames=len(frames), clipboard_checks=3, inherited_cutoff=cutoff, source_hashes=hashes()))
                    (out / 'frames.jsonl').write_text(''.join(json.dumps(item) + '\n' for item in frames), encoding='utf-8')
                    app.exit()
                state['step'] += 1
            except Exception:
                import traceback
                (out / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
                app.exit(1)

        app.call_after_refresh(lambda: app.run_worker(start(), group='probe-start'))
        app.run()
        db.close()
        return int(bool(app.return_code))


def parent(name, selected=None):
    limits()
    out = ROOT / name
    out.mkdir(exist_ok=False)
    results = []
    for width, height in ((80, 24), (160, 48)):
        for skin in ('default', 'mono'):
            if selected is not None and selected != f'{width}x{height}-{skin}':
                continue
            case = out / f'{width}x{height}-{skin}'
            case.mkdir()
            pid, master = pty.fork()
            if pid == 0:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack('HHHH', height, width, 0, 0))
                env = {key: os.environ[key] for key in ('PATH', 'HOME', 'LANG', 'LC_ALL') if key in os.environ}
                env.update(TERM='xterm-256color', PYTHONPATH=str(REPO), HERMES_REDUCED_MOTION='1',
                    HERMES_TYPEWRITER='0', HERMES_HOME=str(case / 'home'), HERMES_CLIPBOARD='0')
                os.execve(str(REPO / 'venv/bin/python'), [str(REPO / 'venv/bin/python'), str(Path(__file__).resolve()), '--child', str(case), skin], env)
            raw = bytearray()
            def pump():
                if select.select([master], [], [], .05)[0]:
                    try:
                        raw.extend(os.read(master, 65536))
                    except OSError:
                        # Linux returns EIO after the PTY child closes its terminal.
                        return
            def wait_phase(phase):
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    pump()
                    if (case / 'failure.txt').exists():
                        raise AssertionError((case / 'failure.txt').read_text(encoding='utf-8'))
                    if (case / 'state.json').exists() and json.loads((case / 'state.json').read_text(encoding='utf-8'))['phase'] == phase:
                        return
                raise AssertionError('Terminal phase timed out: ' + phase)
            try:
                for step, phase in enumerate(('collapse', 'copy', 'expand', 'code'), 1):
                    wait_phase(phase)
                    os.write(master, b'\r')
                    for _ in range(6):
                        pump()
                    save(case / 'advance.json', {'step': step})
                wait_phase('resize')
                resized = (48, 160) if width == 80 else (24, 80)
                fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', *resized, 0, 0))
                os.kill(pid, signal.SIGWINCH)
                for _ in range(20):
                    pump()
                save(case / 'advance.json', {'step': 5})
                deadline = time.monotonic() + 30
                while not (case / 'result.json').exists() and time.monotonic() < deadline:
                    pump()
                    if (case / 'failure.txt').exists():
                        raise AssertionError((case / 'failure.txt').read_text(encoding='utf-8'))
                assert (case / 'result.json').exists()
                results.append(json.loads((case / 'result.json').read_text(encoding='utf-8')))
                print(f'{width}x{height} {skin}: passed', flush=True)
            finally:
                if os.waitpid(pid, os.WNOHANG)[0] == 0:
                    os.kill(pid, signal.SIGTERM)
                    os.waitpid(pid, 0)
                os.close(master)
                (case / 'terminal.bin').write_bytes(raw)
    save(out / 'matrix.json', dict(passed=len(results) == 4, cases=results, at=timestamp()))


if __name__ == '__main__':
    if sys.argv[1] == '--child':
        sys.exit(child(Path(sys.argv[2]), sys.argv[3]))
    parent(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
