"""Selected-order navigation must preserve content without whole-history SQL."""
from dataclasses import replace
import json
import os
from pathlib import Path
import platform
import sqlite3
import time
from datetime import datetime, timezone

import pytest

from agent.transcript_index import ArchivePreparing, StaleArchiveRead
from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.store import TranscriptStore
from hermes_state import SessionDB
from tests.tui.test_transcript_store import make_store, batch


def prepare(store, **kwargs):
    samples = [store.prepare(**kwargs)]
    while samples[-1]['status'] not in ('ready', 'unavailable'):
        assert samples[-1]['records'] <= store.policy.page_entries
        assert samples[-1]['decoded_bytes'] <= store.policy.read_page_bytes
        samples.append(store.prepare())
    return samples


def seed(store, count):
    for number in range(count):
        store.append_batch('synthetic-capture',number+1,
            batch('synthetic text',str(number),'source-'+str(number),'segment-'+str(number)))


@pytest.mark.parametrize('count',[100,1000,10000])
def test_indexed_pages_preserve_lineage_cutoffs_and_branch_isolation(tmp_path,count):
    db,store = make_store(tmp_path)
    seed(store,count)
    cutoff = db.transcript_cutoff(store.session_id)
    db.transcript_compression_split(store.session_id,'synthetic-child',cutoff,source='cli')
    child = TranscriptStore(db,'synthetic-child')
    child.open_capture('synthetic-child-capture')
    child.append_batch('synthetic-child-capture',1,batch('child','child','cs','cp'))
    db.transcript_compression_split(child.session_id,'synthetic-tip',db.transcript_cutoff(child.session_id),source='cli')
    tip = TranscriptStore(db,'synthetic-tip')
    tip.open_capture('synthetic-tip-capture')
    prepare(tip)
    for direction in ('forward','backward'):
        actual = tip.page_entries(tip.session_id,None,direction,32,POLICY.read_page_bytes)
        oracle = db.transcript_view_page(tip.session_id,None,direction,32,POLICY.read_page_bytes,cutoff=0)
        assert actual.records == oracle['records']
    for number in (0,count//2,count-1):
        item = tip.lookup_entry(tip.session_id,str(number),source_session_id=store.session_id)
        assert item['current_revision'] == 1
        assert item['entry_seq'] == number+1
    assert tip.history_extent()['entries'] == count+1
    store.append_batch('synthetic-capture',count+1,batch('changed',str(count-1),'source-'+str(count-1),'replacement',revision=True))
    assert tip.lookup_entry(tip.session_id,str(count-1),source_session_id=store.session_id)['current_revision'] == 1
    db.ensure_session('synthetic-branch',source='cli',parent_session_id=tip.session_id)
    branch = TranscriptStore(db,'synthetic-branch')
    assert not branch.page_entries(branch.session_id,None,'forward',32,POLICY.read_page_bytes).records
    assert branch.history_extent()['entries'] == 0
    db.close()


def steps(db,call):
    work = 0
    def tick():
        nonlocal work
        work += 1
        return 0
    db._conn.set_progress_handler(tick,1)
    try:
        call()
    finally:
        db._conn.set_progress_handler(None,0)
    return work


def test_indexed_lookup_and_extent_work_stays_bounded_as_history_grows(tmp_path):
    samples = {}
    evidence = {}
    for count in (100,1000,10000):
        folder = tmp_path/str(count)
        folder.mkdir()
        db,store = make_store(folder)
        seed(store,count)
        calls = dict(page=lambda:store.page_entries(store.session_id,32,'forward',32,POLICY.read_page_bytes),
                     lookup=lambda:store.lookup_entry(store.session_id,str(count//2),source_session_id=store.session_id),
                     extent=store.history_extent)
        samples[count] = {}
        evidence[count] = {}
        for name,call in calls.items():
            for _ in range(5):
                call()
            measured, timings = [], []
            for _ in range(100):
                started = time.monotonic()
                measured.append(steps(db,call))
                timings.append(time.monotonic()-started)
            samples[count][name] = sorted(measured)[50]
            evidence[count][name] = dict(vm_steps=measured,seconds=timings)
        plans = db._conn.execute('EXPLAIN QUERY PLAN SELECT descriptor FROM ui_order_entries '
            'WHERE viewing_session=? AND generation=? AND view_sequence>? ORDER BY view_sequence LIMIT 33',
            (store.session_id,1,32)).fetchall()
        evidence[count]['page_query_plan'] = [list(row) for row in plans]
        assert all('TEMP B-TREE' not in row[3] and 'SCAN' not in row[3] for row in plans)
        db.close()
    for name in samples[100]:
        assert samples[10000][name] <= 2*samples[100][name], samples
    save_evidence(tmp_path,'navigation',dict(medians=samples,samples=evidence))


def test_index_retry_preserves_canonical_history_after_partial_build(tmp_path):
    db,store = make_store(tmp_path)
    seed(store,40)
    policy = replace(POLICY,page_entries=2)
    store = TranscriptStore(db,store.session_id,policy)
    first = store.prepare(rebuild=True)
    assert first['status'] != 'ready'
    store.append_batch('synthetic-capture',41,batch('next','40','s40','p40'))
    records = batch('synthetic text','0','source-0','revised',revision=True)
    receipt = store.append_batch('synthetic-capture',42,records)
    assert store.append_batch('synthetic-capture',42,records) == receipt
    events = db._conn.execute('SELECT COUNT(*) FROM ui_order_events WHERE session_id=? AND commit_seq=?',
                             (store.session_id,receipt['commit_seq'])).fetchone()[0]
    assert events == 1
    assert store.page_entries(store.session_id,None,'forward',32,POLICY.read_page_bytes).status == 'preparing'
    db.close()
    db = SessionDB(tmp_path/'state.db')
    store = TranscriptStore(db,'synthetic-session',policy)
    prepare(store)
    assert store.history_extent()['entries'] == 41
    assert store.lookup_entry(store.session_id,'0')['current_revision'] == 2
    before = db.transcript_cutoff(store.session_id)
    db._conn.execute("CREATE TRIGGER synthetic_order_failure BEFORE INSERT ON ui_order_events "
                     "BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
    with pytest.raises(sqlite3.IntegrityError,match='synthetic failure'):
        store.append_batch('synthetic-capture',43,batch('failed','41','s41','p41'))
    assert db.transcript_cutoff(store.session_id) == before
    assert store.history_extent()['entries'] == 41
    assert store.lookup_entry(store.session_id,'41') is None
    db.close()


@pytest.mark.parametrize('boundary',['page','mount','extent'])
def test_navigation_restarts_when_receipts_invalidate_its_read_token(tmp_path,boundary):
    db,store = make_store(tmp_path)
    seed(store,2)
    token = store.read_token()
    page = store.page_entries(store.session_id,None,'forward',32,POLICY.read_page_bytes,token=token)
    store.append_batch('synthetic-capture',3,batch('later','2','s2','p2'))
    with pytest.raises(StaleArchiveRead):
        if boundary == 'page':
            store.page_entries(store.session_id,None,'forward',32,POLICY.read_page_bytes,token=token)
        elif boundary == 'mount':
            store.mount_order_keys(page.records,POLICY.read_page_bytes,token=token)
        else:
            store.history_extent(token=token)
    assert store.navigation_page(store.session_id,None,'forward',32,POLICY.read_page_bytes).extent['entries'] == 3
    db.close()


def test_mount_boundaries_resolve_in_one_batch_without_moving_live_tools(tmp_path):
    db,store = make_store(tmp_path)
    seed(store,3)
    descriptors = list(store.page_entries(store.session_id,None,'forward',32,POLICY.read_page_bytes).records)
    for item in descriptors[1:]:
        item['metadata'].update(mount_order_after='0',mount_order_sequence=item['entry_seq'])
    queries = []
    db._conn.set_trace_callback(queries.append)
    page = store.mount_order_keys(descriptors,POLICY.read_page_bytes,token=store.read_token())
    db._conn.set_trace_callback(None)
    assert [item['_mount_order_key'] for item in page.records] == [(1,0,0),(1,1,2),(1,1,3)]
    assert len([query for query in queries if 'entry_id IN' in query]) == 1
    descriptors[1]['turn_id'] = 'synthetic-other-turn'
    with pytest.raises(ValueError,match='another turn'):
        store.mount_order_keys(descriptors,POLICY.read_page_bytes)
    db.close()


def test_preparation_batches_bound_work_for_deep_lineage_and_large_revisions(tmp_path):
    db,store = make_store(tmp_path)
    seed(store,1)
    # Removing derived geometry simulates a database created before THQ.
    db._conn.execute('DELETE FROM ui_revision_geometry')
    store = TranscriptStore(db,store.session_id,replace(POLICY,page_entries=2))
    samples = prepare(store,rebuild=True)
    assert len(samples) > 1
    assert store.history_extent()['logical_rows'] == 1
    assert db._conn.execute('SELECT COUNT(*) FROM ui_revision_geometry').fetchone()[0] == 1
    db.close()


def test_duplicate_unqualified_identity_cannot_select_the_wrong_source(tmp_path):
    db,store = make_store(tmp_path)
    seed(store,1)
    db.transcript_compression_split(store.session_id,'synthetic-child',1,source='cli')
    child = TranscriptStore(db,'synthetic-child')
    child.open_capture('synthetic-capture')
    child.append_batch('synthetic-capture',1,batch('other','0','s','p'))
    prepare(child)
    assert child.lookup_entry(child.session_id,'0') is None
    assert child.lookup_entry(child.session_id,'0',source_session_id=store.session_id)['session_id'] == store.session_id
    db.close()


def test_rebuilt_epoch_keeps_previous_selection_after_journal_cleanup(tmp_path):
    """A second build must freeze revisions even after an earlier journal is removed."""
    db,store = make_store(tmp_path)
    seed(store,5)
    while db.transcript_clean_index(store.session_id):
        pass
    store = TranscriptStore(db,store.session_id,replace(POLICY,page_entries=1))
    store.prepare(rebuild=True)
    store.append_batch('synthetic-capture',6,batch('synthetic text','0','source-0','replacement',revision=True))
    store.prepare()
    assert db._conn.execute('SELECT previous_revision,new_revision FROM ui_order_events').fetchone()[:] == (1,2)
    assert db._conn.execute('SELECT revision FROM ui_order_entries WHERE viewing_session=? AND generation=? AND entry_id=?',
                           (store.session_id,2,'0')).fetchone()[0] == 1
    assert db.transcript_clean_index(store.session_id) == 0
    prepare(store)
    assert store.lookup_entry(store.session_id,'0')['current_revision'] == 2
    assert store.history_extent()['entries'] == 5
    db.close()


@pytest.mark.parametrize('failure',['missing','cycle'])
def test_invalid_lineage_reports_unavailable_without_false_empty_history(tmp_path,failure):
    db,store = make_store(tmp_path)
    seed(store,1)
    parent = store.session_id if failure == 'cycle' else 'synthetic-missing'
    db._execute_write(lambda conn:conn.execute("INSERT INTO ui_lineage VALUES(?,?,'compression',0)",
                                              (store.session_id,parent)))
    assert prepare(store,rebuild=True)[-1]['status'] == 'unavailable'
    assert store.page_entries(store.session_id,None,'forward',32,POLICY.read_page_bytes).status == 'unavailable'
    with pytest.raises(ArchivePreparing):
        store.read_token()
    db.close()


def save_evidence(tmp_path,name,data):
    import textual
    directory = Path(os.environ.get('HERMES_THQ_EVIDENCE',str(tmp_path)))
    directory.mkdir(parents=True,exist_ok=True)
    value = dict(utc=datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),
                 python=platform.python_version(),textual=textual.__version__,
                 platform=platform.system()+' '+platform.release(),data=data)
    (directory/(name+'.json')).write_text(json.dumps(value,indent=2)+'\n')


@pytest.mark.timeout(180)
@pytest.mark.parametrize('kind',['ancestry','segments','activation'])
def test_preparation_work_stays_bounded_across_large_derived_inputs(tmp_path,kind):
    """A preparation transaction must not grow with lineage, segments, or other sessions."""
    evidence = {}
    for count in (100,1000,10000):
        folder = tmp_path/str(count)
        folder.mkdir()
        db,store = make_store(folder)
        seed(store,1)
        def fixtures(conn):
            if kind in ('ancestry','activation'):
                parent = store.session_id
                for index in range(count):
                    name = 'synthetic-extra-'+str(index)
                    conn.execute("INSERT INTO sessions(id,source,started_at) VALUES(?,'cli',0)",(name,))
                    if kind == 'ancestry':
                        conn.execute("INSERT INTO ui_lineage VALUES(?,?,'compression',1)",(parent,name))
                        parent = name
            else:
                for index in range(1,count):
                    conn.execute("INSERT INTO ui_segments VALUES(?,?,?,?,'[]','{}',1)",
                                 (store.session_id,'0','synthetic-segment-'+str(index),'x'))
                    conn.execute('INSERT INTO ui_revision_segments VALUES(?,?,1,?,?)',
                                 (store.session_id,'0',index,'synthetic-segment-'+str(index)))
                conn.execute('DELETE FROM ui_revision_geometry')
        db._execute_write(fixtures)
        store = TranscriptStore(db,store.session_id,replace(POLICY,page_entries=8))
        samples, durations, lock_durations, record_counts = [], [], [], []
        result = None
        def run(rebuild=False):
            nonlocal result
            result = store.prepare(rebuild=rebuild)
        if kind == 'activation':
            for _ in range(5):
                run(True)
            for _ in range(100):
                samples.append(steps(db,lambda:run(True)))
                durations.append(result['transaction_seconds'])
                lock_durations.append(result['lock_seconds'])
                record_counts.append(result['records'])
        else:
            run(True)
            while result['status'] != 'ready':
                samples.append(steps(db,run))
                durations.append(result['transaction_seconds'])
                lock_durations.append(result['lock_seconds'])
                record_counts.append(result['records'])
                assert result['records'] <= store.policy.page_entries
                assert result['decoded_bytes'] <= store.policy.read_page_bytes
            samples = samples[5:]
        assert samples
        evidence[count] = dict(vm_steps=samples,median=sorted(samples)[len(samples)//2],
                               seconds=durations,lock_seconds=lock_durations,records=record_counts)
        db.close()
    assert evidence[10000]['median'] <= 2*evidence[100]['median'], evidence
    save_evidence(tmp_path,'preparation-'+kind,evidence)


@pytest.mark.asyncio
@pytest.mark.timeout(180)
@pytest.mark.parametrize('count',[100,1000,10000])
@pytest.mark.parametrize('inherited',[False,True])
async def test_mounted_navigation_keeps_tool_heavy_history_in_index_order(tmp_path,count,inherited):
    """Cold reveal and return-to-live must preserve archive order at every history size."""
    from tests.tui.test_transcript_navigation import environment
    from tests.tui.test_transcript_window import WindowApp
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    db,store = make_store(tmp_path)
    for number in range(count):
        records = batch('synthetic text',str(number),'s'+str(number),'p'+str(number))
        if number % 2:
            records[0]['kind'] = 'tool'
            records[-1]['metadata'].update(phase='DONE',kind='text',confidence=1,tool_name='synthetic_tool')
        store.append_batch('synthetic-capture',number+1,records)
    source = store.session_id
    if inherited:
        db.transcript_compression_split(source,'synthetic-child',db.transcript_cutoff(source),source='cli')
        store = TranscriptStore(db,'synthetic-child')
    app = WindowApp()
    async with app.run_test() as pilot:
        service,window = await environment(app,store)
        result = await service.reveal(ArchiveLocator(source,'0'))
        assert result.status == 'revealed'
        assert window.anchor.entry_id == '0'
        assert window.views['0'].segments[0]['text'] == 'synthetic text'
        await window.load_page('forward')
        assert not window._failed
        await window.return_to_live_edge()
        if window.task is not None:
            await window.task
        await pilot.pause()
        assert window.at_live_edge
        assert window._extent['entries'] == count
        window.close()
    db.close()


@pytest.mark.asyncio
async def test_preparation_cancellation_keeps_the_viewport_and_worker_reservation(tmp_path,monkeypatch):
    """A cancelled old-session build must retain its charge until its worker completes."""
    import asyncio
    import threading
    from tests.tui.test_transcript_navigation import environment
    from tests.tui.test_transcript_window import WindowApp
    from tests.tui.test_transcript_geometry import settle_slots, drain_hints
    db,store = make_store(tmp_path)
    seed(store,40)
    app = WindowApp()
    async with app.run_test() as pilot:
        service,window = await environment(app,store)
        if window.task is not None:
            await window.task
        await settle_slots(window)
        await drain_hints(window)
        before = dict(window.views)
        store.prepare(rebuild=True)
        started,release = threading.Event(),threading.Event()
        original = store.prepare
        def held():
            started.set()
            assert release.wait(5)
            return original()
        monkeypatch.setattr(store,'prepare',held)
        baseline = service.ledger.payload_bytes
        request = asyncio.create_task(window.prepare_archive(lambda:service.generation == 0))
        while not started.is_set():
            await asyncio.sleep(.001)
        request.cancel()
        service.generation += 1
        await asyncio.sleep(.01)
        assert not request.done()
        assert service.ledger.payload_bytes == baseline+POLICY.read_page_bytes*3
        assert window.views == before
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await request
        assert service.ledger.payload_bytes == baseline
        assert window.views == before
        window.close()
    db.close()


@pytest.mark.asyncio
async def test_mounted_stale_query_discards_candidates_before_any_view_changes(tmp_path,monkeypatch):
    """A receipt between page and mount reads must restart without changing mounted content."""
    from tests.tui.test_transcript_navigation import environment
    from tests.tui.test_transcript_window import WindowApp
    db,store = make_store(tmp_path)
    seed(store,40)
    app = WindowApp()
    async with app.run_test() as pilot:
        service,window = await environment(app,store)
        before = dict(window.views)
        original = store.mount_order_keys
        injected = False
        def publish(descriptors,byte_limit,*,token=None):
            nonlocal injected
            if not injected:
                injected = True
                store.append_batch('synthetic-capture',41,batch('new','40','s40','p40'))
            return original(descriptors,byte_limit,token=token)
        monkeypatch.setattr(store,'mount_order_keys',publish)
        await window.reconcile()
        assert injected and window.views == before
        await window.reconcile()
        assert window._extent['entries'] == 41
        assert not window._failed
        window.close()
    db.close()


@pytest.mark.asyncio
async def test_page_retry_recovers_failed_preparation_without_changing_canonical_history(tmp_path):
    """A preparation commit error must preserve visible content until page retry succeeds."""
    from tests.tui.test_transcript_navigation import environment
    from tests.tui.test_transcript_window import WindowApp
    db,store = make_store(tmp_path)
    seed(store,80)
    app = WindowApp()
    async with app.run_test() as pilot:
        service,window = await environment(app,store)
        before = dict(window.views)
        cutoff = db.transcript_cutoff(store.session_id)
        store.prepare(rebuild=True)
        db._conn.execute("CREATE TRIGGER synthetic_prepare_failure BEFORE INSERT ON ui_order_entries "
                         "BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        await window.load_page('backward')
        assert window._failed
        assert window.views == before
        assert db.transcript_cutoff(store.session_id) == cutoff
        db._conn.execute('DROP TRIGGER synthetic_prepare_failure')
        await window.load_page('backward')
        assert not window._failed
        assert window._extent['entries'] == 80
        assert db.transcript_cutoff(store.session_id) == cutoff
        window.close()
    db.close()



def test_migration_backup_and_rebuild_preserve_canonical_archive_rows(tmp_path):
    """Additive migration and derived rebuild must leave source data and receipts unchanged."""
    db,store = make_store(tmp_path)
    seed(store,80)
    tables = ('ui_entries','ui_captures','ui_revisions','ui_segments','ui_receipts','ui_chunks')
    before = {name:[tuple(row) for row in db._conn.execute('SELECT * FROM '+name)] for name in tables}
    backup = sqlite3.connect(tmp_path/'synthetic-backup.db')
    db._conn.backup(backup)
    backup.close()
    for trigger in ('ui_geometry_revision','ui_geometry_replace','ui_geometry_segment','ui_geometry_delete'):
        db._conn.execute('DROP TRIGGER '+trigger)
    for table in ('ui_order_events','ui_order_entries','ui_order_lineage','ui_order_state','ui_revision_geometry'):
        db._conn.execute('DROP TABLE '+table)
    db._conn.execute('UPDATE schema_version SET version=11')
    db.close()
    db = SessionDB(tmp_path/'state.db')
    store = TranscriptStore(db,'synthetic-session')
    assert store.page_entries(store.session_id,None,'forward',32,POLICY.read_page_bytes).status == 'preparing'
    prepare(store)
    assert store.history_extent()['entries'] == 80
    assert {name:[tuple(row) for row in db._conn.execute('SELECT * FROM '+name)] for name in tables} == before
    db.close()
    restored = SessionDB(tmp_path/'synthetic-backup.db')
    assert restored.transcript_index_extent('synthetic-session')['entries'] == 80
    restored.close()


def test_entry_only_and_staged_receipts_do_not_publish_uncommitted_revision(tmp_path):
    """Preparation must replay entry-only commits while staging keeps the old selection."""
    db,store = make_store(tmp_path)
    store.append_batch('synthetic-capture',1,[dict(record='entry',entry_id='entry',kind='prose')])
    assert store.lookup_entry(store.session_id,'entry')['current_revision'] == 0
    assert store.history_extent()['logical_rows'] == 0
    store = TranscriptStore(db,store.session_id,replace(POLICY,page_entries=1))
    store.prepare(rebuild=True)
    store.append_batch('synthetic-capture',2,[dict(record='stage_revision',entry_id='entry',revision=1,
                                                 sealed=True,metadata={},ranges=[])])
    store.append_batch('synthetic-capture',3,[dict(record='stage_segment',entry_id='entry',revision=1,
        segments=[dict(segment_id='synthetic-segment',segment_seq=0,text='synthetic',source_ranges=[])])])
    assert db._conn.execute('SELECT COUNT(*) FROM ui_order_events WHERE commit_seq IN (2,3)').fetchone()[0] == 0
    store.append_batch('synthetic-capture',4,[dict(record='publish_revision',entry_id='entry',revision=1)])
    store.close_capture('synthetic-capture','complete')
    store.open_capture('synthetic-second-capture')
    store.append_batch('synthetic-second-capture',1,batch('second','second','s2','p2'))
    prepare(store)
    assert store.lookup_entry(store.session_id,'entry')['current_revision'] == 1
    assert store.lookup_entry(store.session_id,'second')['entry_seq'] == 2
    assert store.history_extent()['logical_rows'] == 2
    db.close()



def test_single_record_preparation_policy_cannot_stall_on_legacy_geometry(tmp_path):
    """The smallest valid batch must make progress while rebuilding missing revision geometry."""
    db,store = make_store(tmp_path)
    seed(store,1)
    db._conn.execute('DELETE FROM ui_revision_geometry')
    store = TranscriptStore(db,store.session_id,replace(POLICY,page_entries=1))
    result = store.prepare(rebuild=True)
    for _ in range(12):
        if result['status'] == 'ready':
            break
        result = store.prepare()
    assert result['status'] == 'ready'
    assert store.history_extent()['logical_rows'] == 1
    db.close()


def test_capture_lifecycle_keeps_indexed_descriptors_equal_to_canonical_state(tmp_path):
    """Closing or interrupting a capture must not leave stale open labels in indexed history."""
    db,store = make_store(tmp_path)
    seed(store,1)
    store.open_capture('synthetic-second')
    assert store.lookup_entry(store.session_id,'0')['capture_state'] == 'interrupted'
    assert store.page_entries(store.session_id,None,'forward',32,POLICY.read_page_bytes).records[0]['capture_state'] == 'interrupted'
    db.close()


def test_explicit_older_revision_keeps_historical_semantics_after_migration(tmp_path):
    """An older locator must remain readable when migration has cached only the current revision."""
    db,store = make_store(tmp_path)
    seed(store,1)
    store.append_batch('synthetic-capture',2,batch('synthetic text','0','source-0','replacement',revision=True))
    db._conn.execute('DELETE FROM ui_revision_geometry WHERE revision=1')
    assert store.lookup_entry(store.session_id,'0',revision=1)['current_revision'] == 1
    db.close()
