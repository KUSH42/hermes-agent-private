"""Record EXPLAIN QUERY PLAN rows for the SQL that THQ store calls execute.

Diagnostic evidence only. Run from the repository root with the repository
virtual environment: python specs/.../thq_sql_plans.py OUTPUT.json
"""
from dataclasses import replace
import json
from pathlib import Path
import platform
import sys
import tempfile
from datetime import datetime, timezone

import textual

from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.store import TranscriptStore
from tests.tui.test_transcript_query_scaling import seed
from tests.tui.test_transcript_store import make_store


def traced(conn, call):
    statements = []
    conn.set_trace_callback(statements.append)
    try:
        call()
    finally:
        conn.set_trace_callback(None)
    return statements


def plans(conn, statements):
    result = []
    for sql in dict.fromkeys(statements):
        if not sql.lstrip().upper().startswith(('SELECT', 'WITH')):
            continue
        rows = [list(row) for row in conn.execute('EXPLAIN QUERY PLAN ' + sql).fetchall()]
        details = [row[3] for row in rows]
        result.append(dict(sql=sql, plan=rows,
                           temp_btree=any('TEMP B-TREE' in d for d in details),
                           table_scan=[d for d in details if d.startswith('SCAN ')
                                       and 'USING' not in d and 'CONSTANT ROW' not in d]))
    return result


def main(output):
    evidence = {}
    with tempfile.TemporaryDirectory() as root:
        for count in (100, 1000, 10000):
            folder = Path(root) / str(count)
            folder.mkdir()
            db, store = make_store(folder)
            seed(store, count)
            store = TranscriptStore(db, store.session_id, replace(POLICY, page_entries=8))
            store.prepare(rebuild=True)
            first = traced(db._conn, store.prepare)
            while store.prepare()['status'] != 'ready':
                pass
            calls = dict(
                page=lambda: store.page_entries(store.session_id, 32, 'forward', 32, POLICY.read_page_bytes),
                page_backward=lambda: store.page_entries(store.session_id, count // 2, 'backward', 32, POLICY.read_page_bytes),
                lookup=lambda: store.lookup_entry(store.session_id, str(count // 2), source_session_id=store.session_id),
                extent=store.history_extent)
            evidence[count] = {name: plans(db._conn, traced(db._conn, call)) for name, call in calls.items()}
            evidence[count]['preparation_batch'] = plans(db._conn, first)
            db.close()
    value = dict(utc=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                 python=platform.python_version(), textual=textual.__version__,
                 platform=platform.system() + ' ' + platform.release(), data=evidence)
    Path(output).write_text(json.dumps(value, indent=2) + '\n')
    flagged = [(count, name, entry['sql'][:120], entry['table_scan'], entry['temp_btree'])
               for count, ops in evidence.items() for name, entries in ops.items()
               for entry in entries if entry['table_scan'] or entry['temp_btree']]
    for row in flagged:
        print('FLAG', row)
    print('statements', {c: {n: len(e) for n, e in ops.items()} for c, ops in evidence.items()})


if __name__ == '__main__':
    main(sys.argv[1])
