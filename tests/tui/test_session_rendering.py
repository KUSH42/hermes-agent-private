"""Saved reasoning must retain regions, controls, and complete producer bytes."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import sqlite3
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import pytest_asyncio
from textual.widgets import Button

from hermes_cli.tui.transcript.copy import copy_archive
from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.resources import ResidentLedger
from hermes_cli.tui.transcript.snapshot import CopySnapshot, snapshot_text
from tests.tui.test_transcript_capture import make_capture, drain
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_archive_code_controls import context
from tests.tui.test_transcript_panel_integration import produce, settle, mixed
from hermes_cli.tui.transcript.replay import HistoricalEntry, HistoricalSegment, projected_widget_count
from hermes_cli.tui.transcript.store import Page


def capture_reasoning(tmp_path, count=12, chunks=None):
    db, capture = make_capture(tmp_path)
    capture.begin_turn("Synthetic question")
    capture.reasoning("open", "Synthetic reasoning")
    source = capture._reasoning_source
    root = capture._parsers[source].initial_entry
    if chunks is None:
        chunks = ["**Synthetic opening**\n", "```python\nvalue = 1\nprint(value)\n```\n"]
        chunks += [f"Synthetic fragment {i:03d} λ\n" for i in range(count)]
    for chunk in chunks:
        capture.reasoning("append", chunk)
    capture.reasoning("close")
    capture.close_turn()
    drain(capture)
    capture.writer.finish(time.monotonic() + 5)
    capture.closed = True
    store = capture.store
    for _ in range(100):
        if store.prepare()["status"] == "ready":
            break
    else:
        raise AssertionError("Synthetic archive did not prepare")
    return db, store, root, source, "".join(chunks)


def source_snapshot(service, root, reference=None):
    return CopySnapshot.freeze(service, reasoning_source=(
        root, service.store.session_id, reference or root, service.store.read_token()))


@pytest.mark.asyncio
@pytest.mark.parametrize("descendant", [False, True])
async def test_closed_reasoning_copy_uses_source_references_not_recovery_cursor(tmp_path, descendant):
    db, store, root, source, expected = capture_reasoning(tmp_path)
    page = store.page_entries(store.session_id, None, "forward", 100, POLICY.read_page_bytes)
    child = next(row for row in page.records if row.get("parent_entry_id") == root)
    service = SimpleNamespace(store=store, policy=POLICY, ledger=ResidentLedger(POLICY),
                              generation=1, closed=False)
    snapshot = source_snapshot(service, root, child["entry_id"] if descendant else None)
    assert "".join([text async for text in snapshot_text(service, snapshot)]) == expected
    assert service.ledger.payload_bytes == service.ledger.metadata == 0
    with db._lock:
        cursor = db._conn.execute("SELECT recovery_entry_id FROM ui_sources WHERE source_id=?", (source,)).fetchone()[0]
    assert cursor != root
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(80, 24), (160, 48)])
async def test_cold_reasoning_page_keeps_one_panel_when_root_is_outside_page(tmp_path, monkeypatch, size):
    monkeypatch.setenv("HERMES_REDUCED_MOTION", "1")
    db, store, root, source, expected = capture_reasoning(tmp_path, 300)
    app = make_app(db, store.session_id)
    async with app.run_test(size=size) as pilot:
        await ready(app)
        window = app._output_panel.history_window
        assert root not in window.page_entry_ids
        regions = list(window.reasoning.regions.values())
        assert len(regions) == 1
        region = regions[0]
        assert "continued" in region.title.lower()
        assert len(region.query(".history-reasoning-toggle")) == 1
        assert not any(view.header for view in window.views.values()
                       if view.descriptor["metadata"].get("channel") == "reasoning")
        copied = Mock()
        monkeypatch.setattr(app._svc_theme, "copy_text_with_hint", copied)
        region.query_one(".history-reasoning-toggle", Button).focus()
        region.query_one(".history-reasoning-toggle", Button).press()
        await pilot.pause(.2)
        if window.task is not None:
            await window.task
        region = next(iter(window.reasoning.regions.values()))
        assert region.collapsed
        region.query_one(".history-reasoning-copy", Button).press()
        await pilot.pause()
        await asyncio.gather(*(worker.wait() for worker in app.workers if worker.group == "history-copy"))
        copied.assert_called_once_with(expected)
        assert app.focused is region.query_one(".history-reasoning-toggle", Button)
    db.close()


@pytest.mark.asyncio
async def test_region_copy_freezes_the_complete_selected_reasoning_source(tmp_path):
    """A commit after activation must not expand clipboard copy or export."""
    from hermes_cli.tui.transcript.export import ExportTarget, export_snapshot
    db, store, root, source, expected = capture_reasoning(tmp_path)
    service = SimpleNamespace(store=store, policy=POLICY, ledger=ResidentLedger(POLICY),
                              generation=1, closed=False)
    snapshot = source_snapshot(service, root)
    store.open_capture("synthetic-later")
    # An unrelated later capture must not change the selected source endpoint.
    from tests.tui.test_transcript_store import batch
    store.append_batch("synthetic-later", 1, batch("Other source", "other", "other-source", "other-segment"))
    assert "".join([text async for text in snapshot_text(service, snapshot)]) == expected
    target = ExportTarget.validate("reasoning.txt", tmp_path)
    await export_snapshot(service, snapshot, target)
    assert target.path.read_text() == expected
    assert service.ledger.payload_bytes == 0
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("projection", ["prose", "code"])
async def test_reasoning_collapse_survives_capture_and_resume(tmp_path, projection):
    """A prior-capture reasoning root must persist collapse without changing source."""
    from tests.tui.test_transcript_store import make_store, batch
    db, store = make_store(tmp_path)
    records = batch("Synthetic reason\n", "root")
    records[0]["kind"] = "reasoning"
    records[-1]["metadata"].update(channel="reasoning", projection_kind=projection)
    store.append_batch("synthetic-capture", 1, records)
    original = store.lookup_entry(store.session_id, "root")
    store.open_capture("synthetic-view")
    updated = dict(original["metadata"], user_collapse_override=True)
    store.append_batch("synthetic-view", 1, [dict(record="revision", entry_id="root",
        revision=2, sealed=True, inherit=True, metadata=updated, segments=[])])
    selected = store.lookup_entry(store.session_id, "root")
    assert selected["metadata"]["user_collapse_override"] is True
    assert selected["capture_id"] == original["capture_id"]
    assert store.read_source("source", 0, POLICY.read_page_bytes).records[0]["text"] == "Synthetic reason\n"
    forbidden = dict(updated, title="Forbidden replacement")
    with pytest.raises(sqlite3.IntegrityError):
        store.append_batch("synthetic-view", 2, [dict(record="revision", entry_id="root",
            revision=3, sealed=True, inherit=True, metadata=forbidden, segments=[])])
    assert store.lookup_entry(store.session_id, "root")["current_revision"] == 2
    db.close()


@pytest_asyncio.fixture
async def mounted(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    monkeypatch.setenv('HERMES_TYPEWRITER', '0')
    db, store, root, source, expected = capture_reasoning(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = context(app, pilot)
        ctx.db, ctx.root, ctx.source, ctx.expected = db, root, source, expected
        yield ctx
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('direction', ['forward', 'backward'])
async def test_reasoning_root_reentry_preserves_each_source_once(mounted, monkeypatch, direction):
    ctx = mounted
    original = ctx.service.store.page_entries
    def without_root(*args, **kwargs):
        page = original(*args, **kwargs)
        return replace(page, records=tuple(row for row in page.records if row['entry_id'] != ctx.root))
    with monkeypatch.context() as patch:
        patch.setattr(ctx.service.store, 'page_entries', without_root)
        await ctx.window.reconcile()
        assert 'continued' in next(iter(ctx.window.reasoning.regions.values())).title.lower()
    ctx.window.direction = direction
    await ctx.window.reconcile()
    region = next(iter(ctx.window.reasoning.regions.values()))
    assert region.title == 'Synthetic reasoning'
    entries = [view.descriptor['entry_id'] for view in region.query(HistoricalEntry)]
    assert entries.count(ctx.root) == 1 and len(entries) == len(set(entries))
    assert [view.descriptor['entry_seq'] for view in region.query(HistoricalEntry)] == sorted(
        view.descriptor['entry_seq'] for view in region.query(HistoricalEntry))
    assert len(region.query('.history-reasoning-toggle')) == 1


@pytest.mark.asyncio
async def test_missing_reasoning_root_keeps_readable_children(mounted, monkeypatch):
    ctx = mounted
    original_page, original_lookup = ctx.service.store.page_entries, ctx.service.store.lookup_entry
    monkeypatch.setattr(ctx.service.store, 'page_entries', lambda *a, **kw: replace(original_page(*a, **kw),
        records=tuple(row for row in original_page(*a, **kw).records if row['entry_id'] != ctx.root)))
    monkeypatch.setattr(ctx.service.store, 'lookup_entry', lambda session, entry, **kw:
                        None if entry == ctx.root else original_lookup(session, entry, **kw))
    await ctx.window.reconcile()
    region = next(iter(ctx.window.reasoning.regions.values()))
    assert region.title == 'Reasoning (incomplete)'
    assert region.query_one('.history-reasoning-copy', Button).disabled
    assert not region.query('.history-reasoning-toggle')
    assert region.query(HistoricalSegment)
    assert region.query('.history-copy')


@pytest.mark.asyncio
@pytest.mark.parametrize('owner', ['history-read', 'reasoning-region', 'history-widgets:'])
async def test_reasoning_capacity_keeps_the_previous_view_and_focus(mounted, monkeypatch, owner):
    from hermes_cli.tui.transcript.resources import CapacityError
    ctx = mounted
    before = dict(ctx.window.views)
    region = next(iter(ctx.window.reasoning.regions.values()))
    button = region.query_one('.history-reasoning-copy', Button)
    button.focus()
    monkeypatch.setattr(ctx.service, 'pinned', lambda view: False)
    # Force a replacement without changing producer bytes.
    region.signature = None
    reserve = ctx.service.ledger.reserve
    calls = 0
    def refuse(name, *args, **kwargs):
        nonlocal calls
        if name == 'history-read':
            calls += 1
            if calls == 1:
                return reserve(name, *args, **kwargs)
        if name.startswith(owner):
            raise CapacityError('Synthetic capacity refusal')
        return reserve(name, *args, **kwargs)
    monkeypatch.setattr(ctx.service.ledger, 'reserve', refuse)
    await ctx.window.reconcile()
    assert dict(ctx.window.views) == before
    assert ctx.app.focused is button
    assert region.is_attached and region.display
    assert len(ctx.window.reasoning.regions) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['admission', 'receipt'])
async def test_reasoning_override_failure_restores_all_runs_and_focus(mounted, monkeypatch, failure):
    ctx = mounted
    region = next(iter(ctx.window.reasoning.regions.values()))
    button = region.query_one('.history-reasoning-toggle', Button)
    button.focus()
    owner = ctx.service if failure == 'admission' else ctx.service.store
    method = '_submit' if failure == 'admission' else 'append_batch'
    original = getattr(owner, method)
    def fail(*args, **kwargs):
        records = args[0] if failure == 'admission' else args[2]
        if any('user_collapse_override' in row.get('metadata', {}) for row in records):
            raise OSError('Synthetic reasoning override failure')
        return original(*args, **kwargs)
    monkeypatch.setattr(owner, method, fail)
    button.press()
    for _ in range(200):
        if ctx.service.failed and not ctx.service._ui_pending:
            break
        await asyncio.sleep(.01)
    await ctx.pilot.pause(.2)
    assert ctx.service.failed and ctx.app.query('StorageFailure')
    assert all(not region.collapsed for region in ctx.window.reasoning.regions.values())
    assert ctx.app.focused is button
    assert not ctx.window.local_collapse
    assert region.query(HistoricalSegment)


@pytest.mark.asyncio
@pytest.mark.parametrize('accessible', [False, True])
async def test_saved_control_reservations_match_composed_tree(mounted, monkeypatch, accessible):
    from hermes_cli.tui.transcript import replay
    ctx = mounted
    monkeypatch.setattr(replay, 'accessibility_mode', lambda: accessible)
    next(iter(ctx.window.reasoning.regions.values())).signature = None
    await ctx.window.reconcile()
    await ctx.pilot.pause()
    for region in ctx.window.reasoning.regions.values():
        own_widgets = 1 + sum(1 for widget in region.walk_children()
            if not isinstance(widget, HistoricalEntry) and not any(isinstance(parent, HistoricalEntry) for parent in widget.ancestors))
        assert region.owned[0].widgets == own_widgets
        copy, toggle = region.query_one('.history-reasoning-copy', Button), region.query_one('.history-reasoning-toggle', Button)
        assert copy.region.y == toggle.region.y
        assert copy.region.right <= toggle.region.x
        assert toggle.region.right <= region.content_region.right
        if accessible:
            assert str(copy.label) == '[Copy]' and str(toggle.label) == '[Collapse]'
    for view in ctx.window.views.values():
        expected = projected_widget_count(view.descriptor, view.segments, header=view.header,
            controller=ctx.window, collapsed=view.collapsed, previous_fallback=view.previous_fallback)
        assert ctx.window.reservations[view.descriptor['entry_id']][0].widgets == expected
        assert expected == 1 + len(list(view.walk_children()))


def prior_unsealed(tmp_path, count=1):
    from tests.tui.test_transcript_store import make_store, batch
    db, store = make_store(tmp_path)
    for i in range(count):
        records = batch(f'Synthetic unsealed {i}\n', f'root-{i}', f'source-{i}', f'segment-{i}')
        records[0]['kind'] = 'reasoning'
        records[1]['source_type'] = 'reasoning'
        records[-1].update(sealed=False, metadata={'channel': 'reasoning', 'projection_kind': 'prose'})
        store.append_batch('synthetic-capture', i + 1, records)
    return db, store


@pytest.mark.asyncio
async def test_unsealed_prior_reasoning_collapse_stays_view_local(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = prior_unsealed(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test() as pilot:
        await ready(app)
        window = app._output_panel.history_window
        region = next(iter(window.reasoning.regions.values()))
        cutoff = db.transcript_cutoff(store.session_id)
        window.reasoning.toggle(region)
        await pilot.pause(.2)
        if window.task is not None:
            await window.task
        assert next(iter(window.reasoning.regions.values())).collapsed
        assert db.transcript_cutoff(store.session_id) == cutoff
        key = (store.session_id, 'root-0')
        assert key in window.local_collapse and key in window.reasoning.local_choices
        await window.evict_caches()
        assert key in window.local_collapse
        await window.reconcile()
        assert next(iter(window.reasoning.regions.values())).collapsed
        charge = window.reasoning.local_choices[key]
    assert charge.released
    resumed = make_app(db, store.session_id)
    async with resumed.run_test() as pilot:
        await ready(resumed)
        assert not next(iter(resumed._output_panel.history_window.reasoning.regions.values())).collapsed
    db.close()


@pytest.mark.asyncio
async def test_unloaded_reasoning_choices_refuse_growth_at_retained_capacity(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = prior_unsealed(tmp_path, 2)
    app = make_app(db, store.session_id)
    async with app.run_test() as pilot:
        await ready(app)
        window = app._output_panel.history_window
        window.policy = replace(window.policy, metadata_cache_entries=1)
        first, second = sorted(window.reasoning.regions.values(), key=lambda region: region.root['entry_id'])
        window.reasoning.toggle(first)
        key = (store.session_id, 'root-0')
        charge = window.reasoning.local_choices[key]
        window.reasoning.toggle(first)
        assert window.reasoning.local_choices[key] is charge
        window.reasoning.toggle(second)
        assert len(window.reasoning.local_choices) == 1 and not second.collapsed
        assert key in window.local_collapse
    assert charge.released
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('variant', ['later-commit', 'inherited-cutoff', 'export-capacity', 'generation'])
async def test_region_copy_excludes_later_bytes_and_keeps_its_export_target(tmp_path, variant, monkeypatch):
    from tests.tui.test_transcript_store import make_store, batch
    from tests.tui.test_transcript_copy import environment
    from hermes_cli.tui.transcript.export import ExportTarget, export_snapshot
    from hermes_cli.tui.transcript.resources import CapacityError
    db, store = make_store(tmp_path)
    text = 'Synthetic **reason**\n```python\nprint(1)\n```\n'
    records = batch(text, 'root')
    records[0]['kind'] = 'reasoning'
    records[1]['source_type'] = 'reasoning'
    records[-1]['metadata'].update(channel='reasoning')
    store.append_batch('synthetic-capture', 1, records)
    if variant == 'inherited-cutoff':
        from hermes_cli.tui.transcript.store import TranscriptStore
        db.transcript_compression_split(store.session_id, 'synthetic-child', db.transcript_cutoff(store.session_id), source='cli')
        selected = TranscriptStore(db, 'synthetic-child')
    else:
        selected = store
    while selected.prepare()['status'] != 'ready':
        await asyncio.sleep(0)
    app, service, clipboard, hints = environment(selected)
    snapshot = CopySnapshot.freeze(service, reasoning_source=('root', store.session_id, 'root', selected.read_token()))
    store.append_batch('synthetic-capture', 2, [dict(record='chunk', source_id='source',
        chunk_seq=1, start_byte=len(text.encode()), text='Later bytes must stay outside copy')])
    if variant == 'generation':
        service.generation += 1
        await copy_archive(app, service, snapshot.generation, snapshot=snapshot)
        assert not clipboard
    elif variant == 'export-capacity':
        offered = []
        app._svc_context = SimpleNamespace(offer_history_export=offered.append)
        reserve = service.ledger.reserve
        def refuse_content(owner, *args, **kwargs):
            if owner == 'copy-content':
                raise CapacityError('Synthetic clipboard capacity')
            return reserve(owner, *args, **kwargs)
        monkeypatch.setattr(service.ledger, 'reserve', refuse_content)
        await copy_archive(app, service, snapshot.generation, snapshot=snapshot)
        assert not clipboard and len(offered) == 1
        assert offered[0].reasoning_source.extent == len(text.encode())
        target = ExportTarget.validate('frozen.txt', tmp_path)
        await export_snapshot(service, offered[0], target)
        assert target.path.read_text() == text
    else:
        assert ''.join([part async for part in snapshot_text(service, snapshot)]) == text
    assert service.ledger.payload_bytes == service.ledger.metadata == 0
    db.close()


@pytest.mark.asyncio
async def test_retired_reasoning_lookup_releases_its_reservation(mounted, monkeypatch):
    """A cancelled region lookup must retain its charge until that worker returns."""
    from contextvars import ContextVar
    from tests.tui.test_transcript_geometry import settle_slots, drain_hints
    ctx = mounted
    await settle_slots(ctx.window)
    await drain_hints(ctx.window)
    region_read = ContextVar('region_read', default=False)
    original_page, original_lookup = ctx.service.store.page_entries, ctx.service.store.lookup_entry
    entered, release = threading.Event(), threading.Event()
    def page(*args, **kwargs):
        result = original_page(*args, **kwargs)
        return replace(result, records=tuple(row for row in result.records if row['entry_id'] != ctx.root))
    def lookup(session, entry, **kwargs):
        if entry == ctx.root and region_read.get():
            entered.set()
            assert release.wait(5)
        return original_lookup(session, entry, **kwargs)
    monkeypatch.setattr(ctx.service.store, 'page_entries', page)
    monkeypatch.setattr(ctx.service.store, 'lookup_entry', lookup)
    before = {entry: view for entry, view in ctx.window.views.items() if ctx.window._visible(view)}
    old_regions = dict(ctx.window.reasoning.regions)
    async def reconcile_region():
        token = region_read.set(True)
        try:
            await ctx.window.reconcile()
        finally:
            region_read.reset(token)
    pending = asyncio.create_task(reconcile_region())
    try:
        assert await asyncio.to_thread(entered.wait, 3)
        charged = ctx.service.ledger.payload_bytes
        ctx.service.generation += 1
        pending.cancel()
        await asyncio.sleep(.02)
        assert not pending.done() and ctx.service.ledger.payload_bytes == charged
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending
    assert all(ctx.window.views.get(entry) is view for entry, view in before.items())
    assert ctx.window.reasoning.regions == old_regions
    assert all(region.display for region in ctx.window.reasoning.regions.values())


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (160, 48)])
@pytest.mark.parametrize('unclosed', [False, True])
async def test_resume_preserves_formatted_reasoning_around_fallback(tmp_path, monkeypatch, size, unclosed):
    """Prose fallback recovers at newline; an unclosed fence stays explicitly plain."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    oversized = 'x' * (POLICY.descriptor_metadata_bytes + 512)
    chunks = ['**Formatted opening**\n', '```python\nvalue = 1\nprint(value)\n```\n']
    if unclosed:
        chunks.append('```python\n')
    chunks += [oversized + '\n', '**Formatted recovery**\n']
    db, store, root, source, expected = capture_reasoning(tmp_path, chunks=chunks)
    rows = store.page_entries(store.session_id, None, 'forward', 100, POLICY.read_page_bytes).records
    frozen = [(row['entry_id'], row['current_revision'], row['metadata'],
               store.read_segments(row['entry_id'], row['current_revision'], None, POLICY.read_page_bytes).records) for row in rows]
    segments = [segment for _entry, _revision, _metadata, body in frozen for segment in body]
    assert any(segment.get('annotations') for segment in segments)
    assert any(segment.get('continuation', {}).get('language') == 'python' for segment in segments)
    assert any(segment.get('continuation', {}).get('formatting_fallback') for segment in segments)
    recovered = [segment for segment in segments if 'Formatted recovery' in segment['text']]
    assert recovered and all(bool(segment.get('continuation', {}).get('formatting_fallback')) == unclosed for segment in recovered)
    app = make_app(db, store.session_id)
    async with app.run_test(size=size) as pilot:
        await ready(app)
        window = app._output_panel.history_window
        assert len(window.reasoning.regions) == 1
        region = next(iter(window.reasoning.regions.values()))
        assert region.query('.history-reasoning-copy') and region.query('.history-reasoning-toggle')
        snapshot = source_snapshot(app._svc_transcript, root)
        assert ''.join([part async for part in snapshot_text(app._svc_transcript, snapshot)]) == expected
    for entry, revision, metadata, body in frozen:
        row = store.lookup_entry(store.session_id, entry)
        assert (row['current_revision'], row['metadata']) == (revision, metadata)
        assert store.read_segments(entry, revision, None, POLICY.read_page_bytes).records == body
    db.close()


@pytest.mark.asyncio
async def test_contiguous_fallback_notice_does_not_repeat_per_entry(tmp_path, monkeypatch):
    """Descriptor boundaries must not repeat a notice for one loaded fallback range."""
    from tests.tui.test_transcript_store import make_store, batch
    from textual.widgets import Static
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = make_store(tmp_path)
    texts = ['Fallback first\n', 'Fallback next\n', 'Formatted middle\n', 'Fallback last\n']
    source_text = ''.join(texts)
    offset = 0
    for i, text in enumerate(texts):
        records = batch(text, 'root' if i == 0 else f'child-{i}', 'source', f'segment-{i}')
        records[0].update(kind='reasoning' if i == 0 else 'prose', parent_entry_id=None if i == 0 else 'root')
        records[1]['source_type'] = 'reasoning'
        records[2]['text'] = source_text
        records[-1]['metadata'].update(channel='reasoning', projection_kind='prose')
        records[-1]['ranges'][0].update(start_byte=offset, end_byte=offset + len(text.encode()))
        records[-1]['segments'][0]['continuation'] = {'formatting_fallback': 'plain-text'} if i != 2 else {}
        if i:
            records = [records[0], records[-1]]
        store.append_batch('synthetic-capture', i + 1, records)
        offset += len(text.encode())
    app = make_app(db, store.session_id)
    async with app.run_test() as pilot:
        await ready(app)
        region = next(iter(app._output_panel.history_window.reasoning.regions.values()))
        notices = [widget for widget in region.query(Static) if 'Formatting fallback' in str(widget.content)]
        assert len(notices) == 2
    db.close()


@pytest.mark.asyncio
async def test_reasoning_regions_preserve_a_fixed_live_tool_boundary(mounted):
    """Passive reasoning runs must retain the live tool's parent and sibling order."""
    ctx = mounted
    await produce(ctx, ctx.app.echo_user_message, 'Synthetic boundary question')
    ctx.app.agent_running = True
    await produce(ctx, ctx.app.open_reasoning)
    await produce(ctx, ctx.app.append_reasoning, 'Before fixed tool\n\n')
    await produce(ctx, ctx.app.start_tool_call, 'synthetic-boundary-tool', 'terminal',
                  {'command': 'printf synthetic'}, attempt='synthetic-boundary-attempt')
    await settle(ctx)
    state = ctx.app._svc_tools._tool_views_by_id['synthetic-boundary-tool']
    tool = state.panel or state.block
    parent = tool.parent
    await produce(ctx, ctx.app.append_reasoning, 'After fixed tool\n')
    await produce(ctx, ctx.app.close_reasoning)
    await settle(ctx)
    regions = sorted((region for region in ctx.window.reasoning.regions.values()
               if region.descriptor.get('turn_id') == ctx.service.turn_id), key=lambda region: region.descriptor['entry_seq'])
    assert len(regions) == 2
    assert regions[0].root['entry_id'] == regions[1].root['entry_id']
    assert tool.parent is parent
    children = list(parent.children)
    assert children.index(regions[0]) < children.index(tool) < children.index(regions[1])
    ctx.window.reasoning.toggle(regions[0])
    await settle(ctx)
    assert all(region.collapsed for region in ctx.window.reasoning.regions.values()
               if region.root['entry_id'] == regions[0].root['entry_id'])
    assert tool.parent is parent


@pytest.mark.asyncio
async def test_reasoning_override_rejects_ancestor_and_unrelated_metadata(tmp_path, monkeypatch):
    """Inherited reasoning permits copy while both write owners reject ancestor updates."""
    from hermes_cli.tui.transcript.store import TranscriptStore
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, parent, root, source, expected = capture_reasoning(tmp_path)
    cutoff = db.transcript_cutoff(parent.session_id)
    db.transcript_compression_split(parent.session_id, 'synthetic-child', cutoff, source='cli')
    child = TranscriptStore(db, 'synthetic-child')
    app = make_app(db, child.session_id)
    async with app.run_test() as pilot:
        await ready(app)
        service = app._svc_transcript
        region = next(iter(app._output_panel.history_window.reasoning.regions.values()))
        assert not region.query('.history-reasoning-toggle')
        assert not region.query_one('.history-reasoning-copy', Button).disabled
        with pytest.raises(ValueError):
            service.update_overrides(root, None, True)
        with pytest.raises(sqlite3.IntegrityError):
            child.append_batch(service.capture_id, 1, [dict(record='revision', entry_id=root,
                inherit=True, sealed=True, metadata={'user_collapse_override': True}, segments=[])])
        assert db.transcript_lineage_page(child.session_id)['records'][1]['cutoff'] == cutoff
        assert ''.join([part async for part in snapshot_text(service,
            CopySnapshot.freeze(service, reasoning_source=(root, parent.session_id, root, child.read_token())))]) == expected
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('kind,collapsed,presentation', [('synthetic', True, None), (None, 1, None), (None, True, {'title': 'Forbidden'})])
async def test_reasoning_service_rejects_changes_other_than_boolean_collapse(mounted, kind, collapsed, presentation):
    with pytest.raises(ValueError):
        mounted.service.update_overrides(mounted.root, kind, collapsed, presentation)


@pytest.mark.asyncio
async def test_reasoning_identity_keeps_distinct_roots_separate(tmp_path, monkeypatch):
    """Equal titles and channels must not merge independently owned roots."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = prior_unsealed(tmp_path, 2)
    app = make_app(db, store.session_id)
    async with app.run_test() as pilot:
        await ready(app)
        regions = list(app._output_panel.history_window.reasoning.regions.values())
        assert len(regions) == 2
        assert regions[0].root['entry_id'] != regions[1].root['entry_id']
        assert all(len(region.query('.history-reasoning-copy')) == 1 for region in regions)
    db.close()


@pytest.mark.asyncio
async def test_reasoning_root_code_keeps_separate_source_copy_actions(tmp_path, monkeypatch):
    """A code-first root must copy code without fences and complete reasoning with fences."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store, root, source, expected = capture_reasoning(tmp_path,
        chunks=['```python\nfirst = 1\nsecond = 2\n```\n', 'Later reasoning\n'])
    app = make_app(db, store.session_id)
    async with app.run_test() as pilot:
        await ready(app)
        region = next(iter(app._output_panel.history_window.reasoning.regions.values()))
        assert len(region.query('.history-reasoning-toggle')) == 1
        assert len(region.query('.history-code-toggle')) == 1
        copied = Mock()
        monkeypatch.setattr(app._svc_theme, 'copy_text_with_hint', copied)
        region.query_one('.history-copy', Button).press()
        await pilot.pause()
        await asyncio.gather(*(worker.wait() for worker in app.workers if worker.group == 'history-copy'))
        copied.assert_called_once_with('first = 1\nsecond = 2\n')
        copied.reset_mock()
        region.query_one('.history-reasoning-copy', Button).press()
        await pilot.pause()
        await asyncio.gather(*(worker.wait() for worker in app.workers if worker.group == 'history-copy'))
        copied.assert_called_once_with(expected)
        region.query_one('.history-code-toggle', Button).press()
        await settle(context(app, pilot))
        region = next(iter(app._output_panel.history_window.reasoning.regions.values()))
        assert region.collapsed
        assert app.focused is region.query_one('.history-reasoning-toggle', Button)
        assert region.query_one('.history-reasoning-copy', Button).display
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('root_loaded', [False, True])
async def test_equal_reasoning_ids_keep_source_sessions_separate_on_root_reentry(tmp_path, monkeypatch, root_loaded):
    """Inherited and owned roots with equal IDs must retain both bodies and copy targets."""
    from hermes_cli.tui.transcript.store import TranscriptStore
    from tests.tui.test_transcript_store import make_store, batch

    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, parent = make_store(tmp_path)
    def seed(store, label):
        root = batch(label + ' root\n', 'root', 'source', 'root-segment')
        root[0]['kind'] = 'reasoning'
        root[1]['source_type'] = 'reasoning'
        root[-1]['metadata'].update(channel='reasoning', projection_kind='prose')
        store.append_batch('synthetic-capture', 1, root)
        child = batch(label + ' child\n', 'child', 'source', 'child-segment')
        child.pop(1)
        offset = len((label + ' root\n').encode())
        child[1].update(chunk_seq=1, start_byte=offset)
        child[-1]['ranges'][0].update(start_byte=offset,
            end_byte=offset + len((label + ' child\n').encode()))
        child[0]['parent_entry_id'] = 'root'
        child[-1]['metadata'].update(channel='reasoning', projection_kind='prose')
        store.append_batch('synthetic-capture', 2, child)

    seed(parent, 'Inherited')
    db.transcript_compression_split(parent.session_id, 'synthetic-child', db.transcript_cutoff(parent.session_id), source='cli')
    store = TranscriptStore(db, 'synthetic-child')
    store.open_capture('synthetic-capture')
    seed(store, 'Owned')
    app = make_app(db, store.session_id)
    async with app.run_test() as pilot:
        await ready(app)
        window = app._output_panel.history_window
        original = window.service.store.page_entries
        def page(*args, **kwargs):
            result = original(*args, **kwargs)
            return replace(result, records=tuple(row for row in result.records
                if row['entry_id'] != 'root' or root_loaded))
        with monkeypatch.context() as patch:
            patch.setattr(window.service.store, 'page_entries', page)
            window.schedule()
            await window.task
        window.schedule()
        await window.task
        regions = list(window.reasoning.regions.values())
        assert len(regions) == 2
        assert {region.root['source_session_id'] for region in regions} == {parent.session_id, store.session_id}
        assert len(window.views) == 4
        assert {view.segments[0]['text'] for view in window.views.values()} == {
            'Inherited root\n', 'Inherited child\n', 'Owned root\n', 'Owned child\n'}
        assert len({id(view) for view in window.views.values()}) == 4
        assert all(view.is_attached for view in window.views.values())
        assert all(region.copy_target.source_session_id == region.root['source_session_id'] for region in regions)
        for region in regions:
            label = 'Inherited' if region.root['source_session_id'] == parent.session_id else 'Owned'
            snapshot = CopySnapshot.freeze(window.service, reasoning_source=region.copy_target)
            assert ''.join([text async for text in snapshot_text(window.service, snapshot)]) == label + ' root\n' + label + ' child\n'
        inherited = next(region for region in regions if region.root['source_session_id'] == parent.session_id)
        assert not inherited.query('.history-reasoning-toggle')
        owned = next(region for region in regions if region.root['source_session_id'] == store.session_id)
        owned.query_one('.history-reasoning-toggle', Button).press()
        await settle(context(app, pilot))
        saved = window.service.store.lookup_entry(store.session_id, 'root', source_session_id=store.session_id)
        assert saved['metadata']['user_collapse_override'] is True
        assert not next(region for region in window.reasoning.regions.values()
            if region.root['source_session_id'] == parent.session_id).collapsed
        for source_session in (parent.session_id, store.session_id):
            from hermes_cli.tui.transcript.navigation import ArchiveLocator
            app.query_one('#input-area').focus()
            await pilot.pause()
            result = await window.service.reveal(ArchiveLocator(source_session, 'root'), focus=True)
            assert result.status == 'revealed'
            await pilot.pause()
            assert window._anchor_view(window.anchor).descriptor['source_session_id'] == source_session
            assert window.selected_descriptor['source_session_id'] == source_session
            if source_session == store.session_id:
                region = next(region for region in window.reasoning.regions.values()
                    if region.root['source_session_id'] == source_session)
                assert app.focused is region.query_one('.history-reasoning-copy', Button)
            else:
                assert app.focused.descriptor['source_session_id'] == source_session
        await pilot.pause()
    db.close()


@pytest.mark.asyncio
async def test_inherited_reasoning_body_paging_keeps_its_source_session(tmp_path, monkeypatch):
    """A body spacer must load the inherited entry without addressing an owned view."""
    from hermes_cli.tui.transcript.replay import BodyRangeSpacer
    from hermes_cli.tui.transcript.store import TranscriptStore
    from tests.tui.test_transcript_store import make_store, batch

    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, parent = make_store(tmp_path)
    records = batch('First\nSecond\n', 'root')
    records[0]['kind'] = 'reasoning'
    records[1]['source_type'] = 'reasoning'
    records[-1]['metadata'].update(channel='reasoning', projection_kind='prose')
    first = records[-1]['segments'][0]
    first['text'] = 'First\n'
    records[-1]['segments'].append(dict(first, segment_id='second', segment_seq=1, text='Second\n'))
    parent.append_batch('synthetic-capture', 1, records)
    db.transcript_compression_split(parent.session_id, 'synthetic-child', db.transcript_cutoff(parent.session_id), source='cli')
    original = TranscriptStore.read_segments
    reads = []
    def one_segment(store, *args, **kwargs):
        page = original(store, *args, **kwargs)
        reads.append((args, kwargs, [segment['segment_seq'] for segment in page.records]))
        return replace(page, records=page.records[:1])
    monkeypatch.setattr(TranscriptStore, 'read_segments', one_segment)
    app = make_app(db, 'synthetic-child')
    async with app.run_test() as pilot:
        await ready(app)
        window = app._output_panel.history_window
        inherited = next(iter(window.views.values()))
        assert inherited.segments[0]['text'] == 'Second\n'
        spacer = inherited.query_one(BodyRangeSpacer)
        await window.load_segment_page(spacer.entry_id, spacer.position, spacer.direction)
        inherited = next(iter(window.views.values()))
        assert inherited.descriptor['source_session_id'] == parent.session_id
        assert inherited.segments[0]['text'] == 'First\n', reads
        window.schedule()
        await window.task
        assert next(iter(window.views.values())).segments[0]['text'] == 'First\n', reads
        await pilot.pause()
    db.close()


@pytest.mark.asyncio
async def test_cancelled_reasoning_target_keeps_worker_charge_until_thread_finishes(tmp_path, monkeypatch):
    """Repeated cancellation must not release the worker's reservation or publish late bytes."""
    from tests.tui.test_transcript_copy import environment
    db, store, root, source, expected = capture_reasoning(tmp_path)
    app, service, clipboard, hints = environment(store)
    entered, release = threading.Event(), threading.Event()
    original = store.reasoning_target
    def delayed(*args):
        entered.set()
        assert release.wait(5)
        return original(*args)
    monkeypatch.setattr(store, 'reasoning_target', delayed)
    snapshot = source_snapshot(service, root)
    pending = asyncio.create_task(copy_archive(app, service, service.generation, snapshot=snapshot))
    try:
        assert await asyncio.to_thread(entered.wait, 3)
        charged = service.ledger.payload_bytes
        assert charged >= POLICY.read_page_bytes
        service.generation += 1
        for _ in range(2):
            pending.cancel()
            await asyncio.sleep(.02)
            assert not pending.done() and service.ledger.payload_bytes == charged
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending
    assert not clipboard and service.ledger.payload_bytes == service.ledger.metadata == 0
    db.close()


def test_regression_spr_t2_forget_removes_region_charges_by_identity():
    """Forgetting one entry must not take a sibling's equal charge, or later page unloads fail."""
    from hermes_cli.tui.transcript.regions import ReasoningRegions
    ledger = ResidentLedger(POLICY)
    own = ledger.reserve('reasoning-region', 8, metadata=1)
    first = (ledger.reserve('history-widgets:a', 1, widgets=1), ledger.reserve('reasoning-collapsed-body'))
    second = (ledger.reserve('history-widgets:b', 1, widgets=1), ledger.reserve('reasoning-collapsed-body'))
    assert first[1] == second[1] and first[1] is not second[1]
    views = SimpleNamespace(), SimpleNamespace()
    region = SimpleNamespace(entries={'a': (views[0], first), 'b': (views[1], second)},
                             owned=[own, *first, *second], signature=object())
    regions = ReasoningRegions(SimpleNamespace())
    regions.regions = {'key': region}
    regions.forget('b', views[1])
    for charge in second:
        charge.release()  # The window disposes the dropped entry before its sibling unloads.
    regions.forget('a', views[0])
    assert len(region.owned) == 1 and region.owned[0] is own
    assert region.entries == {} and region.signature is None
