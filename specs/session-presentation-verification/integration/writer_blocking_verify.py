"""Verify failure retention without repeating native or stack-traced runs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'specs/session-presentation-verification/rendering'),
                str(Path(__file__).resolve().parent)]

from run import limits, timestamp
import writer_blocking as blocking


def child_control(case):
    """Failed drains must retain identity and partial checks without hiding errors."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        db, store = blocking.make_store(root)
        try:
            payload = list(blocking.workload(store))
        finally:
            db.close()
        # The admitted chunk retains complete text; sixteen operations bound these controls.
        payload[0] = payload[0][:16]
        payload_path, output = root / 'payload.json', root / 'result.json'
        payload_path.write_text(blocking.canonical_json(payload), encoding='utf-8')
        original_drain, original_finish = blocking.ArchiveWriter.drain, blocking.ArchiveWriter.finish
        calls = 0

        def drain(writer, deadline):
            nonlocal calls
            calls += 1
            if case == 'initial-error' and calls == 1:
                raise RuntimeError('Synthetic private error text')
            if calls == (1 if case == 'initial-false' else 2 if case == 'cleanup-false' else -1):
                return False
            return original_drain(writer, deadline)

        def finish(writer, deadline):
            complete = original_finish(writer, deadline)
            return False if case == 'finish-false' else complete

        raised = None
        with patch.object(blocking.ArchiveWriter, 'drain', drain), \
                patch.object(blocking.ArchiveWriter, 'finish', finish):
            try:
                blocking.child(payload_path, 'idle', output)
            except (AssertionError, RuntimeError) as error:
                raised = type(error).__name__  # These injected errors must escape the child.
        assert blocking.ArchiveWriter.drain is original_drain
        assert blocking.ArchiveWriter.finish is original_finish
        assert output.exists(), 'Failure result disappeared'
        assert not output.with_suffix('.tmp').exists(), 'Partial result remained'
        body = output.read_text(encoding='utf-8')
        assert 'Synthetic private error text' not in body
        result = json.loads(body)
        assert result['worker']['native_id'] > 0 and result['worker']['cpu_ns'] > 0
        assert not result['final_state']['alive']
        assert not result['final_state']['failed'] and result['final_state']['pending'] == 0
        if case in ('success', 'initial-false'):
            assert raised is None and result['passed']
            assert result['drain_returned'] is (case == 'success')
            assert result['contiguous_receipts'] and result['complete_source']
            assert result['cleanup_returned'] and result['finish_returned']
        else:
            assert not result['passed'] and result['failure_type'] == raised
            expected = {'cleanup-false': 'cleanup-drain', 'initial-error': 'initial-drain',
                        'finish-false': 'finish'}
            assert result['stage'] == expected[case]
            if case == 'cleanup-false':
                assert not result['cleanup_returned']
                assert result['contiguous_receipts'] is None and result['complete_source'] is None
            elif case == 'finish-false':
                assert not result['finish_returned']
                assert result['contiguous_receipts'] and result['complete_source']
            else:
                assert result['contiguous_receipts'] is None and result['complete_source'] is None
        return dict(case=case, passed=True, result=result)


def parent_control(case):
    """A failed child must enter the parent record before its exit error propagates."""
    original = subprocess.run
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / 'parent.json'

        def run(command, **kwargs):
            if '--child' not in command:
                return original(command, **kwargs)
            if case == 'retained-result':
                Path(command[-1]).write_text(json.dumps(dict(mode='idle', passed=False,
                    stage='cleanup-drain', failure_type='AssertionError',
                    worker=dict(native_id=123), cleanup_state=dict(pending=7))), encoding='utf-8')
            return subprocess.CompletedProcess(command, 7)

        with patch.object(blocking.subprocess, 'run', run):
            try:
                blocking.main(output)
            except subprocess.CalledProcessError as error:
                assert error.returncode == 7  # The parent must preserve the failed child status.
            else:
                raise AssertionError('Parent swallowed a failed child exit')
        record = json.loads(output.read_text(encoding='utf-8'))
        assert not record['passed'] and len(record['runs']) == 1
        child = record['runs'][0]
        assert child['child_exit_code'] == 7
        if case == 'retained-result':
            assert child['worker']['native_id'] == 123 and child['cleanup_state']['pending'] == 7
        else:
            assert child['result_unavailable'] == 'child-result-missing' and not child['passed']
        return dict(case=case, passed=True, child_result=child)


def main(output):
    resources, boundary = limits()
    sources = ('hermes_state.py', 'hermes_cli/tui/services/transcript.py',
               'hermes_cli/tui/transcript/store.py', 'tests/tui/test_transcript_store.py',
               'tests/tui/test_transcript_geometry.py',
               'specs/session-presentation-verification/integration/writer_replay.py',
               'specs/session-presentation-verification/integration/writer_cpu.py',
               'specs/session-presentation-verification/integration/writer_blocking.py',
               str(Path(__file__).resolve().relative_to(ROOT)))

    def hashes():
        return {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in sources}

    record = dict(started_at=timestamp(), resources=resources, source_hashes=hashes(), checks=[],
                  revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip())
    try:
        for case in ('success', 'initial-false', 'cleanup-false', 'initial-error', 'finish-false'):
            record['checks'].append(child_control(case))
        for case in ('retained-result', 'missing-result'):
            record['checks'].append(parent_control(case))
        record['passed'] = True
    except BaseException:
        record['passed'] = False
        raise
    finally:
        record.update(ended_at=timestamp(), source_hashes_after=hashes(),
                      memory_events=(boundary / 'memory.events').read_text(encoding='utf-8'))
        output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    assert record['source_hashes'] == record['source_hashes_after']
    assert all(int(line.split()[1]) == 0 for line in record['memory_events'].splitlines())
    print(json.dumps(dict(passed=True, controls=len(record['checks']))))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
