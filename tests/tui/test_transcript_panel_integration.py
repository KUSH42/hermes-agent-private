"""Turn ownership must survive streaming, paging, storage failure, and resume."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import pytest_asyncio
from textual.widgets import Button, Static

from hermes_cli.tui.services.transcript import producer_call_from_thread
from hermes_cli.tui.transcript.live import resolve_body
from hermes_cli.tui.transcript.replay import (
    HistoricalEntry, HistoricalSegment, HistoricalTurn, REASONING_CONTINUED,
    projected_widget_count,
)
from hermes_cli.tui.transcript.store import Page
from hermes_cli.tui.transcript.resources import HISTORY_UNAVAILABLE_TEXT
from hermes_cli.tui.widgets.renderers import TitledRule
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store, batch


async def settle(ctx):
    """Wait for producer receipts and real UI projection before inspecting ownership."""
    app, service, window = ctx.app, ctx.service, ctx.window
    assert await asyncio.to_thread(app._stream_ingress.drain, time.monotonic() + 5)
    assert await asyncio.to_thread(app._stream_ingress.wait_projection, time.monotonic() + 5)
    if service._ui_tail is not None:
        await service._ui_tail
    assert await asyncio.to_thread(service.writer.drain, time.monotonic() + 5)
    await ctx.pilot.pause(.1)
    if window.task is not None:
        await window.task
    assert not service.failed


async def produce(ctx, callback, *args, **kwargs):
    await asyncio.to_thread(producer_call_from_thread, ctx.app, callback, *args, **kwargs)


def _spl_configure(ctx, monkeypatch, *, paced=True, kind="gradient_tail"):
    """Resolve test settings through the same readers used by the archive adapter."""
    monkeypatch.setattr("hermes_cli.tui.widgets.utils._typewriter_enabled", lambda: paced)
    monkeypatch.setattr("hermes_cli.tui.widgets.utils._typewriter_delay_s", lambda: 1.0)
    monkeypatch.setattr("hermes_cli.tui.widgets.utils._typewriter_cursor_enabled", lambda: False)
    monkeypatch.setattr("hermes_cli.tui.widgets.utils._typewriter_burst_threshold", lambda: 4096)
    monkeypatch.setattr("hermes_cli.tui.widgets._stream_effect._stream_effect_cfg",
                        lambda: {"stream_effect": kind})
    ctx.app.motion.set_budget(10)
    ctx.app.motion.set_reduced_motion(False)
    if ctx.window.presentation is not None:
        ctx.window.presentation.close()
    ctx.window.presentation = None
    archive = ctx.window._presentation()
    clock = [0.0]
    archive.clock = lambda: clock[0]
    return archive, clock


@pytest.mark.asyncio
@pytest.mark.parametrize("paced", [False, True])
async def test_spl_archive_capture_does_not_wait_for_shared_reveal(ctx, monkeypatch, paced):
    """Slow optional reveal must not delay source capture, receipts, copy, or completion."""
    from hermes_cli.tui.transcript.snapshot import CopySnapshot, snapshot_text

    archive, _clock = _spl_configure(ctx, monkeypatch, paced=paced)
    pieces = ["Synthetic first paragraph\n\n", "\x1b[31me", "\u0301 styled second paragraph",
              "\x1b[0m with a pending final line"]
    for piece in pieces:
        await produce(ctx, ctx.app.write_output, piece)
        await settle(ctx)
    raw = "".join(pieces)
    source_id = ctx.service._assistant_source
    source = archive.sources[source_id]
    assert source.end == len(raw.encode("utf-8"))
    if paced:
        assert source.presentation.pending_count and source.revealed < source.end
    if source.receipt is not None:
        assert source.receipt.done() and source.receipt.exception() is None
    stored = ctx.service.store.read_source(source_id, 0, 65536)
    assert "".join(record["text"] for record in stored.records) == raw
    frozen = CopySnapshot.freeze(ctx.service, turn_id=ctx.turn, source_copy=True, raw=True)
    before = "".join([part async for part in snapshot_text(ctx.service, frozen)])
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    assert source.promoted and source.revealed == source.end
    assert not source.presentation.needs_frame and source.charge.released
    assert tail_text(ctx) == ""
    frozen = CopySnapshot.freeze(ctx.service, turn_id=ctx.turn, source_copy=True, raw=True)
    after = "".join([part async for part in snapshot_text(ctx.service, frozen)])
    assert before == after
    assert "".join(record["text"] for record in ctx.service.store.read_source(source_id, 0, 65536).records) == raw
    assert sum("Synthetic first paragraph" in text for text in texts(ctx)) == 1
    assert not archive.registered and archive.subscription is None


@pytest.mark.asyncio
async def test_spl_archive_painted_prefix_does_not_replay(ctx, monkeypatch):
    """A painted ANSI/grapheme prefix must retire decoded characters without shifting the remaining effect."""
    from hermes_cli.tui.transcript.presentation import _RETAINED_FACTOR

    archive, _clock = _spl_configure(ctx, monkeypatch, paced=False, kind="glow_settle")
    raw = "\x1b[31me\u0301ABCD \x1b[34mTAILabcdef"
    await produce(ctx, ctx.app.write_output, raw)
    await settle(ctx)
    source = archive.sources[ctx.service._assistant_source]
    visible = list(source.visible)
    plain = "".join(unit.text.plain for unit in visible)
    source.presentation.advance(.25)
    before = source.presentation.render(plain, "#abcdef", "#123456")
    retired = visible[:2]
    count = sum(len(unit.text) for unit in retired)
    assert count != len(retired)
    assert count != sum(len(unit.raw.encode("utf-8")) for unit in retired)
    charged = source.charge.payload_bytes
    archive.painted([{"source_id": source.source_id, "end_byte": retired[-1].end_byte}])
    remaining = "".join(unit.text.plain for unit in source.visible)
    after = source.presentation.render(remaining, "#abcdef", "#123456")
    expected = before[count:]
    assert remaining == plain[count:] and after.plain == expected.plain
    assert after.spans == expected.spans
    assert source.charge.payload_bytes == charged - sum(
        len(unit.raw.encode("utf-8")) * _RETAINED_FACTOR for unit in retired)
    assert archive.previews("#abcdef", "#123456")[0][1].plain == remaining
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    assert source.promoted and source.charge.released and tail_text(ctx) == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("event", ["completion", "flush", "cancellation", "scroll", "reduced",
                                  "capacity", "replacement", "unmount", "callback_failure"])
async def test_spl_archive_retirement_preserves_canonical_content(ctx, monkeypatch, event, caplog):
    """Overlapping sources must promote accepted content and release their shared optional group."""
    from hermes_cli.tui.services.motion import Channel

    archive, clock = _spl_configure(ctx, monkeypatch)
    created = []

    def capture():
        for index in range(2):
            raw = f"Synthetic overlapping source {index} with queued text"
            entry = ctx.service.reserve_entry("prose")
            source_id = ctx.service.reserve_source(entry, "assistant")
            ctx.service.append_source(source_id, raw)
            ctx.service.project(entry, raw, source_id=source_id, end=len(raw.encode("utf-8")))
            ctx.service._display_sources.append(source_id)
            created.append((source_id, raw))

    await produce(ctx, capture)
    await settle(ctx)
    snapshots = {source_id: ("assistant", 0, raw, None, True, False, index)
                 for index, (source_id, raw) in enumerate(created)}
    with patch.object(ctx.app.motion, "register", wraps=ctx.app.motion.register) as register:
        ctx.window.set_live_tail(snapshots)
        assert sum(call.args == (Channel.CURSOR,) for call in register.call_args_list) == 1
    sources = [archive.sources[source_id] for source_id, _raw in created]
    assert all(source.presentation.pending_count for source in sources)
    assert archive.registered and archive.subscription is not None
    queued = [callback for _divisor, callback in ctx.app._anim_clock._subscribers.values()
              if "CharacterPacer" in getattr(callback, "__qualname__", "")]
    assert len(queued) == 2
    if event in {"completion", "flush", "cancellation"}:
        # Each producer exit publishes the same closed-source archive boundary.
        ctx.window.set_live_tail({source_id: ("assistant", len(raw.encode("utf-8")), "", None,
                                              False, False, index)
                                  for index, (source_id, raw) in enumerate(created)})
    elif event == "scroll":
        ctx.app._output_panel._user_scrolled_up = True
        archive.tick()
        ctx.app._output_panel._user_scrolled_up = False
    elif event == "reduced":
        ctx.app.motion.set_reduced_motion(True)
        for callback in queued:
            callback()
    elif event == "capacity":
        for index, (source_id, raw) in enumerate(created):
            raw += "x"

            def extend(source_id=source_id, raw=raw):
                ctx.service.append_source(source_id, "x")
                ctx.service.project(ctx.service._sources[source_id]["entry_id"], raw,
                                    source_id=source_id, end=len(raw.encode("utf-8")), replace=True)

            await produce(ctx, extend)
            await settle(ctx)
            created[index] = (source_id, raw)
            filler = ctx.window.ledger.reserve("synthetic-capacity-pressure", ctx.window.ledger.available_bytes)
            try:
                ctx.window.set_live_tail({source_id: ("assistant", 0, raw, None, True, False, 0)})
            finally:
                filler.release()
    elif event == "replacement":
        monkeypatch.setattr(ctx.service, "turn_id", "synthetic-replacement")
        assert ctx.window._presentation() is not archive
        monkeypatch.setattr(ctx.service, "turn_id", ctx.turn)
    elif event == "unmount":
        await ctx.app._output_panel.remove()
    else:
        def fail(source, units):
            raise RuntimeError("synthetic archive reveal failure")

        monkeypatch.setattr(archive, "_reveal", fail)
        clock[0] = 1
        for callback in queued:
            callback()
        assert any(record.exc_info and "host callback failed" in record.message for record in caplog.records)
    for callback in queued:
        callback()
    assert all(source.promoted and source.revealed == source.end for source in sources)
    assert all(source.charge.released and not source.visible and not source.presentation.needs_frame
               for source in sources)
    assert not archive.registered and archive.subscription is None
    assert Channel.CURSOR not in ctx.app.motion._active
    for source_id, raw in created:
        page = ctx.service.store.read_source(source_id, 0, 65536)
        assert "".join(record["text"] for record in page.records) == raw
        await produce(ctx, ctx.service.close_source, source_id)
    if event != "unmount":
        await settle(ctx)


@pytest_asyncio.fixture
async def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        context = SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                                  window=app._output_panel.history_window, db=db)
        await produce(context, app.echo_user_message, 'Synthetic question')
        app.agent_running = True
        await settle(context)
        context.shell = app._output_panel.current_message
        context.turn = context.service.turn_id
        assert context.shell is not None
        yield context
    db.close()


async def mixed(ctx, *, code=True, finalize=False):
    app = ctx.app
    await produce(ctx, app.open_reasoning)
    text = 'First reason\n\nSecond reason\n'
    if code:
        text += '\n```python\nprint(1)\n```\n'
    await produce(ctx, app.append_reasoning, text)
    await produce(ctx, app.close_reasoning)
    await produce(ctx, app.write_output, 'Before tool\n')
    await produce(ctx, app.flush_output)
    await produce(ctx, app.start_tool_call, 'synthetic-call', 'terminal',
                  {'command': 'printf synthetic'}, attempt='synthetic-attempt')
    await settle(ctx)
    view = ctx.app._svc_tools._tool_views_by_id['synthetic-call']
    ctx.tool = view.panel or view.block
    ctx.tool_view = view
    await produce(ctx, app.append_tool_output, 'synthetic-call', 'Synthetic tool output', attempt=view.attempt)
    await produce(ctx, app.complete_tool_call, 'synthetic-call', 'terminal', {},
                  'Synthetic tool output', is_error=False, summary=None, attempt=view.attempt)
    await produce(ctx, app.write_output, 'After tool\n')
    await produce(ctx, app.flush_output)
    await settle(ctx)
    assert view.state.name == 'DONE'
    if finalize:
        app.finalize_response_metrics(42.0, 3.5)
        await settle(ctx)


def turn_views(ctx):
    return [v for v in ctx.window.views.values()
            if v.descriptor.get('turn_id') == ctx.turn and v.descriptor['kind'] != 'user']


def region(ctx):
    return next(v for v in ctx.window.reasoning.regions.values()
                if v.descriptor.get('turn_id') == ctx.turn)


def texts(ctx):
    return [s['text'] for v in turn_views(ctx) for s in v.segments]


def assert_order(ctx, shell):
    for parent in (shell, *shell.query(HistoricalEntry)):
        keys = []
        for child in parent.children:
            descriptor = getattr(child, 'descriptor', None)
            if descriptor:
                keys.append(descriptor['entry_seq'])
            else:
                values = [ctx.window._page_descriptors[e]['entry_seq']
                          for e in getattr(child, '_history_entries', {})
                          if e in ctx.window._page_descriptors]
                if values:
                    keys.append(min(values))
        assert keys == sorted(set(keys)), keys


async def close_turn(ctx):
    ctx.service.defer(ctx.service.close_turn)
    await settle(ctx)


async def cold(ctx):
    await close_turn(ctx)
    await ctx.window.evict_caches()
    assert await ctx.service.detach_view(ctx.service._header_entry[1])
    ctx.window.turn_hosts.pop(ctx.turn, None)
    ctx.window.schedule()
    await settle(ctx)
    return ctx.window.cold_turns[ctx.turn]


async def resume(ctx):
    await close_turn(ctx)
    sid = ctx.service.store.session_id
    away = 'synthetic-away'
    ctx.db.ensure_session(away, source='cli')
    transition = await ctx.service.prepare_session_transition('resume')
    ctx.app.cli.session_id = away
    await ctx.service.complete_session_transition(away, 'resume', transition['token'], sid)
    transition = await ctx.service.prepare_session_transition('resume')
    ctx.app.cli.session_id = sid
    await ctx.service.complete_session_transition(sid, 'resume', transition['token'], away)
    ctx.window = ctx.app._output_panel.history_window
    await settle(ctx)


async def toggle(ctx):
    button = region(ctx).query_one('.history-reasoning-toggle', Button)
    await region(ctx).on_button_pressed(Button.Pressed(button))
    await settle(ctx)


class TestTurnShellOwnership:
    @pytest.mark.asyncio
    async def test_live_mount_during_projection_restores_entry_order(self, ctx):
        """A live shell missing from the read page must not strand earlier reasoning below it."""
        await mixed(ctx)
        root = region(ctx)
        descriptor = root.descriptor
        await ctx.window._drop(descriptor['entry_id'])
        reached, release = asyncio.Event(), asyncio.Event()
        original = ctx.window.reasoning._stage

        async def delayed(item, *args, **kwargs):
            if any(value['entry_id'] == descriptor['entry_id'] for value in item['descriptors']):
                reached.set()
                await release.wait()
            return await original(item, *args, **kwargs)

        entry = ctx.tool_view.archive_entry_id
        with patch.object(ctx.window.reasoning, '_stage', delayed):
            task = asyncio.create_task(ctx.window.reconcile())
            try:
                await asyncio.wait_for(reached.wait(), 5)
                # The live producer mounts while its archive identity is not in this page.
                ctx.window._page_descriptors.pop(entry)
                later = next(child for child in ctx.shell.children
                             if getattr(child, 'descriptor', {}).get('entry_seq', 0) > descriptor['entry_seq'])
                ctx.shell.move_child(ctx.tool, before=later)
            finally:
                release.set()
                await task
        await ctx.window.reconcile()
        assert_order(ctx, ctx.shell)

    @pytest.mark.asyncio
    @pytest.mark.parametrize('size', [(80, 24), (160, 48)])
    async def test_mixed_turn_keeps_bodies_in_owning_panels(self, ctx, size):
        """Archive bodies must stay inside the live turn border at both terminal sizes."""
        await ctx.pilot.resize_terminal(*size)
        threads = []
        original = ctx.window.mount_turn
        def record(*args):
            threads.append(threading.get_ident())
            return original(*args)
        with patch.object(ctx.window, 'mount_turn', record):
            ctx.service.defer(ctx.service.track_message, ctx.shell)
            await mixed(ctx)
        assert threads == [threading.get_ident()]
        assert all(ctx.shell in v.ancestors for v in turn_views(ctx))
        assert all(v.parent is not ctx.app._output_panel for v in turn_views(ctx))
        assert_order(ctx, ctx.shell)

    @pytest.mark.asyncio
    async def test_message_shell_tracks_every_turn_entry(self, ctx):
        """Unload checks must cover reasoning and tools without projected output."""
        await mixed(ctx)
        await produce(ctx, ctx.app.start_tool_call, 'empty-call', 'terminal', {})
        await settle(ctx)
        rows = ctx.service.store.page_entries(ctx.service.store.session_id, None, 'forward', 64,
                                              ctx.service.policy.read_page_bytes).records
        expected = {r['entry_id'] for r in rows if r.get('turn_id') == ctx.turn}
        assert set(ctx.shell._history_entries) == expected
        empty = next(r for r in rows if r['metadata'].get('tool_call_id') == 'empty-call')
        assert empty['entry_id'] in ctx.window._page_descriptors

    @pytest.mark.asyncio
    async def test_message_shell_header_shows_on_first_archive_view(self, ctx):
        """The archive path must reveal the header without the live prose engine."""
        await produce(ctx, ctx.app.write_output, 'Synthetic prose\n')
        await produce(ctx, ctx.app.flush_output)
        await settle(ctx)
        assert ctx.shell._response_rule.has_class('visible')


class TestToolBodyHost:
    @pytest.mark.asyncio
    @pytest.mark.parametrize('size', [(80, 24), (160, 48)])
    async def test_tool_output_renders_once_in_live_panel(self, ctx, size):
        """Live completion must keep one tool body and one body reservation."""
        await ctx.pilot.resize_terminal(*size)
        await mixed(ctx)
        entry = ctx.tool_view.archive_entry_id
        body = resolve_body(ctx.tool)
        assert ctx.window.body_hosts[entry]() is ctx.tool
        view = ctx.window.views.get(entry)
        if getattr(body, '_history_renderer_owned', False):
            assert view is None
        else:
            assert view.parent is body and not view.header
            assert len([v for v in turn_views(ctx) if v.descriptor['entry_id'] == entry]) == 1
        assert not [v for v in turn_views(ctx) if v.descriptor['kind'] == 'tool' and v.header]

    @pytest.mark.asyncio
    async def test_tool_body_bound_before_compose_waits_for_host(self, ctx):
        """Pre-compose binding must wait instead of mounting a second tool block."""
        observations = []
        original = ctx.service.bind_widget
        def bind(widget, entry):
            if hasattr(widget, '_body_pane'):
                observations.append(resolve_body(widget))
            return original(widget, entry)
        with patch.object(ctx.service, 'bind_widget', bind):
            await mixed(ctx)
        assert observations and observations[0] is None
        entry = ctx.tool_view.archive_entry_id
        descriptor = ctx.window._page_descriptors[entry]
        await ctx.window._drop(entry)
        ctx.window._body_composed.discard(entry)
        with patch.object(ctx.tool, '_body_pane', None), patch.object(ctx.window, 'schedule') as schedule:
            assert ctx.window.host_for(descriptor) == (None, False)
            await ctx.window.reconcile()
            assert entry not in ctx.window.views
            schedule.assert_called_once()
        ctx.window.schedule()
        await settle(ctx)
        assert ctx.window.views[entry].parent is resolve_body(ctx.tool)
        assert not ctx.window.views[entry].header



class TestReasoningRegion:
    @pytest.mark.asyncio
    async def test_reasoning_run_has_one_toggle_and_nested_paragraphs(self, ctx):
        """Paragraph and code entries must share one reasoning control."""
        await mixed(ctx)
        root = region(ctx)
        reasoning = [v for v in turn_views(ctx) if v.descriptor['metadata'].get('channel') == 'reasoning']
        assert len(ctx.shell.query('.history-reasoning-toggle')) == 1
        assert all(v is root or root in v.ancestors for v in reasoning)
        assert len(root.query('.history-copy')) == 1
        assert not any(str(s.content) == 'prose' for s in ctx.shell.query(Static))

    @pytest.mark.asyncio
    async def test_reasoning_toggle_hides_all_nested_bodies(self, ctx):
        """Collapse must remove every reasoning paragraph and code body."""
        await mixed(ctx)
        await toggle(ctx)
        root = region(ctx)
        assert str(root.query_one('.history-reasoning-toggle', Button).label).startswith('▸')
        assert not list(root.query(HistoricalSegment))
        assert all(not v.descriptor.get('parent_entry_id') == root.descriptor['entry_id'] for v in turn_views(ctx))

    @pytest.mark.asyncio
    async def test_backward_page_prepares_reasoning_parent_first(self, ctx):
        """Backward paging must prepare a region before children and preserve chronology."""
        await mixed(ctx)
        await ctx.window.evict_caches()
        root_id = next(r['entry_id'] for r in ctx.window._page_descriptors.values() if r['kind'] == 'reasoning')
        original = ctx.window.reasoning._stage
        seen = []
        async def admit(group, *args):
            await asyncio.sleep(.05)
            assert not any(v.descriptor.get('parent_entry_id') == root_id for v in ctx.window.views.values())
            candidate, remaining = await original(group, *args)
            assert not candidate.display
            seen.extend(group['descriptors'])
            return candidate, remaining
        with patch.object(ctx.window.reasoning, '_stage', admit):
            ctx.window.direction = 'backward'
            ctx.window.schedule()
            await settle(ctx)
        assert seen[0]['entry_id'] == root_id
        root = region(ctx)
        assert all(root in v.ancestors for v in turn_views(ctx) if v.descriptor.get('parent_entry_id') == root_id)
        assert_order(ctx, ctx.shell)

    @pytest.mark.asyncio
    async def test_page_boundary_reparents_continued_reasoning(self, ctx):
        """A new page must restore region ownership even when a parent view was retained."""
        await mixed(ctx)
        root_id = region(ctx).descriptor['entry_id']
        original = ctx.service.store.page_entries
        def without_root(*args, **kwargs):
            page = original(*args, **kwargs)
            return replace(page, records=[r for r in page.records if r['entry_id'] != root_id])
        with patch.object(ctx.service.store, 'page_entries', without_root):
            ctx.window.schedule()
            await settle(ctx)
            children = [v for v in turn_views(ctx) if v.descriptor.get('parent_entry_id') == root_id]
            continued = region(ctx)
            assert children and all(v.parent is continued and not v.header for v in children)
            assert continued.title == REASONING_CONTINUED
            assert len(continued.query('.history-reasoning-toggle')) == 1
        ctx.window.schedule()
        await settle(ctx)
        assert all(region(ctx) in v.ancestors for v in turn_views(ctx) if v.descriptor.get('parent_entry_id') == root_id)


class TestReasoningCollapse:
    @pytest.mark.asyncio
    async def test_reasoning_collapse_survives_history_reload(self, ctx):
        """Archive reload must preserve the stored user collapse choice."""
        await mixed(ctx)
        entry = region(ctx).descriptor['entry_id']
        await toggle(ctx)
        await ctx.window.evict_caches()
        ctx.window.schedule()
        await settle(ctx)
        assert region(ctx).collapsed and not list(region(ctx).query(HistoricalSegment))
        assert ctx.service.store.lookup_entry(ctx.service.store.session_id, entry)['metadata']['user_collapse_override'] is True

    @pytest.mark.asyncio
    async def test_reasoning_collapse_after_resume_persists_owned_sealed_roots(self, ctx):
        """Sealed same-session roots must keep the last committed choice across captures."""
        await mixed(ctx)
        await toggle(ctx)
        entry = region(ctx).descriptor['entry_id']
        await resume(ctx)
        assert region(ctx).collapsed
        for expected in (False, True, False):
            await toggle(ctx)
            assert region(ctx).collapsed is expected
            assert bool(list(region(ctx).query(HistoricalSegment))) is not expected
        assert not ctx.window.local_collapse
        assert ctx.service.store.lookup_entry(ctx.service.store.session_id, entry)['metadata']['user_collapse_override'] is False
        original = ctx.service.store.page_entries
        with patch.object(ctx.service.store, 'page_entries', lambda *a, **kw: replace(original(*a, **kw), records=[])):
            ctx.window.schedule()
            await settle(ctx)
        assert not ctx.window.local_collapse

    @pytest.mark.asyncio
    async def test_reasoning_collapse_during_stream_loses_no_text(self, ctx):
        """Capture must continue while the reasoning body is collapsed."""
        await produce(ctx, ctx.app.open_reasoning)
        await produce(ctx, ctx.app.append_reasoning, 'First reason\n\n')
        await settle(ctx)
        await toggle(ctx)
        await produce(ctx, ctx.app.append_reasoning, 'Second reason\n')
        await produce(ctx, ctx.app.close_reasoning)
        await settle(ctx)
        await toggle(ctx)
        assert sum('First reason' in text for text in texts(ctx)) == 1
        assert sum('Second reason' in text for text in texts(ctx)) == 1

    @pytest.mark.asyncio
    async def test_collapsed_out_of_page_parent_keeps_its_region_controls(self, ctx):
        """An off-page root must hide its descendants and retain one reachable control row."""
        await mixed(ctx)
        entry = region(ctx).descriptor['entry_id']
        await toggle(ctx)
        original = ctx.service.store.page_entries
        def without_root(*args, **kwargs):
            page = original(*args, **kwargs)
            return replace(page, records=[r for r in page.records if r['entry_id'] != entry])
        with patch.object(ctx.service.store, 'page_entries', without_root):
            ctx.window.schedule()
            await settle(ctx)
        children = [v for v in turn_views(ctx) if v.descriptor.get('parent_entry_id') == entry]
        assert children and all(not v.segments and not v.display and v.parent is region(ctx) for v in children)
        assert region(ctx).collapsed and len(region(ctx).query('.history-reasoning-toggle')) == 1


class TestColdReplay:
    @pytest.mark.asyncio
    @pytest.mark.parametrize('size', [(80, 24), (160, 48)])
    async def test_cold_replay_restores_panel_grouping(self, ctx, size):
        """Cold replay must preserve the same turn grouping at both terminal sizes."""
        await ctx.pilot.resize_terminal(*size)
        await mixed(ctx)
        shell = await cold(ctx)
        assert len(ctx.app._output_panel.query(HistoricalTurn)) == 1
        assert all(shell in v.ancestors for v in turn_views(ctx))
        assert len([v for v in turn_views(ctx) if v.descriptor['kind'] == 'tool' and v.header]) == 1
        assert_order(ctx, shell)

    @pytest.mark.asyncio
    async def test_cold_turn_shell_releases_with_last_view(self, ctx):
        """Recursive reasoning eviction must release the shell and every child charge."""
        await mixed(ctx)
        await cold(ctx)
        shell_charge = ctx.window.cold_reservations[ctx.turn]
        charges = [c for v in turn_views(ctx) for c in ctx.window.reservations[v.descriptor['entry_id']]]
        await ctx.window.evict_caches()
        assert shell_charge.released and all(c.released for c in charges)
        assert not ctx.window.cold_turns
        assert not list(ctx.app._output_panel.query(HistoricalTurn))

    @pytest.mark.asyncio
    async def test_resume_restores_mixed_turn_order(self, ctx):
        """Resume must restore grouping from committed identities without live producers."""
        await mixed(ctx)
        expected = texts(ctx)
        await resume(ctx)
        shell = ctx.window.cold_turns[ctx.turn]
        assert texts(ctx) == expected
        assert all(shell in v.ancestors for v in turn_views(ctx))
        assert_order(ctx, shell)

    @pytest.mark.asyncio
    async def test_cold_turn_shows_stored_header(self, ctx):
        """Cold headers must use stored title, UTC creation time, and final metrics."""
        await mixed(ctx, finalize=True)
        title = ctx.shell._response_rule.title_text
        shell = await cold(ctx)
        rows = [r for r in ctx.window._page_descriptors.values() if r.get('turn_id') == ctx.turn and r['kind'] != 'user']
        headers = [r for r in rows if 'response_header' in r['metadata']]
        assert len(headers) == 1 and headers[0]['entry_seq'] == min(r['entry_seq'] for r in rows)
        assert headers[0]['metadata']['response_header']['created_at'].endswith('Z')
        rules = list(shell.query(TitledRule))
        assert len(rules) == 1 and shell.children[0] is rules[0]
        assert rules[0].title_text == title
        assert rules[0]._response_metrics_text() == ctx.shell._response_rule._response_metrics_text()

    @pytest.mark.asyncio
    async def test_cold_turn_without_stored_header_shows_no_rule(self, ctx):
        """Older archives must not invent header timestamps or metrics."""
        await mixed(ctx)
        shell = await cold(ctx)
        assert not list(shell.query(TitledRule))

    @pytest.mark.asyncio
    async def test_superseded_cold_shell_mount_releases_charge(self, ctx):
        """Superseded shell attachment must leave no empty shell or widget charge."""
        await mixed(ctx)
        await close_turn(ctx)
        await ctx.window.evict_caches()
        await ctx.service.detach_view(ctx.service._header_entry[1])
        ctx.window.turn_hosts.clear()
        descriptor = next(r for r in ctx.window._page_descriptors.values() if r['kind'] == 'reasoning')
        before = ctx.service.ledger.widgets
        original = ctx.window._mount_ordered
        valid = True
        async def mount(*args):
            nonlocal valid
            await original(*args)
            valid = False
        with patch.object(ctx.window, '_mount_ordered', mount):
            await ctx.window._prepare_turn(descriptor, lambda: valid)
        assert ctx.service.ledger.widgets == before
        assert not ctx.window.cold_turns and not list(ctx.app._output_panel.query(HistoricalTurn))

    @pytest.mark.asyncio
    async def test_late_live_shell_keeps_turn_in_cold_owner(self, ctx):
        """A late live shell and renderer must not split an already loaded cold turn."""
        await mixed(ctx)
        shell = await cold(ctx)
        ctx.service.turn_id = ctx.turn
        live = ctx.app._output_panel.new_message()
        await settle(ctx)
        ctx.window.mount_turn(ctx.turn, live)
        await produce(ctx, ctx.app.start_tool_call, 'late-call', 'terminal', {})
        await settle(ctx)
        tool = ctx.app._svc_tools._tool_views_by_id['late-call']
        resolve_body(tool.panel)._history_renderer_owned = True
        ctx.window.schedule()
        await settle(ctx)
        tool_descriptor = ctx.window._page_descriptors[tool.archive_entry_id]
        assert all(shell in v.ancestors for v in turn_views(ctx))
        assert ctx.window.host_for(tool_descriptor) == (shell, True)
        assert ctx.window.views[tool.archive_entry_id].header
        assert ctx.window.reservations[tool.archive_entry_id][0].widgets == projected_widget_count(tool_descriptor, ())

    @pytest.mark.asyncio
    async def test_long_turn_header_survives_capture_pruning(self, ctx):
        """Header storage must recover its descriptor after the capture cache prunes it."""
        await mixed(ctx)
        entry = ctx.service._header_entry[1]
        ctx.service._entries.pop(entry)
        ctx.service._entry_turn.pop(entry, None)
        ctx.app.finalize_response_metrics(42.0, 3.5)
        await settle(ctx)
        row = ctx.service.store.lookup_entry(ctx.service.store.session_id, entry)
        assert row['metadata']['response_header']['tok_s'] == 42.0
        shell = await cold(ctx)
        assert shell.query_one(TitledRule)._response_tok_s == 42.0

    @pytest.mark.asyncio
    @pytest.mark.parametrize('title', ['界' * 4000, '', '!Synthetic'])
    async def test_header_title_respects_metadata_budget(self, ctx, title):
        """Unicode title bounds must preserve stored spelling and use UI-thread assignments."""
        await mixed(ctx)
        ctx.shell._response_rule.title_text = title
        assignments = []
        original = ctx.service._post
        def post(callback, *args):
            if callback.__name__ == 'assign':
                def record():
                    assignments.append(threading.get_ident())
                    callback()
                original(record)
            else:
                original(callback, *args)
        with patch.object(ctx.service, '_post', post):
            ctx.app.finalize_response_metrics(42.0, 3.5)
            await settle(ctx)
        assert assignments == [threading.get_ident()]
        shell = await cold(ctx)
        assert shell.query_one(TitledRule).title_text == ctx.shell._response_rule.title_text
        assert title.startswith(shell.query_one(TitledRule).title_text)
        row = next(r for r in ctx.window._page_descriptors.values() if 'response_header' in r['metadata'])
        from hermes_cli.tui.transcript.policy import encoded_size
        budget = ctx.service.store.descriptor_metadata_budget(row['entry_id'], row['capture_id'],
            turn_id=row['turn_id'], parent=row.get('parent_entry_id'), kind=row['kind'], revision=row['current_revision'])
        assert encoded_size(row['metadata']) <= budget
        # A queued callback from the retired generation must make no assignment.
        callbacks = []
        ctx.service._turn_widgets[ctx.turn] = ctx.shell
        with patch.object(ctx.service, '_post', lambda callback, *args: callbacks.append((callback, args))):
            header = dict(row['metadata']['response_header'], title='Synthetic replacement')
            await asyncio.to_thread(ctx.service.update_turn_header, ctx.turn, header, ctx.service.generation)
        ctx.service.generation += 1
        for callback, args in callbacks:
            callback(*args)
        assert ctx.shell._response_rule.title_text == shell.query_one(TitledRule).title_text

    @pytest.mark.asyncio
    async def test_cold_shell_admission_preserves_visible_views_at_limit(self, ctx):
        """Cold shell admission must preserve visible bodies when the widget budget is full."""
        await mixed(ctx)
        before = dict(ctx.window.views)
        filler = ctx.service.ledger.reserve('synthetic-full-budget', widgets=ctx.service.policy.mounted_widget_limit - ctx.service.ledger.widgets)
        descriptor = dict(region(ctx).descriptor, turn_id='synthetic-cold-turn')
        with patch.object(ctx.window, '_release_optional', return_value=False):
            from hermes_cli.tui.transcript.resources import CapacityError
            with pytest.raises(CapacityError):
                await ctx.window._prepare_turn(descriptor, lambda: True)
        assert dict(ctx.window.views) == before
        assert not ctx.window.cold_turns
        filler.release()
        records = batch('Synthetic capacity body', 'capacity-entry', 'capacity-source', 'capacity-segment')
        records[0]['turn_id'] = 'synthetic-cold-turn'
        ctx.service.store.open_capture('capacity-capture')
        ctx.service.store.append_batch('capacity-capture', 1, records)
        filler = ctx.service.ledger.reserve('synthetic-shell-only-budget', widgets=ctx.service.policy.mounted_widget_limit - ctx.service.ledger.widgets - 2)
        with patch.object(ctx.window, '_release_optional', return_value=False):
            ctx.window.schedule()
            await settle(ctx)
        assert dict(ctx.window.views) == before
        assert not ctx.window.cold_turns and not ctx.window.cold_reservations
        assert ctx.service.capacity_blocked
        assert not list(ctx.app._output_panel.query(HistoricalTurn))
        filler.release()

    @pytest.mark.asyncio
    async def test_controller_close_releases_cold_shell_charges(self, ctx):
        """Idle shutdown must release shell reservations without another reconciliation pass."""
        await mixed(ctx)
        await cold(ctx)
        charges = list(ctx.window.cold_reservations.values())
        ctx.window.close()
        count = ctx.service.ledger.widgets
        ctx.window.close()
        assert ctx.service.ledger.widgets == count
        assert all(c.released for c in charges)
        assert not ctx.window.cold_turns and not ctx.window.turn_hosts and not ctx.window.local_collapse


class TestYieldAndUnload:
    @pytest.mark.asyncio
    async def test_reconciliation_rechecks_detached_host(self, ctx):
        """A shell detached during body admission must yield one cold owner without charge leaks."""
        await mixed(ctx)
        await close_turn(ctx)
        await ctx.window.evict_caches()
        original = ctx.window._read
        removed = False
        async def read(callback, *args, **kwargs):
            nonlocal removed
            result = await original(callback, *args, **kwargs)
            if callback.__name__ == 'read_body' and not removed:
                removed = True
                await ctx.service.detach_view(ctx.service._header_entry[1])
            return result
        with patch.object(ctx.window, '_read', read):
            ctx.window.schedule()
            await settle(ctx)
        shell = ctx.window.cold_turns[ctx.turn]
        assert all(shell in v.ancestors for v in turn_views(ctx))
        interrupted = ctx.service.ledger.widgets
        await ctx.window.evict_caches()
        ctx.window.schedule()
        await settle(ctx)
        assert ctx.service.ledger.widgets == interrupted

    @pytest.mark.asyncio
    async def test_active_turn_shell_is_not_unloadable(self, ctx):
        """An active turn must retain its live shell even when all current entries are sealed."""
        await mixed(ctx)
        assert not ctx.service.unloadable(ctx.shell)
        ctx.app._output_panel.scroll_to(y=0, animate=False)
        await ctx.window.prune_offscreen()
        assert ctx.shell.is_attached

    @pytest.mark.asyncio
    async def test_scroll_preserves_visible_mixed_turn(self, ctx):
        """Keyboard and wheel scroll must retain nested bodies and their logical anchor."""
        await mixed(ctx)
        for key in ('pageup', 'pagedown'):
            await ctx.pilot.press(key)
        panel = ctx.app._output_panel
        panel.scroll_state = type(panel.scroll_state)('anchored')
        anchor = ctx.window.capture_anchor()
        visible = [v for v in ctx.window.views.values() if ctx.window._visible(v)]
        ctx.window.schedule()
        await settle(ctx)
        after = ctx.window.capture_anchor()
        assert (after.entry_id, after.source_byte_offset) == (anchor.entry_id, anchor.source_byte_offset)
        assert all(v.is_attached for v in visible)

    @pytest.mark.asyncio
    async def test_failed_body_read_marks_gap_inside_turn(self, ctx):
        """Storage failures must show an in-turn marker that an empty successful read clears."""
        await mixed(ctx)
        descriptor = next(v.descriptor for v in turn_views(ctx) if v.descriptor['kind'] == 'prose' and not v.descriptor['metadata'].get('channel'))
        entry = descriptor['entry_id']
        original_charge = ctx.window.reservations[entry][0].widgets
        before = ctx.service.ledger.widgets
        await ctx.window._drop(entry)
        original = ctx.service.store.read_segments
        def fail(entry_id, *args, **kwargs):
            return Page(status='unavailable') if entry_id == entry else original(entry_id, *args, **kwargs)
        with patch.object(ctx.service.store, 'read_segments', fail):
            ctx.window.schedule()
            await settle(ctx)
            view = ctx.window.views[entry]
            assert view.unavailable == HISTORY_UNAVAILABLE_TEXT and ctx.shell in view.ancestors
            count = projected_widget_count(descriptor, (), unavailable=view.unavailable)
            assert ctx.window.reservations[entry][0].widgets == count
            assert ctx.service.ledger.widgets == before - original_charge + count
        def recover(entry_id, *args, **kwargs):
            return Page() if entry_id == entry else original(entry_id, *args, **kwargs)
        with patch.object(ctx.service.store, 'read_segments', recover):
            ctx.window.schedule()
            await settle(ctx)
        view = ctx.window.views[entry]
        assert view.unavailable is None and not view.segments
        count = projected_widget_count(descriptor, ())
        assert ctx.window.reservations[entry][0].widgets == count
        assert ctx.service.ledger.widgets == before - original_charge + count

    @pytest.mark.asyncio
    @pytest.mark.parametrize('during_admission', [False, True])
    async def test_detached_tool_body_rechecks_owner_during_admission(self, ctx, during_admission):
        """Detached renderer-owned bodies must fall back to one headered turn view."""
        await mixed(ctx)
        entry = ctx.tool_view.archive_entry_id
        body = resolve_body(ctx.tool)
        body._history_renderer_owned = False
        await ctx.window._drop(entry)
        if during_admission:
            clock = ctx.app._anim_clock
            original = clock.apply_projection
            async def apply(factory, **kwargs):
                view = await original(factory, **kwargs)
                if isinstance(view, HistoricalEntry) and view.descriptor['entry_id'] == entry:
                    body._history_renderer_owned = True
                    await body.remove()
                return view
            with patch.object(clock, 'apply_projection', apply):
                ctx.window.schedule()
                await settle(ctx)
        else:
            body._history_renderer_owned = True
            await body.remove()
            ctx.window.schedule()
            await settle(ctx)
        view = ctx.window.views[entry]
        assert view.parent is ctx.shell and view.header
        assert ctx.window.reservations[entry][0].widgets == projected_widget_count(view.descriptor, view.segments)


class TestHistoryControls:
    @pytest.mark.asyncio
    async def test_history_controls_match_unloaded_ranges(self, ctx):
        """Page controls must describe unloaded ranges and stay below message shells."""
        await mixed(ctx)
        await close_turn(ctx)
        for index in range(64):
            ctx.service.defer(ctx.service.capture_surface, 'status', f'Synthetic history {index}')
        await settle(ctx)
        window, panel = ctx.window, ctx.app._output_panel
        assert window.earlier.display and not window.later.display
        await window.seek_sequence(1)
        await settle(ctx)
        assert not window.earlier.display
        children = list(panel.children)
        for shell in (*panel.query(HistoricalTurn), ctx.shell):
            if shell in children:
                assert children.index(shell) < children.index(window.bottom) < children.index(panel._live_anchor())
        assert children.index(window.bottom) < children.index(window.later) < children.index(panel._live_anchor())


class TestBlankParagraph:
    @pytest.mark.asyncio
    async def test_blank_paragraph_reserves_no_archive_entry(self, ctx):
        """Blank paragraphs must not consume archive identities or stop source advancement."""
        for text in ('para one\n', '\n', 'para two\n'):
            await produce(ctx, ctx.app.write_output, text)
        await produce(ctx, ctx.app.flush_output)
        await settle(ctx)
        rows = [r for r in ctx.window._page_descriptors.values() if r['kind'] == 'prose']
        assert len(rows) == 2 and all(r['segment_count'] == 1 for r in rows)
        assert all(s['projected'] == s['offset'] for s in ctx.service._sources.values() if s['selection'] == 'display')

    @pytest.mark.asyncio
    async def test_blank_paragraph_mounts_no_zero_height_view(self, ctx):
        """Blank lines must not consume widget residency for invisible bodies."""
        for text in ('para one\n', '\n', 'para two\n'):
            await produce(ctx, ctx.app.write_output, text)
        await produce(ctx, ctx.app.flush_output)
        await settle(ctx)
        assert all(v.size.height > 0 for v in ctx.window.views.values())
        assert len([v for v in turn_views(ctx) if v.descriptor['kind'] == 'prose']) == 2

    @pytest.mark.asyncio
    async def test_window_skips_stored_empty_prose_entry(self, ctx):
        """Legacy empty paragraphs must disappear while segment-free media remains visible."""
        store = ctx.service.store
        records = batch('Synthetic first', 'stored-first', 'stored-source', 'stored-segment')
        records[0]['turn_id'] = ctx.turn
        records.extend([
            dict(record='entry', entry_id='stored-empty', kind='prose', turn_id=ctx.turn),
            dict(record='revision', entry_id='stored-empty', sealed=True, metadata={}, segments=[]),
            dict(record='entry', entry_id='stored-media', kind='prose', turn_id=ctx.turn),
            dict(record='revision', entry_id='stored-media', sealed=True,
                 metadata={'projection_kind': 'media', 'reference': 'synthetic.png'}, segments=[]),
        ])
        store.open_capture('stored-capture')
        store.append_batch('stored-capture', 1, records)
        ctx.window.schedule()
        await settle(ctx)
        assert 'stored-first' in ctx.window.views and 'stored-empty' not in ctx.window.views
        assert 'stored-media' in ctx.window.views


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (160, 48)])
async def test_paragraph_gap_restores_readable_boundaries_without_empty_entries(ctx, size):
    """Paragraph boundaries must remain readable without charging extra widgets."""
    await ctx.pilot.resize_terminal(*size)
    await produce(ctx, ctx.app.write_output, 'First paragraph\n\nSecond paragraph\n')
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    views = turn_views(ctx)
    assert len(views) == 2
    assert [''.join(s['text'] for s in v.segments) for v in views] == ['First paragraph', 'Second paragraph']
    first, second = [v.query_one(HistoricalSegment) for v in views]
    assert second.region.y - first.region.bottom == 1
    assert all(v.size.height > 0 for v in views)
    assert not views[0].has_class('history-paragraph-gap')
    assert views[1].styles.margin.top == 1
    before = (ctx.service.ledger.widgets, len(list(ctx.shell.walk_children())))
    for _ in range(2):
        await ctx.window.reconcile()
        await settle(ctx)
        assert (ctx.service.ledger.widgets, len(list(ctx.shell.walk_children()))) == before
        assert views[1].query_one(HistoricalSegment).region.y - first.region.bottom == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('case', [
    'replay', 'code', 'tool', 'media', 'header', 'spacer', 'recovery', 'hidden',
    'unavailable-first', 'unavailable-second', 'collapsed-first', 'collapsed-second',
    'turn', 'parent', 'channel', 'continued', 'empty-first', 'empty-second',
    'root-code', 'root-empty', 'root-unavailable', 'root-collapsed', 'root-control',
    'root-segments',
])
async def test_paragraph_gap_survives_replay_without_spacing_other_blocks(ctx, case):
    """Spacing must follow displayed prose adjacency, including the reasoning root boundary."""
    if case == 'replay':
        await mixed(ctx, finalize=True)
        async def check():
            root = region(ctx)
            nested = [v for v in turn_views(ctx) if v.parent is root and v.display and
                      v.descriptor['metadata'].get('projection_kind') == 'prose']
            if root.collapsed:
                assert not nested
                assert not list(root.query('.history-paragraph-gap'))
            else:
                assert len(nested) == 2 and nested[1].has_class('history-paragraph-gap')
            assert all(not v.has_class('history-paragraph-gap') for v in turn_views(ctx)
                       if v.descriptor['metadata'].get('projection_kind', v.descriptor['kind']) != 'prose')
            assert all(ctx.window.turn_host(ctx.turn) in v.ancestors for v in turn_views(ctx))
            assert_order(ctx, ctx.window.turn_host(ctx.turn))
            widgets = ctx.service.ledger.widgets
            for _ in range(2):
                await ctx.window.reconcile()
                await settle(ctx)
                assert ctx.service.ledger.widgets == widgets
        await check()
        await toggle(ctx)
        await check()
        await toggle(ctx)
        await check()
        await cold(ctx)
        await check()
        await resume(ctx)
        await check()
        return

    root_case = case.startswith('root-')
    if root_case:
        await produce(ctx, ctx.app.open_reasoning)
        text = ('```python\nprint(1)\n```\n\nSecond paragraph\n' if case == 'root-code'
                else 'First paragraph\n\nSecond paragraph\n')
        await produce(ctx, ctx.app.append_reasoning, text)
        await produce(ctx, ctx.app.close_reasoning)
    else:
        await produce(ctx, ctx.app.write_output, 'First paragraph\n\nSecond paragraph\n')
        await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    views = turn_views(ctx)
    first, second = views[:2]
    parent = second.parent
    # Mutate passive descriptors only after real capture establishes body ownership.
    if case in ('code', 'tool', 'media'):
        first.descriptor = dict(first.descriptor, kind=case,
                                metadata=dict(first.descriptor['metadata'], projection_kind=case))
    elif case in ('header', 'spacer', 'recovery', 'hidden', 'root-control'):
        control = Static('Synthetic boundary')
        await parent.mount(control, before=second)
        control.display = case != 'hidden'
    elif case.startswith('unavailable-') or case == 'root-unavailable':
        (second if case.endswith('second') else first).unavailable = HISTORY_UNAVAILABLE_TEXT
    elif case.startswith('collapsed-') or case == 'root-collapsed':
        (second if case.endswith('second') else first).collapsed = True
    elif case in ('turn', 'parent'):
        key = 'turn_id' if case == 'turn' else 'parent_entry_id'
        second.descriptor = dict(second.descriptor, **{key: 'synthetic-other'})
    elif case == 'channel':
        second.descriptor = dict(second.descriptor, metadata=dict(second.descriptor['metadata'], channel='synthetic-other'))
    elif case == 'continued':
        second.header = True
        second.descriptor = dict(second.descriptor, metadata=dict(second.descriptor['metadata'], channel='reasoning'))
    elif case in ('empty-first', 'empty-second', 'root-empty'):
        (second if case.endswith('second') else first).segments = ()
    elif case == 'root-segments':
        # A second root segment has no entry margin. Only the final segment meets the nested entry.
        segment = dict(first.segments[-1], text='Synthetic extra root segment', segment_seq=99)
        first.segments = (*first.segments, segment)
        extra = HistoricalSegment(segment, first.descriptor['metadata'])
        await first.mount(extra)
        assert not extra.has_class('history-paragraph-gap')
    ctx.window._order_children(parent)
    await ctx.pilot.pause()
    expected = case in ('hidden', 'root-segments')
    assert second.has_class('history-paragraph-gap') == expected
    # Every exclusion also verifies removal of an earlier eligible gap.
    if expected:
        second.unavailable = HISTORY_UNAVAILABLE_TEXT
        ctx.window._order_children(parent)
        assert not second.has_class('history-paragraph-gap')


@pytest.mark.asyncio
@pytest.mark.parametrize('cached', [False, True])
async def test_paragraph_gap_recomputes_at_page_edges_without_anchor_drift(ctx, cached):
    """Removing an off-page predecessor must preserve the second paragraph's source anchor."""
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    from hermes_cli.tui.transcript.anchor import LogicalAnchor
    if cached:
        from tests.tui.test_transcript_window import WindowApp, WindowStore, setup_window
        async with WindowApp().run_test() as pilot:
            window, service = await setup_window(pilot.app, WindowStore(3))
            view = window.views['2']
            assert view.has_class('history-paragraph-gap')
            await window._drop('2', cache=True)
            await window._drop('1')
            assert await window.seek('2', source_id='2')
            assert window.views['2'] is view
            assert not view.has_class('history-paragraph-gap')
            window.close()
            assert service.ledger.widgets == service.ledger.payload_bytes == 0
        return
    await produce(ctx, ctx.app.write_output, 'First paragraph\n\nSecond paragraph\n')
    await produce(ctx, ctx.app.flush_output)
    # Keep enough later text to allow the target to remain at a fixed viewport row.
    await produce(ctx, ctx.app.write_output, '\n' + ''.join(f'Synthetic later line {index}\n' for index in range(80)))
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    first, second = turn_views(ctx)[:2]
    first_id, first_seq = first.descriptor['entry_id'], first.descriptor['entry_seq']
    source = second.segments[0]['source_ranges'][0]
    locator = ArchiveLocator(ctx.service.store.session_id, second.descriptor['entry_id'],
                             source['source_id'], source['start_byte'])
    assert await ctx.service.reveal(locator)
    assert not ctx.window.views[locator.entry_id].has_class('history-paragraph-gap')
    await settle(ctx)
    anchor = LogicalAnchor(locator.entry_id, locator.source_id, locator.source_byte_offset)
    # The row-sized window leaves room to scroll. Measure the row this anchor restores to.
    await ctx.window.restore_anchor(anchor)
    await ctx.pilot.pause()
    second = ctx.window.views[locator.entry_id]
    body = second.query_one(HistoricalSegment)
    y = body.region.y
    ctx.window.cursor, ctx.window.direction = first_seq - 1, 'forward'
    await ctx.window.reconcile()
    await settle(ctx)
    second = ctx.window.views[locator.entry_id]
    body = second.query_one(HistoricalSegment)
    await ctx.window._drop(first_id)
    ctx.window._order_children(second.parent)
    assert not second.has_class('history-paragraph-gap')
    await ctx.window.restore_anchor(anchor)
    await ctx.pilot.pause()
    assert abs(body.region.y - y) <= 1
    for size in ((160, 48), (80, 24)):
        await ctx.window.reconcile()
        await ctx.pilot.resize_terminal(*size)
        await settle(ctx)
        await ctx.window.restore_anchor(anchor)
        await ctx.pilot.pause()
        view = ctx.window.views[locator.entry_id]
        assert view.has_class('history-paragraph-gap')
        assert abs(view.query_one(HistoricalSegment).region.y - y) <= 1
        restored = ctx.window.capture_anchor()
        assert restored.entry_id == locator.entry_id
        assert restored.source_id == locator.source_id
        assert restored.source_byte_offset == locator.source_byte_offset


@pytest.mark.asyncio
async def test_paragraph_gap_does_not_change_snapshot_copy_text(ctx):
    """Presentation whitespace must not enter frozen source or projection copies."""
    from hermes_cli.tui.transcript.snapshot import CopySnapshot, snapshot_text
    from hermes_cli.tui.transcript.copy import archive_copy
    await produce(ctx, ctx.app.write_output, 'First paragraph\n\nSecond paragraph\n')
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    captured = []
    with patch.object(ctx.app._svc_theme, 'copy_text_with_hint', captured.append):
        expected = []
        for source_copy in (False, True):
            entries = tuple(v.descriptor['entry_id'] for v in turn_views(ctx))
            snapshot = CopySnapshot.freeze(ctx.service, entries if source_copy else None,
                                           turn_id=None if source_copy else ctx.turn, source_copy=source_copy)
            expected.append(''.join([part async for part in snapshot_text(ctx.service, snapshot)]))
            target = SimpleNamespace(_history_entries=dict.fromkeys(entries, 1), parent=None) if source_copy else ctx.shell
            assert archive_copy(ctx.app, target)
            await ctx.app.workers.wait_for_complete([worker for worker in ctx.app.workers
                                                   if worker.group == 'history-copy'])
        assert captured == expected
        assert expected[0] == 'First paragraph\nSecond paragraph'
        assert expected[1] == 'First paragraph\nSecond paragraph'


@pytest.mark.asyncio
async def test_archive_html_copy_returns_content_so_windowed_mode_cannot_skip(ctx):
    """Windowed tool HTML copy must complete a real archive worker with escaped content."""
    from hermes_cli.tui.tool_panel import ToolPanel
    await mixed(ctx)
    await produce(ctx, ctx.app.start_tool_call, 'html-call', 'terminal', {}, attempt='synthetic-html')
    await settle(ctx)
    view = ctx.app._svc_tools._tool_views_by_id['html-call']
    text = 'Synthetic <value> & result'
    await produce(ctx, ctx.app.append_tool_output, 'html-call', text, attempt=view.attempt)
    await produce(ctx, ctx.app.complete_tool_call, 'html-call', 'terminal', {}, text,
                  is_error=False, summary=None, attempt=view.attempt)
    await settle(ctx)
    assert isinstance(view.panel, ToolPanel)
    captured = []
    with patch.object(ctx.app._svc_theme, 'copy_text_with_hint', captured.append):
        view.panel.action_copy_html()
        workers = [worker for worker in ctx.app.workers if worker.group == 'history-copy']
        assert len(workers) == 1
        await ctx.app.workers.wait_for_complete(workers)
    assert len(captured) == 1
    assert '<pre>' in captured[0]
    assert 'Synthetic &lt;value&gt; &amp; result' in captured[0]
    assert not captured[0].startswith('/tmp/')




@pytest.mark.asyncio
async def test_regression_long_answer_flush_keeps_parser_entries(ctx):
    """A long answer must flush without a storage failure.

    The capture cache prunes sealed entries once a page of entries exists.
    The flush still reads the parser's first entry, so pruning must not
    remove it. A failure here pauses output and interrupts the agent.
    """
    count = ctx.service.policy.page_entries + 8
    await produce(ctx, ctx.app.write_output, ''.join(f'paragraph {n}\n\n' for n in range(count)))
    await settle(ctx)
    # An unterminated tail forces the flush to commit one more entry.
    await produce(ctx, ctx.app.write_output, 'unterminated tail')
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    assert ctx.app._stream_ingress.failure is None


@pytest.mark.asyncio
async def test_regression_streaming_entry_never_paints_history_unavailable(ctx):
    """A reserved live entry must not paint the storage recovery text.

    The capture reserves an entry before it publishes the first revision. A
    read in that gap is not a storage failure. Painting the recovery text for
    it makes "History unavailable" flicker on each new paragraph.
    """
    window = ctx.window
    failures = []
    original = window.reconcile

    async def observed():
        try:
            await original()
        finally:
            failures.append(window._failed or any(view.unavailable for view in window.views.values()))

    with patch.object(window, 'reconcile', observed):
        await mixed(ctx)
    assert failures and not any(failures)


async def long_reasoning(ctx):
    """Archive more reasoning paragraphs than the history window holds."""
    app = ctx.app
    await produce(ctx, app.open_reasoning)
    # The window holds the overscan rows. More rows leave a placeholder taller than the viewport.
    count = app._output_panel.size.height * 8
    await produce(ctx, app.append_reasoning, ''.join(f'Synthetic reason {index}\n\n' for index in range(count)))
    await produce(ctx, app.close_reasoning)
    await produce(ctx, app.write_output, 'Synthetic answer\n')
    await produce(ctx, app.flush_output)
    app.finalize_response_metrics(42.0, 3.5)
    app.agent_running = False
    await settle(ctx)


@pytest.mark.asyncio
async def test_regression_scroll_into_unloaded_range_fills_the_page(ctx):
    """A user scroll into an unloaded range must not leave one entry on screen.

    The seek mounts its target entry alone. Without a second pass the rows
    around that entry stay blank, so the reasoning text disappears on scroll.
    """
    await long_reasoning(ctx)
    window, panel = ctx.window, ctx.app._output_panel
    assert window.top.start is not None
    # The second step reads the placeholder region that the first step laid out.
    # A position inside the placeholder selects a sequence, not a plain page.
    for rows in (3, 2):
        panel._scroll_by_user(window.top.virtual_region.y + rows, animate=False)
        await ctx.pilot.pause(.1)
    # The window refills after the next refresh: a sequence seek far inside the placeholder,
    # or a pass around the reader near its edge. Both must fill the viewport.
    if window._navigation_task is not None:
        await window._navigation_task
    await settle(ctx)
    assert panel.scroll_state.value in ('jumped', 'anchored')
    visible = [view for view in window.views.values() if window._visible(view)]
    assert len(visible) > 1
    assert max(view.region.bottom for view in visible) >= panel.content_region.bottom


@pytest.mark.asyncio
async def test_regression_forward_page_near_end_keeps_a_full_page(ctx):
    """A forward page near the end must not shrink the window to the last entries.

    A page that starts at the last mounted entry holds only the short tail.
    The placeholder then replaces the rows above it and the viewport is blank.
    """
    await long_reasoning(ctx)
    window = ctx.window
    # The row budget decides how many entries one page retains.
    limit = len(window.views)
    await window.seek_sequence(window._extent['last_seq'] - limit - 8)
    await settle(ctx)
    assert len(window.views) >= limit - 1 and not window.at_live_edge
    await window.load_page('forward')
    await settle(ctx)
    sequences = [view.descriptor['entry_seq'] for view in window.views.values()]
    assert sequences[-1] == window._extent['last_seq']
    assert len(sequences) >= limit - 1


def tail_text(ctx):
    from hermes_cli.tui.transcript.window import LiveTail
    return '\n'.join(getattr(tail.content, 'plain', str(tail.content))
                     for tail in ctx.shell.query(LiveTail) if tail.display)


async def paragraphs(ctx, count, start=0):
    await produce(ctx, ctx.app.write_output,
                  ''.join(f'Synthetic paragraph {index}\n\n' for index in range(start, start + count)))
    await settle(ctx)


@pytest.mark.asyncio
async def test_regression_partial_stream_line_is_visible_before_its_paragraph_commits(ctx):
    """The reader must see the words of a paragraph while the model still writes it.

    The archive commits a paragraph when its source line ends. A slow model
    writes one paragraph as one line, so the panel stayed empty for the whole
    paragraph. The preview shows the unprojected text and leaves no copy
    behind after the archive entry paints.
    """
    app = ctx.app
    await produce(ctx, app.open_reasoning)
    await produce(ctx, app.append_reasoning, 'Synthetic partial reason')
    await settle(ctx)
    assert 'Synthetic partial reason' in tail_text(ctx)
    assert 'Synthetic partial reason' not in ''.join(texts(ctx))
    await produce(ctx, app.append_reasoning, ' ends here\n\n')
    await produce(ctx, app.close_reasoning)
    await settle(ctx)
    assert tail_text(ctx) == ''
    assert [text for text in texts(ctx) if 'Synthetic partial reason' in text] == ['Synthetic partial reason ends here']
    await produce(ctx, app.write_output, 'Synthetic partial answer')
    await settle(ctx)
    assert 'Synthetic partial answer' in tail_text(ctx)
    await produce(ctx, app.flush_output)
    await settle(ctx)
    assert tail_text(ctx) == ''
    assert [text for text in texts(ctx) if 'Synthetic partial answer' in text] == ['Synthetic partial answer']
    # The preview holds one widget only while a stream is open.
    assert ctx.window._tail_reservation is None and not ctx.window.tail.is_attached


@pytest.mark.asyncio
async def test_stream_preview_keeps_blank_row_before_new_paragraph(ctx):
    """The first words of a new paragraph must not touch the paragraph above.

    The source has a blank line between two paragraphs. The preview dropped
    that line, so the new words showed directly under the previous paragraph
    and moved down one row when the archive entry mounted.
    """
    app = ctx.app
    await produce(ctx, app.write_output, 'Synthetic first paragraph\n\nSynthetic second par')
    await settle(ctx)
    assert texts(ctx)[-1] == 'Synthetic first paragraph'
    assert tail_text(ctx) == '\nSynthetic second par'
    row = ctx.window.tail.region.y + 1
    await produce(ctx, app.write_output, 'agraph\n\nSynthetic third')
    await settle(ctx)
    second = [widget for view in ctx.window.views.values() for widget in view.query(HistoricalSegment)][-1]
    # The archive entry takes the row that the preview text had.
    assert texts(ctx)[-1] == 'Synthetic second paragraph' and second.region.y == row
    assert tail_text(ctx) == '\nSynthetic third'
    # A complete line that waits for the next line keeps the blank row too.
    await produce(ctx, app.write_output, ' paragraph\n')
    await settle(ctx)
    assert tail_text(ctx) == '\nSynthetic third paragraph'


@pytest.mark.asyncio
async def test_regression_user_scroll_during_history_pass_is_kept(ctx):
    """A wheel scroll during a history pass must move the view and stay.

    A pass runs for each stream commit. The pass marked every scroll as its
    own, so a scroll during a pass left the panel pinned and the next follow
    returned the view to the bottom. An anchored reader returned to the
    position that the pass captured before the scroll.
    """
    await paragraphs(ctx, 60)
    window, panel, store = ctx.window, ctx.app._output_panel, ctx.service.store
    assert panel.scroll_state.value == 'pinned' and panel.max_scroll_y > 20
    original = store.history_extent
    for expected in ('anchored', 'anchored'):
        gate, entered = threading.Event(), threading.Event()

        def slow_extent(*, token=None):
            entered.set()
            gate.wait(5)
            return original(token=token)

        with patch.object(store, 'history_extent', slow_extent):
            window.schedule()
            assert await asyncio.to_thread(entered.wait, 5)
            # A follow scroll from the last mount can still be pending. Read the rows after it.
            await ctx.pilot.pause(.1)
            top = panel.content_region.y
            probe = next(widget for view in window.views.values() for widget in view.query(HistoricalSegment)
                         if widget.region.y >= top + 4)
            row = probe.region.y
            panel._scroll_by_user(panel.scroll_y - 6, animate=False)
            await ctx.pilot.pause(.05)
            gate.set()
            await window.task
            await ctx.pilot.pause(.2)
        assert panel.scroll_state.value == expected
        # The pass can move the window. The row on screen states what the reader sees.
        assert probe.is_attached and probe.region.y == row + 6


@pytest.mark.asyncio
async def test_regression_live_edge_hides_later_control_for_unpublished_entry(ctx):
    """The live edge must not offer "Load later output" for an entry that has no text yet.

    The capture reserves an entry before its first revision publishes. The
    window counted that entry as a later page, showed the control inside the
    live turn, and left the live edge, which stopped the follow scroll.
    """
    await paragraphs(ctx, 3)
    window = ctx.window
    await asyncio.to_thread(ctx.service.reserve_entry, 'prose')
    assert await asyncio.to_thread(ctx.service.writer.drain, time.monotonic() + 5)
    window.schedule()
    await window.task
    last = next(reversed(window.views.values())).descriptor['entry_seq']
    assert window._extent['last_seq'] > last
    assert window.at_live_edge and window.later.disabled and not window.later.display
    assert window.bottom.start is None


@pytest.mark.asyncio
async def test_regression_reader_position_survives_new_stream_output(ctx):
    """New output must not remove the paragraph that a scrolled-up reader reads.

    The window held the newest index page only. A long answer pushed the rows
    under the reader out of that page and the text slid away under a fixed
    scroll position.
    """
    await paragraphs(ctx, 40)
    window, panel = ctx.window, ctx.app._output_panel
    panel._scroll_by_user(panel.scroll_y - 20, animate=False)
    await ctx.pilot.pause(.1)
    await settle(ctx)
    assert panel.scroll_state.value == 'anchored'
    top = panel.content_region.y
    body = next(widget for view in window.views.values() for widget in view.query(HistoricalSegment)
                if widget.region.y >= top)
    text, row = body._history_segment['text'], body.region.y
    await paragraphs(ctx, window._page_limit() * 3, start=40)
    assert panel.scroll_state.value == 'anchored'
    visible = {widget._history_segment['text']: widget.region.y for view in window.views.values()
               for widget in view.query(HistoricalSegment) if widget.region.y >= top}
    assert visible.get(text) == row
    # The newest output stays outside the window until the reader returns.
    assert not window.at_live_edge and len(window.views) <= window._page_limit() + 1


@pytest.mark.asyncio
async def test_regression_live_user_message_keeps_its_text_when_the_page_moves_on(ctx):
    """An attached user message must keep its text when its entry leaves the index page.

    The live user shell renders only a bullet; the archive view holds the text.
    The window dropped that view when the entry left the page, so the reader
    found a bare bullet above the answer.
    """
    from hermes_cli.tui.widgets.message_panel import UserMessagePanel
    window, panel = ctx.window, ctx.app._output_panel
    # Enough rows to scroll three viewports below the message; few enough that the shell stays loaded.
    await paragraphs(ctx, 44)
    shell = panel.query_one(UserMessagePanel)
    # Three viewports below the message: outside the rows above the reader, inside the unload distance.
    panel._scroll_by_user(shell.virtual_region.y + 3 * panel.size.height, animate=False)
    await ctx.pilot.pause(.1)
    window.schedule()
    await window.task
    await settle(ctx)
    user = next(view for view in window.views.values() if view.descriptor['kind'] == 'user')
    assert user.descriptor['entry_id'] not in window.page_entry_ids
    assert shell.is_attached
    assert [body._history_segment['text'] for body in shell.query(HistoricalSegment)] == ['Synthetic question']
    # The page ranges describe the page, not the retained user body.
    first = next(view for entry, view in window.views.items() if entry in window._ranged)
    assert window.top.end == first.descriptor['entry_seq'] - 1


@pytest.mark.asyncio
async def test_regression_unloaded_user_message_keeps_the_user_message_look(ctx):
    """A user message that returns from the archive must still read as a user message.

    The window unloads the live user shell far from the viewport. The archive
    entry then showed the kind label "user" over plain text, which read as a
    lost or fallback panel.
    """
    await mixed(ctx)
    await close_turn(ctx)
    entry = next(view for view in ctx.window.views.values() if view.descriptor['kind'] == 'user').descriptor['entry_id']
    assert await ctx.service.detach_view(entry)
    ctx.window.schedule()
    await settle(ctx)
    view = ctx.window.views[entry]
    assert view.parent is ctx.app._output_panel and view.has_class('history-user')
    labels = [str(widget.content) for widget in view.query(Static)]
    assert labels == ['●']
    assert [body._history_segment['text'] for body in view.query(HistoricalSegment)] == ['Synthetic question']
