"""Compare isolated writer blocking without repeating native acceptance."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import shutil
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
from writer_cpu import sample_writer, scheduler_delta
from writer_replay import workload, seed_range_archive, make_store, canonical_json, ArchiveWriter

SYSCALLS = ('futex', 'pread64', 'pwrite64', 'fdatasync', 'fsync')
LOAD_SECONDS = 1


def trace_totals(path):
    """Reject incomplete traces instead of treating omitted calls as zero cost."""
    totals = defaultdict(lambda: dict(calls=0, elapsed_ns=0, maximum_ns=0))
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.startswith(('--- ', '+++ ')):
            continue  # Signal and exit notices carry no syscall duration.
        match = re.fullmatch(r'(\w+)\(.*\)\s+=.*<([0-9]+\.[0-9]+)>', line)
        assert match is not None, 'Unparsed writer syscall; attribution is incomplete'
        name, duration = match.groups()
        assert name in SYSCALLS
        seconds, fraction = duration.split('.')
        elapsed = int(seconds) * 1_000_000_000 + int(fraction.ljust(9, '0'))
        row = totals[name]
        row['calls'] += 1
        row['elapsed_ns'] += elapsed
        row['maximum_ns'] = max(row['maximum_ns'], elapsed)
    assert totals, 'Writer trace is empty'
    return dict(totals)


def child(payload_path, mode, output):
    """Keep receipts, bytes, deadlines, and writer cleanup observable in each case."""
    payload = json.loads(payload_path.read_text(encoding='utf-8'))
    operations, capture, source, text = payload
    worker = {}
    writer = None
    result = dict(mode=mode, passed=False, stage='setup', worker=worker,
                  operations=len(operations), contiguous_receipts=None,
                  complete_source=None)
    original = ArchiveWriter._run

    def run(writer):
        worker['native_id'] = threading.get_native_id()
        started = time.thread_time_ns()
        try:
            return original(writer)
        finally:
            worker['cpu_ns'] = time.thread_time_ns() - started

    def compete():
        deadline = time.monotonic() + LOAD_SECONDS
        while time.monotonic() < deadline:
            pass

    # A separate interpreter supplies CPU load without sharing this interpreter lock.
    code = ('import sys,time; print("ready",flush=True); sys.stdin.readline(); '
            f'end=time.monotonic()+{LOAD_SECONDS}\n'
            'while time.monotonic()<end: pass\n')
    try:
        with tempfile.TemporaryDirectory() as directory:
            db, store = make_store(Path(directory))
            try:
                seed_range_archive(store, 160)
                store.open_capture(capture)
                result['pragmas'] = {name: db._conn.execute('PRAGMA ' + name).fetchone()[0]
                                     for name in ('journal_mode', 'synchronous', 'wal_autocheckpoint')}
                with patch.object(ArchiveWriter, '_run', run):
                    writer = ArchiveWriter(store, capture)
                    competitor = None
                    try:
                        receipts = [writer.submit(records) for records in operations]
                        if mode == 'process':
                            competitor = subprocess.Popen([sys.executable, '-c', code],
                                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                          text=True)
                            import select
                            assert select.select([competitor.stdout], [], [], 5)[0], 'Competitor did not start'
                            assert competitor.stdout.readline().strip() == 'ready'
                        result['stage'] = 'initial-drain'
                        with writer.condition:
                            before = sample_writer(writer.thread)
                            pending = len(writer.pending)
                            if mode == 'thread':
                                competitor = threading.Thread(target=compete, name='synthetic-cpu')
                                competitor.start()
                            elif mode == 'process':
                                competitor.stdin.write('start\n')
                                competitor.stdin.flush()
                            started = time.monotonic_ns()
                            drained = writer.drain(time.monotonic() + 5)
                            elapsed = time.monotonic_ns() - started
                            after = sample_writer(writer.thread)
                            remaining = len(writer.pending)
                        result.update(drain_returned=drained, drain_elapsed_ns=elapsed,
                                      pending_at_entry=pending, pending_at_return=remaining,
                                      scheduler_delta=scheduler_delta(before, after))
                        if isinstance(competitor, threading.Thread):
                            competitor.join(5)
                            assert not competitor.is_alive(), 'Competitor thread did not stop'
                        elif competitor is not None:
                            assert competitor.wait(timeout=5) == 0
                        result['stage'] = 'cleanup-drain'
                        result['cleanup_returned'] = writer.drain(time.monotonic() + 5)
                        with writer.condition:
                            result['cleanup_state'] = dict(pending=len(writer.pending),
                                                           committed_operation=writer.committed_operation,
                                                           failed=writer.failed)
                        assert result['cleanup_returned'], 'Cleanup drain failed'
                        result['stage'] = 'receipt-check'
                        committed = [receipt.result(timeout=0)['commit_seq'] for receipt in receipts]
                        assert committed == list(range(committed[0], committed[0] + len(operations)))
                        result['contiguous_receipts'] = True
                        result['stage'] = 'source-check'
                        actual = store.read_source(source, 0, len(text.encode()) + 1)
                        assert ''.join(row['text'] for row in actual.records) == text
                        result.update(complete_source=True, source_bytes=len(text.encode()))
                        assert not writer.failed
                    finally:
                        if isinstance(competitor, subprocess.Popen):
                            if competitor.poll() is None:
                                competitor.terminate()
                            competitor.communicate(timeout=5)
                        elif competitor is not None:
                            competitor.join(5)
                            assert not competitor.is_alive()
                        if sys.exc_info()[0] is None:
                            result['stage'] = 'finish'
                        result['finish_returned'] = writer.finish(time.monotonic() + 5)
                        assert result['finish_returned'], 'Writer did not stop'
            finally:
                db.close()
        result.update(passed=True, stage='complete')
    except BaseException as error:
        result['failure_type'] = type(error).__name__
        raise
    finally:
        if writer is not None:
            with writer.condition:
                result['final_state'] = dict(pending=len(writer.pending),
                                             committed_operation=writer.committed_operation,
                                             failed=writer.failed, alive=writer.thread.is_alive())
        temporary = output.with_suffix('.tmp')
        temporary.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        temporary.replace(output)


def main(output):
    resources, boundary = limits()
    raw_root = output.with_suffix('.raw')
    raw_root.mkdir(exist_ok=False)
    sources = ('hermes_state.py', 'hermes_cli/tui/services/transcript.py',
               'hermes_cli/tui/transcript/store.py', 'tests/tui/test_transcript_store.py',
               'tests/tui/test_transcript_geometry.py',
               'specs/session-presentation-verification/rendering/run.py',
               'specs/session-presentation-verification/integration/writer_replay.py',
               'specs/session-presentation-verification/integration/writer_cpu.py',
               str(Path(__file__).resolve().relative_to(ROOT)))

    def hashes():
        return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}

    record = dict(started_at=timestamp(), revision=subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], text=True).strip(), resources=resources,
        source_hashes=hashes(), runs=[], load_seconds=LOAD_SECONDS,
        memory_events_before=(boundary / 'memory.events').read_text(encoding='utf-8'))
    try:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db, store = make_store(root)
            try:
                payload = workload(store)
            finally:
                db.close()
            frozen = canonical_json(payload)
            payload_path = root / 'payload.json'
            payload_path.write_text(frozen, encoding='utf-8')
            record['workload_sha256'] = hashlib.sha256(frozen.encode()).hexdigest()
            tracer = shutil.which('strace')
            assert tracer is not None, 'strace is required for the isolated trace'
            record['strace_version'] = subprocess.check_output([tracer, '--version'], text=True).splitlines()[0]
            for traced, mode in ((False, 'idle'), (False, 'thread'), (False, 'process'),
                                 (True, 'idle'), (True, 'thread'), (True, 'process')):
                case = root / f'{mode}-{traced}.json'
                command = [sys.executable, str(Path(__file__).resolve()), '--child',
                           str(payload_path), mode, str(case)]
                prefix = raw_root / f'{mode}-trace'
                if traced:
                    command = [tracer, '-ff', '-qq', '-T', '-e', 'trace=' + ','.join(SYSCALLS),
                               '-e', 'raw=pread64,pwrite64', '-o', str(prefix), *command]
                completed = subprocess.run(command, check=False, timeout=40)
                result = (json.loads(case.read_text(encoding='utf-8')) if case.exists()
                          else dict(mode=mode, passed=False, result_unavailable='child-result-missing'))
                result.update(traced=traced, child_exit_code=completed.returncode)
                record['runs'].append(result)
                output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
                completed.check_returncode()
                assert result['passed'], 'Child result failed despite exit 0'
                if traced:
                    trace = prefix.with_name(prefix.name + '.' + str(result['worker']['native_id']))
                    result['writer_syscalls'] = trace_totals(trace)
                    result['trace_sha256'] = hashlib.sha256(trace.read_bytes()).hexdigest()
                output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
                assert payload_path.read_text(encoding='utf-8') == frozen
                print(f'{mode}, traced={traced}: drain={result["drain_returned"]}, '
                      f'{result["drain_elapsed_ns"] / 1e6:.3f} ms', flush=True)
            assert all(run['pragmas'] == record['runs'][0]['pragmas'] for run in record['runs'])
            record['passed'] = True
    except BaseException:
        record['passed'] = False
        raise
    finally:
        record.update(ended_at=timestamp(), source_hashes_after=hashes(),
                      memory_events_after=(boundary / 'memory.events').read_text(encoding='utf-8'))
        output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    assert record['source_hashes'] == record['source_hashes_after']
    assert all(int(line.split()[1]) == 0 for line in record['memory_events_after'].splitlines())


if __name__ == '__main__':
    if sys.argv[1] == '--child':
        child(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    else:
        main(Path(sys.argv[1]))
