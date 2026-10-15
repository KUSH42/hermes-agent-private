"""ORD: admission order survives delayed painting, generation adoption, and reload."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
import time

import pytest

from hermes_cli.tui.services.stream_ingress import StreamIngress
from hermes_cli.tui.transcript.policy import POLICY, PREVIEW_CONSUMED_RANGES, SOURCE_BYTE_MAP, merge_preview_ranges
from hermes_cli.tui.transcript.store import display_order_key
from hermes_cli.tui.transcript.replay import HistoricalEntry
from hermes_cli.tui.tool_panel import ToolPanel
from hermes_cli.tui.tool_blocks import StreamingToolBlock
from tests.tui.test_transcript_capture import make_capture, entries, finish, drain
from tests.tui.test_tool_generation_pairing import ctx as generation_ctx, gen_view, until, generation_shell_gone
from tests.tui.test_transcript_panel_integration import produce, settle, cold as unload_turn

ctx = generation_ctx


async def cold(ctx):
    """Finish calls before testing the supported terminal-shell unload path."""
    ctx.turn = ctx.service.turn_id
    for call, view in tuple(ctx.svc._tool_views_by_id.items()):
        await produce(ctx, ctx.app.complete_tool_call, call, view.tool_name, view.args,
                      'Synthetic result', is_error=False, attempt=view.attempt)
    await settle(ctx)
    ctx.app.set_focus(None)
    return await unload_turn(ctx)


@pytest.fixture
def capture(tmp_path):
    db, history = make_capture(tmp_path)
    history.begin_turn('Synthetic question')
    history.app._svc_transcript = history
    ingress = history.app._stream_ingress = StreamIngress(history.app)
    yield history, ingress
    assert ingress.close(time.monotonic() + 5)
    finish(db, history)


def admit(capture, kind, *args, **kwargs):
    history, ingress = capture
    result = ingress.submit_required(ingress.event(kind, args, kwargs))
    assert ingress.drain(time.monotonic() + 5)
    assert ingress.failure is None
    return next((item for item in ingress.projection if item.event.sequence == result.sequence), None)


def segment(text, source='source', start=0, end=None, position=0):
    return dict(segment_seq=position, text=text, logical_rows=1, source_ranges=[], annotations=[],
                continuation={PREVIEW_CONSUMED_RANGES: [dict(source_id=source, start_byte=start,
                                                           end_byte=end if end is not None else len(text.encode()))]})


def descriptor(sequence, entry=None):
    return dict(entry_id=entry or f'entry-{sequence}', entry_seq=sequence, current_revision=1,
                sealed=True, kind='prose', format_version=1, metadata={},
                _mount_order_key=display_order_key(sequence))


def prose(ctx, text):
    return next(view for view in ctx.window.views.values()
                if any(text in part['text'] for part in view.segments))


async def panel(ctx, sequence, gap=1):
    shell = ToolPanel(StreamingToolBlock('Synthetic tool', tool_name='terminal'), tool_name='terminal')
    shell._mount_order_after = None
    shell._mount_order_sequence = sequence
    shell._mount_order_gap = gap
    await ctx.shell.mount(shell, before=ctx.shell._response_block)
    return shell


async def preview_view(ctx, text, source, start, end, sequence=1):
    view = HistoricalEntry(descriptor(sequence), [segment(text, source, start, end)], header=False)
    await ctx.shell.mount(view, before=ctx.shell._response_block)
    return view


def hold(window, source, text, gap):
    window.set_live_tail({source: ('assistant', 0, text, None, True, False, gap)})
    window.set_live_tail({source: ('assistant', len(text.encode()), '', None, False, False, gap)})
    for chunk in window._tail_held:
        chunk[3] = True


class TestOrderBoundarySeal:
    def test_regression_ord_2_start_seals_open_assistant_source(self, capture):
        """Prose after a start cannot join the entry before the tool."""
        history, _ = capture
        admit(capture, 'assistant', 'A')
        admit(capture, 'start_tool_call', 'call', 'terminal', {}, None, attempt='one')
        assert history._assistant_source is None
        admit(capture, 'assistant', 'B')
        admit(capture, 'flush')
        rows = entries(history)
        tool = next(row for row in rows if row['kind'] == 'tool')
        b = history._last_entry_id
        assert next(row for row in rows if row['entry_id'] == b)['entry_seq'] > tool['entry_seq']

    def test_ord_2_generation_seals_open_assistant_source(self, capture):
        """Generation is the first visible boundary, before runtime start."""
        admit(capture, 'assistant', 'A')
        admit(capture, 'open_tool_generation', 0, 'terminal')
        assert capture[0]._assistant_source is None
        assert not any(row['kind'] == 'tool' for row in entries(capture[0]))

    def test_ord_2_nested_start_does_not_seal_parent_prose(self, capture):
        """Children render inside their delegate and must not split parent prose."""
        admit(capture, 'assistant', 'A')
        source = capture[0]._assistant_source
        admit(capture, 'start_tool_call', 'child', 'terminal', {}, 0, parent_id='parent', attempt='one')
        assert capture[0]._assistant_source == source

    def test_ord_2_boundary_releases_planned_assistant_slot(self, capture):
        """New assistant sources need reserved workspace after every boundary."""
        history, ingress = capture
        with ingress.condition:
            ingress.submit_required(ingress.event('assistant', ('A',)))
            ingress.submit_required(ingress.event('open_tool_generation', (0, 'terminal')))
            ingress.submit_required(ingress.event('assistant', ('B',)))
            assert ingress.pending[-1].source_slots == 1
        assert ingress.drain(time.monotonic() + 5)


@pytest.mark.asyncio
class TestGenerationOrderKey:
    async def test_regression_ord_3_late_prose_view_mounts_above_generation_panel(self, ctx, monkeypatch):
        """Delayed archive paint must not place earlier prose below a live tool."""
        with patch.object(ctx.window, 'schedule'):
            await produce(ctx, ctx.app.write_output, 'A\n')
            await produce(ctx, ctx.app.open_tool_generation, 0, 'terminal')
            await settle(ctx)
            shell = gen_view(ctx, 0).panel
        with patch.object(ctx.shell, 'move_child', wraps=ctx.shell.move_child) as move:
            await ctx.window.reconcile()
            assert list(ctx.shell.children).index(prose(ctx, 'A')) < list(ctx.shell.children).index(shell)
            assert all(call.args[0] is not shell for call in move.call_args_list)

    async def test_ord_3_generation_event_stamped_with_preceding_entry(self, ctx):
        """A generation stamp must describe admission, not paint timing."""
        await produce(ctx, ctx.app.write_output, 'A')
        await produce(ctx, ctx.app.flush_output)
        await produce(ctx, ctx.app.open_tool_generation, 0, 'terminal')
        await settle(ctx)
        assert gen_view(ctx, 0).panel._mount_order_after == prose(ctx, 'A').descriptor['entry_id']

    async def test_ord_3_start_stamp_reads_after_seal(self, ctx):
        """The seal can reserve the final prose entry before the start."""
        await produce(ctx, ctx.app.write_output, 'A\n\nB')
        await produce(ctx, ctx.app.start_tool_call, 'call', 'terminal', {}, attempt='one')
        await settle(ctx)
        view = ctx.svc._tool_views_by_id['call']
        assert view.panel._mount_order_after == prose(ctx, 'B').descriptor['entry_id']
        assert view.panel._mount_order_after != view.archive_entry_id

    async def test_ord_3_unknown_anchor_keeps_existing_placement(self, ctx):
        """An evicted, uncached anchor must not fall back to a later tool entry."""
        shell = await panel(ctx, 3)
        shell._mount_order_after = 'missing'
        shell._history_entries = {'bound': 1}
        ctx.window._page_descriptors['bound'] = descriptor(99, 'bound')
        assert ctx.window._entry_order(shell) is None

    @pytest.mark.parametrize('name', ['terminal', 'delegate'])
    async def test_ord_3_binding_preserves_generation_order_boundary(self, ctx, name):
        """Both tool and delegate shells retain their generation position after binding."""
        await produce(ctx, ctx.app.write_output, 'A')
        await produce(ctx, ctx.app.open_tool_generation, 0, name)
        await produce(ctx, ctx.app.write_output, 'B')
        await settle(ctx)
        view = gen_view(ctx, 0)
        shell = view.panel
        await ctx.window.reconcile()
        key = ctx.window._entry_order(shell)
        with patch.object(ctx.shell, 'move_child', wraps=ctx.shell.move_child) as move:
            await produce(ctx, ctx.app.start_tool_call, 'call', name, {}, 0, attempt='one')
            await settle(ctx)
            children = list(ctx.shell.children)
            assert children.index(prose(ctx, 'A')) < children.index(shell) < children.index(prose(ctx, 'B'))
            ctx.window._page_descriptors.pop(shell._mount_order_after, None)
            assert ctx.window._entry_order(shell) == key
            assert all(call.args[0] is not shell for call in move.call_args_list)

    async def test_ord_3_archive_reload_preserves_generation_order_boundary(self, ctx):
        """Durable tool placement must match the generation boundary after reload."""
        await self._paired(ctx)
        tool = ctx.svc._tool_views_by_id['call'].archive_entry_id
        anchor = ctx.svc._tool_views_by_id['call'].panel._mount_order_after
        row = await asyncio.to_thread(ctx.service.store.lookup_entry, ctx.service.store.session_id, tool)
        assert row['metadata']['mount_order_after'] == anchor
        key = await asyncio.to_thread(ctx.service.store.mount_order_key, row)
        host = await cold(ctx)
        assert ctx.window.views[tool].descriptor['_mount_order_key'] == key
        children = list(host.children)
        assert children.index(prose(ctx, 'A')) < children.index(ctx.window.views[tool]) < children.index(prose(ctx, 'B'))
        # Lookup is independent of resident descriptors.
        ctx.window._page_descriptors.pop(anchor, None)
        assert await asyncio.to_thread(ctx.service.store.mount_order_key, row) == key

    async def test_ord_3_generation_anchor_metadata_stays_bounded_and_survives_fallback(self, capture):
        """Metadata fallback and map turnover must keep anchors without leaking charges."""
        history, ingress = capture
        admit(capture, 'open_tool_generation', 0, 'terminal')
        charge = next(iter(ingress.generation_mounts.values()))[2]
        item = admit(capture, 'start_tool_call', 'call', 'terminal', {}, 0, attempt='one')
        assert charge.released and not ingress.generation_mounts
        entry = history._tool_entries[('call', 'one')]
        history._entries[entry]['metadata']['oversized'] = 'x' * POLICY.descriptor_metadata_bytes
        history._bound_metadata(entry)
        assert history._entries[entry]['metadata']['mount_order_after'] == item.order_after
        admit(capture, 'open_tool_generation', 1, 'terminal')
        charge = next(iter(ingress.generation_mounts.values()))[2]
        admit(capture, 'turn-end')
        assert charge.released and not ingress.generation_mounts

    async def test_ord_3_nested_archive_reload_keeps_delegate_before_child(self, ctx):
        """Nested entries keep integer compatibility ordering behind the delegate."""
        await produce(ctx, ctx.app.start_tool_call, 'parent', 'delegate', {}, attempt='p')
        await produce(ctx, ctx.app.start_tool_call, 'child', 'terminal', {}, attempt='c', parent_id='parent')
        await settle(ctx)
        row = ctx.service.store.lookup_entry(ctx.service.store.session_id, ctx.service._tool_entries[('child', 'c')])
        assert 'mount_order_after' not in row['metadata']
        host = await cold(ctx)
        keyed = [ctx.window._entry_order(child) for child in host.children if ctx.window._entry_order(child) is not None]
        assert keyed == sorted(keyed)

    async def test_ord_3_later_prose_mounts_after_panel_before_reorder(self, ctx):
        """The first mount must be correct even when an earlier-gap tail remains."""
        shell = await panel(ctx, 2)
        shell._mount_order_key = display_order_key(5, mount_sequence=2)
        await ctx.shell.mount(ctx.window.tail, before=shell)
        view = HistoricalEntry(descriptor(6), [segment('B')], header=False)
        await ctx.window._mount_ordered(ctx.shell, view, view.descriptor)
        assert list(ctx.shell.children).index(view) > list(ctx.shell.children).index(shell)

    async def test_ord_3_equal_anchors_preserve_generation_order_on_reload(self, ctx):
        """Execution can reverse two starts without reversing their generation positions."""
        await produce(ctx, ctx.app.write_output, 'A')
        await produce(ctx, ctx.app.open_tool_generation, 0, 'terminal')
        await produce(ctx, ctx.app.open_tool_generation, 1, 'terminal')
        await settle(ctx)
        shells = [gen_view(ctx, index).panel for index in (0, 1)]
        with patch.object(ctx.shell, 'move_child', wraps=ctx.shell.move_child) as move:
            for index in (1, 0):
                await produce(ctx, ctx.app.start_tool_call, f'call-{index}', 'terminal', {}, index, attempt=str(index))
            await settle(ctx)
            assert list(ctx.shell.children).index(shells[0]) < list(ctx.shell.children).index(shells[1])
            assert all(call.args[0] not in shells for call in move.call_args_list)
        ids = [ctx.svc._tool_views_by_id[f'call-{index}'].archive_entry_id for index in (0, 1)]
        host = await cold(ctx)
        for direction in ('forward', 'backward'):
            ctx.window.direction, ctx.window.cursor = direction, None
            await ctx.window.reconcile()
            assert list(host.children).index(ctx.window.views[ids[0]]) < list(host.children).index(ctx.window.views[ids[1]])

    async def test_ord_3_incompatible_repair_uses_fresh_start_boundary(self, ctx):
        """An incompatible repaired name creates its shell after intervening prose."""
        await produce(ctx, ctx.app.write_output, 'A')
        await produce(ctx, ctx.app.open_tool_generation, 0, 'Write_File')
        await produce(ctx, ctx.app.write_output, 'B')
        await settle(ctx)
        stale = gen_view(ctx, 0)
        await produce(ctx, ctx.app.start_tool_call, 'call', 'write_file', {}, 0, generated_name='Write_File', attempt='one')
        await settle(ctx)
        await until(ctx, lambda: generation_shell_gone(stale))
        shell = ctx.svc._tool_views_by_id['call'].panel
        assert list(ctx.shell.children).index(prose(ctx, 'B')) < list(ctx.shell.children).index(shell)
        entry = ctx.svc._tool_views_by_id['call'].archive_entry_id
        host = await cold(ctx)
        assert list(host.children).index(prose(ctx, 'B')) < list(host.children).index(ctx.window.views[entry])

    async def test_ord_3_null_anchor_live_and_reload_keys_match(self, ctx):
        """An explicit null anchor must use sequence zero in both displays."""
        ctx.service._last_entry_id = None
        await produce(ctx, ctx.app.open_tool_generation, 0, 'terminal')
        await produce(ctx, ctx.app.start_tool_call, 'call', 'terminal', {}, 0, attempt='one')
        await settle(ctx)
        shell = ctx.svc._tool_views_by_id['call'].panel
        key = ctx.window._entry_order(shell)
        entry = ctx.svc._tool_views_by_id['call'].archive_entry_id
        row = ctx.service.store.lookup_entry(ctx.service.store.session_id, entry)
        assert key[0] == 0 and ctx.service.store.mount_order_key(row) == key
        await cold(ctx)
        assert ctx.window.views[entry].descriptor['_mount_order_key'] == key

    @pytest.mark.parametrize('mode', ['adopt', 'cancel', 'replace', 'retry'])
    async def test_ord_3_no_index_fallback_has_one_live_and_durable_adoption_decision(self, ctx, mode):
        """Capture and projection must agree on fallback and excluded candidates."""
        await produce(ctx, ctx.app.write_output, 'A')
        await produce(ctx, ctx.app.open_tool_generation, 0, 'terminal')
        await produce(ctx, ctx.app.write_output, 'B')
        await settle(ctx)
        old = gen_view(ctx, 0)
        if mode == 'cancel':
            await produce(ctx, ctx.app.cancel_tool_call, gen_index=0, generated_name='terminal')
        elif mode == 'replace':
            await produce(ctx, ctx.app.open_tool_generation, 0, 'read_file')
        elif mode == 'retry':
            ctx.svc._pending_retry['one'] = SimpleNamespace(archive_entry_id=None, retry_count=0)
        await produce(ctx, ctx.app.start_tool_call, 'call', 'terminal', {}, attempt='one', is_retry=mode == 'retry')
        await settle(ctx)
        view = ctx.svc._tool_views_by_id['call']
        assert (view is old) == (mode == 'adopt')
        row = ctx.service.store.lookup_entry(ctx.service.store.session_id, view.archive_entry_id)
        assert row['metadata']['mount_order_after'] == view.panel._mount_order_after
        if mode == 'adopt':
            entry = view.archive_entry_id
            host = await cold(ctx)
            assert list(host.children).index(ctx.window.views[entry]) < list(host.children).index(prose(ctx, 'B'))

    async def _paired(self, ctx):
        await produce(ctx, ctx.app.write_output, 'A')
        await produce(ctx, ctx.app.open_tool_generation, 0, 'terminal')
        await produce(ctx, ctx.app.write_output, 'B')
        await produce(ctx, ctx.app.start_tool_call, 'call', 'terminal', {}, 0, attempt='one')
        await settle(ctx)


@pytest.mark.asyncio
class TestTailPlacement:
    async def test_regression_ord_5_new_text_never_paints_above_later_tool(self, ctx):
        """Later text waits while earlier preview still occupies the gap above a tool."""
        p = await panel(ctx, 2, 1)
        hold(ctx.window, 'a', 'A\n', 0)
        ctx.window.set_live_tail({'b': ('assistant', 0, 'B', None, True, False, 1)})
        ctx.window._paint_tail()
        await ctx.pilot.pause()
        assert ctx.window.tail.render().plain == 'A'
        assert list(ctx.shell.children).index(ctx.window.tail) < list(ctx.shell.children).index(p)

    async def test_ord_5_tail_moves_below_tool_after_held_lines_paint(self, ctx):
        """Rendering the older source allows preview to advance below the tool."""
        p = await panel(ctx, 2, 1)
        hold(ctx.window, 'a', 'A\n', 0)
        ctx.window.set_live_tail({'b': ('assistant', 0, 'B', None, True, False, 1)})
        ctx.window._paint_tail()
        await ctx.pilot.pause()
        view = await preview_view(ctx, 'A', 'a', 0, 2)
        ctx.window._release_painted_tail_for_view(view)
        assert ctx.window.tail.render().plain == 'B'
        assert list(ctx.shell.children).index(ctx.window.tail) > list(ctx.shell.children).index(p)

    async def test_ord_5_tail_unchanged_when_nothing_mounted_below(self, ctx):
        """A single gap needs no repeated DOM movement."""
        hold(ctx.window, 'a', 'A\n', 0)
        ctx.window.set_live_tail({'b': ('assistant', 0, 'B', None, True, False, 0)})
        ctx.window._paint_tail()
        await ctx.pilot.pause()
        with patch.object(ctx.shell, 'move_child', wraps=ctx.shell.move_child) as move:
            ctx.window._paint_tail()
            assert not move.called
        assert ctx.window.tail.render().plain == 'A\nB'

    async def test_ord_5_repeated_boundaries_keep_preview_in_its_gap(self, ctx):
        """Batched preview updates must advance through A/P1/B/P2/C without mixing gaps."""
        p1, p2 = await panel(ctx, 2, 1), await panel(ctx, 3, 2)
        hold(ctx.window, 'a', 'A\n', 0)
        hold(ctx.window, 'b', 'B\n', 1)
        ctx.window.set_live_tail({'c': ('assistant', 0, 'C', None, True, False, 2)})
        ctx.window._paint_tail()
        await ctx.pilot.pause()
        with patch.object(ctx.shell, 'move_child', wraps=ctx.shell.move_child) as move:
            assert ctx.window.tail.render().plain == 'A'
            assert list(ctx.shell.children).index(ctx.window.tail) < list(ctx.shell.children).index(p1)
            for source, label, before in [('a', 'B', p2), ('b', 'C', ctx.shell._response_block)]:
                view = await preview_view(ctx, source.upper(), source, 0, 2)
                ctx.window._release_painted_tail_for_view(view)
                assert ctx.window.tail.render().plain == label
                children = list(ctx.shell.children)
                assert children.index(ctx.window.tail) < children.index(before)
                assert children.index(ctx.window.tail) > children.index(p1 if source == 'a' else p2)
            assert all(call.args[0] not in (p1, p2) for call in move.call_args_list)

    async def test_ord_5_backward_paint_releases_only_matching_preview_ranges(self, ctx):
        """Page direction and partial coverage cannot release another source's preview."""
        hold(ctx.window, 'a', 'AAAA\n', 0)
        hold(ctx.window, 'b', 'BBBB\n', 1)
        view = await preview_view(ctx, 'AA', 'a', 0, 2)
        ctx.window._release_painted_tail_for_view(view)
        assert len(ctx.window._tail_held) == 2
        view2 = await preview_view(ctx, 'AA', 'a', 2, 5, 2)
        ctx.window._release_painted_tail_for_view(view2)
        assert [chunk[5] for chunk in ctx.window._tail_held] == ['b']
        b = await preview_view(ctx, 'BBBB', 'b', 0, 5, 3)
        ctx.window._release_painted_tail_for_view(b)
        ctx.window._release_painted_tail_for_view(b)
        assert not ctx.window._tail_held and ctx.window._tail_metadata.payload_bytes == 0

    @pytest.mark.parametrize('raw', ['A\n', '**A**\n', '**' + 'word ' * 300 + '**\n'])
    async def test_ord_5_formatted_raw_preview_releases_after_consumed_segments_render(self, ctx, raw):
        """Raw formatting bytes release with rendered coverage without altering copy ranges."""
        await self._raw_coverage(ctx, raw)

    async def _raw_coverage(self, ctx, raw):
        ctx.service.store.policy = replace(ctx.service.store.policy, segment_rows=1, source_chunk_bytes=512)
        with patch.object(ctx.window, 'schedule'):
            await produce(ctx, ctx.app.write_output, raw)
            await produce(ctx, ctx.app.flush_output)
            await settle(ctx)
        drain(ctx.service)
        source = next(key for key, value in ctx.service._sources.items() if value['source_type'] == 'assistant')
        rows = entries(ctx.service)
        segments = [part for row in rows if row['kind'] == 'prose'
                    for part in ctx.service.store.read_segments(row['entry_id'], row['current_revision'], None, POLICY.read_page_bytes).records]
        ranges = [value for part in segments for value in part['continuation'].get(PREVIEW_CONSUMED_RANGES, [])]
        assert merge_preview_ranges(ranges) == [dict(source_id=source, start_byte=0, end_byte=len(raw.encode()))]
        if raw.startswith('**'):
            mapped = [part for part in segments if part['text']]
            assert mapped[0]['source_ranges'][0]['start_byte'] >= 2
        hold(ctx.window, source, raw, 0)
        for index, part in enumerate(segments):
            view = HistoricalEntry(descriptor(100 + index), [part], header=False)
            await ctx.shell.mount(view, before=ctx.shell._response_block)
            ctx.window._release_painted_tail_for_view(view)
            if index + 1 < len(segments):
                assert ctx.window._tail_held
        assert not ctx.window._tail_held

    async def test_ord_5_rewrite_before_first_paint_preserves_consumed_coverage(self, ctx):
        """Replacing an unpainted revision must retain coverage from overwritten segments."""
        service = ctx.service
        service.store.policy = replace(service.store.policy, segment_rows=1)
        entry = service.reserve_entry('prose')
        source = service.reserve_source(entry, 'assistant')
        service.append_source(source, 'A\nB\nC\n')
        first = dict(source_id=source, start_byte=0, end_byte=4)
        second = dict(source_id=source, start_byte=4, end_byte=6)
        service.project(entry, 'A\nB\n', source_id=source, start=0, end=4, preview_consumed_ranges=[first])
        service.project(entry, 'C', source_id=source, start=4, end=6, replace=True, preview_consumed_ranges=[second])
        await asyncio.to_thread(drain, service)
        row = service.store.lookup_entry(service.store.session_id, entry)
        parts = service.store.read_segments(entry, row['current_revision'], None, POLICY.read_page_bytes).records
        assert len(parts) == 1
        assert parts[0]['continuation'][PREVIEW_CONSUMED_RANGES] == [dict(source_id=source, start_byte=0, end_byte=6)]
        hold(ctx.window, source, 'A\nB\nC\n', 0)
        view = HistoricalEntry(descriptor(88), parts, header=False)
        await ctx.shell.mount(view, before=ctx.shell._response_block)
        ctx.window._release_painted_tail_for_view(view)
        assert not ctx.window._tail_held and ctx.window._tail_metadata.payload_bytes == 0

    async def test_ord_5_buffered_numbered_code_releases_only_rendered_lines(self, ctx):
        """Buffered code must retain raw bytes and release only the rendered line intervals."""
        ctx.service.store.policy = replace(ctx.service.store.policy, segment_rows=1)
        with patch.object(ctx.window, 'schedule'):
            for line in ['1 | alpha\n', '2 | beta\n']:
                await produce(ctx, ctx.app.write_output, line)
                await settle(ctx)
            parser = ctx.service._parsers[ctx.service._assistant_source]
            assert parser._pending_source.startswith('1 | alpha\n')
            await produce(ctx, ctx.app.write_output, '\nFollowing prose\n')
            await produce(ctx, ctx.app.flush_output)
            await settle(ctx)
        rows = entries(ctx.service)
        code = next(row for row in rows if row['metadata'].get('projection_kind') == 'code')
        parts = ctx.service.store.read_segments(code['entry_id'], code['current_revision'], None, POLICY.read_page_bytes).records
        code_parts = [part for part in parts if part['text']]
        assert len(code_parts) == 2
        source = code_parts[0]['source_ranges'][0]['source_id']
        ctx.window._tail_held.clear()
        ctx.window._tail_sources.clear()
        ctx.window._tail_metadata.resize(0)
        hold(ctx.window, source, '1 | alpha\n2 | beta\n\nFollowing prose\n', 0)
        for index, part in enumerate(code_parts):
            assert part['continuation'][SOURCE_BYTE_MAP]
            view = HistoricalEntry(descriptor(80 + index), [part], header=False)
            await ctx.shell.mount(view, before=ctx.shell._response_block)
            ctx.window._release_painted_tail_for_view(view)
            held = [chunk[1] for chunk in ctx.window._tail_held]
            assert 'Following prose' in ''.join(held)
            if index == 0:
                assert '2 | beta' in held and '1 | alpha' not in held
        assert [chunk[1].strip() for chunk in ctx.window._tail_held] == ['Following prose']


@pytest.mark.asyncio
class TestLivePanelsNeverMove:
    @pytest.mark.parametrize('trailing', [False, True])
    async def test_regression_ord_6_reorder_never_moves_live_panel(self, ctx, trailing):
        """Only views can move when a panel's key arrives after its mount."""
        p = await panel(ctx, 5)
        p._mount_order_key = display_order_key(5)
        v = await preview_view(ctx, '6', 's', 0, 1, 6)
        ctx.shell.move_child(v, before=p)
        if trailing:
            await preview_view(ctx, '7', 's', 1, 2, 7)
        with patch.object(ctx.shell, 'move_child', wraps=ctx.shell.move_child) as move:
            ctx.window._order_children(ctx.shell)
            assert list(ctx.shell.children).index(p) < list(ctx.shell.children).index(v)
            assert all(call.args[0] is not p for call in move.call_args_list)

    async def test_ord_6_views_ordered_inside_gaps(self, ctx):
        """Historical views must sort into their gaps without moving either tool."""
        p5 = await panel(ctx, 5)
        p5._mount_order_key = display_order_key(5)
        v2 = await preview_view(ctx, '2', 's', 0, 1, 2)
        v1 = await preview_view(ctx, '1', 's', 0, 1, 1)
        p9 = await panel(ctx, 9)
        p9._mount_order_key = display_order_key(9)
        v8 = await preview_view(ctx, '8', 's', 0, 1, 8)
        with patch.object(ctx.shell, 'move_child', wraps=ctx.shell.move_child) as move:
            ctx.window._order_children(ctx.shell)
            selected = [child for child in ctx.shell.children if child in (p5, v2, v1, p9, v8)]
            assert selected == [v1, v2, p5, v8, p9]
            assert all(call.args[0] not in (p5, p9) for call in move.call_args_list)

    async def test_ord_6_live_pair_out_of_order_warns_once(self, ctx, caplog):
        """Conflicting live order must be visible without moving tools or flooding logs."""
        p7, p6 = await panel(ctx, 7), await panel(ctx, 6)
        with patch.object(ctx.shell, 'move_child', wraps=ctx.shell.move_child) as move:
            ctx.window._order_children(ctx.shell)
            ctx.window._order_children(ctx.shell)
            assert not move.called
        assert list(ctx.shell.children).index(p7) < list(ctx.shell.children).index(p6)
        assert sum('live tool panels out of admission order' in record.message for record in caplog.records) == 1

    async def test_ord_6_live_shells_still_reordered_at_output_panel(self, ctx):
        """The fixed-panel rule must preserve ordering of live message shells."""
        from hermes_cli.tui.widgets.message_panel import MessagePanel
        output = ctx.app._output_panel
        left, right = MessagePanel(), MessagePanel()
        left._history_entries, right._history_entries = {'later': 1}, {'earlier': 1}
        ctx.window._page_descriptors.update(later=descriptor(100), earlier=descriptor(99))
        await output.mount(left, right, before=output._live_anchor())
        ctx.window._order_children(output)
        assert list(output.children).index(right) < list(output.children).index(left)


@pytest.mark.asyncio
async def test_sli_3_ord_survivor_retains_own_anchor_after_block_and_reload(ctx):
    """A blocked sibling must not lend its earlier boundary to the surviving call."""
    await produce(ctx, ctx.app.write_output, 'A')
    await produce(ctx, ctx.app.open_tool_generation, 0, 'terminal')
    await produce(ctx, ctx.app.write_output, 'B')
    await produce(ctx, ctx.app.open_tool_generation, 1, 'terminal')
    await settle(ctx)
    blocked, survivor = gen_view(ctx, 0), gen_view(ctx, 1)
    anchor = survivor.panel._mount_order_after
    assert anchor != blocked.panel._mount_order_after
    await produce(ctx, ctx.app.cancel_tool_call, gen_index=0, generated_name='terminal')
    await produce(ctx, ctx.app.start_tool_call, 'survivor', 'terminal', {}, 1, attempt='one')
    await settle(ctx)
    await until(ctx, lambda: generation_shell_gone(blocked))
    assert ctx.svc._tool_views_by_id['survivor'] is survivor
    assert survivor.panel._mount_order_after == anchor
    entry = survivor.archive_entry_id
    host = await cold(ctx)
    assert ctx.window.views[entry].descriptor['metadata']['mount_order_after'] == anchor
    assert list(host.children).index(prose(ctx, 'B')) < list(host.children).index(ctx.window.views[entry])


@pytest.mark.parametrize('invalid', ['ordinal', 'missing', 'turn'])
def test_ord_3_invalid_durable_boundary_fails_instead_of_reordering(capture, invalid):
    """Corrupt anchors must show unavailable history rather than invent placement."""
    history, _ = capture
    user = history._last_entry_id
    row = dict(descriptor(2), turn_id=history.turn_id)
    row['metadata'] = dict(mount_order_after=user, mount_order_sequence=1)
    if invalid == 'ordinal':
        row['metadata'].pop('mount_order_sequence')
    elif invalid == 'missing':
        row['metadata']['mount_order_after'] = 'missing'
    else:
        row['turn_id'] = 'another-turn'
    drain(history)
    with pytest.raises(ValueError):
        history.store.mount_order_key(row)


@pytest.mark.parametrize('cleanup', ['response', 'replacement', 'rebind', 'close'])
def test_ord_3_generation_records_release_capacity_on_every_lifetime_end(capture, cleanup):
    """Unstarted boundaries cannot retain charged metadata after their lifetime ends."""
    history, ingress = capture
    admit(capture, 'open_tool_generation', 0, 'terminal')
    old = next(iter(ingress.generation_mounts.values()))[2]
    if cleanup == 'response':
        admit(capture, 'open_tool_generation', 1, 'read_file', new_response=True)
    elif cleanup == 'replacement':
        admit(capture, 'open_tool_generation', 0, 'read_file')
    elif cleanup == 'rebind':
        ingress.gate('transition')
        ingress.rebind('transition')
    else:
        assert ingress.close(time.monotonic() + 5)
    assert old.released
    assert all(record[2] is not old for record in ingress.generation_mounts.values())


@pytest.mark.asyncio
async def test_ord_3_missing_selected_identity_latches_projection_failure(ctx):
    """Projection must not guess another shell after its admitted selection disappears."""
    with patch.object(ctx.app._stream_ingress, '_schedule'):
        await produce(ctx, ctx.app.open_tool_generation, 0, 'terminal')
        await produce(ctx, ctx.app.start_tool_call, 'call', 'terminal', {}, 0, attempt='one')
        assert await asyncio.to_thread(ctx.app._stream_ingress.drain, time.monotonic() + 5)
    ingress = ctx.app._stream_ingress
    ingress._project_one()
    ctx.svc._tool_views_by_gen_index.clear()
    ingress._project_one()
    assert ingress.failure[1] == 'projection'
    assert 'call' not in ctx.svc._tool_views_by_id


@pytest.mark.asyncio
async def test_ord_5_hidden_or_unavailable_segments_do_not_release_preview(ctx):
    """Durability alone cannot remove preview content whose view has not rendered."""
    hold(ctx.window, 'source', 'A\n', 0)
    view = await preview_view(ctx, 'A', 'source', 0, 2)
    for field, value in [('collapsed', True), ('unavailable', 'Unavailable'), ('display', False)]:
        original = getattr(view, field)
        setattr(view, field, value)
        ctx.window._release_painted_tail_for_view(view)
        assert len(ctx.window._tail_held) == 1
        setattr(view, field, original)
    ctx.window._tail_held[0][3] = False
    ctx.window._release_painted_tail_for_view(view)
    assert len(ctx.window._tail_held) == 1
    ctx.window._tail_held[0][3] = True
    ctx.window._release_painted_tail_for_view(view)
    assert not ctx.window._tail_held


def test_ord_2_concurrent_boundary_capture_cannot_break_message_tracking(capture):
    """A worker reserving boundary entries must not invalidate shell ownership iteration."""
    import threading
    history, _ = capture
    history.reserve_entry('prose')
    history.app._output_panel = SimpleNamespace(history_window=None)
    tracking = threading.Event()
    producer_started = threading.Event()
    produced = threading.Event()
    errors = []
    tracking_thread = threading.get_ident()

    def post(callback, *args):
        if threading.get_ident() == tracking_thread and not tracking.is_set():
            tracking.set()
            assert producer_started.wait(2)
            # With the lock, the producer waits until tracking exits. Without the
            # lock, its entry invalidates the iterator before the next loop step.
            produced.wait(.2)

    history._post = post

    def reserve():
        try:
            assert tracking.wait(2)
            producer_started.set()
            history.reserve_entry('tool')
        except BaseException as error:
            errors.append(error)  # The test thread re-raises worker failures below.
        finally:
            produced.set()

    class Shell:
        pass

    producer = threading.Thread(target=reserve)
    producer.start()
    try:
        history.track_message(Shell())
    finally:
        tracking.set()
        producer.join(3)
    assert not producer.is_alive()
    if errors:
        raise errors[0]
