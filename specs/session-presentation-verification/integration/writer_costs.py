"""Measure writer phases in a diagnostic process without changing transactions."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack, nullcontext
import json
from pathlib import Path
import threading
import time
from unittest.mock import patch

from writer_observer import observe


class WriterCosts:
    """Keep fixed counters; nested phases overlap and must not be added."""

    PHASES = ('append', 'transaction', 'body', 'commit', 'lock_wait',
              'lock_hold', 'checkpoint', 'callback')

    def __init__(self, clock=time.monotonic_ns):
        self.clock = clock
        self.lock = threading.Lock()
        self.rows = {name: [0, 0, 0, None] for name in self.PHASES}

    def start(self, name):
        with self.lock:
            row = self.rows[name]
            assert row[3] is None, 'Writer phase unexpectedly reentered'
            row[3] = self.clock()

    def stop(self, name):
        with self.lock:
            row = self.rows[name]
            elapsed = self.clock() - row[3]
            row[:3] = row[0] + 1, row[1] + elapsed, max(row[2], elapsed)
            row[3] = None

    def call(self, name, function, *args, **kwargs):
        if threading.current_thread().name != 'history-writer':
            return function(*args, **kwargs)
        self.start(name)
        try:
            return function(*args, **kwargs)
        finally:
            self.stop(name)

    def snapshot(self):
        with self.lock:
            now = self.clock()
            return {name: dict(completed=count, completed_ns=total, max_ns=maximum,
                               active_ns=0 if start is None else now - start,
                               active=start is not None)
                    for name, (count, total, maximum, start) in self.rows.items()}


class _Connection:
    def __init__(self, connection, costs):
        self.connection, self.costs = connection, costs

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def commit(self):
        return self.costs.call('commit', self.connection.commit)


class _Lock:
    def __init__(self, lock, costs):
        self.lock, self.costs = lock, costs

    def __enter__(self):
        self.costs.call('lock_wait', self.lock.acquire)
        if threading.current_thread().name == 'history-writer':
            self.costs.start('lock_hold')
        return self

    def __exit__(self, *_exception):
        self.lock.release()
        if threading.current_thread().name == 'history-writer':
            self.costs.stop('lock_hold')

    def locked(self):
        return self.lock.locked()


@contextmanager
def observe_writer_costs(db, path):
    """Install before writer startup; restore only after every writer stops."""
    from hermes_cli.tui.services.transcript import ArchiveWriter, TranscriptService
    from hermes_cli.tui.transcript.store import TranscriptStore

    costs = WriterCosts()
    execute, checkpoint = db._execute_write, db._try_wal_checkpoint
    append, callback, drain = (TranscriptStore.append_batch,
                               TranscriptService._writer_committed, ArchiveWriter.drain)
    captured = False

    def transaction(function):
        def body(connection):
            return costs.call('body', function, connection)
        return costs.call('transaction', execute, body)

    def appended(store, *args, **kwargs):
        if store.db is db:
            return costs.call('append', append, store, *args, **kwargs)
        return append(store, *args, **kwargs)

    def committed(service):
        if service.store.db is db:
            return costs.call('callback', callback, service)
        return callback(service)

    def drained(writer, deadline):
        if writer.store.db is not db:
            return drain(writer, deadline)
        phases = {}

        def measured(target, limit):
            phases['entry'] = costs.snapshot()
            result = drain(target, limit)
            phases['return'] = costs.snapshot()
            return result

        def emit(value):
            nonlocal captured
            if captured:
                return
            phases['interval_ns'] = {
                name: (phases['return'][name]['completed_ns']
                       + phases['return'][name]['active_ns']
                       - phases['entry'][name]['completed_ns']
                       - phases['entry'][name]['active_ns'])
                for name in costs.PHASES}
            value['phases'] = phases
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
            temporary.replace(path)
            captured = True

        # observe holds the writer condition across measured() and state capture.
        return observe(measured, emit)(writer, deadline)

    with ExitStack() as stack:
        for owner, name, replacement in (
            (db, '_conn', _Connection(db._conn, costs)),
            (db, '_lock', _Lock(db._lock, costs)),
            (db, '_execute_write', transaction),
            (db, '_try_wal_checkpoint', lambda: costs.call('checkpoint', checkpoint)),
            (TranscriptStore, 'append_batch', appended),
            (TranscriptService, '_writer_committed', committed),
            (ArchiveWriter, 'drain', drained),
        ):
            stack.enter_context(patch.object(owner, name, replacement))
        yield costs


def cost_check():
    """Measure one serial control pair; it does not estimate native overhead."""
    import tempfile
    from hermes_cli.tui.services.transcript import ArchiveWriter
    from tests.tui.test_transcript_store import make_store

    runs = []
    for observed in (False, True):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db, store = make_store(root)
            try:
                pragmas = {name: db._conn.execute('PRAGMA ' + name).fetchone()[0]
                           for name in ('journal_mode', 'synchronous', 'wal_autocheckpoint')}
                with observe_writer_costs(db, root / 'costs.json') if observed else nullcontext() as costs:
                    writer = ArchiveWriter(store, 'synthetic-capture')
                    try:
                        started = time.monotonic_ns()
                        receipts = [writer.submit([]) for _ in range(256)]
                        assert [receipt.result(timeout=2)['commit_seq'] for receipt in receipts] == list(range(1, 257))
                        elapsed = time.monotonic_ns() - started
                        runs.append(dict(observed=observed, operations=len(receipts),
                                         elapsed_ns=elapsed, pragmas=pragmas,
                                         phases=costs.snapshot() if observed else None))
                    finally:
                        assert writer.finish(time.monotonic() + 2)
            finally:
                db.close()
    return dict(runs=runs, elapsed_ratio=runs[1]['elapsed_ns'] / runs[0]['elapsed_ns'])


def self_check():
    """Check interval clipping, exception fidelity, real writes, and restoration."""
    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    from hermes_cli.tui.services.transcript import ArchiveWriter
    from tests.tui.test_transcript_store import make_store

    now = [10]
    costs = WriterCosts(clock=lambda: now[0])
    costs.start('commit')
    now[0] = 20
    entry = costs.snapshot()['commit']
    now[0] = 30
    costs.stop('commit')
    now[0] = 40
    costs.start('commit')
    now[0] = 45
    returned = costs.snapshot()['commit']
    assert returned == dict(completed=1, completed_ns=20, max_ns=20,
                            active=True, active_ns=5)
    assert returned['completed_ns'] + returned['active_ns'] - entry['active_ns'] == 15
    now[0] = 50
    costs.stop('commit')
    assert costs.snapshot()['commit']['completed_ns'] == 30

    def failure():
        raise ValueError('Synthetic transaction failure')

    original_name = threading.current_thread().name
    threading.current_thread().name = 'history-writer'
    try:
        try:
            costs.call('body', failure)
        except ValueError as error:
            assert str(error) == 'Synthetic transaction failure'
        else:
            raise AssertionError('Observer swallowed transaction failure')
    finally:
        threading.current_thread().name = original_name
    assert not costs.snapshot()['body']['active']

    original_drain = ArchiveWriter.drain
    for boundary in ('success', 'commit', 'lock_wait', 'callback', 'body_error'):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db, store = make_store(root)
            connection, lock = db._conn, db._lock
            path = root / 'costs.json'
            entered, release = threading.Event(), threading.Event()
            try:
                with observe_writer_costs(db, path) as real:
                    def held_callback():
                        entered.set()
                        assert release.wait(2), 'Controlled callback was not released'

                    class HeldCommit:
                        def __getattr__(self, name):
                            return getattr(connection, name)

                        def commit(self):
                            held_callback()
                            return connection.commit()

                    with ExitStack() as gates:
                        if boundary == 'commit':
                            gates.enter_context(patch.object(db._conn, 'connection', HeldCommit()))
                        writer = ArchiveWriter(store, 'synthetic-capture')
                        if boundary == 'callback':
                            writer.on_commit = lambda: real.call('callback', held_callback)
                        try:
                            # The original lock remains available for failure cleanup.
                            with ExitStack() as contention:
                                if boundary == 'lock_wait':
                                    contention.enter_context(lock)
                                receipt = writer.submit([])
                                if boundary in ('success', 'body_error'):
                                    receipt.result(timeout=2)
                                    assert writer.drain(time.monotonic() + 2)
                                    assert not path.exists()
                                    state = real.snapshot()
                                    for name in ('append', 'transaction', 'body', 'commit',
                                                 'lock_wait', 'lock_hold'):
                                        assert state[name]['completed'] == 1, (name, state)
                                else:
                                    if boundary != 'lock_wait':
                                        assert entered.wait(2), 'Writer did not enter held phase'
                                    if boundary == 'callback':
                                        writer.submit([])
                                    assert not writer.drain(time.monotonic() + .02)
                                    value = json.loads(path.read_text(encoding='utf-8'))
                                    phases = value['phases']
                                    assert phases['return'][boundary]['active'], phases
                                    assert phases['interval_ns'][boundary] > 0
                                    assert value['state']['pending_count'] == 1
                                    assert not phases['return']['body']['active']
                                    if boundary != 'commit':
                                        assert not phases['return']['commit']['active']
                                    assert all(value >= 0 for value in phases['interval_ns'].values())
                                    assert 'synthetic-capture' not in path.read_text(encoding='utf-8')
                                    retained = path.read_bytes()
                                    assert not writer.drain(time.monotonic() - .01)
                                    assert path.read_bytes() == retained
                                    release.set()
                            receipt.result(timeout=2)
                        finally:
                            release.set()
                            writer.on_commit = None
                            assert writer.finish(time.monotonic() + 2)

                    if boundary == 'body_error':
                        def invalid_writer():
                            threading.current_thread().name = 'history-writer'
                            return db._execute_write(lambda _connection: failure())
                        with ThreadPoolExecutor(max_workers=1) as executor:
                            failed = executor.submit(invalid_writer)
                            try:
                                failed.result(timeout=2)
                            except ValueError as error:
                                assert str(error) == 'Synthetic transaction failure'
                            else:
                                raise AssertionError('Observer swallowed SQLite body failure')
                        assert not db._conn.in_transaction
                        assert not real.snapshot()['body']['active']
                assert db._conn is connection and db._lock is lock
                assert ArchiveWriter.drain is original_drain
                try:
                    with observe_writer_costs(db, path):
                        raise RuntimeError('Synthetic context exit')
                except RuntimeError as error:
                    assert str(error) == 'Synthetic context exit'
                assert db._conn is connection and db._lock is lock
                assert ArchiveWriter.drain is original_drain
            finally:
                db.close()
    print(json.dumps(dict(passed=True, checks=[
        'active-and-completed-intervals', 'exception-preservation', 'real-writer-phases',
        'success-artifact-suppression', 'failed-drain-phases', 'held-commit',
        'database-lock-wait', 'held-callback', 'first-failure-retention',
        'sqlite-rollback', 'patch-restoration'])))


if __name__ == '__main__':
    import sys
    if sys.argv[1:] != ['--self-check']:
        raise SystemExit('Use --self-check; native use requires explicit repetition approval')
    self_check()
