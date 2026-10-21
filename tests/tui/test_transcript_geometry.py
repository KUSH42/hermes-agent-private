"""Disposable geometry must preserve source and bound every retained cache owner."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, ExitStack
from contextvars import ContextVar
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import pytest_asyncio

from hermes_state import SessionDB
from hermes_cli.tui.transcript import geometry
from hermes_cli.tui.transcript.geometry import (GeometryHint, GeometryHintKey, GeometryHints,
                                               GeometryProfile, GeometrySlot, GeometryBlock)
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


def slot_window(store, monkeypatch):
    """Exercise charged inputs without creating a second layout or navigation owner."""
    window = cache_window(store, monkeypatch, page_entries=4)
    window.panel._vertical_scrollbar = SimpleNamespace(grabbed=None)
    monkeypatch.setattr(window, 'schedule', Mock())
    window._extent = dict(first_seq=1, last_seq=8, entries=8, logical_rows=32)
    window._sync_slot_table((store.session_id, 1, 1), GeometryProfile.from_panel(window.panel), [])
    window._apply_slot_inputs()
    return window


def example_slots(table):
    keys = [GeometryHintKey(table.session_id, str(index), 1, table.profile_key, False)
            for index in range(1, 5)]
    return (GeometrySlot(1, keys[0], 2, hint=(10, 2)),
            GeometrySlot(2, keys[1], 3, hint=(7, 2)),
            GeometrySlot(3, keys[2], 6, (table.session_id, 'root'), True, (8, 6)),
            GeometrySlot(4, keys[3], 4))


def seed_range_archive(store, count):
    """Use one mixed generator at both archive sizes; source text remains synthetic."""
    pending, operation = [], 0
    for sequence in range(1, count + 1):
        text = (f'Synthetic source {sequence:05d}\n' if sequence % 4 else
                f'Synthetic wrapped source {sequence:05d} ' + 'wide words ' * 80 + '\n')
        records = batch(text, str(sequence), f'source-{sequence}', f'segment-{sequence}')
        if sequence % 8 == 1:
            records[0]['kind'] = 'reasoning'
            records[-1]['metadata'].update(channel='reasoning', projection_kind='prose')
        elif sequence % 8 == 2:
            records[0]['parent_entry_id'] = str(sequence - 1)
            records[-1]['metadata'].update(channel='reasoning', projection_kind='prose')
        elif sequence % 8 == 3:
            records[0]['kind'] = 'code'
            records[-1]['segments'][0]['continuation'] = dict(language='python')
        elif sequence % 8 == 4:
            records[-1]['metadata']['formatting_fallback'] = 'plain-text'
            records[-1]['segments'][0]['continuation'] = dict(formatting_fallback='plain-text')
        pending.extend(records)
        if sequence % 32 == 0 or sequence == count:
            operation += 1
            store.append_batch('synthetic-capture', operation, pending)
            pending = []
    return operation


async def settle_slots(window):
    """Let optional work finish, then apply inputs through real reconciliation."""
    for _index in range(20):
        if window.task is not None:
            await window.task
        if window._slot_worker_task is not None:
            await window._slot_worker_task
        if window.slot_table is not None and not window.slot_table.pending:
            return
        window.schedule()
    raise AssertionError('Geometry inputs did not settle')


def range_source_state(db):
    """Resume opens a capture; compare source and revisions separately from its empty receipt."""
    return {key: value for key, value in source_state(db).items()
            if key not in ('ui_receipts', 'ui_source_selections')}


@asynccontextmanager
async def mounted_range(tmp_path, monkeypatch):
    """Hold the actual hint writer while mounted navigation and corrections compete."""
    from tests.tui.test_transcript_rollout import make_app, ready
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    monkeypatch.setenv('HERMES_HOME', str(tmp_path / 'home'))
    db, store = make_store(tmp_path)
    seed_range_archive(store, 160)
    app = make_app(db, store.session_id)
    release, entered = threading.Event(), threading.Event()
    try:
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            window = app._output_panel.history_window
            assert await window.seek_sequence(80)
            await settle_slots(window)
            await drain_hints(window)
            panel = window.panel
            panel._scroll_by_user(-1, animate=False)
            await pilot.pause()
            await settle_slots(window)
            write = window.service.store.write_geometry_hints
            def held(changes):
                entered.set()
                assert release.wait(10), 'Hint writer was not released'
                return write(changes)
            monkeypatch.setattr(window.service.store, 'write_geometry_hints', held)
            view = next(iter(window.views.values()))
            key = GeometryHintKey.from_descriptor(view.descriptor,
                GeometryProfile.from_panel(panel).key, view.collapsed)
            window._queue_geometry_hint(key, (view.size.height + 1, 1))
            assert await asyncio.to_thread(entered.wait, 2)
            try:
                yield SimpleNamespace(app=app, pilot=pilot, window=window,
                                      panel=panel, db=db, store=window.service.store,
                                      service=window.service)
            finally:
                release.set()
                window.close()
                if window._slot_worker_task is not None:
                    await window._slot_worker_task
                await drain_hints(window)
    finally:
        release.set()
        db.close()


def queue_range_correction(window):
    table = window.slot_table
    slot = table.blocks[0].slots[0]
    assert window._queue_slot_input(table, 0, 'measurement',
                                   (slot.sequence, slot.key, (slot.rows + 100, slot.logical_rows)))
    return table


async def resize_range(ctx):
    from tests.tui.test_transcript_frame_continuity import FrameRecorder
    recorder = FrameRecorder(ctx, 'geometry-resize')
    try:
        recorder.expect_resize((160, 48))
        await ctx.pilot.resize_terminal(160, 48)
        await recorder.resize_painted.wait()
        if ctx.window.task is not None:
            await ctx.window.task
    finally:
        recorder.close()


async def resume_slot_probe(path, session):
    """A new process observes body calls, hint hits, SQL, and the estimate oracle."""
    from tests.tui.test_transcript_rollout import make_app, ready
    db = SessionDB(Path(path))
    app = make_app(db, session)
    stored = {tuple(row) for row in db._conn.execute(
        'SELECT session_id,entry_id,revision,profile_key,collapsed FROM ui_geometry_hints_v1')}
    counts = dict(body=0, descriptors=0, hints=0, roots=0, exact_unmounted=0, layout_matches=0)
    sql = []
    db._conn.set_trace_callback(sql.append)
    body = TranscriptStore.read_segments
    preparation = TranscriptWindowController._prepare_slot_block
    preparing = ContextVar('geometry_preparation', default=False)
    async def prepare(owner, *args, **kwargs):
        token = preparing.set(True)
        try:
            return await preparation(owner, *args, **kwargs)
        finally:
            preparing.reset(token)
    def read_body(owner, *args, **kwargs):
        assert not preparing.get(), 'Geometry preparation reads an unmounted body'
        counts['body'] += 1
        return body(owner, *args, **kwargs)
    def counted(function, name):
        def read(owner, *args, **kwargs):
            if preparing.get():
                counts[name] += 1
            return function(owner, *args, **kwargs)
        return read
    from unittest.mock import patch
    try:
        with ExitStack() as patches:
            patches.enter_context(patch.object(TranscriptStore, 'read_segments', read_body))
            patches.enter_context(patch.object(TranscriptWindowController, '_prepare_slot_block', prepare))
            for method, name in (('page_entries', 'descriptors'), ('read_geometry_hints', 'hints'), ('lookup_entry', 'roots')):
                patches.enter_context(patch.object(TranscriptStore, method, counted(getattr(TranscriptStore, method), name)))
            async with app.run_test(size=(80, 24)):
                await ready(app)
                window = app._output_panel.history_window
                await settle_slots(window)
                await drain_hints(window)
                table = window.slot_table
                assert table is not None and table.blocks
                for block in table.blocks.values():
                    assert block.state == 'prepared'
                    for slot in block.slots:
                        if slot.root_collapsed:
                            expected = 0
                        elif slot.hint is None:
                            expected = max(1, slot.logical_rows) + 1
                        else:
                            rows, logical = slot.hint
                            expected = rows if logical in (0, slot.logical_rows) else (
                                rows * slot.logical_rows + logical - 1) // logical
                            if (slot.key.entry_id not in window.views and logical == slot.logical_rows
                                    and slot.key.values in stored):
                                counts['exact_unmounted'] += 1
                        assert slot.rows == expected
                        view = window.views.get(slot.key.entry_id)
                        if (view is not None and view.display and not slot.root_collapsed
                                and slot.hint is not None and slot.hint[1] == slot.logical_rows
                                and slot.logical_rows == sum(item['logical_rows'] for item in view.segments)):
                            assert view.size.height == slot.rows
                            counts['layout_matches'] += 1
                before = counts['body']
                await window._prepare_slot_blocks(table)
                assert counts['body'] == before
                counts.update(slots=sum(len(block.slots) for block in table.blocks.values()),
                              total=table.range_rows(1, table.end),
                              source=hashlib.sha256(json.dumps(range_source_state(db), sort_keys=True,
                                                               default=str).encode()).hexdigest())
                report = dict(counts)
                report['phases'] = dict(resume=dict(counts, sql_statements=len(sql)))
                body_before, sql_before = counts['body'], len(sql)
                assert await window.seek_sequence(1)
                await settle_slots(window)
                assert window.views
                report['phases']['browse'] = dict(body=counts['body'] - body_before, sql_statements=len(sql) - sql_before)
                window.close()
                if window._slot_worker_task is not None:
                    await window._slot_worker_task
                await drain_hints(window)
    finally:
        db.close()
    return report


class TestRangeCorrection:
    @pytest.mark.asyncio
    async def test_unpublished_slot_keeps_average_without_an_invalid_hint_key(self, tmp_path, monkeypatch):
        """An unpublished entry must not abort preparation or foreground reconciliation."""
        db, store = make_store(tmp_path)
        operation = seed_range_archive(store, 2)
        store.append_batch('synthetic-capture', operation + 1,
                           [dict(record='entry', entry_id='unpublished', kind='prose')])
        window = slot_window(store, monkeypatch)
        try:
            window._extent = store.history_extent()
            profile = GeometryProfile.from_panel(window.panel)
            window._sync_slot_table(store.read_token(), profile, [])
            window._apply_slot_inputs()
            table = window.slot_table
            block = await window._prepare_slot_block(table, 0, store)
            assert [slot.sequence for slot in block.slots] == [1, 2]
            assert window._queue_slot_input(table, 0, 'block', block)
            window._apply_slot_inputs()
            assert table.range_rows(1, 3) == block.total + table.average_rows
            pending = store.lookup_entry(store.session_id, 'unpublished')
            assert pending['current_revision'] == 0
            window._sync_slot_table(store.read_token(), profile, [pending])
            store.append_batch('synthetic-capture', operation + 2,
                               batch('Synthetic published output', 'unpublished',
                                     'published-source', 'published-segment')[1:])
            window._extent = store.history_extent()
            window._sync_slot_table(store.read_token(), profile, [])
            window._apply_slot_inputs()
            published = await window._prepare_slot_block(table, 0, store)
            assert [slot.sequence for slot in published.slots] == [1, 2, 3]
            assert published.slots[-1].key.revision == 1
        finally:
            window.close()
            assert window.ledger.payload_bytes == window.ledger.metadata == 0
            db.close()

    @pytest.mark.asyncio
    async def test_unpin_during_pass_keeps_source_when_estimates_change(self, tmp_path, monkeypatch):
        """A pass that starts pinned must capture the reader before applying late estimates."""
        async with mounted_range(tmp_path, monkeypatch) as ctx:
            window, panel = ctx.window, ctx.panel
            await ctx.service.return_to_live()
            await settle_slots(window)
            await ctx.pilot.pause(.05)
            assert panel.scroll_state.value == 'pinned'
            entered, release = threading.Event(), threading.Event()
            original = ctx.store.history_extent
            def held(*args, **kwargs):
                entered.set()
                assert release.wait(5), 'Foreground extent read was not released'
                return original(*args, **kwargs)
            with monkeypatch.context() as patch:
                patch.setattr(ctx.store, 'history_extent', held)
                window.schedule()
                try:
                    assert await asyncio.to_thread(entered.wait, 2)
                    panel._scroll_by_user(panel.scroll_y - 6, animate=False)
                    await ctx.pilot.pause(.05)
                    before = window.capture_anchor(store=False)
                    assert before is not None and panel.scroll_state.value == 'anchored'
                    queue_range_correction(window)
                finally:
                    release.set()
                await window.task
            await settle_slots(window)
            after = window.capture_anchor(store=False)
            assert after == before

    @pytest.mark.asyncio
    @pytest.mark.parametrize('event_kind', ['wheel', 'keyboard', 'scrollbar'])
    async def test_delayed_geometry_preserves_every_painted_source_row(self, tmp_path, monkeypatch, event_kind):
        """Every eligible paint must retain the source row plus accepted user movement."""
        from textual import events
        from textual.scrollbar import ScrollTo
        from tests.tui.test_transcript_frame_continuity import FrameRecorder
        async with mounted_range(tmp_path, monkeypatch) as ctx:
            window, panel = ctx.window, ctx.panel
            recorder = FrameRecorder(ctx, 'range-' + event_kind)
            try:
                visible = [strip.text for strip in ctx.app.screen._compositor.render_strips()]
                markers = [(row, re.search(r'Synthetic (?:wrapped )?source \d+', text))
                           for row, text in enumerate(visible)]
                markers = [(row, match[0]) for row, match in markers if match]
                assert markers, visible
                row, marker = markers[len(markers) // 2]
                recorder.watch_marker(marker, row)
                rows = window._user_scroll_rows
                scroll = panel.scroll_y
                queue_range_correction(window)
                if event_kind == 'wheel':
                    panel.post_message(events.MouseScrollDown(panel, 1, 1, 0, 1, 0, False, False, False))
                elif event_kind == 'keyboard':
                    panel.focus()
                    await ctx.pilot.press('down')
                else:
                    panel.vertical_scrollbar.post_message(ScrollTo(y=panel.scroll_y + 1, animate=False))
                await ctx.pilot.pause(.1)
                await settle_slots(window)
                await ctx.pilot.pause(.05)
                assert recorder.frames
                for frame in recorder.frames:
                    event = recorder.events[frame['event_sequence']]
                    # Textual paints at integer scroll offsets during smooth keyboard movement.
                    expected = row - (round(scroll + event['user_rows'] - rows) - round(scroll))
                    if panel.content_region.y <= expected < panel.content_region.bottom:
                        assert [index for index, text in enumerate(frame['rows']) if marker in text] == [expected], (
                            event_kind, marker, expected, frame)
            finally:
                recorder.close()

    @pytest.mark.asyncio
    @pytest.mark.parametrize('pinned', [False, True], ids=['reading', 'pinned'])
    async def test_geometry_corrections_preserve_reading_and_pinned_follow(self, tmp_path, monkeypatch, pinned):
        """Appending output during delayed corrections must retain focus and the pane's follow contract."""
        async with mounted_range(tmp_path, monkeypatch) as ctx:
            window, panel = ctx.window, ctx.panel
            if pinned:
                await ctx.service.return_to_live()
                await settle_slots(window)
                await ctx.pilot.pause(.05)
            before = panel.scroll_state
            anchor = window.capture_anchor(store=False)
            focused = ctx.app.focused
            queue_range_correction(window)
            ctx.service.begin_turn('Synthetic appended question')
            ctx.service.write_assistant('Synthetic appended output\n')
            ctx.service.flush_assistant()
            from tests.tui.test_transcript_panel_integration import settle
            await settle(ctx)
            await settle_slots(window)
            assert ctx.app.focused is focused
            assert panel.scroll_state == before
            if pinned:
                assert window.at_live_edge and panel.scroll_y == panel.max_scroll_y
            else:
                assert window.capture_anchor(store=False) == anchor

    @pytest.mark.asyncio
    async def test_region_titles_and_gaps_stay_outside_range_totals(self, tmp_path, monkeypatch):
        """Unloaded entry totals must exclude reasoning-region chrome even when a page starts inside a run."""
        async with mounted_range(tmp_path, monkeypatch) as ctx:
            table = ctx.window.slot_table
            expected = sum(slot.rows for block in table.blocks.values() for slot in block.slots)
            assert table.range_rows(1, 160) == expected
            assert ctx.window.reasoning.regions
            assert await ctx.window.seek_sequence(82)
            await settle_slots(ctx.window)
            assert ctx.window.slot_table.range_rows(1, 160) == expected

    @pytest.mark.asyncio
    async def test_reconcile_keeps_source_and_extent_on_unchanged_reasoning_page(self, tmp_path, monkeypatch):
        """A pass without page or geometry inputs must leave source, scroll offset, and extent unchanged."""
        async with mounted_range(tmp_path, monkeypatch) as ctx:
            window, panel = ctx.window, ctx.panel
            await settle_slots(window)
            before = (tuple(window.page_entry_ids), window.capture_anchor(store=False),
                      panel.scroll_y, panel.virtual_size.height)
            updated = Mock(wraps=window.top.update)
            monkeypatch.setattr(window.top, 'update', updated)
            for _number in range(3):
                await window.reconcile()
                await ctx.pilot.pause(.05)
                assert (tuple(window.page_entry_ids), window.capture_anchor(store=False),
                        panel.scroll_y, panel.virtual_size.height) == before
            updated.assert_not_called()
            window.top.update('Synthetic previous status')
            window.top.set_range(window.top.start, window.top.end, window.top.aggregate_height)
            assert window.top.content == ''
            queue_range_correction(window)
            await window.task
            await ctx.pilot.pause(.05)
            assert (tuple(window.page_entry_ids), window.capture_anchor(store=False)) == before[:2]
            assert panel.virtual_size.height != before[3]
            restore, replaced = window.restore_anchor, False
            async def replace_after_paint(*args, **kwargs):
                nonlocal replaced
                result = await restore(*args, **kwargs)
                if not replaced:
                    replaced = True
                    window._clear_slot_tables(rebuild=True)
                return result
            monkeypatch.setattr(window, 'restore_anchor', replace_after_paint)
            await window.reconcile()
            assert replaced
            assert window._slot_published_serial != window._slot_current.serial

    @pytest.mark.asyncio
    @pytest.mark.parametrize('moving', [False, True], ids=['stationary', 'moving'])
    async def test_scrollbar_drag_defers_pending_inputs_until_release(self, tmp_path, monkeypatch, moving):
        """Drag corrections must preserve the release source instead of reapplying the pointer fraction."""
        from textual.geometry import Offset
        from textual.scrollbar import ScrollTo
        async with mounted_range(tmp_path, monkeypatch) as ctx:
            window, panel = ctx.window, ctx.panel
            scrollbar = panel.vertical_scrollbar
            scrollbar.grabbed = Offset(0, 0)
            await ctx.pilot.pause(.01)
            before = window.slot_table.range_rows(1, 32)
            average = window.slot_table.average_rows
            table = queue_range_correction(window)
            if moving:
                scrollbar.post_message(ScrollTo(y=panel.scroll_y + 1, animate=False))
            await ctx.pilot.pause(.05)
            if window.task is not None:
                await window.task
            assert table.pending and table.range_rows(1, 32) == before
            assert table.average_rows == average
            anchor = window.capture_anchor(store=False)
            focus = ctx.app.focused
            scrollbar.grabbed = None
            await ctx.pilot.pause(.05)
            await settle_slots(window)
            assert window.capture_anchor(store=False) == anchor
            assert ctx.app.focused is focus
            assert table.range_rows(1, 32) != before and not table.pending

    @pytest.mark.asyncio
    async def test_resize_during_drag_rebuilds_for_new_width(self, tmp_path, monkeypatch):
        """A width change must invalidate pending old-width inputs while a drag stays active."""
        from textual.geometry import Offset
        async with mounted_range(tmp_path, monkeypatch) as ctx:
            window, panel = ctx.window, ctx.panel
            old = queue_range_correction(window)
            panel.vertical_scrollbar.grabbed = Offset(0, 0)
            anchor = window.capture_anchor(store=False)
            await resize_range(ctx)
            assert window._slot_current is not old, (ctx.app.size, panel.size, GeometryProfile.from_panel(panel))
            assert not old.pending
            assert window.slot_table.profile_key == GeometryProfile.from_panel(panel).key
            if window._slot_worker_task is not None:
                await window._slot_worker_task
            assert window.slot_table.pending
            panel.vertical_scrollbar.grabbed = None
            await ctx.pilot.pause(.05)
            await settle_slots(window)
            after = window.capture_anchor(store=False)
            assert after.entry_id == anchor.entry_id
            assert after.source_id == anchor.source_id
            assert ctx.app.focused is not None

    @pytest.mark.asyncio
    @pytest.mark.parametrize('case', ['session', 'seek', 'profile'])
    async def test_late_geometry_cannot_publish(self, tmp_path, monkeypatch, case):
        """Late optional reads must not replace current navigation or record stale-profile hints."""
        async with mounted_range(tmp_path, monkeypatch) as ctx:
            window = ctx.window
            table = window.slot_table
            entered, release = threading.Event(), threading.Event()
            original = ctx.store.read_geometry_hints
            recorded = Mock(wraps=window._record_geometry_hints)
            def held(*args):
                entered.set()
                assert release.wait(5), 'Hint read was not released'
                return original(*args)
            monkeypatch.setattr(ctx.store, 'read_geometry_hints', held)
            monkeypatch.setattr(window, '_record_geometry_hints', recorded)
            pending = asyncio.create_task(window._prepare_slot_block(table, 0, ctx.store))
            try:
                assert await asyncio.to_thread(entered.wait, 2)
                if case == 'session':
                    window.close()
                elif case == 'seek':
                    window._begin_navigation()
                    request, navigation = window.request_id, window._navigation_id
                else:
                    await resize_range(ctx)
                release.set()
                result = await pending
                if case == 'seek':
                    assert (window.request_id, window._navigation_id) == (request, navigation)
                else:
                    assert result is None
                    recorded.assert_not_called()
            finally:
                release.set()
                await pending

    @pytest.mark.asyncio
    @pytest.mark.parametrize('count', [100, 10_000, None], ids=['100', '10000', 'no-hints'])
    async def test_resume_reuses_exact_hints_without_unmounted_body_reads(self, tmp_path, monkeypatch, count):
        """Fresh resume must reuse unmounted hints without loading or wrapping their bodies."""
        monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
        monkeypatch.setenv('HERMES_HOME', str(tmp_path / 'home'))
        db, store = make_store(tmp_path)
        size = count or 100
        seed_range_archive(store, size)
        before = range_source_state(db)
        app = WindowApp()
        try:
            async with app.run_test(size=(80, 24)):
                window, _service = await setup_window(app, store)
                for sequence in (1, size // 2, size):
                    assert await window.seek_sequence(sequence)
                    await settle_slots(window)
                    await drain_hints(window)
                if count is None:
                    db._conn.execute('DELETE FROM ui_geometry_hints_v1')
                    db._conn.commit()
                    window._clear_geometry_hints()
                    window._clear_slot_tables(rebuild=True)
                    descriptor = next(view.descriptor for view in window.views.values()
                                      if not view.collapsed and view.display)
                    sequence = descriptor['entry_seq']
                    entered, release = threading.Event(), threading.Event()
                    write = store.write_geometry_hints
                    def held(changes):
                        entered.set()
                        assert release.wait(5), 'No-hints measurement was not released'
                        return write(changes)
                    with monkeypatch.context() as patch:
                        patch.setattr(store, 'write_geometry_hints', held)
                        patch.setattr(window, 'schedule', Mock())
                        patch.setattr(window, '_start_slot_worker', lambda: None)
                        window._measure_geometry(GeometryProfile.from_panel(window.panel), lambda: True)
                        try:
                            assert await asyncio.to_thread(entered.wait, 2)
                            await window._drop(window.entry_key(descriptor))
                            block = await window._prepare_slot_block(window.slot_table,
                                window.slot_table.block_index(sequence), store)
                            slot = next(slot for slot in block.slots if slot.sequence == sequence)
                            assert slot.hint is None and not slot.root_collapsed
                            assert slot.rows == max(1, slot.logical_rows) + 1
                        finally:
                            release.set()
                            await drain_hints(window)
                window.close()
                if window._slot_worker_task is not None:
                    await window._slot_worker_task
                await drain_hints(window)
            assert range_source_state(db) == before
            if count is None:
                db._conn.execute('DELETE FROM ui_geometry_hints_v1')
                db._conn.commit()
            path, session = str(db.db_path), store.session_id
            db.close()
            output = tmp_path / 'resumed.json'
            script = ('import asyncio,json,sys; from pathlib import Path; '
                      'from tests.tui.test_transcript_geometry import resume_slot_probe; '
                      'Path(sys.argv[3]).write_text(json.dumps(asyncio.run('
                      'resume_slot_probe(sys.argv[1],sys.argv[2]))))')
            result = await asyncio.to_thread(subprocess.run,
                [sys.executable, '-c', script, path, session, str(output)],
                capture_output=True, text=True, env=dict(os.environ))
            assert result.returncode == 0, result.stderr
            observed = json.loads(output.read_text())
            assert observed['slots'] == size
            assert observed['descriptors'] > 0 and observed['hints'] > 0
            if count is not None:
                assert observed['exact_unmounted'] > 0
                assert observed['layout_matches'] > 0
            directory = os.environ.get('SPR_RANGE_WORK_DIR')
            if directory:
                destination = Path(directory)
                destination.mkdir(parents=True, exist_ok=True)
                (destination / f'resume-{count or "no-hints"}.json').write_text(json.dumps(observed, indent=2) + '\n')
            reopened = SessionDB(Path(path))
            try:
                assert range_source_state(reopened) == before
            finally:
                reopened.close()
        finally:
            db.close()

    @pytest.mark.parametrize('case', ['prepared', 'unprepared', 'mixed', 'collapse', 'held'])
    def test_slot_table_totals_match_oracle(self, seeded, monkeypatch, case):
        """Mixed ranges must retain stored estimates, zero collapsed children, and charged held values."""
        _db, store = seeded
        window = slot_window(store, monkeypatch)
        table = window.slot_table
        try:
            if case == 'unprepared':
                assert table.range_rows(1, 8) == 32
                return
            slots = example_slots(table)
            assert window._queue_slot_input(table, 0, 'block', GeometryBlock(slots, 'prepared'))
            window._apply_slot_inputs()
            assert table.range_rows(1, 4) == 26
            assert table.range_rows(2, 3) == 11
            assert table.range_rows(1, 8) == 42
            if case == 'prepared':
                window.top.set_range(1, 2, 21)
                window.schedule.reset_mock()
                window._queue_slot_input(table, 0, 'measurement', (4, slots[3].key, (5, 4)))
                window.schedule.assert_not_called()
                window._queue_slot_input(table, 0, 'measurement', (1, slots[0].key, (100, 2)))
                window.schedule.assert_called_once()
                window._queue_slot_input(table, 0, 'measurement', (1, slots[0].key, (200, 2)))
                window._queue_slot_input(table, 0, 'measurement', (1, slots[0].key, (100, 2)))
                window._apply_slot_inputs()
                assert table.range_rows(1, 4) == 116
            elif case == 'mixed':
                table.blocks[1] = GeometryBlock(state='refused')
                assert table.range_rows(3, 8) == 21
            elif case == 'collapse':
                lookup = Mock(side_effect=AssertionError('root collapse must not read'))
                monkeypatch.setattr(store, 'lookup_entry', lookup)
                window.geometry_root_changed((table.session_id, 'root'), False)
                assert table.range_rows(1, 4) == 26
                window.geometry_root_changed((table.session_id, 'root'), True)
                window._apply_slot_inputs()
                assert table.range_rows(1, 4) == 26
                window.geometry_root_changed((table.session_id, 'root'), False)
                window._apply_slot_inputs()
                assert table.range_rows(1, 4) == 34
                key = replace(slots[3].key, collapsed=True)
                window._queue_slot_input(table, 0, 'collapse', (4, key))
                window._apply_slot_inputs()
                assert table.blocks[0].state == 'stale'
                assert table.blocks[0].slots[-1].key == key
                lookup.assert_not_called()
            elif case == 'held':
                original = window.height_reservations[('block', table.serial, 0)]
                window._queue_slot_input(table, 0, 'measurement', (1, slots[0].key, (100, 2)))
                reserve = window.ledger.reserve
                def refuse(owner, *args, **kwargs):
                    if owner == 'history-geometry-block':
                        raise CapacityError('synthetic block refusal')
                    return reserve(owner, *args, **kwargs)
                with monkeypatch.context() as patch:
                    patch.setattr(window.ledger, 'reserve', refuse)
                    window._apply_slot_inputs()
                assert table.blocks[0].state == 'held'
                assert table.range_rows(1, 4) == 26
                assert window.height_reservations[('block', table.serial, 0)] is original
                assert table.pick((1,), 4) is None
                assert not table.pending
                window._queue_slot_input(table, 0, 'extent', 8)
                window._apply_slot_inputs()
                assert table.blocks[0].state == 'stale'
                assert table.pick((1,), 4) == 0
        finally:
            window.close()
            assert window.ledger.payload_bytes == window.ledger.metadata == 0

    def test_spacer_target_maps_through_slot_estimates(self, seeded, monkeypatch):
        """Scrollbar seeks must select the height-weighted slot and skip zero-height children."""
        _db, store = seeded
        window = slot_window(store, monkeypatch)
        table = window.slot_table
        try:
            window._queue_slot_input(table, 0, 'block', GeometryBlock(example_slots(table), 'prepared'))
            window._apply_slot_inputs()
            assert [table.sequence_at(1, 4, row) for row in (0, 9, 10, 20, 21, 25)] == [1, 1, 2, 2, 4, 4]
            assert table.sequence_at(1, 8, 30) == 6
            window.top.set_range(1, 8, table.range_rows(1, 8))
            from textual.geometry import Region
            monkeypatch.setattr(type(window.panel), 'content_region', property(lambda _: Region(0, 21, 80, 24)))
            assert window._spacer_target(window.top, 'backward') == ('sequence', 4)
        finally:
            window.close()

    @pytest.mark.asyncio
    async def test_slot_table_preparation_reads_descriptor_pages_only(self, tmp_path, monkeypatch):
        """Optional preparation must reserve before SQL and never read an unmounted body."""
        db, store = make_store(tmp_path)
        seed_range_archive(store, 10_000)
        window = slot_window(store, monkeypatch)
        table = window.slot_table
        window.policy = store.policy = replace(window.policy, page_entries=32)
        table.page_entries, table.end = 32, 10_000
        table.token = store.read_token()
        window._extent = store.history_extent()
        reads = []
        read_page = store.page_entries
        def traced(*args, **kwargs):
            reads.append(args[1])
            return read_page(*args, **kwargs)
        monkeypatch.setattr(store, 'page_entries', traced)
        monkeypatch.setattr(store, 'read_segments', Mock(side_effect=AssertionError('unmounted body read')))
        try:
            # Retiring views do not prove that this replacement table has a painted viewport.
            window._ready = True
            window.views['retiring'] = object()
            try:
                window._start_slot_worker()
                assert window._slot_worker_task is None
                window._slot_published_serial = table.serial
                window.task = asyncio.create_task(asyncio.sleep(0))
                window._start_slot_worker()
                assert window._slot_worker_task is None
                await window.task
            finally:
                window.views.clear()
                window._ready = False
            reserve = window.ledger.reserve
            def refuse(owner, *args, **kwargs):
                if owner == 'history-geometry-read':
                    raise CapacityError('synthetic read refusal')
                return reserve(owner, *args, **kwargs)
            with monkeypatch.context() as patch:
                patch.setattr(window.ledger, 'reserve', refuse)
                await window._prepare_slot_blocks(table)
            assert reads == [] and table.blocks[0].state == 'refused'
            table.blocks.clear()
            table.refused.clear()
            table.side = 0
            await window._prepare_slot_blocks(table)
            assert len(reads) == 313
            assert reads[:2] == [0, 9984]
            window._apply_slot_inputs()
            slot = table.blocks[0].slots[0]
            assert slot.rows == max(1, slot.logical_rows) + 1
        finally:
            window.close()
            assert window.ledger.payload_bytes == window.ledger.metadata == 0
            db.close()
