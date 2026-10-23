"""Verify bounded writer lock stacks without a full traced replay."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'specs/session-presentation-verification/rendering'),
                str(Path(__file__).resolve().parent)]

from run import limits, timestamp
import writer_blocking as blocking

SYSCALL_LIMIT = 256
FRAME_LIMIT = 12


def stack_counts(body, *, observer_detached=False):
    """Reject unknown trace lines so missing stacks cannot become lock evidence."""
    counts = Counter()
    call = None
    gil = False

    def finish():
        if call is not None:
            counts['calls'] += 1
            counts['complete' if call else 'incomplete'] += 1
            if gil:
                counts['take_gil_calls'] += 1

    lines = body.splitlines()
    for index, line in enumerate(lines):
        if line.startswith(('--- ', '+++ ')):
            continue  # Signal and exit notices are not syscall stacks.
        if line == ' > too many stack frames':
            assert call is not None, 'Truncation without syscall'
            counts['truncated_stacks'] += 1
            continue
        if line.startswith(' > '):
            assert call is not None, 'Stack without syscall'
            assert re.fullmatch(r' > .+\(.+\) \[0x[0-9a-f]+\]', line), 'Unknown frame format'
            counts['frames'] += 1
            gil = gil or '(take_gil+' in line
            continue
        if line.startswith(' >'):
            raise AssertionError('Truncated stack frame')
        finish()
        assert line.startswith(('futex(', '<... futex resumed>')), 'Unknown trace line'
        call = bool(re.search(r'= .*<[0-9]+\.[0-9]+>$', line))
        detached_tail = (observer_detached and index == len(lines) - 1
                         and not body.endswith('\n') and line.startswith('futex(')
                         and '=' not in line and not line.endswith(')'))
        assert call or '<unfinished ...>' in line or '<detached ...>' in line or detached_tail, 'Unknown syscall result'
        if detached_tail:
            counts['unterminated_detach'] += 1
        gil = False
    finish()
    return dict(counts)


def parser_controls():
    """Lock attribution requires an exact symbol and a syscall-owned stack."""
    call = 'futex(0x123, FUTEX_WAIT_PRIVATE, 0, NULL) = 0 <0.001000>\n'
    frame = ' > /synthetic/python(take_gil+0x12) [0x123]\n'
    other = ' > /synthetic/python(not_take_gil+0x12) [0x123]\n'
    assert stack_counts(call + frame) == dict(calls=1, complete=1, take_gil_calls=1, frames=1)
    assert stack_counts(call + other).get('take_gil_calls', 0) == 0
    assert stack_counts(call + ' > too many stack frames\n')['truncated_stacks'] == 1
    assert stack_counts('futex(0x123, FUTEX_WAIT_PRIVATE, 0, NULL <detached ...>\n')['incomplete'] == 1
    tail = 'futex(0x123, FUTEX_WAIT_PRIVATE, 0, NULL'
    assert stack_counts(tail, observer_detached=True) == dict(calls=1, incomplete=1, unterminated_detach=1)
    for body in (frame, call + ' > broken\n', 'private unknown line\n', tail):
        try:
            stack_counts(body)
        except AssertionError:
            continue  # Each malformed synthetic trace must fail closed.
        raise AssertionError('Malformed trace accepted')
    try:
        stack_counts(tail + '\n' + call, observer_detached=True)
    except AssertionError:
        pass  # Only an unterminated final record is a known detach boundary.
    else:
        raise AssertionError('Nonfinal truncated syscall accepted')
    return 10


def main(output, *, full=False):
    resources, boundary = limits()
    sources = ('hermes_state.py', 'hermes_cli/tui/services/transcript.py',
               'hermes_cli/tui/transcript/store.py', 'tests/tui/test_transcript_store.py',
               'tests/tui/test_transcript_geometry.py',
               'specs/session-presentation-verification/integration/writer_replay.py',
               'specs/session-presentation-verification/integration/writer_blocking.py',
               str(Path(__file__).resolve().relative_to(ROOT)))

    def hashes():
        return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}

    record = dict(started_at=timestamp(), resources=resources, source_hashes=hashes(),
                  revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                  syscall_limit=SYSCALL_LIMIT, frame_limit=FRAME_LIMIT, runs=[],
                  memory_events_before=(boundary / 'memory.events').read_text(encoding='utf-8'))
    raw = output.with_suffix('.raw')
    raw.mkdir(exist_ok=False)
    try:
        record['parser_controls'] = parser_controls()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db, store = blocking.make_store(root)
            try:
                payload = list(blocking.workload(store))
            finally:
                db.close()
            if not full:
                payload[0] = payload[0][:16]
            record['operations'] = len(payload[0])
            frozen = blocking.canonical_json(payload)
            payload_path = root / 'payload.json'
            payload_path.write_text(frozen, encoding='utf-8')
            record['workload_sha256'] = hashlib.sha256(frozen.encode()).hexdigest()
            tracer = shutil.which('strace')
            assert tracer is not None
            record['strace_version'] = subprocess.check_output([tracer, '--version'], text=True).splitlines()[0]
            started = time.monotonic()
            control = subprocess.run([tracer, '-D', '-qq', '--syscall-limit=1', '-e', 'trace=futex',
                                      '-o', str(raw / 'exit-control'), sys.executable, '-c',
                                      'import time,sys; time.sleep(0.2); sys.exit(7)'],
                                     timeout=5, check=False)
            elapsed = time.monotonic() - started
            assert control.returncode == 7 and elapsed >= 0.2, 'Tracer exit replaced child status'
            record['child_exit_control'] = dict(exit_code=control.returncode, elapsed_seconds=elapsed)
            for traced in (False, True):
                result_path = root / f'{traced}.json'
                command = [sys.executable, str(Path(blocking.__file__)), '--child',
                           str(payload_path), 'thread', str(result_path)]
                if traced:
                    # Keep the Python child as our child after the tracer detaches.
                    command = [tracer, '-D', '-ff', '-qq', '-T', '-k',
                               f'--stack-trace-frame-limit={FRAME_LIMIT}',
                               f'--syscall-limit={SYSCALL_LIMIT}', '-e', 'trace=futex',
                               '-o', str(raw / 'trace'), *command]
                completed = subprocess.run(command, timeout=30, check=False)
                result = (json.loads(result_path.read_text(encoding='utf-8')) if result_path.exists()
                          else dict(passed=False, result_unavailable='child-result-missing'))
                result.update(traced=traced, child_exit_code=completed.returncode)
                record['runs'].append(result)
                output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
                completed.check_returncode()
                assert result['passed'] and result['contiguous_receipts'] and result['complete_source']
                assert result['cleanup_returned'] and result['finish_returned']
                assert not result['final_state']['alive']
                assert payload_path.read_text(encoding='utf-8') == frozen
                if traced:
                    traces = []
                    for path in sorted(raw.glob('trace.*')):
                        counts = stack_counts(path.read_text(encoding='utf-8'))
                        traces.append(dict(native_id=int(path.suffix[1:]), counts=counts,
                                           sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                           bytes=path.stat().st_size))
                    record['traces'] = traces
                    assert sum(row['counts'].get('complete', 0) for row in traces) <= SYSCALL_LIMIT
                    writer = [row for row in traces if row['native_id'] == result['worker']['native_id']]
                    assert len(writer) == 1, 'Writer trace missing before cap'
                    record['writer_stack_counts'] = writer[0]['counts']
                    assert writer[0]['counts'].get('take_gil_calls', 0) > 0, 'No writer interpreter-lock stack'
                print(f'traced={traced}: complete bytes and receipts, child exit 0', flush=True)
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
    main(Path(sys.argv[1]), full='--full' in sys.argv[2:])
