"""Painted frames must preserve admitted source rows and the reader's position."""
from __future__ import annotations

import asyncio
from contextlib import ExitStack, asynccontextmanager, contextmanager
from contextvars import Context
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import threading
from types import SimpleNamespace
import time
from unittest.mock import patch

import pytest
from textual import events

from tests.tui.test_transcript_panel_integration import produce, settle
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store


class FrameRecorder:
    """Observe completed paints without adding waits or changing frame scheduling."""

    def __init__(self, ctx, name):
        self.ctx, self.frames, self.phase = ctx, [], "startup"
        self.painted = asyncio.Event()
        self.events, self.markers = [], []
        self.hooks = ExitStack()
        self.geometry_depth = 0
        self.resize_target = self.resize_delivery = None
        self.resize_painted = asyncio.Event()
        self.original = ctx.app._display
        directory = os.environ.get("TVV_TRACE_DIR")
        self.path = Path(directory) / (name + ".jsonl") if directory else None
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        ctx.app._display = self.display
        self._install_hooks()

    def event(self, kind, **detail):
        """Keep causality and geometry in one sequence without adding an await."""
        panel, window = self.ctx.app._output_panel, self.ctx.window
        record = dict(sequence=len(self.events), kind=kind, phase=self.phase,
            monotonic=time.monotonic(),
            utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            frame=len(self.frames), scroll=panel.scroll_y, maximum=panel.max_scroll_y,
            virtual=panel.virtual_size.height, size=list(panel.size),
            width=panel.content_size.width, follow=panel.scroll_state.value,
            at_live_edge=window.at_live_edge, generation=panel._follow_generation,
            user_rows=window._user_scroll_rows, geometry_depth=self.geometry_depth,
            request=window.request_id, navigation=window._navigation_id,
            anchor=vars(window.anchor) if window.anchor else None,
            spacers=[dict(direction=w.direction, start=w.start, end=w.end,
                          aggregate_height=w.aggregate_height) for w in (window.top, window.bottom)],
            controls=[dict(direction=w.direction, display=w.display, disabled=w.disabled)
                      for w in (window.earlier, window.later)], **detail)
        self.events.append(record)
        if self.path:
            with self.path.with_suffix(".events.jsonl").open("a", encoding="utf-8") as output:
                output.write(json.dumps(record) + "\n")
        return record

    def _install_hooks(self):
        from hermes_cli.tui.transcript import window as module
        from hermes_cli.tui.transcript.replay import HistoricalEntry
        panel, window = self.ctx.app._output_panel, self.ctx.window

        def sync(owner, name, kind, result=None):
            original = getattr(owner, name)
            def traced(*args, **kwargs):
                self.event(kind + "-begin")
                value = original(*args, **kwargs)
                self.event(kind + "-end", **(result(value) if result else {}))
                return value
            self.hooks.enter_context(patch.object(owner, name, traced))

        original_resize = type(panel).on_resize
        def resize(owner, event):
            if owner is panel:
                self.event("resize-delivery", delivered=list(event.size))
            value = original_resize(owner, event)
            if owner is panel:
                self.resize_delivery = tuple(event.size)
            return value
        self.hooks.enter_context(patch.object(type(panel), "on_resize", resize))
        sync(panel, "_resolve_layout", "density-layout")
        sync(panel, "_follow_pinned", "pinned-follow")
        sync(panel, "_scroll_by_user", "user-scroll")
        sync(window, "capture_anchor", "anchor-capture",
             lambda value: {"captured": vars(value) if value else None})
        sync(window, "_reader_page", "page-selection", lambda value: {"selected": list(value)})
        sync(window, "_restore_anchor_position", "compensation")
        original_resolve = module.resolve_anchor
        def resolve(anchor, descriptor, segments, width, **kwargs):
            self.event("source-resolution-begin", input_anchor=vars(anchor),
                       entry=descriptor["entry_id"], revision=descriptor["current_revision"], body_width=width)
            value = original_resolve(anchor, descriptor, segments, width, **kwargs)
            self.event("source-resolution-end", resolved=list(value))
            return value
        self.hooks.enter_context(patch.object(module, "resolve_anchor", resolve))
        sync(panel.screen, "_refresh_layout", "layout-measurement")
        original_geometry = window._geometry_update
        @contextmanager
        def geometry(*widgets):
            self.geometry_depth += 1
            self.event("geometry-begin", changed=[type(w).__name__ for w in widgets])
            try:
                with original_geometry(*widgets):
                    yield
            finally:
                self.event("geometry-end")
                self.geometry_depth -= 1
        self.hooks.enter_context(patch.object(window, "_geometry_update", geometry))
        original_collapse = HistoricalEntry.set_code_collapsed
        def collapse(view, collapsed):
            self.event("collapse-begin" if collapsed else "expand-begin",
                       entry=view.descriptor["entry_id"])
            value = original_collapse(view, collapsed)
            self.event("collapse-end" if collapsed else "expand-end")
            return value
        self.hooks.enter_context(patch.object(HistoricalEntry, "set_code_collapsed", collapse))

        def asynchronous(name, kind):
            original = getattr(window, name)
            async def traced(*args, **kwargs):
                self.event(kind + "-begin")
                try:
                    return await original(*args, **kwargs)
                finally:
                    self.event(kind + "-end")
            self.hooks.enter_context(patch.object(window, name, traced))
        asynchronous("reconcile", "reconcile")
        asynchronous("_admit_view", "admission")
        asynchronous("_replace_region", "replacement")
        asynchronous("_drop", "eviction")

    def watch_marker(self, marker, row):
        """Retain an exact raw source coordinate for the visible synthetic marker."""
        from hermes_cli.tui.transcript.anchor import source_offset_at
        for view in self.ctx.window.views.values():
            for segment in view.segments:
                index = segment["text"].find(marker)
                if index < 0:
                    continue
                offset = source_offset_at(segment, len(segment["text"][:index].encode("utf-8")))
                if offset is None:
                    continue
                source = segment["source_ranges"][0]["source_id"]
                record = dict(marker=marker, row=row, entry=view.descriptor["entry_id"],
                    revision=view.descriptor["current_revision"], source_id=source,
                    source_byte_offset=offset, width=self.ctx.app._output_panel.content_size.width,
                    user_rows=self.ctx.window._user_scroll_rows)
                self.markers.append(record)
                self.event("marker-capture", marker=record)
                return record
        raise AssertionError(("Visible marker needs an exact source coordinate", marker))

    def expect_resize(self, size):
        """Ignore animation paints until the requested resize reaches the pane."""
        self.resize_target = tuple(size)
        self.resize_delivery = None
        self.resize_painted.clear()
        self.event("resize-request", target=list(size))

    def assert_resize_trace(self, phase):
        """Missing causal stages must not turn an incomplete trace into acceptance."""
        events = [event for event in self.events if event["phase"] == phase]
        kinds = {event["kind"] for event in events}
        required = {"resize-delivery", "density-layout-end", "anchor-capture-end",
                    "reconcile-begin", "page-selection-end", "geometry-end",
                    "layout-measurement-end", "paint"}
        if phase == "resize-anchored":
            required |= {"source-resolution-end", "compensation-end", "marker-capture"}
        assert required <= kinds, (phase, required - kinds)
        assert all(a["monotonic"] <= b["monotonic"] for a, b in zip(events, events[1:]))

    def display(self, screen, renderable):
        eligible = renderable is not None and not self.ctx.app._batch_count
        self.original(screen, renderable)
        if not eligible:
            return
        ctx = self.ctx
        panel, window = ctx.app._output_panel, ctx.window
        frame = dict(
            frame=len(self.frames), phase=self.phase, monotonic=time.monotonic(),
            utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            rows=[strip.text for strip in ctx.app.screen._compositor.render_strips()],
            scroll=panel.scroll_y, maximum=panel.max_scroll_y,
            virtual=panel.virtual_size.height, follow=panel.scroll_state.value,
            request=window.request_id, navigation=window._navigation_id,
            at_live_edge=window.at_live_edge, follow_generation=panel._follow_generation,
            startup_hold=panel._startup_hold, user_scroll_active=panel._user_scroll_token is not None,
            anchor=vars(window.anchor) if window.anchor else None,
            views=[dict(entry=key, revision=view.descriptor.get("current_revision"),
                        host=id(view.parent), identity=id(view), display=view.display,
                        sources=[s.get("source_ranges", ()) for s in view.segments])
                   for key, view in window.views.items()],
            tail=[list(value[:3]) for value in window._tail_sources.values()],
            presentation={key: dict(revealed=value.revealed)
                          for key, value in window.presentation.sources.items()}
                         if window.presentation else {},
            ledger=dict(payload=ctx.service.ledger.payload_bytes,
                        widgets=ctx.service.ledger.widgets, metadata=ctx.service.ledger.metadata),
            pending_retirements=[[id(view) for view, _charges in region]
                                 for region in window.pending_retirements]
                                if hasattr(window, "pending_retirements") else [],
        )
        frame["eligible_code"] = []
        if panel.scroll_state.value == "pinned" and window.at_live_edge:
            shift = panel.max_scroll_y - panel.scroll_y
            for view in window.views.values():
                if not view.is_attached or not view.display or view.collapsed:
                    continue
                for body in view.children:
                    segment = getattr(body, "_history_segment", None)
                    if segment is None or not body.display:
                        continue
                    for offset, line in enumerate(segment["text"].splitlines()):
                        marker = re.search(r"print\(\d+\)", line)
                        row = body.region.y + offset - shift
                        if marker and panel.content_region.y <= row < panel.content_region.bottom:
                            frame["eligible_code"].append(dict(marker=marker[0], row=row,
                                source_ranges=segment.get("source_ranges", ()),
                                present=sum(marker[0] in value for value in frame["rows"]) == 1))
        frame["event_sequence"] = len(self.events)
        compositor = ctx.app.screen._compositor
        geometry = (compositor._visible_map if compositor._full_map_invalidated
                    else compositor._full_map)
        frame["geometry"] = [dict(kind=type(w).__name__,
                                  region=list(geometry[w].region)
                                  if geometry is not None and w in geometry else None)
                             for w in (window.top, window.bottom, window.earlier, window.later)]
        frame["markers"] = [dict(marker=value["marker"], expected_row=value["row"],
            rows=[i for i, row in enumerate(frame["rows"]) if value["marker"] in row])
            for value in self.markers]
        self.event("paint", painted_frame=frame["frame"])
        self.frames.append(frame)
        if self.path:
            with self.path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(frame) + "\n")
        self.painted.set()
        if (self.resize_target == tuple(ctx.app.size)
                and self.resize_delivery == tuple(panel.size)):
            self.resize_painted.set()

    def close(self):
        self.ctx.app._display = self.original
        self.hooks.close()


@asynccontextmanager
async def mounted(tmp_path, monkeypatch, *, size=(100, 40), effects=False, name="frames"):
    monkeypatch.setenv("HERMES_TYPEWRITER", "0")
    monkeypatch.setenv("HERMES_REDUCED_MOTION", "0" if effects else "1")
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    config = {"stream_effect": "flash" if effects else "none"}
    try:
        with patch("hermes_cli.tui.widgets._stream_effect._stream_effect_cfg", return_value=config):
            async with app.run_test(size=size) as pilot:
                await ready(app)
                ctx = SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                                      window=app._output_panel.history_window, db=db)
                await produce(ctx, app.echo_user_message, "Synthetic viewport question")
                app.agent_running = True
                await settle(ctx)
                ctx.recorder = FrameRecorder(ctx, name)
                try:
                    yield ctx
                finally:
                    ctx.recorder.close()
                    if ctx.recorder.path:
                        def retained_sources():
                            records = []
                            for source_id, source in tuple(ctx.service._sources.items()):
                                page = ctx.service.store.read_source(source_id, 0, ctx.service.policy.read_page_bytes)
                                records.append(dict(source=source_id, accepted=source["offset"],
                                    projected=source.get("projected"), status=page.status,
                                    text="".join(value["text"] for value in page.records)))
                            return records
                        sources = await asyncio.to_thread(retained_sources)
                        ctx.recorder.path.with_suffix(".sources.json").write_text(json.dumps(sources) + "\n", encoding="utf-8")
    finally:
        db.close()


async def write(ctx, channel, text):
    callback = ctx.app.append_reasoning if channel == "reasoning" else ctx.app.write_output
    await produce(ctx, callback, text)
    await ctx.pilot.pause(.08)


def marker_frames(ctx, marker, start):
    frames = ctx.recorder.frames[start:]
    assert frames, "The probe must observe actual paints"
    return [(frame["frame"], [i for i, row in enumerate(frame["rows"]) if marker in row])
            for frame in frames]


@pytest.mark.asyncio
async def test_code_publication_retires_covered_preview_before_geometry_paints(tmp_path, monkeypatch):
    """Publishing code revisions must retire covered preview bytes before geometry can paint."""
    async with mounted(tmp_path, monkeypatch, effects=True, name="code-preview-handoff") as ctx:
        window = ctx.window
        original = window._geometry_update
        handoffs = []
        revisions = set()

        @contextmanager
        def observe(*widgets):
            with original(*widgets):
                yield
                code = [view for view in window.views.values()
                        if view.is_attached and view.display
                        and any("print(101)" in segment["text"] for segment in view.segments)]
                if code:
                    revisions.update(view.descriptor["current_revision"] for view in code)
                    covered = {marker for view in code for segment in view.segments
                               for marker in re.findall(r"print\(\d+\)", segment["text"])}
                    preview = set(re.findall(r"print\(\d+\)", window.tail.content.plain)) if window.tail.display else set()
                    handoffs.append(sorted(covered & preview))

        with patch.object(window, "_geometry_update", observe):
            await write(ctx, "assistant", "```python\nprint(101)\n")
            await settle(ctx)
            await write(ctx, "assistant", "print(102)\n")
            await settle(ctx)
        assert handoffs, "The regression must observe code publication before the geometry commit"
        assert {1, 2} <= revisions, "The regression must observe both first admission and replacement"
        assert not any(handoffs), "An archive view and its covered preview must not publish together"


@pytest.mark.asyncio
async def test_recorder_does_not_arrange_offscreen_debug_geometry(tmp_path, monkeypatch):
    """Observing a paint must not run layout to locate off-screen debug widgets."""
    async with mounted(tmp_path, monkeypatch, name="display-geometry-observation") as ctx:
        compositor = ctx.app.screen._compositor
        update = compositor.render_update(full=True)
        assert update is not None
        controls = (ctx.window.top, ctx.window.bottom, ctx.window.earlier, ctx.window.later)
        visible = {widget: geometry for widget, geometry in compositor._full_map.items()
                   if widget not in controls}
        with ExitStack() as hooks:
            hooks.enter_context(patch.object(compositor, "_full_map", dict(compositor._full_map)))
            hooks.enter_context(patch.object(compositor, "_full_map_invalidated", True))
            hooks.enter_context(patch.object(compositor, "_visible_map", visible))
            hooks.enter_context(patch.object(compositor, "_visible_widgets", None))
            arrange = hooks.enter_context(patch.object(compositor, "_arrange_root",
                                                       wraps=compositor._arrange_root))
            count = len(ctx.recorder.frames)
            ctx.app._display(ctx.app.screen, update)
            assert len(ctx.recorder.frames) == count + 1
            assert arrange.call_count == 0
            assert compositor._full_map_invalidated
            assert all(value["region"] is None for value in ctx.recorder.frames[-1]["geometry"])


@pytest.mark.asyncio
async def test_recorder_ignores_null_and_batched_display_attempts(tmp_path, monkeypatch):
    """Ignored display calls must not fabricate frames or false source-row failures."""
    async with mounted(tmp_path, monkeypatch, name="display-eligibility") as ctx:
        update = ctx.app.screen._compositor.render_update(full=True)
        assert update is not None
        count = len(ctx.recorder.frames)
        ctx.app._display(ctx.app.screen, None)
        assert len(ctx.recorder.frames) == count
        with ctx.app.batch_update():
            count = len(ctx.recorder.frames)
            ctx.app._display(ctx.app.screen, update)
            assert len(ctx.recorder.frames) == count
        count = len(ctx.recorder.frames)
        ctx.app._display(ctx.app.screen, update)
        assert len(ctx.recorder.frames) == count + 1


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["assistant", "reasoning"])
@pytest.mark.parametrize("size", [(100, 40), (80, 24)])
@pytest.mark.parametrize("effects", [False, True])
async def test_existing_code_rows_survive_each_revision_paint(tmp_path, monkeypatch, channel, size, effects):
    """An existing code row must stay visible exactly once across growing revisions."""
    name = f"code-{channel}-{size[0]}-{effects}"
    async with mounted(tmp_path, monkeypatch, size=size, effects=effects, name=name) as ctx:
        if channel == "reasoning":
            await produce(ctx, ctx.app.open_reasoning)
        await write(ctx, channel, "```python\nprint(101)\n")
        await ctx.pilot.pause(.2)
        start = len(ctx.recorder.frames)
        ctx.recorder.phase = "revision-growth"
        for number in range(102, 108):
            await write(ctx, channel, f"print({number})\n")
        await write(ctx, channel, "```\n")
        await produce(ctx, ctx.app.close_reasoning if channel == "reasoning" else ctx.app.flush_output)
        await ctx.pilot.pause(.2)
        assert all(len(rows) == 1 for _, rows in marker_frames(ctx, "print(101)", start)), marker_frames(ctx, "print(101)", start)


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["assistant", "reasoning"])
async def test_unchanged_anchor_roundtrip_cannot_move_reader(tmp_path, monkeypatch, channel):
    """Restoring an unchanged source boundary ten times must never move the reader."""
    async with mounted(tmp_path, monkeypatch, size=(80, 24), name=f"roundtrip-{channel}") as ctx:
        if channel == "reasoning":
            await produce(ctx, ctx.app.open_reasoning)
        await write(ctx, channel, "```python\n" + "".join(f"print({i})\n" for i in range(50)))
        await settle(ctx)
        panel = ctx.app._output_panel
        panel._scroll_by_user(panel.max_scroll_y - 12, animate=False)
        await ctx.pilot.pause(.1)
        before = (panel.scroll_y, panel.scroll_state, ctx.window.capture_anchor())
        for _ in range(10):
            await ctx.window.restore_anchor(ctx.window.capture_anchor())
        after = (panel.scroll_y, panel.scroll_state, ctx.window.capture_anchor())
        assert after == before
        from dataclasses import replace
        anchor = before[2]
        view = ctx.window.views[anchor.entry_id]
        end = max(r["end_byte"] for segment in view.segments for r in segment.get("source_ranges", ())
                  if r["source_id"] == anchor.source_id)
        for fallback in (replace(anchor, source_id=None),
                         replace(anchor, source_byte_offset=end),
                         replace(anchor, source_id="synthetic-unmapped-source")):
            revision = ctx.window.views[anchor.entry_id].descriptor["current_revision"]
            with patch.object(ctx.window, "capture_anchor", return_value=fallback):
                await write(ctx, channel, "print(51)\n")
                await settle(ctx)
            assert ctx.window.views[anchor.entry_id].descriptor["current_revision"] > revision
            assert not ctx.window._failed


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["assistant", "reasoning"])
async def test_stream_growth_below_reader_keeps_source_row_each_paint(tmp_path, monkeypatch, channel):
    """Code appended below an anchored source marker must not move its painted row."""
    from hermes_cli.tui.transcript.store import TranscriptStore

    async with mounted(tmp_path, monkeypatch, size=(80, 24), name=f"anchored-{channel}") as ctx:
        if channel == "reasoning":
            await produce(ctx, ctx.app.open_reasoning)
        await write(ctx, channel, "```python\n" + "".join(f"print({i})\n" for i in range(120)))
        await settle(ctx)
        panel = ctx.app._output_panel
        panel._scroll_by_user(panel.max_scroll_y - 10, animate=False)
        await ctx.pilot.pause(.1)
        visible = ctx.recorder.frames[-1]["rows"]
        marker = next(row.strip() for row in visible if "print(" in row)
        expected = next(i for i, row in enumerate(visible) if marker in row)
        start = len(ctx.recorder.frames)
        anchor = ctx.window.capture_anchor()
        previous = ctx.window.views[anchor.entry_id].descriptor["current_revision"]
        source_session = anchor.source_session_id or ctx.service.store.session_id
        read = TranscriptStore.read_segments
        located_reads = []

        def checked_read(store, entry_id, revision, cursor, limit, *, direction="forward"):
            if (store.db is ctx.db and store.session_id == source_session
                    and entry_id == anchor.entry_id and revision > previous):
                position = store.locate_segment(entry_id, revision, anchor.source_id, anchor.source_byte_offset)
                assert direction == "forward" and cursor is not None and cursor.position == position
                located_reads.append(position)
            return read(store, entry_id, revision, cursor, limit, direction=direction)

        with patch.object(TranscriptStore, "read_segments", checked_read):
            for number in range(120, 128):
                await write(ctx, channel, f"print({number})\n")
            await settle(ctx)
        assert located_reads
        bad = [frame for frame, rows in marker_frames(ctx, marker, start) if rows != [expected]]
        assert not bad, (marker, expected, bad)


async def scenario(ctx, flow):
    """Exercise synthetic stream, scroll, navigation, and forced-wait boundaries."""
    app, panel = ctx.app, ctx.app._output_panel
    ctx.recorder.phase = flow
    if flow == "turns":
        await produce(ctx, app.open_reasoning)
        await write(ctx, "reasoning", "Synthetic reason\n\n```python\nprint(101)\n")
        await write(ctx, "reasoning", "print(102)\n```\n")
        await produce(ctx, app.close_reasoning)
        await write(ctx, "assistant", "Synthetic answer\n\n")
        await produce(ctx, app.flush_output)
        await settle(ctx)
        app.finalize_response_metrics(1.0, 1.0)
        app.agent_running = False
        await produce(ctx, app.echo_user_message, "Synthetic second question")
        app.agent_running = True
        await write(ctx, "assistant", "Second synthetic answer\n\n")
    else:
        ctx.recorder.phase = flow + "-initial-stream"
        await write(ctx, "assistant", "```python\n" + "".join(f"print({i})\n" for i in range(120)))
        ctx.recorder.phase = flow + "-initial-settle"
        await settle(ctx)
        if flow == "overflow":
            ctx.recorder.phase = "overflow-user-input"
            await ctx.pilot.hover(panel)
            panel.post_message(events.MouseScrollUp(panel, 1, 1, 0, -1, 0, False, False, False))
            await ctx.pilot.pause(.1)
            panel.focus(scroll_visible=False)
            await ctx.pilot.press("pageup")
            visible = ctx.recorder.frames[-1]["rows"]
            marker = next(row.strip() for row in visible if "print(" in row)
            expected_row = next(i for i, row in enumerate(visible) if marker in row)
            ctx.recorder.watch_marker(marker, expected_row)
            start = len(ctx.recorder.frames)
            ctx.recorder.phase = "overflow-anchored-growth"
            await write(ctx, "assistant", "print(120)\n")
            assert all(rows == [expected_row] for _, rows in marker_frames(ctx, marker, start))
            ctx.recorder.markers.clear()
            ctx.recorder.phase = "overflow-rejoin"
            await ctx.pilot.press("end")
            await settle(ctx)
            assert panel.scroll_state.value == "pinned" and ctx.window.at_live_edge
        elif flow == "paging":
            ctx.recorder.phase = "paging-backward"
            await ctx.window.load_page("backward")
            ctx.recorder.phase = "paging-live"
            await ctx.window.return_to_live_edge()
            view = next(v for v in ctx.window.views.values()
                        if v.descriptor["metadata"].get("projection_kind") == "code")
            view.set_code_collapsed(True)
            await ctx.pilot.pause(.08)
            view.set_code_collapsed(False)
            await settle(ctx)
            await ctx.service.return_to_live()
            await settle(ctx)
            assert panel.scroll_state.value == "pinned" and ctx.window.at_live_edge
            assert panel.scroll_y == panel.max_scroll_y
            ctx.recorder.phase = "resize-pinned"
            ctx.recorder.expect_resize((100, 32))
            ctx.recorder.painted.clear()
            await ctx.pilot.resize_terminal(100, 32)
            await ctx.recorder.resize_painted.wait()
            assert panel.scroll_state.value == "pinned" and ctx.window.at_live_edge
            assert panel.scroll_y == panel.max_scroll_y
            await settle(ctx)
            ctx.recorder.assert_resize_trace("resize-pinned")
            panel._scroll_by_user(panel.max_scroll_y - 8, animate=False)
            await ctx.pilot.pause(.1)
            assert panel.scroll_state.value == "anchored"
            visible = ctx.recorder.frames[-1]["rows"]
            markers = [(i, row.strip()) for i, row in enumerate(visible) if "print(" in row]
            assert markers
            expected_row, marker = markers[min(1, len(markers) - 1)]
            start = len(ctx.recorder.frames)
            ctx.recorder.phase = "resize-anchored"
            ctx.recorder.watch_marker(marker, expected_row)
            ctx.recorder.expect_resize((90, 28))
            ctx.recorder.painted.clear()
            await ctx.pilot.resize_terminal(90, 28)
            await ctx.recorder.resize_painted.wait()
            await settle(ctx)
            assert all(rows == [expected_row] for _, rows in marker_frames(ctx, marker, start))
            ctx.recorder.assert_resize_trace("resize-anchored")
        elif flow == "delays":
            original = ctx.window._mount_ordered
            entered, release = asyncio.Event(), asyncio.Event()
            async def delayed(*args):
                entered.set()
                await release.wait()
                return await original(*args)
            ctx.recorder.phase = "forced-readiness"
            with patch.object(ctx.window, "_mount_ordered", delayed):
                await produce(ctx, app.write_output, "print(120)\n")
                await asyncio.wait_for(entered.wait(), 5)
                await ctx.pilot.pause(.08)
                release.set()
                await ctx.pilot.pause(.1)
            entered_receipt, release_receipt = threading.Event(), threading.Event()
            append = ctx.service.store.append_batch
            def held_receipt(*args, **kwargs):
                entered_receipt.set()
                assert release_receipt.wait(5)
                return append(*args, **kwargs)
            ctx.recorder.phase = "forced-storage"
            with patch.object(ctx.service.store, "append_batch", held_receipt):
                try:
                    await produce(ctx, app.write_output, "print(121)\n")
                    assert await asyncio.to_thread(entered_receipt.wait, 5)
                    await ctx.pilot.pause(.08)
                finally:
                    release_receipt.set()
                await ctx.pilot.pause(.1)
            from hermes_cli.tui.transcript.resources import CapacityError
            reserve = ctx.window.ledger.reserve
            def refuse_candidate(owner, *args, **kwargs):
                if owner.startswith("history-widgets:"):
                    raise CapacityError("Synthetic capacity refusal")
                return reserve(owner, *args, **kwargs)
            ctx.recorder.phase = "forced-capacity"
            with patch.object(ctx.window.ledger, "reserve", refuse_candidate):
                await write(ctx, "assistant", "print(122)\n")
            ctx.window.schedule()
    await produce(ctx, app.flush_output)
    ctx.recorder.phase = flow + "-final-settle"
    await settle(ctx)
    assert not ctx.service.failed
    assert ctx.service.ledger.widgets <= ctx.service.policy.mounted_widget_limit
    if flow == "delays":
        # Fault recovery must finish at the real live edge, not a stale layout maximum.
        assert panel.scroll_state.value == "pinned"
        assert ctx.window.at_live_edge
        assert panel.scroll_y == panel.max_scroll_y, (panel.scroll_y, panel.max_scroll_y)
        frames = ctx.recorder.frames
        first = next(i for i, frame in enumerate(frames)
                     if any("print(" in row for row in frame["rows"]))
        assert all(any("print(" in row for row in frame["rows"]) for frame in frames[first:])
        bad_frames = [frame for frame in frames[first:]
                      if any(not value["present"] for value in frame["eligible_code"])]
        assert not bad_frames, ("Eligible source rows must survive every paint",
                                len(bad_frames), bad_frames[0])
        expected = "```python\n" + "".join(f"print({i})\n" for i in range(123))
        retained = []
        for source_id in tuple(ctx.service._sources):
            page = await asyncio.to_thread(ctx.service.store.read_source, source_id, 0,
                                           ctx.service.policy.read_page_bytes)
            retained.append("".join(record["text"] for record in page.records))
        assert expected in retained


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["turns", "overflow", "paging", "delays"])
@pytest.mark.parametrize("size", [(80, 24), (160, 48)])
@pytest.mark.parametrize("effects", [False, True])
async def test_investigation_flows_retain_painted_frame_traces(tmp_path, monkeypatch, flow, size, effects):
    """Paint traces must preserve source visibility and pinned recovery after faults."""
    async with mounted(tmp_path, monkeypatch, size=size, effects=effects,
                       name=f"{flow}-{size[0]}-{effects}") as ctx:
        task = asyncio.create_task(scenario(ctx, flow))
        done, _pending = await asyncio.wait({task}, timeout=12)
        if not done:
            def chain(task):
                current = task.get_coro() if task else None
                result = []
                while current is not None and len(result) < 20:
                    result.append(getattr(current, "__qualname__", type(current).__name__))
                    current = getattr(current, "cr_await", getattr(current, "gi_yieldfrom", None))
                return result
            state = dict(phase=ctx.recorder.phase, scenario=chain(task), window=chain(ctx.window.task))
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise AssertionError(state)
        await task
        assert ctx.recorder.frames


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["read", "page", "capacity", "readiness", "navigation"])
async def test_failed_candidate_keeps_old_content_and_releases_charges(tmp_path, monkeypatch, fault):
    """Failed or delayed revisions must retain old content and preserve each resource owner."""
    from hermes_cli.tui.transcript.resources import CapacityError
    from hermes_cli.tui.transcript.store import Page
    async with mounted(tmp_path, monkeypatch, name=f"forced-{fault}") as ctx:
        await write(ctx, "assistant", "```python\nprint(101)\n")
        await settle(ctx)
        window = ctx.window
        old = next(v for v in window.views.values()
                   if v.descriptor["metadata"].get("projection_kind") == "code")
        entry = old.descriptor["entry_id"]
        old_charges = window.reservations[entry]
        charges = []
        reserve = window.ledger.reserve
        def tracked_reserve(*args, **kwargs):
            if fault == "capacity" and args[0] == "history-widgets:" + entry:
                raise CapacityError("Synthetic capacity refusal")
            charge = reserve(*args, **kwargs)
            charges.append(charge)
            return charge
        read = ctx.service.store.read_segments
        def faulty_read(*args, **kwargs):
            if args[0] == entry and args[1] > old.descriptor["current_revision"]:
                if fault == "read":
                    raise RuntimeError("Synthetic read refusal")
                if fault == "page":
                    return Page(status="unavailable")
            return read(*args, **kwargs)
        mount = window._mount_ordered
        entered, release = asyncio.Event(), asyncio.Event()
        async def delayed_mount(*args):
            if args[2]["entry_id"] == entry:
                entered.set()
                await release.wait()
            return await mount(*args)
        ctx.recorder.phase = "forced-" + fault
        with patch.object(window.ledger, "reserve", tracked_reserve), \
             patch.object(ctx.service.store, "read_segments", faulty_read), \
             patch.object(window, "_mount_ordered", delayed_mount if fault in ("readiness", "navigation") else mount):
            start = len(ctx.recorder.frames)
            await produce(ctx, ctx.app.write_output, "print(102)\n")
            if fault in ("readiness", "navigation"):
                await asyncio.wait_for(entered.wait(), 5)
                await ctx.pilot.pause(.08)
                assert window.views[entry] is old and old.display
                assert all(not c.released for c in old_charges)
                if fault == "navigation":
                    window._begin_navigation()
                    window.request_id += 1
                    window._navigation_guard = lambda: False
                release.set()
            await ctx.pilot.pause(.2)
            if window.task is not None:
                await window.task
            assert all(len(rows) == 1 for _, rows in marker_frames(ctx, "print(101)", start))
            if fault != "readiness":
                assert window.views[entry] is old and old.display
                assert all(not c.released for c in old_charges)
            else:
                assert window.views[entry] is not old
                assert all(c.released for c in old_charges)
            owned = {id(c) for values in (*window.reservations.values(), *window.cached_reservations.values()) for c in values}
            for charge in charges:
                if charge.owner.startswith(("history-body:", "history-widgets:")):
                    assert charge.released or id(charge) in owned
        window._navigation_guard = None
        window.schedule()
        await ctx.pilot.pause(.15)
        if fault == "read":
            from hermes_cli.tui.transcript.anchor import LogicalAnchor
            panel = ctx.app._output_panel
            panel.scroll_state = type(panel.scroll_state)("anchored")
            for failure in ("locator", "source-page"):
                current = window.views[entry]
                source_segment = next(segment for segment in current.segments if "print(101)" in segment["text"])
                source = source_segment["source_ranges"][0]
                anchor = LogicalAnchor(entry, source["source_id"], source["start_byte"], source_segment["segment_seq"])
                owned_before = window.reservations[entry]
                with patch.object(window, "capture_anchor", return_value=anchor), \
                     patch.object(ctx.service.store, "locate_segment", return_value=None) if failure == "locator" else \
                     patch.object(ctx.service.store, "read_segments", return_value=Page()), \
                     patch.object(window.ledger, "reserve", tracked_reserve):
                    await write(ctx, "assistant", "print(104)\n")
                    if window.task is not None:
                        await window.task
                    assert window.views[entry] is current and current.display
                    assert all(not charge.released for charge in owned_before)
                    owners = {id(charge) for values in (*window.reservations.values(), *window.cached_reservations.values()) for charge in values}
                    assert all(charge.released or id(charge) in owners for charge in charges
                               if charge.owner.startswith(("history-body:", "history-widgets:")))
                window.schedule()
                await settle(ctx)


@pytest.mark.asyncio
async def test_delayed_old_region_cleanup_keeps_new_view_and_ledger_owned(tmp_path, monkeypatch):
    """A failed old-subtree removal must retain its charges until reconciliation or close retries it."""
    async with mounted(tmp_path, monkeypatch, name="forced-retirement") as ctx:
        await write(ctx, "assistant", "```python\nprint(101)\n")
        await settle(ctx)
        window = ctx.window
        old = next(v for v in window.views.values()
                   if v.descriptor["metadata"].get("projection_kind") == "code")
        entry = old.descriptor["entry_id"]
        charges = window.reservations[entry]
        dispose = window._dispose
        entered, release = asyncio.Event(), asyncio.Event()
        async def delayed(view, reservations):
            if view is old:
                entered.set()
                await release.wait()
                raise RuntimeError("Synthetic removal refusal")
            await dispose(view, reservations)
        with patch.object(window, "_dispose", delayed):
            await produce(ctx, ctx.app.write_output, "print(102)\n")
            await asyncio.wait_for(entered.wait(), 5)
            assert window.views[entry] is not old
            assert not old.display
            assert all(not c.released for c in charges)
            assert window.pending_retirements
            release.set()
            await ctx.pilot.pause(.1)
            assert window.pending_retirements
            assert all(not c.released for c in charges)
        window.schedule()
        await window.task
        assert not window.pending_retirements
        assert all(c.released for c in charges)
        second = window.views[entry]
        second_charges = window.reservations[entry]
        async def failed_close(view, reservations):
            if view is second:
                raise RuntimeError("Synthetic close removal refusal")
            await dispose(view, reservations)
        with patch.object(window, "_dispose", failed_close):
            await write(ctx, "assistant", "print(103)\n")
            if window.task is not None:
                await window.task
            assert window.pending_retirements
            window.close()
            await window._retirement_task
            assert window.pending_retirements
            assert all(not c.released for c in second_charges)
        window.close()
        await window._retirement_task
        assert not window.pending_retirements
        assert all(c.released for c in second_charges)


@pytest.mark.asyncio
async def test_reasoning_region_commit_preserves_children_controls_and_live_tool(tmp_path, monkeypatch):
    """A reasoning-region replacement must preserve archive children and a live sibling tool's placement."""
    from hermes_cli.tui.transcript.replay import HistoricalEntry, ReasoningRegion
    async with mounted(tmp_path, monkeypatch, name="reasoning-region") as ctx:
        app, window = ctx.app, ctx.window
        await produce(ctx, app.open_reasoning)
        await write(ctx, "reasoning", "First reason\n\n```python\nprint(101)\n```\n")
        await settle(ctx)
        await produce(ctx, app.start_tool_call, "synthetic-call", "terminal",
                      {"command": "printf synthetic"}, attempt="synthetic-attempt")
        await settle(ctx)
        state = app._svc_tools._tool_views_by_id["synthetic-call"]
        tool = state.panel or state.block
        parent, siblings = tool.parent, list(tool.parent.children)
        root = next(region for region in window.reasoning.regions.values()
                    if region.root is not None and region.root["kind"] == "reasoning")
        entry = root.root["entry_id"]
        child_ids = {key for key, view in window.views.items()
                     if root in view.ancestors and view.descriptor["entry_id"] != entry}
        assert child_ids
        button = root.query_one(".history-reasoning-toggle")
        button.focus(scroll_visible=False)
        start = len(ctx.recorder.frames)
        await write(ctx, "reasoning", "Second reason\n\n")
        await asyncio.to_thread(ctx.service.update_metadata, entry, {"title": "Updated synthetic reasoning"})
        await settle(ctx)
        assert window.reasoning.regions[root.key] is root
        from hermes_cli.tui.input.widget import HermesInput
        app.query_one(HermesInput).focus(scroll_visible=False)
        window.schedule()
        await window.task
        await ctx.pilot.pause(.1)
        current = window.reasoning.regions[root.key]
        assert current is not root
        assert child_ids <= window.views.keys()
        assert all(current in window.views[key].ancestors for key in child_ids)
        assert len(current.query(".history-reasoning-toggle")) == 1
        assert tool.parent is parent
        assert [v for v in parent.children if not isinstance(v, (HistoricalEntry, ReasoningRegion))] == [v for v in siblings if not isinstance(v, (HistoricalEntry, ReasoningRegion))]
        assert all(not c.released for key in child_ids | {entry} for c in window.reservations[key])
        assert all(len(rows) == 1 for _, rows in marker_frames(ctx, "print(101)", start))
        await produce(ctx, app.close_reasoning)
        await produce(ctx, app.complete_tool_call, "synthetic-call", "terminal", {},
                      "Synthetic result", is_error=False, summary=None, attempt=state.attempt)
        await produce(ctx, app.flush_output)
        await settle(ctx)
        before = [(key, tuple(s["text"] for s in v.segments)) for key, v in window.views.items()
                  if key in child_ids | {entry}]
        assert await window._drop(entry)
        window.schedule()
        await window.task
        after = [(key, tuple(s["text"] for s in v.segments)) for key, v in window.views.items()
                 if key in child_ids | {entry}]
        assert after == before


@pytest.mark.asyncio
async def test_archive_mount_retains_app_context_during_effect_projection(tmp_path, monkeypatch):
    """A context-free mount must compose controls and release every owned charge."""
    from textual._context import active_app
    from hermes_cli.tui.transcript.replay import HistoricalEntry
    async with mounted(tmp_path, monkeypatch, size=(160, 48), effects=True,
                       name="context-free-mount") as ctx:
        mount = ctx.window._mount_ordered
        compose = HistoricalEntry.compose
        contexts = []

        async def context_free_mount(*args):
            async def run():
                assert active_app.get(None) is None
                return await mount(*args)
            return await Context().run(asyncio.create_task, run())

        def observed_compose(view):
            if view.descriptor["metadata"].get("projection_kind") == "code":
                contexts.append(active_app.get(None) is ctx.app)
            yield from compose(view)

        with patch.object(ctx.window, "_mount_ordered", context_free_mount), \
             patch.object(HistoricalEntry, "compose", observed_compose):
            await asyncio.wait_for(scenario(ctx, "paging"), 12)
        assert contexts and all(contexts)
        assert any(view.query(".history-code-toggle") for view in ctx.window.views.values())
        charges = [charge for owned in (*ctx.window.reservations.values(),
                   *ctx.window.cached_reservations.values()) for charge in owned]
        charges.extend(ctx.window.height_reservations.values())
        charges.extend(ctx.window.cold_reservations.values())
        charges.extend(charge for charge in (ctx.window._tail_metadata,
                       ctx.window._tail_reservation, ctx.window._extent_reservation,
                       ctx.window._controls_reservation) if charge is not None)
        await ctx.service.finish_close()
        assert not ctx.window.views and not ctx.window.pending_retirements
        assert charges and all(charge.released for charge in charges)


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["assistant", "reasoning"])
async def test_refill_removal_above_reader_keeps_source_row_each_paint(tmp_path, monkeypatch, channel):
    """Removing an offscreen archive view must compensate before its first paint."""
    from dataclasses import replace
    async with mounted(tmp_path, monkeypatch, size=(80, 24),
                       name=f"removal-{channel}") as ctx:
        panel, window = ctx.app._output_panel, ctx.window
        victim = next(view for view in window.views.values() if view.descriptor["kind"] == "user")
        pinned = window._pinned
        # Retain the removal target until the test starts its observed reconciliation.
        with patch.object(window, "_pinned", lambda view: view is victim or pinned(view)):
            if channel == "reasoning":
                await produce(ctx, ctx.app.open_reasoning)
            await write(ctx, channel, "```python\n" + "".join(f"print({i})\n" for i in range(120)))
            await settle(ctx)
            panel._scroll_by_user(panel.max_scroll_y - 10, animate=False)
            await ctx.pilot.pause(.1)
        anchor = window.capture_anchor()
        assert victim.region.bottom <= panel.content_region.y
        entry = victim.descriptor["entry_id"]
        page_entries, shell_bound = ctx.service.store.page_entries, window._shell_bound
        drop = window._drop
        removed = []

        def omit_victim(*args, **kwargs):
            page = page_entries(*args, **kwargs)
            return replace(page, records=tuple(item for item in page.records if item["entry_id"] != entry))

        async def observed_drop(entry_id, **kwargs):
            result = await drop(entry_id, **kwargs)
            if entry_id == entry:
                removed.append(result)
            return result

        visible = ctx.recorder.frames[-1]["rows"]
        marker = next(row.strip() for row in visible if "print(" in row)
        expected = next(i for i, row in enumerate(visible) if marker in row)
        start = len(ctx.recorder.frames)
        revision = window.views[anchor.entry_id].descriptor["current_revision"]
        with patch.object(ctx.service.store, "page_entries", omit_victim), \
             patch.object(window, "_shell_bound", lambda view: False if view is victim else shell_bound(view)), \
             patch.object(window, "_drop", observed_drop):
            window.schedule()
            await window.task
            await ctx.pilot.pause(.1)
        assert removed and all(removed)
        assert window.views[anchor.entry_id].descriptor["current_revision"] == revision
        assert all(rows == [expected] for _, rows in marker_frames(ctx, marker, start)), [(frame, rows) for frame, rows in marker_frames(ctx, marker, start) if rows != [expected]]


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["assistant", "reasoning"])
async def test_range_control_geometry_preserves_reader_and_new_scroll(tmp_path, monkeypatch, channel):
    """Spacer and control reflow must preserve the source row and later user scroll."""
    async with mounted(tmp_path, monkeypatch, size=(80, 24),
                       name=f"range-control-{channel}") as ctx:
        if channel == "reasoning":
            await produce(ctx, ctx.app.open_reasoning)
        await write(ctx, channel, "```python\n" + "".join(f"print({i})\n" for i in range(120)))
        await settle(ctx)
        panel, window = ctx.app._output_panel, ctx.window
        panel._scroll_by_user(panel.max_scroll_y - 10, animate=False)
        await ctx.pilot.pause(.1)
        set_range, page_entries = window.top.set_range, ctx.service.store.page_entries
        count = 0

        def grow_range(start, end, rows, **kwargs):
            nonlocal count
            count += 1
            set_range(start or 1, end or 1, rows + count * 3, **kwargs)

        for move in (False, True):
            entered, release = threading.Event(), threading.Event()

            def held_page(*args, **kwargs):
                entered.set()
                assert release.wait(5)
                return page_entries(*args, **kwargs)

            with patch.object(window.top, "set_range", grow_range), \
                 patch.object(ctx.service.store, "page_entries", held_page):
                window.schedule()
                try:
                    assert await asyncio.to_thread(entered.wait, 5)
                    if move:
                        panel._scroll_by_user(panel.scroll_y + 1, animate=False)
                        await ctx.pilot.pause(.05)
                    visible = ctx.recorder.frames[-1]["rows"]
                    marker = [row.strip() for row in visible if "print(" in row][4]
                    expected = next(i for i, row in enumerate(visible) if marker in row)
                    start = len(ctx.recorder.frames)
                finally:
                    release.set()
                await window.task
                await ctx.pilot.pause(.1)
            assert all(rows == [expected] for _, rows in marker_frames(ctx, marker, start)), [(frame, rows) for frame, rows in marker_frames(ctx, marker, start) if rows != [expected]]
        assert count >= 2


@pytest.mark.asyncio
async def test_pinned_geometry_growth_keeps_first_paint_at_live_edge(tmp_path, monkeypatch):
    """Completed archive geometry must not publish a stale pinned viewport."""
    async with mounted(tmp_path, monkeypatch, size=(80, 24), name="pinned-geometry") as ctx:
        await write(ctx, "assistant", "```python\n" + "".join(f"print({i})\n" for i in range(120)))
        await settle(ctx)
        panel, window = ctx.app._output_panel, ctx.window
        panel.scroll_end(animate=False, immediate=True)
        await ctx.pilot.pause(.1)
        assert panel.scroll_state.value == "pinned" and window.at_live_edge
        maximum = panel.max_scroll_y
        start = len(ctx.recorder.frames)
        with window._geometry_update(window.top):
            window.top.styles.height = window.top.size.height + 7
            window.top._check_refresh()
            panel.screen._refresh_layout()
        assert panel.max_scroll_y > maximum
        assert panel.scroll_y == panel.max_scroll_y
        await ctx.pilot.pause(.1)
        assert ctx.recorder.frames[start:]
        assert all(frame["scroll"] == frame["maximum"] for frame in ctx.recorder.frames[start:])


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["user", "generation", "startup", "active-scroll", "historical", "detached"])
async def test_pinned_follow_preserves_reader_authority(tmp_path, monkeypatch, invalid):
    """Automatic follow must not override changed intent or an unavailable live pane."""
    async with mounted(tmp_path, monkeypatch, size=(80, 24), name=f"follow-invalid-{invalid}") as ctx:
        await write(ctx, "assistant", "```python\n" + "".join(f"print({i})\n" for i in range(120)))
        await settle(ctx)
        panel, window = ctx.app._output_panel, ctx.window
        panel.scroll_end(animate=False, immediate=True)
        await ctx.pilot.pause(.1)
        panel.scroll_to(y=panel.max_scroll_y - 7, animate=False, immediate=True)
        generation = panel._follow_generation
        with monkeypatch.context() as changed:
            if invalid == "user":
                panel._scroll_by_user(panel.scroll_y - 1, animate=False)
            elif invalid == "generation":
                changed.setattr(panel, "_follow_generation", generation + 1)
            elif invalid == "startup":
                changed.setattr(panel, "_startup_hold", True)
            elif invalid == "active-scroll":
                changed.setattr(panel, "_user_scroll_token", object())
            elif invalid == "historical":
                changed.setattr(window, "at_live_edge", False)
            else:
                changed.setattr(type(panel), "is_attached", property(lambda self: False))
            before = panel.scroll_y
            panel._follow_pinned(generation, animate=False)
            assert panel.scroll_y == before


@pytest.mark.asyncio
async def test_invalid_archive_request_cannot_scroll_pinned_geometry(tmp_path, monkeypatch):
    """A stale archive request must not compensate the current reader's viewport."""
    async with mounted(tmp_path, monkeypatch, size=(80, 24), name="pinned-stale-request") as ctx:
        await write(ctx, "assistant", "```python\n" + "".join(f"print({i})\n" for i in range(120)))
        await settle(ctx)
        panel, window = ctx.app._output_panel, ctx.window
        panel.scroll_end(animate=False, immediate=True)
        await ctx.pilot.pause(.1)
        before = panel.scroll_y
        with patch.object(window, "_reading_anchor", (None, lambda: False, window._user_scroll_rows)):
            with window._geometry_update(window.top):
                window.top.styles.height = window.top.size.height + 7
                window.top._check_refresh()
                panel.screen._refresh_layout()
            assert panel.max_scroll_y > before
            assert panel.scroll_y == before


@pytest.mark.asyncio
@pytest.mark.parametrize("effects", [False, True])
async def test_rapid_expand_resize_keeps_mapped_reader_visible(tmp_path, monkeypatch, effects):
    """Rapid expansion and resize must preserve a visible reader rather than jump into unloaded history."""
    async with mounted(tmp_path, monkeypatch, size=(80, 24), effects=effects,
                       name=f"rapid-expand-resize-{effects}") as ctx:
        panel, window = ctx.app._output_panel, ctx.window
        await write(ctx, "assistant", "```python\n" + "".join(f"print({i})\n" for i in range(120)))
        await settle(ctx)
        await ctx.service.return_to_live()
        assert panel.scroll_state.value == "pinned" and window.at_live_edge
        view = next(v for v in window.views.values()
                    if v.descriptor["metadata"].get("projection_kind") == "code")
        view.set_code_collapsed(True)
        await ctx.pilot.pause(.08)
        view.set_code_collapsed(False)
        ctx.recorder.painted.clear()
        await ctx.pilot.resize_terminal(100, 32)
        await ctx.recorder.painted.wait()
        assert panel.scroll_state.value == "pinned" and window.at_live_edge
        assert panel.scroll_y == panel.max_scroll_y
        ctx.recorder.painted.clear()
        before = panel.scroll_y
        panel._scroll_by_user(before - 8, animate=False)
        await ctx.recorder.painted.wait()
        assert panel.scroll_y < before and panel.scroll_state.value == "anchored"
        visible = ctx.recorder.frames[-1]["rows"]
        markers = [(i, row.strip()) for i, row in enumerate(visible) if "print(" in row]
        assert markers
        expected_row, marker = markers[min(1, len(markers) - 1)]
        start = len(ctx.recorder.frames)
        ctx.recorder.phase = "rapid-anchored-resize"
        ctx.recorder.painted.clear()
        await ctx.pilot.resize_terminal(90, 28)
        await ctx.recorder.painted.wait()
        assert all(rows == [expected_row] for _, rows in marker_frames(ctx, marker, start))


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (160, 48)])
async def test_tpc_checkpoint_keeps_reader_source_row_at_every_paint(tmp_path, monkeypatch, size):
    """A pending layout at a checkpoint must restore the reading source before its first paint."""
    async with mounted(tmp_path, monkeypatch, size=size, name='tpc-reader') as ctx:
        source_text = '```python\n' + ''.join(f'print({i})\n' for i in range(180))
        await write(ctx, 'assistant', source_text)
        await settle(ctx)
        panel, window = ctx.app._output_panel, ctx.window
        panel._scroll_by_user(panel.max_scroll_y - 8, animate=False)
        await ctx.pilot.pause(.1)
        anchor = window.capture_anchor()
        visible = ctx.recorder.frames[-1]['rows']
        assert any('print(' in row for row in visible), (visible, panel.scroll_y, panel.max_scroll_y,
            [(view.display, len(view.segments)) for view in window.views.values()])
        marker = next(row.strip() for row in visible if 'print(' in row)
        expected = next(i for i, row in enumerate(visible) if marker in row)
        start = len(ctx.recorder.frames)
        window._reading_anchor = (anchor, lambda: True, window._user_scroll_rows)
        try:
            # Queue geometry without serving it; the checkpoint owns compensation before paint.
            with ctx.app.batch_update():
                window.top.styles.height = window.top.size.height + 7
                window.top.refresh(layout=True)
                window.top._check_refresh()
                # Model the screen's receipt of the queued Layout message.
                panel.screen._layout_required = True
            assert await window._paint_checkpoint()
            await ctx.pilot.pause(.1)
            positions = marker_frames(ctx, marker, start)
            assert all(rows == [expected] for _, rows in positions), (marker, expected, positions)
        finally:
            window._reading_anchor = None
        page = await asyncio.to_thread(ctx.service.store.read_source, anchor.source_id, 0,
                                       ctx.service.policy.read_page_bytes)
        assert page.status == 'ok'
        assert ''.join(record['text'] for record in page.records).encode('utf-8') == source_text.encode('utf-8')


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (160, 48)])
async def test_tpc_checkpoint_keeps_pinned_first_paint_at_live_edge(tmp_path, monkeypatch, size):
    """Checkpoint geometry must follow immediately; deferred follow cannot repair its first paint."""
    async with mounted(tmp_path, monkeypatch, size=size, name='tpc-pinned') as ctx:
        source_text = '```python\n' + ''.join(f'print({i})\n' for i in range(180))
        await write(ctx, 'assistant', source_text)
        await settle(ctx)
        panel, window = ctx.app._output_panel, ctx.window
        panel.scroll_end(animate=False, immediate=True)
        await ctx.pilot.pause(.1)
        maximum = panel.max_scroll_y
        window._checkpoint_follow = panel._follow_generation
        window._reading_anchor = (None, lambda: True, window._user_scroll_rows)
        start = len(ctx.recorder.frames)
        try:
            with ctx.app.batch_update():
                window.top.styles.height = window.top.size.height + 7
                window.top.refresh(layout=True)
                window.top._check_refresh()
                panel.screen._layout_required = True
            assert await window._paint_checkpoint()
            # Check before any deferred follow callback can repair the live edge.
            assert panel.max_scroll_y > maximum
            assert panel.scroll_y == panel.max_scroll_y
            await ctx.pilot.pause(.1)
            frames = ctx.recorder.frames[start:]
            assert frames and all(frame['scroll'] == frame['maximum'] for frame in frames)
        finally:
            window._reading_anchor = None
        view = next(view for view in window.views.values()
                    if view.descriptor['metadata'].get('projection_kind') == 'code')
        source = view.segments[0]['source_ranges'][0]['source_id']
        page = await asyncio.to_thread(ctx.service.store.read_source, source, 0,
                                       ctx.service.policy.read_page_bytes)
        assert page.status == 'ok'
        assert ''.join(record['text'] for record in page.records).encode('utf-8') == source_text.encode('utf-8')


async def _tpc_target(ctx, *, separate=False):
    """Prepare one cold source offset while a different body page stays visible."""
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    from hermes_cli.tui.transcript.anchor import LogicalAnchor
    await write(ctx, 'assistant', '```python\n' + ''.join(f'print({i})\n' for i in range(400)))
    await settle(ctx)
    window, panel = ctx.window, ctx.app._output_panel
    panel._scroll_by_user(panel.max_scroll_y - 5, animate=False)
    await ctx.pilot.pause(.1)
    old = next(view for view in window.views.values()
               if view.descriptor['metadata'].get('projection_kind') == 'code')
    source = old.segments[0]['source_ranges'][0]['source_id']
    # The opening fence has ten UTF-8 bytes; this is the first body's source byte.
    offset = len('```python\n'.encode())
    locator = ArchiveLocator(ctx.service.store.session_id, old.descriptor['entry_id'], source, offset)
    assert not window._contains_source_anchor(old, LogicalAnchor(old.descriptor['entry_id'], source, offset))
    if separate:
        await write(ctx, 'assistant', '```\n\n```python\n' + ''.join(f'print({1000+i})\n' for i in range(400)))
        await settle(ctx)
        await window._drop(locator.entry_id)
        panel._scroll_by_user(panel.max_scroll_y - 5, animate=False)
        await ctx.pilot.pause(.1)
        old = next(view for view in window.views.values()
                   if view.descriptor['metadata'].get('projection_kind') == 'code')
        assert old.descriptor['entry_id'] != locator.entry_id
        segment = old.segments[max(0, len(old.segments) - 12)]
        reference = segment['source_ranges'][0]
        await window.restore_anchor(LogicalAnchor(old.descriptor['entry_id'], reference['source_id'],
            reference['start_byte'], segment['segment_seq']))
        await ctx.pilot.pause(.1)
    return old, locator


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (160, 48)])
@pytest.mark.parametrize('intent', ['reading', 'pinned'])
async def test_tpc_requested_target_cannot_paint_before_anchor_restore(tmp_path, monkeypatch, size, intent):
    """Cold reveal must retain old source bytes and restore the destination before its first frame."""
    async with mounted(tmp_path, monkeypatch, size=size, name='tpc-target') as ctx:
        old, locator = await _tpc_target(ctx, separate=True)
        window, panel = ctx.window, ctx.app._output_panel
        if intent == 'pinned':
            await window.return_to_live_edge()
            panel._resume_follow_at_bottom()
            await ctx.pilot.pause(.1)
            assert window.at_live_edge and panel.scroll_state.value == 'pinned'
            old = next(view for view in window.views.values()
                       if view.descriptor['metadata'].get('projection_kind') == 'code'
                       and window._visible(view))
            # Storing capture preserves an absent anchor while pinned; seek needs the displayed source.
            window.anchor = None
            assert window.capture_anchor() is None
        entry, old_entry = locator.entry_id, old.descriptor['entry_id']
        charges = window.reservations[old_entry]
        original, cleanup = window._mount_ordered, window._clean_cold_turns
        entered, release = asyncio.Event(), asyncio.Event()
        cleanup_entered, cleanup_release = asyncio.Event(), asyncio.Event()
        async def held(host, view, descriptor):
            result = await original(host, view, descriptor)
            if descriptor['entry_id'] == entry and view is not old:
                entered.set()
                await release.wait()
            return result
        async def held_cleanup():
            publication = window._seek_publication
            if publication is not None and publication.published and not cleanup_entered.is_set():
                cleanup_entered.set()
                await cleanup_release.wait()
            return await cleanup()
        visible = ctx.recorder.frames[-1]['rows']
        marker = next(row.strip() for row in visible if 'print(' in row)
        expected = next(i for i, row in enumerate(visible) if marker in row)
        start = len(ctx.recorder.frames)
        stored_anchor = window.anchor
        with patch.object(window, '_mount_ordered', held), \
             patch.object(window, '_clean_cold_turns', held_cleanup):
            task = asyncio.create_task(ctx.service.reveal(locator))
            try:
                await asyncio.wait_for(entered.wait(), 5)
                publication = window._seek_publication
                assert publication.anchor is not None and publication.anchor.source_id is not None
                assert publication.anchor != window.anchor
                if intent == 'pinned':
                    assert stored_anchor is None
                with window._geometry_update(window.top):
                    window.top.styles.height = window.top.size.height + 7
                await ctx.pilot.pause(.1)
                assert window.views[old_entry] is old and old.display
                assert all(not charge.released for charge in charges)
                assert all(rows == [expected] for _, rows in marker_frames(ctx, marker, start))
            finally:
                release.set()
            try:
                await asyncio.wait_for(cleanup_entered.wait(), 5)
                await ctx.pilot.pause(.1)
                frames = ctx.recorder.frames[start:]
                target_frames = [frame for frame in frames
                                 if any(view['entry'] == entry and view['display'] for view in frame['views'])]
                assert target_frames
                assert all(sum('print(0)' in row for row in frame['rows']) == 1 for frame in target_frames)
                assert window._seek_publication.published
            finally:
                cleanup_release.set()
            assert (await task).status == 'revealed'
        await ctx.pilot.pause(.1)
        target_frames = [frame for frame in ctx.recorder.frames[start:]
                         if any(view['entry'] == entry and view['identity'] != id(old) and view['display']
                                for view in frame['views'])]
        assert target_frames
        assert all(sum('print(0)' in row for row in frame['rows']) == 1 for frame in target_frames), target_frames
        assert window._seek_publication is None


@pytest.mark.asyncio
async def test_tpc_same_entry_seek_commits_only_after_source_restore(tmp_path, monkeypatch):
    """A same-entry candidate must not replace its charged mapping during preparation."""
    async with mounted(tmp_path, monkeypatch, size=(80, 24), name='tpc-same-entry') as ctx:
        old, locator = await _tpc_target(ctx)
        window = ctx.window
        entry, charges = old.descriptor['entry_id'], window.reservations[old.descriptor['entry_id']]
        original = window._prepare_target_publication
        entered, release = asyncio.Event(), asyncio.Event()
        async def held(candidate, valid):
            entered.set()
            await release.wait()
            assert window.views[entry] is old
            return await original(candidate, valid)
        with patch.object(window, '_prepare_target_publication', held):
            task = asyncio.create_task(ctx.service.reveal(locator))
            try:
                await asyncio.wait_for(entered.wait(), 5)
                await ctx.pilot.pause(.08)
                assert old.display and all(not charge.released for charge in charges)
            finally:
                release.set()
            assert (await task).status == 'revealed'
        assert window.views[entry] is not old
        anchor = window.capture_anchor(store=False)
        assert anchor.source_id == locator.source_id
        assert anchor.source_byte_offset == locator.source_byte_offset
