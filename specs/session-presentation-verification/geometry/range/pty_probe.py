"""Drive native range navigation and drag corrections through a Linux PTY."""
from __future__ import annotations

import asyncio
import cProfile
from contextlib import nullcontext
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import sys
import tempfile
import termios
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'specs/session-presentation-verification/rendering'))
sys.path.insert(0, str(REPO / 'specs/session-presentation-verification/integration'))
from run import limits, timestamp
from writer_observer import observe_writer_failures
from writer_costs import observe_writer_costs
from writer_cpu import observe_writer_cpu, validate_cpu_mode
from writer_targeted import observe_writer_targeted, validate_targeted_mode
from writer_quiet import quiet_partial_notifications
from tests.tui.test_transcript_geometry import seed_range_archive, settle_slots, drain_hints, queue_range_correction
from tests.tui.test_transcript_store import make_store
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_frame_continuity import FrameRecorder
from tests.tui.test_transcript_panel_integration import produce


def save(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def resize_target(width):
    return (160, 48) if width == 80 else (80, 24)


def reap_child(pid, pump, grace):
    """Retain child status and allow bounded diagnostic summary cleanup."""
    deadline = time.monotonic() + grace
    exited, status = os.waitpid(pid, os.WNOHANG)
    while not exited and time.monotonic() < deadline:
        pump()
        exited, status = os.waitpid(pid, os.WNOHANG)
    terminated = not exited
    if terminated:
        os.kill(pid, signal.SIGTERM)
        _exited, status = os.waitpid(pid, 0)
    return dict(exit_code=os.waitstatus_to_exitcode(status), terminated_by_parent=terminated)


def child(out, effects, observe_writer=False, observe_costs=False, observe_cpu=False, *, observe_stacks=False, profile_setup=False, quiet_partial=False):
    validate_cpu_mode(observe_writer, observe_costs, observe_cpu)
    validate_targeted_mode(observe_stacks, observe_cpu)
    resources, _boundary = limits()
    os.environ['TVV_TRACE_DIR'] = str(out / 'frames')
    logging.basicConfig(filename=out / 'child.log', level=logging.WARNING)
    assert os.isatty(0) and os.isatty(1)
    with tempfile.TemporaryDirectory() as directory:
        db, store = make_store(Path(directory))
        seed_range_archive(store, 160)
        text = ''.join(f'print({index})\n' for index in range(512))
        source_text = '```python\n' + text
        app = make_app(db, store.session_id)
        release, entered = threading.Event(), threading.Event()
        hint_entered, hint_release = threading.Event(), threading.Event()
        body_entered, body_release = threading.Event(), threading.Event()
        recorder = None

        async def command(phase):
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                path = out / 'advance.json'
                if path.exists() and json.loads(path.read_text()) == phase:
                    return
                await asyncio.sleep(.01)
            raise TimeoutError('Native terminal command did not arrive: ' + phase)

        def thumb(panel):
            bar = panel.vertical_scrollbar
            for y in range(bar.region.y, bar.region.bottom):
                style = app.screen.get_style_at(bar.region.x, y)
                if 'grab' in str(style.meta.get('@mouse.down', '')):
                    return [bar.region.x + 1, y + 1]
            raise AssertionError('The native scrollbar has no draggable thumb')

        async def probe():
            nonlocal recorder
            try:
                await ready(app)
                window, panel = app._output_panel.history_window, app._output_panel
                ctx = SimpleNamespace(app=app, window=window, service=window.service)
                await produce(ctx, app.echo_user_message, 'Synthetic native geometry question')
                app.agent_running = True
                await produce(ctx, app.write_output, source_text)
                assert await asyncio.to_thread(app._stream_ingress.drain, time.monotonic() + 5)
                assert await asyncio.to_thread(app._stream_ingress.wait_projection, time.monotonic() + 5)
                profiler = cProfile.Profile(timer=time.thread_time_ns, timeunit=1e-9) if profile_setup else None
                if profiler is not None:
                    profiler.enable()
                try:
                    with (quiet_partial_notifications(window.service.writer, out / 'notify-control.json')
                          if quiet_partial else nullcontext()):
                        assert await asyncio.to_thread(window.service.writer.drain, time.monotonic() + 5)
                finally:
                    if profiler is not None:
                        profiler.disable()
                        profiler.dump_stats(str(out / 'setup.prof'))
                if window.service._ui_tail is not None:
                    await window.service._ui_tail
                await settle_slots(window)
                view = next(view for view in window.views.values()
                            if view.descriptor['metadata'].get('projection_kind', view.descriptor['kind']) == 'code')
                body_entry, body_revision = view.descriptor['entry_id'], view.descriptor['current_revision']
                body_source = view.segments[0]['source_ranges'][0]['source_id']
                assert await window.seek(body_entry, source_id=body_source, byte_offset=source_text.index('print(200)'))
                await settle_slots(window)
                await drain_hints(window)
                panel.focus(scroll_visible=False)
                await asyncio.sleep(.1)
                recorder = FrameRecorder(ctx, 'terminal')
                if os.environ.get('SPR_DISPLAY_PAYLOADS') == '1':
                    from display_payload import observe_display_payloads
                    recorder.hooks.enter_context(observe_display_payloads(recorder))
                write = window.service.store.write_geometry_hints
                def held(changes):
                    entered.set()
                    assert release.wait(90), 'Native hint writer was not released'
                    return write(changes)
                read_hints = window.service.store.read_geometry_hints
                def held_hints(keys, limit):
                    if any(key.entry_id == '129' for key in keys):
                        hint_entered.set()
                        assert hint_release.wait(10), 'Native hint read was not released'
                    return read_hints(keys, limit)
                read_body = window.service.store.read_segments
                def held_body(entry, revision, *args, **kwargs):
                    if entry == body_entry and revision > body_revision:
                        body_entered.set()
                        assert body_release.wait(10), 'Native body page was not released'
                    return read_body(entry, revision, *args, **kwargs)
                summaries = []
                with patch.object(window.service.store, 'write_geometry_hints', held), patch.object(
                        window.service.store, 'read_geometry_hints', held_hints), patch.object(
                        window.service.store, 'read_segments', held_body):
                    from hermes_cli.tui.transcript.geometry import GeometryHintKey, GeometryProfile
                    view = window.views[body_entry]
                    key = GeometryHintKey.from_descriptor(view.descriptor, GeometryProfile.from_panel(panel).key, False)
                    window._queue_geometry_hint(key, (999, 512))
                    assert await asyncio.to_thread(entered.wait, 2)
                    for phase in ('wheel', 'keyboard', 'stationary', 'moving'):
                        recorder.phase = phase
                        if phase == 'wheel':
                            slot = window.slot_table.blocks[4].slots[0]
                            late_rows = slot.rows + 10
                            assert store.write_geometry_hints([(slot.key, (late_rows, slot.logical_rows))])
                            window._queue_slot_input(window.slot_table, 4, 'extent', window.slot_table.end)
                            await window.task
                            assert await asyncio.to_thread(hint_entered.wait, 2)
                            recorder.event('late-hints-held')
                        elif phase == 'keyboard':
                            await produce(ctx, app.write_output, 'print(512)\n')
                            assert await asyncio.to_thread(body_entered.wait, 2)
                            recorder.event('late-body-held')
                        visible = [strip.text for strip in app.screen._compositor.render_strips()]
                        markers = [(row, re.search(r'print\(\d+\)', line)) for row, line in enumerate(visible)]
                        markers = [(row, match[0]) for row, match in markers if match]
                        assert markers, visible
                        row, marker = markers[len(markers) // 2]
                        anchor = window.capture_anchor(store=False)
                        assert anchor.source_id == body_source, 'Native fixture requires an exact source anchor'
                        recorder.watch_marker(marker, row)
                        movement, scroll = window._user_scroll_rows, panel.scroll_y
                        start = len(recorder.frames)
                        save(out / 'state.json', dict(phase=phase, thumb=thumb(panel),
                             anchor=vars(anchor), size=list(app.size)))
                        if phase in ('stationary', 'moving'):
                            await command(phase + '-grabbed')
                            for _index in range(100):
                                if panel.vertical_scrollbar.grabbed is not None:
                                    break
                                await asyncio.sleep(.01)
                            assert panel.vertical_scrollbar.grabbed is not None
                        queue_range_correction(window)
                        if phase in ('stationary', 'moving'):
                            before = window.slot_table.range_rows(1, 32)
                            await asyncio.sleep(.05)
                            assert window.slot_table.pending
                            assert window.slot_table.range_rows(1, 32) == before
                            save(out / 'state.json', dict(phase=phase + '-release'))
                        await command(phase + '-sent')
                        if phase == 'wheel':
                            hint_release.set()
                            recorder.event('late-hints-release')
                        elif phase == 'keyboard':
                            body_release.set()
                            recorder.event('late-body-release')
                        await asyncio.sleep(.2)
                        await settle_slots(window)
                        await asyncio.sleep(.05)
                        if phase == 'wheel':
                            assert window.slot_table.blocks[4].slots[0].rows == late_rows
                        elif phase == 'keyboard':
                            assert window.views[body_entry].descriptor['current_revision'] > body_revision
                        eligible = 0
                        for frame in recorder.frames[start:]:
                            event = recorder.events[frame['event_sequence']]
                            expected = row - (round(scroll + event['user_rows'] - movement) - round(scroll))
                            if panel.content_region.y <= expected < panel.content_region.bottom:
                                positions = [index for index, line in enumerate(frame['rows']) if marker in line]
                                assert positions == [expected], (phase, marker, expected, positions, frame)
                                eligible += 1
                        assert eligible
                        summaries.append(dict(phase=phase, paints=len(recorder.frames) - start,
                                              eligible=eligible, source=vars(anchor), focus=type(app.focused).__name__))
                    await window.service.return_to_live()
                    await settle_slots(window)
                    recorder.expect_resize(resize_target(app.size.width))
                    save(out / 'state.json', dict(phase='pinned-resize', size=list(app.size)))
                    await command('resized')
                    await asyncio.wait_for(recorder.resize_painted.wait(), 5)
                    await settle_slots(window)
                    assert panel.scroll_state.value == 'pinned' and panel.scroll_y == panel.max_scroll_y
                release.set()
                await drain_hints(window)
                actual = window.service.store.read_source(body_source, 0, store.policy.read_page_bytes)
                expected_source = source_text + 'print(512)\n'
                assert ''.join(item['text'] for item in actual.records) == expected_source
                save(out / 'result.json', dict(passed=True, at=timestamp(), effects=effects,
                    cases=summaries, resources=resources, pinned_resize=True,
                    late_hint_read=hint_entered.is_set(), late_body_page=body_entered.is_set(),
                    source_sha256=hashlib.sha256(expected_source.encode()).hexdigest()))
                save(out / 'state.json', dict(phase='finished'))
                await command('exit')
            except Exception:
                logging.exception('Native geometry acceptance failed')
                save(out / 'failure.json', dict(failed=True, size=list(app.size),
                    panel=list(app._output_panel.size),
                    resize_delivery=recorder.resize_delivery if recorder is not None else None))
            finally:
                release.set()
                hint_release.set()
                body_release.set()
                if recorder is not None:
                    recorder.close()
                app.exit()

        app._startup_fn = lambda: app.call_from_thread(app.run_worker, probe())
        try:
            with patch('hermes_cli.tui.widgets._stream_effect._stream_effect_cfg',
                       return_value=dict(stream_effect='flash' if effects else 'none')), (
                    observe_writer_failures(out / 'writer-timeout.json')
                    if observe_writer else nullcontext()), (
                    observe_writer_costs(db, out / 'writer-costs.json',
                                         summary_path=out / 'writer-drains.json')
                    if observe_costs else nullcontext()), (
                    observe_writer_cpu(db, out / 'writer-cpu.json')
                    if observe_cpu else nullcontext()), (
                    observe_writer_targeted(db, out / 'writer-stacks.json', attach_on_drain=True)
                    if observe_stacks else nullcontext()):
                app.run()
        finally:
            db.close()


def parent(out, selected=None, observe_writer=False, observe_costs=False, observe_cpu=False, *, observe_stacks=False, profile_setup=False, quiet_partial=False):
    validate_cpu_mode(observe_writer, observe_costs, observe_cpu)
    validate_targeted_mode(observe_stacks, observe_cpu)
    limits()
    out.mkdir(parents=True, exist_ok=False)
    for width, height in ((80, 24), (160, 48)):
        for effects in (False, True):
            name = f'{width}x{height}-{int(effects)}'
            if selected is not None and selected != name:
                continue
            case = out / name
            case.mkdir()
            pid, master = pty.fork()
            if pid == 0:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack('HHHH', height, width, 0, 0))
                env = {key: os.environ[key] for key in ('PATH', 'HOME', 'LANG', 'LC_ALL', 'SPR_DISPLAY_PAYLOADS') if key in os.environ}
                env.update(TERM='xterm-256color', HERMES_HOME=str(case / 'home'),
                           HERMES_TYPEWRITER='0', HERMES_REDUCED_MOTION='0' if effects else '1')
                os.execve(sys.executable, [sys.executable, str(Path(__file__).resolve()),
                          '--child', str(case), str(int(effects)),
                          *(['--observe-writer'] if observe_writer else []),
                          *(['--observe-writer-costs'] if observe_costs else []),
                          *(['--observe-writer-cpu'] if observe_cpu else []),
                          *(['--observe-writer-stacks'] if observe_stacks else []),
                          *(['--profile-setup'] if profile_setup else []),
                          *(['--quiet-partial-notify'] if quiet_partial else [])], env)
            raw = bytearray()
            def pump():
                if select.select([master], [], [], .02)[0]:
                    try:
                        raw.extend(os.read(master, 65536))
                    except OSError:
                        # A closed Linux PTY returns EIO while the parent collects its result.
                        return
            def state(phase):
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    pump()
                    assert not (case / 'failure.json').exists(), 'Native child failed; inspect child.log'
                    if (case / 'state.json').exists():
                        value = json.loads((case / 'state.json').read_text())
                        if value['phase'] == phase:
                            return value
                raise TimeoutError('Native terminal phase timed out: ' + phase)
            try:
                for phase in ('wheel', 'keyboard', 'stationary', 'moving'):
                    value = state(phase)
                    if phase in ('stationary', 'moving'):
                        x, y = value['thumb']
                        os.write(master, f'\x1b[<0;{x};{y}M'.encode())
                        for _index in range(10):
                            pump()
                        save(case / 'advance.json', phase + '-grabbed')
                        state(phase + '-release')
                        if phase == 'moving':
                            os.write(master, f'\x1b[<32;{x};{y + 1}M'.encode())
                            for _index in range(10):
                                pump()
                        os.write(master, f'\x1b[<0;{x};{y + int(phase == "moving")}m'.encode())
                    else:
                        os.write(master, b'\x1b[<65;40;8M' if phase == 'wheel' else b'\x1b[B')
                    save(case / 'advance.json', phase + '-sent')
                state('pinned-resize')
                resized_width, resized_height = resize_target(width)
                fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', resized_height, resized_width, 0, 0))
                os.kill(pid, signal.SIGWINCH)
                save(case / 'advance.json', 'resized')
                state('finished')
                save(case / 'advance.json', 'exit')
            finally:
                status = reap_child(pid, pump, 5)
                save(case / 'child-exit.json', status)
                os.close(master)
                (case / 'terminal.bytes').write_bytes(raw)
            assert status == dict(exit_code=0, terminated_by_parent=False), status
            if observe_costs or observe_cpu:
                summary = 'writer-cpu.json' if observe_cpu else 'writer-drains.json'
                assert (case / summary).exists(), 'Writer summary missing after child exit'
                if observe_stacks:
                    stacks = json.loads((case / 'writer-stacks.json').read_text())
                    assert stacks['passed'] and stacks['attachment_verified'], 'Writer stack observation failed'
                    assert stacks['permission_revoked'] and stacks['final_task_tracer'] in (None, 0)
            print(name + ': passed', flush=True)


if __name__ == '__main__':
    if sys.argv[1] == '--child':
        child(Path(sys.argv[2]), bool(int(sys.argv[3])), '--observe-writer' in sys.argv[4:],
              '--observe-writer-costs' in sys.argv[4:], '--observe-writer-cpu' in sys.argv[4:],
              observe_stacks='--observe-writer-stacks' in sys.argv[4:],
              **({'profile_setup': True} if '--profile-setup' in sys.argv[4:] else {}),
              **({'quiet_partial': True} if '--quiet-partial-notify' in sys.argv[4:] else {}))
    else:
        parent(Path(sys.argv[1]).resolve(), sys.argv[2] if len(sys.argv) > 2 else None,
               '--observe-writer' in sys.argv[3:], '--observe-writer-costs' in sys.argv[3:],
               '--observe-writer-cpu' in sys.argv[3:],
               observe_stacks='--observe-writer-stacks' in sys.argv[3:],
               **({'profile_setup': True} if '--profile-setup' in sys.argv[3:] else {}),
               **({'quiet_partial': True} if '--quiet-partial-notify' in sys.argv[3:] else {}))
