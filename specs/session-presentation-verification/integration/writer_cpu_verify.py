"""Verify CPU attribution and probe forwarding without starting native acceptance."""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'specs/session-presentation-verification/rendering'),
                str(Path(__file__).resolve().parent)]
from run import limits, timestamp
from hermes_cli.tui.services.transcript import ArchiveWriter
from hermes_cli.tui.transcript.policy import POLICY
from tests.tui.test_transcript_store import make_store
import writer_cpu


def writer_control(case):
    """Preserve drain behavior while distinguishing CPU work from blocked time."""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'cpu.json'
        entered, release, failed = threading.Event(), threading.Event(), threading.Event()
        selected_db = object()

        def append(_capture, operation, _records):
            entered.set()
            if case == 'failed':
                raise RuntimeError('Synthetic CPU observer failure')
            assert release.wait(2), 'Controlled append release missing'
            if case == 'busy':
                deadline = time.thread_time_ns() + 60_000_000
                while time.thread_time_ns() < deadline:
                    pass
            return dict(commit_seq=operation)

        store = SimpleNamespace(db=object() if case == 'other-database' else selected_db,
                                session_id='synthetic-session', policy=POLICY,
                                append_batch=append, close_capture=lambda *_args: None)
        original = ArchiveWriter.drain
        timer = None
        try:
            with writer_cpu.observe_writer_cpu(selected_db, path):
                writer = ArchiveWriter(store, 'synthetic-capture', failed.set)
                try:
                    receipt = writer.submit([])
                    assert entered.wait(2)
                    if case == 'failed':
                        assert failed.wait(2)
                    if case in ('busy', 'blocked'):
                        timer = threading.Timer(.06, release.set)
                        timer.start()
                    elif case != 'expired':
                        release.set()
                    if case in ('bounds', 'other-database', 'exception'):
                        receipt.result(timeout=2)
                    if case == 'exception':
                        # The wrapper must propagate a drain exception and restore its patch.
                        with patch.object(writer_cpu, 'sample_writer', side_effect=RuntimeError('Synthetic sample failure')):
                            try:
                                writer.drain(time.monotonic() + 2)
                            except RuntimeError as error:
                                assert str(error) == 'Synthetic sample failure'  # Expected control exception.
                            else:
                                raise AssertionError('Observer swallowed a sampling exception')
                    else:
                        result = writer.drain(time.monotonic() + (-.01 if case == 'expired' else 2))
                        assert result is (case not in ('failed', 'expired'))
                        if case == 'bounds':
                            for _index in range(4):
                                assert writer.drain(time.monotonic() + 2)
                    assert not path.exists(), 'Summary I/O ran during a drain'
                finally:
                    release.set()
                    if timer is not None:
                        timer.join(2)
                        assert not timer.is_alive()
                    if case == 'failed':
                        with writer.condition:
                            writer.stopping = True
                            writer.condition.notify_all()
                        writer.thread.join(2)
                    else:
                        assert writer.finish(time.monotonic() + 2)
                    assert not writer.thread.is_alive()
            assert ArchiveWriter.drain is original
            record = json.loads(path.read_text())
            if case == 'other-database':
                assert record['returned_drains'] == 0 and record['drains'] == []
            elif case != 'exception':
                sample = record['drains'][0]
                assert sample['returned'] is (case not in ('failed', 'expired'))
                assert sample['cpu_ns'] is not None
                assert sample['scheduler_delta']['unavailable'] is None
                assert sample['scheduler_delta']['runqueue_wait_ns'] >= 0
                assert sample['entry']['ended_offset_ns'] <= sample['end']['started_offset_ns']
                assert sample['sampling_excess_ns'] == sample['sample_span_ns'] - sample['elapsed_ns']
                assert sample['sample_span_ns'] == sample['end']['ended_offset_ns'] - sample['entry']['started_offset_ns']
                assert sample['committed_at_return'] >= sample['committed_at_entry']
                assert abs(sample['budget_at_entry_ms'] - sample['remaining_at_return_ms']
                           - sample['elapsed_ns'] / 1e6) < .001
                if case == 'busy':
                    assert sample['cpu_ns'] >= 40_000_000, sample
                    assert sample['scheduler_delta']['runtime_ns'] >= 40_000_000, sample
                if case == 'blocked':
                    assert sample['elapsed_ns'] >= 40_000_000, sample
                    assert sample['cpu_ns'] <= 20_000_000, sample
                    assert sample['scheduler_delta']['runtime_ns'] <= 20_000_000, sample
                if case == 'expired':
                    assert sample['budget_at_entry_ms'] < 0
                if case == 'bounds':
                    assert len(record['drains']) == writer_cpu.DRAIN_SAMPLES
                    assert record['returned_drains'] == 6
            return dict(case=case, passed=True, summary=record)
        finally:
            assert ArchiveWriter.drain is original


def counter_controls():
    """Missing counters and recycled tasks must never produce invented CPU costs."""
    thread = SimpleNamespace(native_id=None)
    assert writer_cpu.sample_writer(thread)['unavailable'] == 'thread-not-started'
    thread.native_id = threading.get_native_id()
    with patch.object(Path, 'read_text', side_effect=FileNotFoundError(2, 'Synthetic missing task')):
        missing = writer_cpu.sample_writer(thread)
    assert missing['counters'] is None and missing['unavailable'] == 'proc-errno-2'
    current = writer_cpu.sample_writer(thread)
    assert current['counters'] is not None
    assert writer_cpu.cpu_delta(missing, current)['cpu_ns'] is None
    changed = dict(current, counters=dict(current['counters'], start_ticks=-1))
    assert writer_cpu.cpu_delta(current, changed)['unavailable'] == 'thread-replaced'
    fields = ['0'] * 20
    fields[11], fields[12], fields[19] = '7', '3', '123'
    with patch.object(Path, 'read_text', side_effect=[
            '42 (synthetic ) name) ' + ' '.join(fields), '70000000 3000000 12']):
        parsed = writer_cpu.sample_writer(thread)
    assert parsed['counters'] == dict(user_ticks=7, system_ticks=3, start_ticks=123)
    return ['unstarted-thread', 'missing-task', 'live-task', 'missing-delta', 'recycled-task', 'comm-parentheses']


def scheduler_controls():
    """Never turn missing, invalid, decreasing, or recycled counters into zero waits."""
    thread = SimpleNamespace(native_id=threading.get_native_id())
    fields = ['0'] * 20
    fields[19] = '123'
    stat = '42 (synthetic task) ' + ' '.join(fields)
    def sample(raw):
        with patch.object(Path, 'read_text', side_effect=[stat, raw]):
            return writer_cpu.sample_writer(thread)
    before, after = sample('100 200 3'), sample('150 280 5')
    assert writer_cpu.scheduler_delta(before, after) == dict(
        runtime_ns=50, runqueue_wait_ns=80, timeslices=2, unavailable=None)
    checks = ['scheduler-delta']
    for raw in ('0 0', '0 0 0 0', '-1 0 0', '1.5 0 0', 'x 0 0', '١ 0 0'):
        value = sample(raw)
        assert value['scheduler'] is None and value['scheduler_unavailable'] == 'invalid-schedstat'
        assert value['counters'] is not None
        checks.append('reject-' + repr(raw))
    missing = sample(FileNotFoundError(2, 'Synthetic missing scheduler counters'))
    assert missing['scheduler_unavailable'] == 'proc-errno-2'
    assert writer_cpu.cpu_delta(before, missing)['cpu_ns'] == 0
    assert writer_cpu.scheduler_delta(before, missing)['unavailable'] == 'scheduler-counter-unavailable'
    checks.append('missing-scheduler-preserves-cpu')
    absent = dict(before, counters=None)
    assert writer_cpu.scheduler_delta(absent, after)['unavailable'] == 'boundary-counter-unavailable'
    checks.append('missing-task-rejects-scheduler')
    replaced = dict(after, counters=dict(after['counters'], start_ticks=456))
    assert writer_cpu.scheduler_delta(before, replaced)['unavailable'] == 'thread-replaced'
    checks.append('recycled-task-rejects-scheduler')
    for name in before['scheduler']:
        decreased = dict(after, scheduler=dict(after['scheduler'], **{name: 0}))
        assert writer_cpu.scheduler_delta(before, decreased)['unavailable'] == 'scheduler-counter-decreased'
        checks.append('decreased-' + name)
    unstarted = writer_cpu.sample_writer(SimpleNamespace(native_id=None))
    assert unstarted['scheduler'] is None and unstarted['scheduler_unavailable'] == 'thread-not-started'
    checks.append('unstarted-scheduler')
    zero = sample('0 0 0')
    assert writer_cpu.scheduler_delta(zero, zero) == dict(
        runtime_ns=0, runqueue_wait_ns=0, timeslices=0, unavailable=None)
    checks.append('zero-delta-is-not-missing')
    return checks


def contention_control():
    """Completed runqueue waits must advance under controlled same-CPU contention."""
    # Separate processes avoid attributing Python's interpreter lock to the runqueue.
    program = '''
import json, os, sys, threading, time
sys.path.insert(0, sys.argv[1])
from writer_cpu import sample_writer, scheduler_delta
os.sched_setaffinity(0, {int(sys.argv[2])})
print('ready', flush=True)
sys.stdin.readline()
thread = type('Thread', (), {'native_id': threading.get_native_id()})()
before = sample_writer(thread)
started = time.monotonic_ns()
deadline = time.thread_time_ns() + 250_000_000
while time.thread_time_ns() < deadline:
    pass
after = sample_writer(thread)
print(json.dumps(dict(elapsed_ns=time.monotonic_ns() - started,
                     delta=scheduler_delta(before, after))), flush=True)
'''
    cpu = min(os.sched_getaffinity(0))
    processes = []
    try:
        for _index in range(2):
            processes.append(subprocess.Popen(
                [sys.executable, '-c', program, str(Path(__file__).resolve().parent), str(cpu)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        for process in processes:
            assert select.select([process.stdout], [], [], 5)[0], 'Contention child did not become ready'
            assert process.stdout.readline().strip() == 'ready'
        for process in processes:
            process.stdin.write('start\n')
            process.stdin.flush()
        results = []
        for process in processes:
            output, error = process.communicate(timeout=5)
            assert process.returncode == 0, error
            result = json.loads(output)
            delta = result['delta']
            assert delta['unavailable'] is None, result
            assert delta['runtime_ns'] >= 200_000_000, result
            assert delta['runqueue_wait_ns'] >= 20_000_000, result
            assert delta['timeslices'] > 1, result
            results.append(result)
        return dict(passed=True, same_cpu=True, processes=results,
                    sched_schedstats=Path('/proc/sys/kernel/sched_schedstats').read_text(encoding='utf-8').strip())
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)


def forwarding_controls():
    """Keep CPU mode separate and carry its flag through parent and child dispatch."""
    path = ROOT / 'specs/session-presentation-verification/geometry/range/pty_probe.py'
    spec = importlib.util.spec_from_file_location('writer_cpu_pty_control', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    checks = []
    class Forwarded(Exception):
        pass
    def execve(_program, arguments, _environment):
        assert arguments[-1] == '--observe-writer-cpu'
        assert '--observe-writer-costs' not in arguments and '--observe-writer' not in arguments
        raise Forwarded()
    with tempfile.TemporaryDirectory() as directory, patch.object(module, 'limits'), (
            patch.object(module.pty, 'fork', return_value=(0, 0))), (
            patch.object(module.fcntl, 'ioctl')), patch.object(module.os, 'execve', execve):
        try:
            module.parent(Path(directory) / 'forwarding', '160x48-1', observe_cpu=True)
        except Forwarded:
            checks.append('parent-exec-forwarding')  # Expected intercepted exec.
        else:
            raise AssertionError('Parent did not forward CPU mode')
    entry = ast.Module(body=[ast.parse(path.read_text()).body[-1]], type_ignores=[])
    for args, target in ((['--child', 'synthetic-output', '1', '--observe-writer-cpu'], 'child'),
                         (['synthetic-output', '160x48-1', '--observe-writer-cpu'], 'parent')):
        with patch.object(sys, 'argv', [str(path), *args]), patch.object(module, target) as called:
            exec(compile(entry, str(path), 'exec'), dict(vars(module), __name__='__main__'))
            assert called.call_args.args[-3:] == (False, False, True)
            checks.append(target + '-cli')
    for writer, costs in ((True, False), (False, True), (True, True)):
        try:
            module.parent(Path('synthetic-output'), observe_writer=writer,
                          observe_costs=costs, observe_cpu=True)
        except ValueError:
            checks.append('reject-mixed-' + str((writer, costs)))  # Expected mode rejection before a PTY starts.
        else:
            raise AssertionError('CPU mode admitted per-operation or stack hooks')
    return checks


def durable_control():
    """Real SQLite receipts remain durable while only drain is patched."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        db, store = make_store(root)
        connection, lock, execute = db._conn, db._lock, db._execute_write
        try:
            with writer_cpu.observe_writer_cpu(db, root / 'cpu.json'):
                assert db._conn is connection and db._lock is lock and db._execute_write == execute
                writer = ArchiveWriter(store, 'synthetic-capture')
                try:
                    receipts = [writer.submit([]) for _index in range(16)]
                    assert writer.drain(time.monotonic() + 2)
                    assert [receipt.result(timeout=0)['commit_seq'] for receipt in receipts] == list(range(1, 17))
                finally:
                    assert writer.finish(time.monotonic() + 2)
            return dict(passed=True, receipts=len(receipts))
        finally:
            db.close()


def exceptional_context_control():
    """Context failure must restore the drain method and retain its summary."""
    original = ArchiveWriter.drain
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'cpu.json'
        try:
            with writer_cpu.observe_writer_cpu(object(), path):
                raise RuntimeError('Synthetic context failure')
        except RuntimeError as error:
            assert str(error) == 'Synthetic context failure'  # Expected context exception.
        else:
            raise AssertionError('Observer swallowed the context exception')
        assert ArchiveWriter.drain is original
        assert json.loads(path.read_text())['returned_drains'] == 0
    return dict(passed=True)


def main():
    output = Path(sys.argv[1])
    resources, boundary = limits()
    sources = ['hermes_cli/tui/services/transcript.py', 'tests/tui/test_transcript_store.py',
               'specs/session-presentation-verification/geometry/range/pty_probe.py',
               *(f'specs/session-presentation-verification/integration/{name}.py'
                 for name in ('writer_cpu', 'writer_cpu_verify', 'writer_costs_verify'))]
    def hashes():
        return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}
    record = dict(started_at=timestamp(), resources=resources, source_hashes=hashes(),
                  revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip())
    record.update(writers=[writer_control(case) for case in
                           ('busy', 'blocked', 'failed', 'expired', 'bounds', 'other-database', 'exception')],
                  counters=counter_controls(), forwarding=forwarding_controls(), durable=durable_control(),
                  scheduler=scheduler_controls(), contention=contention_control(),
                  exceptional_context=exceptional_context_control(),
                  ended_at=timestamp(), source_hashes_after=hashes(),
                  memory_events=(boundary / 'memory.events').read_text())
    assert record['source_hashes'] == record['source_hashes_after']
    output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(passed=True, writers=len(record['writers']), counters=len(record['counters']),
                         scheduler=len(record['scheduler']), contention=record['contention'],
                         forwarding=len(record['forwarding']), durable=record['durable'])))


if __name__ == '__main__':
    main()
