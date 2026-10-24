"""Verify exact writer attachment without running native acceptance."""
from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor, wait
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'specs/session-presentation-verification/rendering'),
                str(Path(__file__).resolve().parent)]

from run import limits, timestamp
import writer_blocking as blocking
import writer_targeted as targeted
from writer_timing import timing_controls


def writer_control(case, output, *, attach_on_drain=False):
    """Only the selected task can be traced; failures must revoke permission and escape."""
    original_init, original_drain = blocking.ArchiveWriter.__init__, blocking.ArchiveWriter.drain
    original_authorize = targeted.authorize
    calls, writer, worker = [], None, None

    def authorize(pid):
        calls.append(pid)
        if case == 'authorization-error' and pid:
            raise OSError('Synthetic permission failure')
        original_authorize(pid)

    def compete():
        deadline = time.monotonic() + .25
        while time.monotonic() < deadline:
            pass

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        db, store = blocking.make_store(root)
        payload = blocking.workload(store)
        operations, capture, source, text = payload
        operations = operations[:16]
        store.open_capture(capture)
        checks = dict(receipts=None, source=None)
        raised = None
        try:
            with patch.object(targeted, 'authorize', authorize):
                try:
                    with targeted.observe_writer_targeted(db, output, attach_on_drain=attach_on_drain):
                        if case == 'no-writer':
                            pass  # Exiting without a selected writer must fail the observer.
                        else:
                            if case == 'other-database':
                                other = root / 'other'
                                other.mkdir()
                                other_db, other_store = blocking.make_store(other)
                                try:
                                    ignored = blocking.ArchiveWriter(other_store, 'synthetic-capture')
                                    assert ignored.finish(time.monotonic() + 5)
                                finally:
                                    other_db.close()
                            if case == 'background':
                                with ThreadPoolExecutor(max_workers=1) as executor:
                                    writer = executor.submit(blocking.ArchiveWriter, store, capture).result(timeout=5)
                            else:
                                writer = blocking.ArchiveWriter(store, capture)
                            if case not in ('detach-live', 'no-drain'):
                                worker = threading.Thread(target=compete)
                                worker.start()
                                receipts = [writer.submit(row) for row in operations]
                                assert writer.drain(time.monotonic() + 5)
                                # Queue removal precedes Future completion in ArchiveWriter._run.
                                assert not wait(receipts, timeout=5).not_done, 'Receipt acknowledgement timed out'
                                values = [receipt.result(timeout=0)['commit_seq'] for receipt in receipts]
                                assert values == list(range(values[0], values[0] + 16))
                                checks['receipts'] = True
                                actual = store.read_source(source, 0, len(text.encode()) + 1)
                                assert ''.join(row['text'] for row in actual.records) == text
                                checks['source'] = True
                            if case == 'body-error':
                                raise RuntimeError('Synthetic private body failure')
                            if case == 'detach-live' and attach_on_drain:
                                assert writer.drain(time.monotonic() + 5)
                            if case not in ('detach-live', 'no-drain'):
                                assert writer.finish(time.monotonic() + 5)
                except (AssertionError, RuntimeError, OSError) as error:
                    raised = type(error).__name__  # Injected and missing-writer failures must propagate.
            result = json.loads(output.read_text(encoding='utf-8'))
            assert blocking.ArchiveWriter.__init__ is original_init
            assert blocking.ArchiveWriter.drain is original_drain
            assert targeted.authorize is original_authorize
            assert 'Synthetic private' not in output.read_text(encoding='utf-8')
            assert not output.with_suffix('.tmp').exists()
            if case in ('body-error', 'authorization-error', 'no-writer', 'no-drain'):
                expected = {'body-error': 'RuntimeError', 'authorization-error': 'OSError',
                            'no-writer': 'AssertionError', 'no-drain': 'AssertionError'}
                assert raised == expected[case] and not result['passed']
                assert result['failure_type'] == raised
            else:
                assert raised is None and result['passed']
                assert result['attachment_verified']
            if case not in ('authorization-error', 'no-writer', 'no-drain'):
                assert calls[0] == result['tracer_pid'] and calls[-1] == 0 and len(calls) == 2
                assert result['permission_revoked'] and result['final_task_tracer'] in (None, 0)
                assert result['stack_counts'].get('complete', 0) <= targeted.SYSCALL_LIMIT
                assert result['timestamped_calls'] == result['stack_counts'].get('calls', 0)
                assert result['timestamps_nondecreasing'] and result['clock_mapping']['available']
                assert result['attachment_entry']['lower_offset_ns'] <= result['attachment_return']['upper_offset_ns']
                for sample in result['drain_boundaries']:
                    assert sample['entry']['lower_offset_ns'] <= sample['end']['upper_offset_ns']
                    assert sample['returned'] is True
                if case != 'detach-live':
                    assert result['drain_boundaries'], 'Controlled drain lacks clock anchors'
                if attach_on_drain:
                    assert result['attachment_trigger'] == 'first-drain'
                    first = result['drain_boundaries'][0]
                    assert first['entry']['upper_offset_ns'] <= result['attachment_entry']['lower_offset_ns']
                    assert result['attachment_return']['upper_offset_ns'] <= first['end']['lower_offset_ns']
                    assert first['deadline_offset_ns'] > first['entry']['lower_offset_ns']
            if case == 'other-database':
                assert result['ignored_other_database'] == 1
            if case == 'authorization-error':
                assert result['attachment_failure_shutdown']
            if case == 'detach-live':
                assert result['final_writer']['alive'] and result['tracer_terminated_by_observer']
                assert targeted.task_tracer(writer.thread.native_id) == 0
                receipts = [writer.submit(row) for row in operations]
                assert writer.drain(time.monotonic() + 5)
                assert not wait(receipts, timeout=5).not_done, 'Detached writer acknowledgement timed out'
                values = [receipt.result(timeout=0)['commit_seq'] for receipt in receipts]
                assert values == list(range(values[0], values[0] + 16))
                actual = store.read_source(source, 0, len(text.encode()) + 1)
                assert ''.join(row['text'] for row in actual.records) == text
                checks.update(receipts=True, source=True)
            if case == 'success':
                if attach_on_drain:
                    # The short competitor can finish before delayed attachment.
                    # This mode must prove drain coverage, not invent lock activity.
                    assert result['stack_counts'].get('complete', 0) > 0
                    first = result['drain_boundaries'][0]
                    assert result['first_call']['lower_offset_ns'] >= first['entry']['lower_offset_ns']
                    assert result['first_call']['upper_offset_ns'] <= first['end']['upper_offset_ns']
                else:
                    assert result['stack_counts'].get('take_gil_calls', 0) > 0
            return dict(case=case, attach_on_drain=attach_on_drain, passed=True, checks=checks, observation=result)
        finally:
            if worker is not None:
                worker.join(5)
                assert not worker.is_alive()
            if writer is not None and writer.thread.is_alive():
                assert writer.finish(time.monotonic() + 5)
            db.close()


def forwarding_controls():
    """Native flags must select the exact observer and retain CPU-only defaults."""
    path = ROOT / 'specs/session-presentation-verification/geometry/range/pty_probe.py'
    spec = importlib.util.spec_from_file_location('writer_targeted_pty_control', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    checks = []

    class Forwarded(Exception):
        pass

    def execve(_program, arguments, _environment):
        assert arguments.count('--observe-writer-stacks') == 1
        assert arguments.count('--observe-writer-cpu') == 1
        assert arguments.count('--profile-setup') == int(profile)
        raise Forwarded()

    for profile in (False, True):
        with tempfile.TemporaryDirectory() as directory, patch.object(module, 'limits'), (
                patch.object(module.pty, 'fork', return_value=(0, 0))), (
                patch.object(module.fcntl, 'ioctl')), patch.object(module.os, 'execve', execve):
            try:
                module.parent(Path(directory) / 'case', '160x48-1', observe_cpu=True,
                              observe_stacks=True, profile_setup=profile)
            except Forwarded:
                checks.append('parent-exec-profile' if profile else 'parent-exec')  # Expected intercepted exec; no PTY child starts.
            else:
                raise AssertionError('Observer flags not forwarded')
    entry = ast.Module(body=[ast.parse(path.read_text()).body[-1]], type_ignores=[])
    for arguments, target in ((['--child', 'synthetic-output', '1'], 'child'),
                              (['synthetic-output', '160x48-1'], 'parent')):
        for profile in (False, True):
            with patch.object(sys, 'argv', [str(path), *arguments,
                              '--observe-writer-cpu', '--observe-writer-stacks',
                              *(['--profile-setup'] if profile else [])]), patch.object(module, target) as called:
                exec(compile(entry, str(path), 'exec'), dict(vars(module), __name__='__main__'))
                assert called.call_args.kwargs == dict(observe_stacks=True, **({'profile_setup': True} if profile else {}))
                assert called.call_args.args[-3:] == (False, False, True)
                checks.append(target + ('-cli-profile' if profile else '-cli'))
    for target, arguments in ((module.parent, (Path('synthetic-output'),)),
                              (module.child, (Path('synthetic-output'), True))):
        try:
            target(*arguments, observe_stacks=True)
        except ValueError:
            checks.append(target.__name__ + '-reject-missing-cpu')  # Reject before resource or PTY setup.
        else:
            raise AssertionError('Stack mode admitted without CPU child contract')
    return checks


def main(output):
    resources, boundary = limits()
    sources = ('hermes_cli/tui/services/transcript.py', 'hermes_state.py',
               'tests/tui/test_transcript_store.py', 'tests/tui/test_transcript_geometry.py',
               'specs/session-presentation-verification/geometry/range/pty_probe.py',
               *(f'specs/session-presentation-verification/integration/{name}.py' for name in
                 ('writer_targeted', 'writer_targeted_verify', 'writer_cpu', 'writer_stack_bound',
                  'writer_blocking', 'writer_replay', 'writer_timing')))

    def hashes():
        return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}

    record = dict(started_at=timestamp(), resources=resources, source_hashes=hashes(), checks=[],
                  revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                  memory_events_before=(boundary / 'memory.events').read_text(encoding='utf-8'))
    raw = output.with_suffix('.raw')
    raw.mkdir(exist_ok=False)
    try:
        header = Path('/usr/include/linux/prctl.h').read_text(encoding='utf-8')
        value = re.search(r'^#define PR_SET_PTRACER (0x[0-9a-f]+)$', header, re.M)
        assert value and int(value[1], 16) == targeted.PR_SET_PTRACER
        record['linux_uapi_constant_matches'] = True
        record['timing_controls'] = timing_controls()
        for case in ('success', 'background', 'other-database', 'body-error',
                     'authorization-error', 'no-writer', 'detach-live'):
            record['checks'].append(writer_control(case, raw / f'{case}.json'))
        for case in ('success', 'background', 'other-database', 'body-error',
                     'authorization-error', 'no-writer', 'detach-live', 'no-drain'):
            record['checks'].append(writer_control(case, raw / f'drain-{case}.json', attach_on_drain=True))
        record['forwarding'] = forwarding_controls()
        record['passed'] = True
    except BaseException as error:
        record.update(passed=False, failure_type=type(error).__name__)
        raise
    finally:
        record.update(ended_at=timestamp(), source_hashes_after=hashes(),
                      memory_events_after=(boundary / 'memory.events').read_text(encoding='utf-8'))
        output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    assert record['source_hashes'] == record['source_hashes_after']
    assert all(int(line.split()[1]) == 0 for line in record['memory_events_after'].splitlines())
    print(json.dumps(dict(passed=True, writers=len(record['checks']), forwarding=len(record['forwarding']))))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
