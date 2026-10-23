"""Attribute isolated archive writes without repeating native acceptance."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import Future
from contextlib import nullcontext
import cProfile
import hashlib
import json
from pathlib import Path
import pstats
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
from writer_costs import observe_writer_costs
from hermes_cli.tui.services.transcript import ArchiveWriter, TranscriptService
from hermes_cli.tui.transcript.policy import canonical_json
from tests.tui.test_transcript_geometry import seed_range_archive
from tests.tui.test_transcript_store import make_store


class RecordedWriter:
    """Freeze production submissions; generation performs no archive writes."""

    accepting = True

    def __init__(self):
        self.operation = 0
        self.operations = []

    def submit(self, records, *, internal=False):
        self.operations.append(json.loads(canonical_json(records)))
        self.operation += 1
        receipt = Future()
        receipt.set_result(dict(commit_seq=self.operation, revisions=[]))
        return receipt


def workload(store):
    """Use the native probe's user text and unsealed 512-line code source."""
    app = SimpleNamespace(cli=SimpleNamespace(config={}))
    service = TranscriptService(app)
    service.capture_id = 'synthetic-replay-capture'
    service.store = store
    service.writer = RecordedWriter()
    service.ready = True
    service.begin_turn('Synthetic native geometry question')
    text = '```python\n' + ''.join(f'print({index})\n' for index in range(512))
    service.write_assistant(text)
    return service.writer.operations, service.capture_id, service._assistant_source, text


def profile_rows(profile):
    """Retain function names and costs without arguments, SQL, or absolute paths."""
    rows = []
    for (filename, line, function), (primitive, calls, own, cumulative, _callers) in pstats.Stats(profile).stats.items():
        path = Path(filename)
        if path.is_absolute():
            filename = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
        rows.append(dict(file=filename, line=line, function=function, calls=calls,
                         primitive_calls=primitive, own_seconds=own, cumulative_seconds=cumulative))
    return sorted(rows, key=lambda row: row['own_seconds'], reverse=True)[:30]


def replay(operations, capture, source, text, observed, profiled):
    """Require durable receipts and complete source bytes for every replay."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        db, store = make_store(root)
        profile = cProfile.Profile()
        worker = {}
        original_run = ArchiveWriter._run

        def run(writer):
            started = time.thread_time_ns()
            if profiled:
                profile.enable()
            try:
                return original_run(writer)
            finally:
                if profiled:
                    profile.disable()
                worker['cpu_ns'] = time.thread_time_ns() - started

        try:
            seed_range_archive(store, 160)
            store.open_capture(capture)
            pragmas = {name: db._conn.execute('PRAGMA ' + name).fetchone()[0]
                       for name in ('journal_mode', 'synchronous', 'wal_autocheckpoint')}
            context = observe_writer_costs(db, root / 'failure.json') if observed else nullcontext()
            with context as costs, patch.object(ArchiveWriter, '_run', run):
                writer = ArchiveWriter(store, capture)
                try:
                    started = time.monotonic_ns()
                    receipts = [writer.submit(records) for records in operations]
                    drained = writer.drain(time.monotonic() + 5)
                    elapsed = time.monotonic_ns() - started
                    assert drained, 'Isolated replay did not drain within five seconds'
                    committed = [receipt.result(timeout=0)['commit_seq'] for receipt in receipts]
                    assert committed == list(range(committed[0], committed[0] + len(operations)))
                    actual = store.read_source(source, 0, len(text.encode()) + 1)
                    assert ''.join(row['text'] for row in actual.records) == text
                    assert not writer.failed
                    result = dict(observed=observed, profiled=profiled, operations=len(receipts),
                                  elapsed_ns=elapsed, pragmas=pragmas, source_bytes=len(text.encode()),
                                  source_sha256=hashlib.sha256(text.encode()).hexdigest(),
                                  phases=costs.snapshot() if observed else None)
                finally:
                    assert writer.finish(time.monotonic() + 5), 'Isolated writer did not stop'
            assert worker['cpu_ns'] > 0
            result.update(worker=worker, profile=profile_rows(profile) if profiled else None)
            return result
        finally:
            db.close()


def main():
    output = Path(sys.argv[1])
    resources, boundary = limits()
    sources = ['hermes_state.py', 'agent/transcript_index.py',
               'hermes_cli/tui/services/transcript.py', 'hermes_cli/tui/transcript/parser.py',
               'hermes_cli/tui/transcript/store.py', 'tests/tui/test_transcript_store.py',
               'tests/tui/test_transcript_geometry.py',
               'specs/session-presentation-verification/integration/writer_costs.py',
               str(Path(__file__).resolve().relative_to(ROOT))]

    def hashes():
        return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}

    record = dict(started_at=timestamp(), resources=resources, source_hashes=hashes(), runs=[],
                  revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip())
    try:
        with tempfile.TemporaryDirectory() as directory:
            db, store = make_store(Path(directory))
            try:
                operations, capture, source, text = workload(store)
            finally:
                db.close()
        frozen = canonical_json(operations)
        record['workload'] = dict(operations=len(operations), lines=512,
                                  records=dict(Counter(row['record'] for rows in operations for row in rows)),
                                  sha256=hashlib.sha256(frozen.encode()).hexdigest())
        for observed, profiled in ((False, False), (True, False), (True, False),
                                   (False, False), (False, True)):
            record['runs'].append(replay(operations, capture, source, text, observed, profiled))
            assert canonical_json(operations) == frozen, 'Replay changed the frozen workload'
            output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
        assert all(run['pragmas'] == record['runs'][0]['pragmas'] for run in record['runs'])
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
    print(json.dumps(dict(passed=True, operations=len(operations),
                          elapsed_ms=[round(run['elapsed_ns'] / 1e6, 3) for run in record['runs']]), indent=2))


if __name__ == '__main__':
    main()
