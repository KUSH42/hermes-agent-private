"""Record failed archive drains without retaining output, identifiers, or locals."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading
import time
import traceback
from unittest.mock import patch


def observe(original, emit):
    """Keep the writer condition locked from the drain return through the snapshot."""
    def drain(writer, deadline):
        started = time.monotonic()
        # Condition's default RLock releases every level during wait().
        with writer.condition:
            result = original(writer, deadline)
            if result:
                return result
            returned = time.monotonic()
            pending = writer.pending
            state = dict(operation=writer.operation,
                         committed_operation=writer.committed_operation,
                         pending_count=len(pending), pending_bytes=writer.pending_bytes,
                         head_operation=pending[0][0] if pending else None,
                         head_bytes=pending[0][2] if pending else None,
                         head_receipt_done=pending[0][3].done() if pending else None,
                         failed=writer.failed, accepting=writer.accepting,
                         stopping=writer.stopping, thread_alive=writer.thread.is_alive(),
                         database_lock_locked=writer.store.db._lock.locked())
            frames = sys._current_frames()
            stacks = [dict(role='writer' if ident == writer.thread.ident else
                           'observer' if ident == threading.get_ident() else 'other',
                           frames=[dict(file=Path(frame.f_code.co_filename).name,
                                        function=frame.f_code.co_name, line=line)
                                   for frame, line in traceback.walk_stack(stack)])
                      for ident, stack in frames.items()]
            del frames
        # File I/O runs after releasing the condition. Stack samples are sequential.
        emit(dict(at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                  budget_at_entry_ms=(deadline - started) * 1000,
                  elapsed_ms=(returned - started) * 1000,
                  remaining_at_return_ms=(deadline - returned) * 1000,
                  state=state, stacks=stacks))
        return result
    return drain


@contextmanager
def observe_writer_failures(path):
    """Patch only the diagnostic process; a successful drain writes no artifact."""
    from hermes_cli.tui.services.transcript import ArchiveWriter

    def emit(value):
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
        temporary.replace(path)

    with patch.object(ArchiveWriter, 'drain', observe(ArchiveWriter.drain, emit)):
        yield


def self_check():
    """Prove return preservation and failure snapshots with real controlled writers."""
    from types import SimpleNamespace
    from hermes_cli.tui.services.transcript import ArchiveWriter
    from hermes_cli.tui.transcript.policy import POLICY

    results = []
    for case in ('success', 'held-write', 'failed-write', 'held-callback',
                 'expired-entry', 'database-lock'):
        entered, release, failed = threading.Event(), threading.Event(), threading.Event()
        snapshots = []
        database_lock = threading.Lock()
        if case == 'database-lock':
            database_lock.acquire()

        def append(_capture, operation, _records):
            if case == 'failed-write':
                raise RuntimeError('Synthetic write failure')
            if case in ('held-write', 'expired-entry'):
                entered.set()
                assert release.wait(2), 'Controlled writer release missing'
            if case == 'database-lock':
                entered.set()
                with database_lock:
                    return dict(commit_seq=operation)
            return dict(commit_seq=operation)

        def committed():
            if case == 'held-callback':
                entered.set()
                assert release.wait(2), 'Controlled callback release missing'

        store = SimpleNamespace(policy=POLICY, session_id='synthetic-session',
                                db=SimpleNamespace(_lock=database_lock),
                                append_batch=append, close_capture=lambda *_args: None)
        writer = ArchiveWriter(store, 'synthetic-capture', failed.set, committed)
        try:
            receipt = writer.submit([])
            if case in ('held-write', 'held-callback', 'expired-entry', 'database-lock'):
                assert entered.wait(2), 'Controlled writer did not reach the held boundary'
            if case == 'held-callback':
                writer.submit([])
            if case == 'failed-write':
                assert failed.wait(2), 'Controlled failure callback missing'
            if case == 'success':
                receipt.result(timeout=2)
            deadline = time.monotonic() + (-.01 if case == 'expired-entry' else .03)
            result = observe(ArchiveWriter.drain, snapshots.append)(writer, deadline)
            assert result is (case == 'success')
            assert len(snapshots) == int(not result)
            if snapshots:
                value = snapshots[0]
                state = value['state']
                assert state['pending_count'] == 1 and state['thread_alive']
                assert state['failed'] is (case == 'failed-write')
                assert state['committed_operation'] == int(case == 'held-callback')
                assert state['head_operation'] == state['committed_operation'] + 1
                assert state['database_lock_locked'] is (case == 'database-lock')
                if case == 'expired-entry':
                    assert value['budget_at_entry_ms'] < 0
                stack = next(item for item in value['stacks'] if item['role'] == 'writer')
                assert stack['frames']
                serialized = json.dumps(value)
                assert 'synthetic-session' not in serialized
                assert 'synthetic-capture' not in serialized
                assert 'Synthetic write failure' not in serialized
                assert all('/' not in frame['file'] for item in value['stacks']
                           for frame in item['frames'])
            results.append(dict(case=case, returned=result, snapshots=len(snapshots)))
        finally:
            release.set()
            if case == 'database-lock':
                database_lock.release()
            with writer.condition:
                writer.stopping = True
                writer.condition.notify_all()
            writer.thread.join(2)
            assert not writer.thread.is_alive(), 'Controlled writer did not stop'
    print(json.dumps(dict(passed=True, cases=results)))


if __name__ == '__main__':
    if sys.argv[1:] != ['--self-check']:
        raise SystemExit('Use --self-check; native observation uses pty_probe.py --observe-writer')
    self_check()
