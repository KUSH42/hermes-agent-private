"""Disposable geometry must preserve source and bound every retained cache owner."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import sqlite3
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import pytest_asyncio

from hermes_state import SessionDB
from hermes_cli.tui.transcript import geometry
from hermes_cli.tui.transcript.geometry import GeometryHint, GeometryHintKey, GeometryHints, GeometryProfile
from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.resources import CapacityError, ResidentLedger
from hermes_cli.tui.transcript.store import TranscriptStore
from hermes_cli.tui.transcript.window import TranscriptWindowController
from tests.tui.test_transcript_store import batch, make_store
from tests.tui.test_transcript_window import WindowApp, WindowPanel, setup_window


@pytest.fixture
def seeded(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch('synthetic-capture', 1, batch())
    session, path = store.session_id, db.db_path
    db.close()
    db = SessionDB(path)
    store = TranscriptStore(db, session)
    yield db, store
    db.close()


def key_for(store, index=0):
    return GeometryHintKey(store.session_id, 'entry', 1, f'{index:064x}', False)


def cache_window(store, monkeypatch, **limits):
    store.policy = replace(POLICY, **limits)
    service = SimpleNamespace(store=store, ledger=ResidentLedger(store.policy), generation=1)
    window = TranscriptWindowController(WindowPanel(), service)
    monkeypatch.setattr(window, '_start_geometry_writer', lambda: None)
    return window


async def drain_hints(window):
    while window._geometry_writer_task is not None:
        await window._geometry_writer_task


@pytest_asyncio.fixture
async def measured(seeded, monkeypatch):
    db, store = seeded
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    app = WindowApp()
    async with app.run_test(size=(80, 24)) as pilot:
        window, service = await setup_window(app, store)
        await drain_hints(window)
        monkeypatch.setattr(window, '_start_geometry_writer', lambda: None)
        window._clear_geometry_hints()
        yield SimpleNamespace(db=db, store=store, app=app, pilot=pilot,
                              window=window, service=service,
                              view=window.views['entry'])
        window.close()
        await drain_hints(window)


def source_state(db):
    """Compare durable source, revisions, receipts, and selections without cache rows."""
    names = ('ui_sources', 'ui_chunks', 'ui_entries', 'ui_revisions', 'ui_segments',
             'ui_revision_segments', 'ui_ranges', 'ui_receipts', 'ui_source_selections')
    with db._lock:
        return {name: tuple(tuple(row) for row in db._conn.execute(f'SELECT * FROM {name}'))
                for name in names}


class TestGeometryHints:
    @pytest.mark.asyncio
    @pytest.mark.parametrize('changed', ['revision', 'width', 'collapse', 'accessibility', 'skin', 'version'])
    async def test_geometry_profile_rejects_stale_inputs(self, measured, monkeypatch, changed):
        """A stale layout must miss instead of supplying another view's height."""
        ctx = measured
        original = GeometryHintKey.from_descriptor(ctx.view.descriptor,
            GeometryProfile.from_panel(ctx.window.panel).key, ctx.view.collapsed)
        assert ctx.store.read_geometry_hints([original], POLICY.read_page_bytes).hints
        candidate = original
        if changed == 'revision':
            ctx.store.append_batch('synthetic-capture', 2, batch(segment='later-segment', revision=True))
            selected = ctx.store.lookup_entry(ctx.store.session_id, 'entry')
            candidate = GeometryHintKey.from_descriptor(selected, original.profile_key, False)
        elif changed == 'collapse':
            candidate = replace(original, collapsed=True)
        elif changed == 'width':
            await ctx.pilot.resize_terminal(100, 24)
        elif changed == 'accessibility':
            monkeypatch.setenv('HERMES_ACCESSIBLE', '1')
        elif changed == 'skin':
            monkeypatch.setattr('hermes_cli.skin_engine.get_active_skin_name', lambda: 'synthetic-skin')
        else:
            monkeypatch.setattr(geometry, 'GEOMETRY_FORMAT_VERSION', geometry.GEOMETRY_FORMAT_VERSION + 1)
        if changed not in ('revision', 'collapse'):
            candidate = replace(original, profile_key=GeometryProfile.from_panel(ctx.window.panel).key)
        assert candidate != original
        assert not ctx.store.read_geometry_hints([candidate], POLICY.read_page_bytes).hints
        assert ctx.store.read_geometry_hints([original], POLICY.read_page_bytes).hints

    @pytest.mark.asyncio
    async def test_theme_change_reuses_geometry(self, measured):
        """Color changes must preserve reusable heights because they do not change layout."""
        ctx = measured
        profile = GeometryProfile.from_panel(ctx.window.panel)
        ctx.app.theme = 'textual-light' if ctx.app.theme != 'textual-light' else 'textual-dark'
        await ctx.pilot.pause()
        assert GeometryProfile.from_panel(ctx.window.panel) == profile
        key = GeometryHintKey.from_descriptor(ctx.view.descriptor, profile.key, False)
        hint, = ctx.store.read_geometry_hints([key], POLICY.read_page_bytes).hints
        assert hint.rows == ctx.view.size.height
        assert hint.logical_rows == sum(row['logical_rows'] for row in ctx.view.segments)

    def test_inherited_geometry_uses_selected_revision(self, seeded):
        """An ancestor update must not invalidate a descendant's frozen revision."""
        db, store = seeded
        key = key_for(store)
        assert store.write_geometry_hints([(key, (7, 1))])
        db.transcript_compression_split(store.session_id, 'synthetic-child',
                                       db.transcript_cutoff(store.session_id), source='cli')
        child = store.for_session('synthetic-child')
        store.append_batch('synthetic-capture', 2, batch(segment='later-segment', revision=True))
        descriptor = child.lookup_entry(child.session_id, 'entry')
        selected = GeometryHintKey.from_descriptor(descriptor, key.profile_key, False)
        assert selected == key
        assert child.read_geometry_hints([selected], POLICY.read_page_bytes).hints == (GeometryHint(key, 7, 1),)
        own = store.lookup_entry(store.session_id, 'entry')
        assert not store.read_geometry_hints([
            GeometryHintKey.from_descriptor(own, key.profile_key, False)], POLICY.read_page_bytes).hints
        db.ensure_session('synthetic-other', source='cli')
        other = store.for_session('synthetic-other')
        other.open_capture('synthetic-capture')
        other.append_batch('synthetic-capture', 1, batch('Other synthetic source'))
        other_key = replace(key, session_id=other.session_id)
        assert other.write_geometry_hints([(other_key, (11, 1))])
        assert child.read_geometry_hints([key, other_key], POLICY.read_page_bytes).hints == (
            GeometryHint(key, 7, 1), GeometryHint(other_key, 11, 1))

    @pytest.mark.parametrize('case', ['corrupt', 'deletion', 'older-database'])
    def test_disposable_geometry_never_mutates_source(self, seeded, monkeypatch, case):
        """Cache repair, cascade deletion, and additive schema creation must preserve source ownership."""
        db, store = seeded
        key = key_for(store)
        assert store.write_geometry_hints([(key, (7, 1))])
        before = source_state(db)
        if case == 'corrupt':
            with db._lock:
                db._conn.execute('PRAGMA ignore_check_constraints=ON')
                db._conn.execute('UPDATE ui_geometry_hints_v1 SET rows=-1')
                db._conn.execute('PRAGMA ignore_check_constraints=OFF')
            result = store.read_geometry_hints([key], POLICY.read_page_bytes)
            assert result.corrupt == (key,) and not result.hints
            assert store.write_geometry_hints([(key, None)])
            assert source_state(db) == before
        elif case == 'deletion':
            db.ensure_session('synthetic-survivor', source='cli')
            other = store.for_session('synthetic-survivor')
            other.open_capture('synthetic-capture')
            other.append_batch('synthetic-capture', 1, batch('Surviving synthetic source'))
            assert other.write_geometry_hints([(replace(key, session_id=other.session_id), (9, 1))])
            expected = other.read_source('source', 0, POLICY.read_page_bytes)
            db.delete_session(store.session_id)
            assert not store.read_geometry_hints([key], POLICY.read_page_bytes).hints
            assert other.read_source('source', 0, POLICY.read_page_bytes) == expected
        else:
            with db._lock:
                db._conn.execute('DROP TABLE ui_geometry_hints_v1')
            path = db.db_path
            db.close()
            statements = []
            connect = sqlite3.connect
            def traced_connect(*args, **kwargs):
                connection = connect(*args, **kwargs)
                connection.set_trace_callback(statements.append)
                return connection
            with monkeypatch.context() as patch:
                patch.setattr(sqlite3, 'connect', traced_connect)
                reopened = SessionDB(path)
            try:
                assert TranscriptStore(reopened, store.session_id).write_geometry_hints([(key, (3, 1))])
                assert source_state(reopened) == before
                assert not any('VACUUM' in statement.upper() for statement in statements)
            finally:
                reopened.close()

    @pytest.mark.asyncio
    @pytest.mark.parametrize('case', ['database', 'entry', 'validation'])
    async def test_geometry_caps_hold_after_each_batch(self, seeded, monkeypatch, case):
        """Rebuildable geometry must stay bounded after each transaction and reopen."""
        db, store = seeded
        if case == 'validation':
            for name in ('geometry_hint_records', 'geometry_hint_profiles_per_entry'):
                for value in (0, -1):
                    with pytest.raises(ValueError):
                        replace(POLICY, **{name: value})
            return
        store.policy = replace(POLICY, geometry_hint_records=3,
                               geometry_hint_profiles_per_entry=2 if case == 'entry' else 8)
        before = source_state(db)
        for index in range(8):
            assert store.write_geometry_hints([(key_for(store, index), (index + 1, 1))])
            with db._lock:
                total, = db._conn.execute('SELECT COUNT(*) FROM ui_geometry_hints_v1').fetchone()
                maximum, = db._conn.execute('SELECT MAX(n) FROM (SELECT COUNT(*) n FROM '
                    'ui_geometry_hints_v1 GROUP BY session_id,entry_id,revision)').fetchone()
            assert total <= 3 and maximum <= store.policy.geometry_hint_profiles_per_entry
        window = cache_window(store, monkeypatch)
        window._record_geometry_hints(store.read_geometry_hints([key_for(store, 7)], POLICY.read_page_bytes))
        await window.evict_caches()
        assert not window.geometry_known
        assert source_state(db) == before
        path = db.db_path
        db.close()
        reopened = SessionDB(path)
        try:
            resumed = TranscriptStore(reopened, store.session_id)
            assert resumed.read_geometry_hints([key_for(store, 7)], POLICY.read_page_bytes).hints
            assert not resumed.read_geometry_hints([key_for(store, 0)], POLICY.read_page_bytes).hints
            assert source_state(reopened) == before
        finally:
            reopened.close()
            window.close()

    @pytest.mark.parametrize('failure', [sqlite3.OperationalError, sqlite3.DatabaseError, RuntimeError])
    def test_geometry_write_errors_follow_error_table(self, seeded, monkeypatch, caplog, failure):
        """A failed cache write must leave archive admission usable and stop only fatal cache writes."""
        db, store = seeded
        key = key_for(store)
        original = db._execute_write
        failures = (sqlite3.IntegrityError, failure) if failure is sqlite3.OperationalError else (failure,)
        for error in failures:
            with monkeypatch.context() as patch:
                def fail(_write):
                    raise error('synthetic cache failure')
                patch.setattr(db, '_execute_write', fail)
                assert not store.write_geometry_hints([(key, (3, 1))])
            assert caplog.records[-1].exc_info
        assert store.read_source('source', 0, POLICY.read_page_bytes).records[0]['text'] == 'synthetic output'
        store.append_batch('synthetic-capture', 2, batch('Next source', 'next', 'next-source', 'next-segment'))
        assert store.read_source('next-source', 0, POLICY.read_page_bytes).records[0]['text'] == 'Next source'
        if failure is sqlite3.DatabaseError:
            count = len(caplog.records)
            guard = Mock(side_effect=AssertionError('disabled hint writes must not reach SQL'))
            monkeypatch.setattr(db, '_execute_write', guard)
            assert not store.for_session(store.session_id).write_geometry_hints([(key, None)])
            assert not store.write_geometry_hints([(key, (4, 1))])
            guard.assert_not_called()
            assert len(caplog.records) == count
            monkeypatch.setattr(db, '_execute_write', original)
        else:
            assert store.write_geometry_hints([(key, (4, 1))])

    @pytest.mark.asyncio
    @pytest.mark.parametrize('case', ['skips', 'bounds', 'release', 'replacement'])
    async def test_measurement_queues_only_changed_hints(self, measured, monkeypatch, case):
        """Measurement must preserve selected geometry and retain charges until workers finish."""
        ctx, window = measured, measured.window
        profile = GeometryProfile.from_panel(window.panel)
        key = GeometryHintKey.from_descriptor(ctx.view.descriptor, profile.key, ctx.view.collapsed)
        if case == 'skips':
            queued = Mock()
            monkeypatch.setattr(window, '_queue_geometry_hint', queued)
            window._measure_geometry(profile, lambda: False)
            window._measure_geometry(replace(profile, width=profile.width + 1), lambda: True)
            window._page_descriptors['entry'] = dict(ctx.view.descriptor, current_revision=0)
            window._measure_geometry(profile, lambda: True)
            window._page_descriptors['entry'] = dict(ctx.view.descriptor, current_revision=2)
            window._measure_geometry(profile, lambda: True)
            window._page_descriptors['entry'] = dict(ctx.view.descriptor, source_session_id='synthetic-other')
            window._measure_geometry(profile, lambda: True)
            window._page_descriptors['entry'] = ctx.view.descriptor
            ctx.view.display = False
            window._measure_geometry(profile, lambda: True)
            ctx.view.display = True
            with monkeypatch.context() as patch:
                patch.setattr(ctx.view.parent, 'collapsed', True, raising=False)
                window._measure_geometry(profile, lambda: True)
            queued.assert_not_called()
            window._measure_geometry(profile, lambda: True)
            queued.assert_called_once_with(key, (ctx.view.size.height,
                sum(row['logical_rows'] for row in ctx.view.segments)))
        elif case == 'bounds':
            bare = cache_window(ctx.store, monkeypatch, metadata_cache_entries=2, page_entries=2)
            try:
                keys = [replace(key, profile_key=f'{index:064x}') for index in range(5)]
                for current in keys:
                    bare._queue_geometry_hint(current, (3, 1))
                assert list(bare.geometry_queue) == keys[-2:]
                assert len(bare.height_reservations) == 2
                before = dict(bare.geometry_queue)
                original = bare.ledger.reserve
                with monkeypatch.context() as patch:
                    patch.setattr(bare.ledger, 'reserve', Mock(side_effect=CapacityError('synthetic capacity')))
                    assert not bare._queue_geometry_hint(keys[-1], (5, 1))
                assert dict(bare.geometry_queue) == before
                for current in keys[:3]:
                    bare._record_geometry_hints(GeometryHints((GeometryHint(current, 3, 1),)))
                bare._record_geometry_hints(GeometryHints((GeometryHint(keys[1], 3, 1),)))
                bare._record_geometry_hints(GeometryHints((GeometryHint(keys[3], 3, 1),)))
                assert list(bare.geometry_known) == [keys[1], keys[3]]
                assert bare.ledger.metadata == 0
                assert not bare._queue_geometry_hint(keys[1], (3, 1))
                assert list(bare.geometry_known) == [keys[3], keys[1]]
                with monkeypatch.context() as patch:
                    patch.setattr(bare.ledger, 'reserve', Mock(side_effect=CapacityError('synthetic capacity')))
                    bare._record_geometry_hints(GeometryHints((GeometryHint(keys[4], 3, 1),)))
                assert keys[4] not in bare.geometry_known
                assert bare.ledger.reserve == original
                batches = []
                bare.policy = replace(bare.policy, metadata_cache_entries=8)
                bare.ledger.policy = ctx.store.policy = bare.policy
                monkeypatch.setattr(ctx.store, 'write_geometry_hints', lambda changes:
                                    batches.append(changes) or True)
                for current in keys:
                    bare._record_geometry_hints(GeometryHints(corrupt=(current,)))
                await bare._write_geometry_hints()
                assert [len(batch) for batch in batches] == [2, 2, 1]
                assert all(pair is None for batch in batches for _key, pair in batch)
            finally:
                bare.close()
                assert bare.ledger.payload_bytes == bare.ledger.metadata == 0
        elif case == 'release':
            original = ctx.store.write_geometry_hints
            started, release = threading.Event(), threading.Event()
            def held(changes):
                started.set()
                assert release.wait(5)
                return original(changes)
            window._queue_geometry_hint(key, (8, 1))
            monkeypatch.setattr(ctx.store, 'write_geometry_hints', held)
            worker = asyncio.create_task(window._write_geometry_hints())
            try:
                assert await asyncio.to_thread(started.wait, 5)
                in_flight = window.ledger.payload_bytes
                assert ('hint', window._geometry_queue_serial) not in window.height_reservations
                await window.evict_caches()
                assert not window.geometry_known and not window.geometry_queue
                assert window.ledger.payload_bytes > 0
                assert window.ledger.payload_bytes <= in_flight
                window._record_geometry_hints(GeometryHints((GeometryHint(key, 3, 1),)))
                window._queue_geometry_hint(replace(key, profile_key='f' * 64), (4, 1))
                window.close()
                assert not window.height_reservations
                assert window.ledger.payload_bytes > 0
            finally:
                release.set()
                await worker
            assert not window.geometry_known and not window.geometry_queue
            assert window.ledger.payload_bytes == 0
            monkeypatch.setattr(ctx.store, 'write_geometry_hints', original)
            assert original([(key, (8, 1))])
            first = ctx.db._conn.execute('SELECT written FROM ui_geometry_hints_v1').fetchone()[0]
            assert original([(key, (8, 1))])
            assert ctx.db._conn.execute('SELECT written FROM ui_geometry_hints_v1').fetchone()[0] == first
        else:
            keys = [replace(key, profile_key=f'{index:064x}') for index in range(3)]
            for current in keys:
                window._queue_geometry_hint(current, (3, 1))
            window._queue_geometry_hint(keys[0], None)
            assert list(window.geometry_queue) == [keys[1], keys[2], keys[0]]
            previous = dict(window.geometry_queue)
            with monkeypatch.context() as patch:
                patch.setattr(window.ledger, 'reserve', Mock(side_effect=CapacityError('synthetic capacity')))
                assert not window._queue_geometry_hint(keys[0], (7, 1))
            assert dict(window.geometry_queue) == previous
            window._queue_geometry_hint(keys[0], (7, 1))
            await window._write_geometry_hints()
            assert ctx.store.read_geometry_hints([keys[0]], POLICY.read_page_bytes).hints == (
                GeometryHint(keys[0], 7, 1),)
            assert not window.geometry_queue
            assert not window._queue_geometry_hint(keys[0], (7, 1))

    @pytest.mark.asyncio
    async def test_hint_query_and_recording_step(self, seeded, monkeypatch):
        """Bounded reads must report corrupt keys without admitting values past their byte limit."""
        db, store = seeded
        keys = [key_for(store, index) for index in range(3)]
        assert store.write_geometry_hints([(key, (index + 3, 1)) for index, key in enumerate(keys)])
        with db._lock:
            db._conn.execute('PRAGMA ignore_check_constraints=ON')
            db._conn.execute('UPDATE ui_geometry_hints_v1 SET logical_rows=-1 WHERE profile_key=?',
                             (keys[1].profile_key,))
            db._conn.execute('PRAGMA ignore_check_constraints=OFF')
        one = store.read_geometry_hints([keys[0]], POLICY.read_page_bytes)
        bounded = store.read_geometry_hints(keys, one.byte_size)
        assert bounded.hints == one.hints and not bounded.corrupt
        result = store.read_geometry_hints(keys, POLICY.read_page_bytes)
        assert result.corrupt == (keys[1],)
        assert result.hints == (GeometryHint(keys[0], 3, 1), GeometryHint(keys[2], 5, 1))
        window = cache_window(store, monkeypatch)
        before = source_state(db)
        try:
            window._record_geometry_hints(result)
            assert dict(window.geometry_known) == {keys[0]: (3, 1), keys[2]: (5, 1)}
            assert list(window.geometry_queue) == [keys[1]]
            await window._write_geometry_hints()
            assert not store.read_geometry_hints([keys[1]], POLICY.read_page_bytes).corrupt
            assert source_state(db) == before
        finally:
            window.close()
            assert window.ledger.payload_bytes == window.ledger.metadata == 0
