"""Archive windows must remain recoverable without accumulating display content."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace, MethodType
import threading
import time
from unittest.mock import Mock

import pytest
from textual.app import App
from textual.containers import VerticalScroll
from textual.widgets import Static

from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.resources import ResidentLedger
from hermes_cli.tui.transcript.store import Page, SegmentCursor
from hermes_cli.tui.transcript.window import TranscriptWindowController


class WindowStore:
    def __init__(self, count=1000, kind="prose", segments=1):
        self.policy = POLICY
        self.session_id = "synthetic-session"
        self.count, self.kind, self.segment_count = count, kind, segments
        self.reads = []
        self.barrier = None

    def descriptor(self, sequence):
        return dict(session_id=self.session_id, entry_id=str(sequence), entry_seq=sequence, current_revision=1,
                    sealed=True, kind=self.kind, format_version=1, metadata={})

    def page_entries(self, session_id, cursor, direction, limit, byte_limit):
        candidates = range(1, self.count + 1)
        candidates = [n for n in candidates if cursor is None or (n < cursor if direction == "backward" else n > cursor)]
        if direction == "backward":
            candidates.reverse()
        selected = candidates[:limit]
        return Page(tuple(self.descriptor(n) for n in selected), selected[-1] if selected else cursor,
                    has_more=len(candidates) > limit)

    def read_segments(self, entry_id, revision, cursor, byte_limit, *, direction="forward"):
        """Exact source ranges let first-paint checks verify source restoration."""
        self.reads.append((entry_id, byte_limit))
        if self.barrier is not None:
            self.barrier.wait(2)
        positions = list(range(self.segment_count))
        if cursor is not None:
            positions = [n for n in positions if n < cursor.position] if direction == "backward" else [n for n in positions if n >= cursor.position]
        if direction == "backward":
            positions.reverse()
        positions = positions[:min(8, max(1, byte_limit // 1024))]
        records = tuple(dict(segment_seq=n, text=f"synthetic {entry_id}:{n}\n", logical_rows=1,
                             annotations=[], continuation={}, source_ranges=[dict(source_id=entry_id, start_byte=n * 32, end_byte=n * 32 + len(f"synthetic {entry_id}:{n}\n".encode()))]) for n in positions)
        return Page(records, SegmentCursor(entry_id, revision, positions[-1] if direction == "backward" else positions[-1] + 1) if positions else cursor)

    def lookup_entry(self, session_id, entry_id):
        return self.descriptor(int(entry_id))

    def locate_segment(self, entry_id, revision, source_id, source_offset):
        return source_offset // 32 if source_id == entry_id else None

    def history_extent(self):
        return dict(first_seq=1, last_seq=self.count, entries=self.count, logical_rows=self.count * self.segment_count)

    def write_geometry_hints(self, changes):
        """Window-only fixtures acknowledge disposable hints without storing source."""
        return True


class WindowPanel(VerticalScroll):
    scroll_state = "anchored"
    def _live_anchor(self):
        return self.query_one("#live")


class WindowApp(App):
    def get_default_screen(self):
        from hermes_cli.tui.frame_screen import _HermesScreen
        return _HermesScreen()

    def compose(self):
        with WindowPanel(id="output"):
            yield Static("Live", id="live")


async def setup_window(app, store):
    from hermes_cli.tui.services.transcript import TranscriptService

    panel = app.query_one(WindowPanel)
    service = SimpleNamespace(app=app, store=store, ledger=ResidentLedger(store.policy), generation=1,
                              defer=lambda fn, *args: fn(*args), update_overrides=Mock())
    service.pinned = MethodType(TranscriptService.pinned, service)
    controller = TranscriptWindowController(panel, service)
    panel.history_window = controller
    await controller.start()
    await controller.task
    return controller, service


@pytest.mark.asyncio
async def test_regression_thq_d3_cold_pass_layouts_do_not_scale_with_mounted_views():
    """THQ-AC3: a cold pass at 160x48 mounts 19 views; a full layout per view misses 1,300 ms."""
    from dataclasses import replace
    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(200)
        window, service = await setup_window(app, store)
        # One slice holds the whole pass, so the count does not depend on machine speed.
        window.policy = replace(store.policy, reconcile_slice_ms=60_000)
        for entry_id in tuple(window.views):
            await window._drop(entry_id)
        await pilot.pause()
        screen, layouts = app.screen, []
        original = screen._refresh_layout
        def counted(*args, scroll=False, **kwargs):
            if not scroll:
                layouts.append(len(window.views))
            return original(*args, scroll=scroll, **kwargs)
        screen._refresh_layout = counted
        try:
            await window.reconcile()
        finally:
            del screen._refresh_layout
        mounted = len(window.views)
        assert mounted >= 10
        assert len(layouts) <= 4, (mounted, layouts)
        window.close()


@pytest.mark.asyncio
async def test_regression_thq_d6_slices_release_batch_and_reveal_views_in_groups(monkeypatch):
    """THQ-D6: a layout per slice end missed 1,300 ms, and a batch held across slices stops animation paints."""
    from dataclasses import replace
    import hermes_cli.tui.transcript.window as window_module
    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(200)
        window, service = await setup_window(app, store)
        # Every slice check passes 2 ms, so every view ends a slice; no group interval passes.
        window.policy = replace(store.policy, reconcile_slice_ms=1, reveal_group_ms=60_000)
        # The kept view is the reading anchor; the slice end then compensates the reader's rows.
        kept = next(reversed(window.views))
        for entry_id in tuple(window.views):
            if entry_id != kept:
                await window._drop(entry_id)
        await pilot.pause()
        clock = iter(range(10**6))
        # Replace the module's name only; asyncio reads the real time.monotonic.
        monkeypatch.setattr(window_module, "time", SimpleNamespace(monotonic=lambda: next(clock) * 0.002))
        screen, layouts, slices = app.screen, [], []
        original_layout, original_end = screen._refresh_layout, window._end_paint_slice
        def counted(*args, scroll=False, **kwargs):
            if not scroll:
                layouts.append(len(window.views))
            return original_layout(*args, scroll=scroll, **kwargs)
        async def ended(*args, **kwargs):
            await original_end(*args, **kwargs)
            slices.append((app._batch_count, sum(not view.display for view in window.views.values())))
        screen._refresh_layout = counted
        window._end_paint_slice = ended
        try:
            await window.reconcile()
        finally:
            del screen._refresh_layout
            monkeypatch.undo()
        mounted = len(window.views)
        assert mounted >= 10
        assert len(slices) >= mounted - 1, slices
        assert all(count == 0 for count, _pending in slices), slices
        # The pass end runs 7 fixed layouts (reveal, ranges, order, anchor); none depends on the slice count.
        assert len(layouts) <= 8, (mounted, layouts)
        # New views stay hidden across slice ends and appear together.
        assert max(pending for _count, pending in slices) >= mounted - 2, slices
        assert all(view.display for view in window.views.values())
        window.close()


@pytest.mark.asyncio
async def test_regression_thq_d7_grouped_slice_end_services_each_dirty_boundary(monkeypatch):
    """A dirty frame needs service at every safe boundary, even before one clock period passes."""
    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        window, _service = await setup_window(app, WindowStore(20))
        await pilot.pause()
        paints = []
        screen = app.screen
        def serviced():
            paints.append(1)
            screen._dirty_widgets.clear()
            screen._repaint_required = False
        monkeypatch.setattr(screen, '_on_timer_update', serviced)
        async def hold(view=None):
            pass
        for _ in range(3):
            screen._repaint_required = True
            window._begin_paint_slice()
            await window._end_paint_slice(hold, group=True)
        assert app._batch_count == 0
        assert len(paints) == 3
        window.close()


@pytest.mark.asyncio
async def test_regression_thq_d7_visible_slice_change_reveals_hidden_group_at_once():
    """THQ-D7: a slice end paints now, so held compensation would show the reader's rows displaced."""
    from dataclasses import replace
    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(20)
        window, _service = await setup_window(app, store)
        window.policy = replace(store.policy, reveal_group_ms=60_000)
        visible, hidden = list(window.views.values())[-2:]
        hidden.display = False
        await pilot.pause()
        async def hold(view=None):
            pass
        window._begin_paint_slice()
        window._group_views, window._group_started = [hidden], time.monotonic()
        with window._geometry_update(hidden):
            pass
        await window._end_paint_slice(hold, group=True)
        # Only hidden views changed: the group waits for the interval.
        assert not hidden.display and window._group_views == [hidden]
        window._begin_paint_slice()
        with window._geometry_update(visible):
            pass
        await window._end_paint_slice(hold, group=True)
        assert hidden.display and window._group_views == []
        assert app._batch_count == 0
        window.close()


def _count_full_layouts(screen):
    layouts = []
    original = screen._refresh_layout
    def counted(*args, scroll=False, **kwargs):
        if not scroll:
            layouts.append(1)
        return original(*args, scroll=scroll, **kwargs)
    screen._refresh_layout = counted
    return layouts


@pytest.mark.asyncio
async def test_regression_thq_d9_explicit_layout_serves_queued_layout_requests():
    """THQ-D9: Textual's timer repeated each explicit window layout; one cold movement ran 368 such repeats."""
    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(20)
        window, _service = await setup_window(app, store)
        await pilot.pause()
        view = next(reversed(window.views.values()))
        # A request that is queued before the explicit layout is served by it.
        view.refresh(layout=True)
        view._check_refresh()
        layouts = _count_full_layouts(app.screen)
        await window.restore_anchor(window.capture_anchor(), paint=False)
        await pilot.pause()
        del app.screen._refresh_layout
        assert len(layouts) == 1
        window.close()


@pytest.mark.asyncio
async def test_regression_thq_d10_restore_layout_uses_pending_margin_change():
    """THQ-D10: the restore measured a removed paragraph gap at its old row; the reader moved one row."""
    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(20)
        window, _service = await setup_window(app, store)
        await pilot.pause()
        view = next(reversed(window.views.values()))
        row = view.virtual_region.y
        # Textual clears the parent's cached arrangement only on the view's next idle.
        view.styles.margin = (view.styles.margin.top + 1, 0, 0, 0)
        await window.restore_anchor(window.capture_anchor(), paint=False)
        assert view.virtual_region.y == row + 1
        window.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("intent", ["reading", "pinned"])
async def test_regression_thq_d14_pass_end_reflows_once_and_preserves_viewport(monkeypatch, intent):
    """THQ-D14: merge pass-end layouts without moving the reader or painting a stale live edge."""
    from types import MethodType
    from hermes_cli.tui.widgets.output_panel import OutputPanel

    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(200)
        window, _service = await setup_window(app, store)
        panel = app.query_one(WindowPanel)
        # Use the production follow methods; the small window fixture has no scroll-state watchers.
        for name in ("_at_live_edge", "_follow_pinned", "scroll_end_if_pinned"):
            monkeypatch.setattr(panel, name, MethodType(getattr(OutputPanel, name), panel), raising=False)
        monkeypatch.setattr(panel, "_follow_generation", 1, raising=False)
        monkeypatch.setattr(panel, "_startup_hold", False, raising=False)
        monkeypatch.setattr(panel, "_user_scroll_token", None, raising=False)
        if intent == "reading":
            # Keep this descriptor page fixed while capturing an ordinary reading anchor.
            window.cursor, window.direction = store.count + 1, "backward"
            reader = list(window.views.values())[len(window.views) // 2]
            panel.scroll_to(y=reader.virtual_region.y, animate=False, immediate=True)
        else:
            panel.scroll_state = "pinned"
            panel.scroll_end(animate=False, immediate=True)
        await pilot.pause()
        assert not window._requested_anchor
        if intent == "reading":
            anchor = window.capture_anchor()
            assert anchor is not None and anchor.entry_id in window.views
            reader = window.views[anchor.entry_id]
            row = reader.region.y
        else:
            assert window.at_live_edge and panel.scroll_y == panel.max_scroll_y
        top_before, maximum_before = window.top.aggregate_height, panel.max_scroll_y
        assert top_before > 0
        extent = store.history_extent
        store.history_extent = lambda: {**extent(), "logical_rows": extent()["logical_rows"] * 3}
        phase, counts, paints = [False], dict(full=0, visible=0), []
        original_range = window.top.set_range
        compositor = app.screen._compositor
        original_full, original_visible = compositor.reflow, compositor.reflow_visible
        original_callback = panel.call_after_refresh

        def set_range(*args, **kwargs):
            phase[0] = True
            return original_range(*args, **kwargs)

        def full(*args, **kwargs):
            if phase[0]:
                counts["full"] += 1
            return original_full(*args, **kwargs)

        def visible(*args, **kwargs):
            if phase[0]:
                counts["visible"] += 1
            return original_visible(*args, **kwargs)

        def after_refresh(callback, *args, **kwargs):
            # restore_anchor waits on Event.set; observe that paint before waking the pass.
            if phase[0] and isinstance(getattr(callback, "__self__", None), asyncio.Event):
                def painted():
                    paints.append(dict(counts=counts.copy(), top=window.top.aggregate_height,
                                       maximum=panel.max_scroll_y, scroll=panel.scroll_y,
                                       row=reader.region.y if intent == "reading" else None))
                    phase[0] = False
                    callback(*args, **kwargs)
                return original_callback(painted)
            return original_callback(callback, *args, **kwargs)

        try:
            with monkeypatch.context() as observe:
                observe.setattr(window.top, "set_range", set_range)
                observe.setattr(compositor, "reflow", full)
                observe.setattr(compositor, "reflow_visible", visible)
                observe.setattr(panel, "call_after_refresh", after_refresh)
                await window.reconcile()
            assert len(paints) == 1, paints
            paint = paints[0]
            assert paint["top"] > top_before
            if intent == "reading":
                assert paint["row"] == row, paint
            else:
                assert paint["maximum"] > maximum_before
                assert paint["scroll"] == paint["maximum"], paint
            assert paint["counts"] == dict(full=1, visible=1), paint
        finally:
            window.close()


@pytest.mark.asyncio
async def test_regression_thq_d9_hidden_group_views_do_not_force_a_layout():
    """THQ-D9: layouts requested only by hidden views were half of the cold movement's timer layouts."""
    from dataclasses import replace
    app = WindowApp()
    async with app.run_test(size=(160, 48)) as pilot:
        store = WindowStore(20)
        window, _service = await setup_window(app, store)
        window.policy = replace(store.policy, reveal_group_ms=60_000)
        hidden = next(reversed(window.views.values()))
        hidden.display = False
        await pilot.pause()
        async def hold(view=None):
            pass
        window._begin_paint_slice()
        window._group_views, window._group_started = [hidden], time.monotonic()
        hidden.children[0].refresh(layout=True)
        await pilot.pause()
        assert app.screen._layout_required
        layouts = _count_full_layouts(app.screen)
        # The slice end paints one animation frame; the hidden request must not lay out the screen.
        await window._end_paint_slice(hold, group=True)
        await pilot.pause()
        del app.screen._refresh_layout
        assert layouts == [] and not hidden.display
        window.close()


@pytest.mark.asyncio
async def test_shell_unload_releases_nested_history_before_later_mounts():
    """A detached live shell must not leave an archive view as a mount anchor."""
    from textual.containers import Vertical
    app = WindowApp()
    async with app.run_test() as pilot:
        window, service = await setup_window(app, WindowStore(1))
        view = window.views['1']
        shell = Vertical()
        shell._history_entries = {'1': 1}
        await window.panel.mount(shell)
        await view.remove()
        await shell.mount(view)
        shell.styles.offset = (0, -1000)
        await pilot.pause()
        service.unloadable = lambda widget: True

        async def detach(entry_id):
            assert entry_id not in window.views
            await shell.remove()

        service.detach_view = detach
        await window.prune_offscreen()
        assert '1' not in window.views
        assert '1' not in window.reservations
        await window.reconcile()
        assert window.views['1'].parent is window.panel
        window.close()


@pytest.mark.asyncio
async def test_detached_body_reloads_even_when_archive_revision_is_unchanged():
    """A shell removal must not make the unchanged-revision shortcut hide content."""
    async with WindowApp().run_test() as pilot:
        window, service = await setup_window(pilot.app, WindowStore(1))
        old = window.views['1']
        await old.remove()
        await window.reconcile()
        replacement = window.views['1']
        assert replacement is not old
        assert replacement.is_mounted and replacement.display
        assert replacement.segments[0]['text'] == 'synthetic 1:0\n'
        window.close()


@pytest.mark.asyncio
async def test_long_session_keeps_only_the_loaded_window():
    """Cold entries stay archived; pending cache writes release charges when their worker returns."""
    app = WindowApp()
    async with app.run_test() as pilot:
        window, service = await setup_window(app, WindowStore(3000))
        for entry in ("100", "2900", "200", "2800"):
            assert await window.seek(entry, source_id=entry)
            assert len(window.views) <= window._page_limit()
            assert service.ledger.widgets <= window.policy.mounted_widget_limit
            assert service.ledger.payload_bytes <= window.policy.resident_payload_bytes
        writer = window._geometry_writer_task
        window.close()
        if writer is not None:
            await writer
        assert service.ledger.payload_bytes == 0


@pytest.mark.asyncio
async def test_active_turn_cannot_bypass_segment_unloading():
    """One large entry replaces segment pages before its turn ends."""
    app = WindowApp()
    async with app.run_test() as pilot:
        window, service = await setup_window(app, WindowStore(1, segments=10000))
        first = set(next(iter(window.views.values()))._history_keys)
        await window.seek("1", source_id="1", byte_offset=100 * 32)
        second = set(next(iter(window.views.values()))._history_keys)
        assert first.isdisjoint(second)
        assert len(second) <= 8
        window.close()
    # A newline-free segment must paint rows lazily instead of materializing its height.
    from hermes_cli.tui.transcript.replay import HistoricalSegment
    app = WindowApp()
    store = WindowStore(1)
    original_read = store.read_segments
    def large_read(*args, **kwargs):
        page = original_read(*args, **kwargs)
        records = tuple(dict(record, text="x" * 65536) for record in page.records)
        return Page(records, page.cursor)
    store.read_segments = large_read
    async with app.run_test() as pilot:
        window, service = await setup_window(app, store)
        departing_caches = [widget._styles_cache for widget in window.views["1"].walk_children()]
        await window.seek("1", source_id="1")
        body = window.views["1"].query_one(HistoricalSegment)
        from hermes_cli.tui.transcript.replay import projected_widget_count
        view = window.views["1"]
        assert projected_widget_count(view.descriptor, view.segments) == 1 + len(list(view.walk_children()))
        assert body.get_content_height(body.size, body.size, 80) > 800
        assert body.render_line(0).cell_length <= body.size.width
        assert body.render_line(500).cell_length <= body.size.width
        assert len(body._encoded) == 65536
        await window.evict_caches()
        assert all(not cache._cache for cache in departing_caches)
        window.close()


@pytest.mark.asyncio
async def test_standalone_output_obeys_history_bounds():
    """Bash and status output receive the same residency policy without turn IDs."""
    for kind in ("bash", "status"):
        app = WindowApp()
        async with app.run_test() as pilot:
            window, service = await setup_window(app, WindowStore(1000, kind))
            await window.seek("20", source_id="20")
            assert all(view.descriptor["kind"] == kind for view in window.views.values())
            assert len(window.views) <= window._page_limit()
            window.close()


@pytest.mark.asyncio
async def test_scroll_reversal_cannot_mount_stale_pages():
    """A newer range invalidates delayed workers before their results mount."""
    app = WindowApp()
    async with app.run_test() as pilot:
        window, service = await setup_window(app, WindowStore())
        window.service.store.barrier = threading.Event()
        earlier = asyncio.create_task(window.seek("10", source_id="10"))
        await asyncio.sleep(0.03)
        later = asyncio.create_task(window.seek("900", source_id="900"))
        await asyncio.sleep(0.03)
        window.service.store.barrier.set()
        await asyncio.gather(earlier, later)
        assert "10" not in window.views
        assert "900" in window.views
        keys = [key for view in window.views.values() for key in view._history_keys]
        assert len(keys) == len(set(keys))
        window.close()


@pytest.mark.asyncio
async def test_paged_mode_cannot_accumulate_every_loaded_page():
    """Manual controls replace old pages so repeated browsing remains bounded."""
    app = WindowApp()
    async with app.run_test() as pilot:
        window, service = await setup_window(app, WindowStore())
        for _ in range(8):
            await window.load_page("backward")
            assert len(window.views) <= window._page_limit()
        assert next(iter(window.views.values())).descriptor["entry_seq"] < 900
        assert window.top.aggregate_height > 0
        await window.seek("20", source_id="20")
        await window.seek("900", source_id="900")
        assert any(key[0] == "20" for key in window.cached_views)
        original_descriptor = window.service.store.descriptor
        def descriptor(sequence):
            value = original_descriptor(sequence)
            if sequence == 20:
                value["metadata"]["user_collapse_override"] = True
            return value
        window.service.store.descriptor = descriptor
        before_reads = len(window.service.store.reads)
        await window.seek("20", source_id="20")
        assert window.views["20"].segments == ()
        assert not any(key[0] == "20" for key in window.cached_views)
        assert not any(entry_id == "20" for entry_id, _limit in window.service.store.reads[before_reads:])
        window.close()


@pytest.mark.asyncio
async def test_pressure_shrinks_overscan_before_visible_content():
    """Canceled reads stay charged until worker acknowledgment prevents over-admission."""
    app = WindowApp()
    async with app.run_test() as pilot:
        window, service = await setup_window(app, WindowStore())
        protected_id, protected = next(iter(window.views.items()))
        service.pinned = lambda view: view is protected
        assert await window._drop(protected_id, cache=True) is False
        assert window.views[protected_id] is protected and protected.display
        await window.release_optional_capacity()
        assert window.views[protected_id] is protected
        barrier = threading.Event()
        def delayed(limit):
            barrier.wait(2)
            return Page()
        baseline = service.ledger.payload_bytes
        reader = asyncio.create_task(window._read(delayed))
        await asyncio.sleep(0.02)
        charged = service.ledger.payload_bytes
        reader.cancel()
        await asyncio.sleep(0.02)
        assert service.ledger.payload_bytes == charged > baseline
        barrier.set()
        with pytest.raises(asyncio.CancelledError):
            await reader
        assert service.ledger.payload_bytes == baseline
        window.close()


@pytest.mark.asyncio
async def test_warmed_fence_target_reuses_nearest_source_page_and_row_index(tmp_path):
    """A grammar-only byte must reuse its warmed readable body without rereading or wrapping it."""
    from unittest.mock import patch
    from tests.tui.test_transcript_store import make_store
    db, store = make_store(tmp_path)
    store.policy = POLICY
    opening = "```text\n"
    first, later = "a" * 16384, "b" * 16384
    raw = opening + first + later
    first_start = len(opening.encode())
    later_start = first_start + len(first.encode())
    ranges = [dict(source_id="source", start_byte=start, end_byte=start + len(text.encode()))
              for start, text in ((first_start, first), (later_start, later))]
    store.append_batch("synthetic-capture", 1, [
        dict(record="entry", entry_id="code-entry", kind="code"),
        dict(record="source", source_id="source", source_type="assistant", recovery_entry_id="code-entry"),
        dict(record="chunk", source_id="source", chunk_seq=0, start_byte=0, text=raw),
        dict(record="revision", entry_id="code-entry", sealed=True, metadata={}, ranges=ranges,
             segments=[dict(segment_id=f"segment-{index}", segment_seq=index, text=text,
                            source_ranges=[ranges[index]], annotations=[], continuation={}, logical_rows=1)
                       for index, text in enumerate((first, later))]),
    ])
    app = WindowApp()
    try:
        async with app.run_test(size=(80, 24)):
            window, service = await setup_window(app, store)
            assert await window.seek("code-entry", source_id="source", byte_offset=0)
            warmed = window.views["code-entry"]
            assert warmed.segments[0]["source_ranges"][0]["start_byte"] == first_start
            assert await window.seek("code-entry", source_id="source", byte_offset=later_start)
            assert any(cached is warmed for cached in window.cached_views.values())
            with patch.object(store, "read_segments", side_effect=AssertionError("Warm body reread")), \
                 patch.object(store, "locate_segment", wraps=store.locate_segment) as locate, \
                 patch("hermes_cli.tui.transcript.anchor.row_offsets", side_effect=AssertionError("Warm anchor rewrapped")), \
                 patch("hermes_cli.tui.transcript.window.row_offsets", side_effect=AssertionError("Warm anchor rewrapped")):
                assert await window.seek("code-entry", source_id="source", byte_offset=0)
                locate.assert_called_once_with("code-entry", 1, "source", 0)
            assert window.views["code-entry"] is warmed
            assert window.anchor.source_id == "source"
            assert window.anchor.source_byte_offset == 0
            window.close()
    finally:
        db.close()


@pytest.mark.asyncio
async def test_overscan_eviction_preserves_warmed_navigation_targets():
    """Refill must not evict a requested body in favor of unrequested overscan."""
    app = WindowApp()
    async with app.run_test(size=(80, 24)):
        window, service = await setup_window(app, WindowStore())
        assert await window.seek("20", source_id="20")
        warmed = window.views["20"]
        assert await window.seek("900", source_id="900")
        for _ in range(4):
            await window.load_page("backward")
            assert len(window.cached_views) <= window.policy.page_entries
        assert warmed in window.cached_views.values()
        before_reads = len(service.store.reads)
        assert await window.seek("20", source_id="20")
        assert window.views["20"] is warmed
        assert not any(entry == "20" for entry, _limit in service.store.reads[before_reads:])
        window.close()


@pytest.mark.asyncio
async def test_explicit_follow_resume_restores_latest_window_without_pinning_history():
    """Resume must restore live residency before the pane can enable follow."""
    app = WindowApp()
    async with app.run_test() as pilot:
        window, service = await setup_window(app, WindowStore(3000))
        assert await window.seek("100", source_id="100")
        assert not window.at_live_edge
        panel = app.query_one(WindowPanel)
        panel.scroll_state = "anchored"
        await window.return_to_live_edge()
        assert window.at_live_edge
        assert window.cursor is None
        assert window.direction == "backward"
        assert window.segment_target is None
        assert "3000" in window.views
        assert panel.scroll_state == "anchored"
        window.close()
        assert service.ledger.payload_bytes == 0


@pytest.mark.asyncio
async def test_regression_empty_history_hides_dead_page_controls():
    """A fresh session has no earlier or later output, so the user must not see inert load buttons."""
    app = WindowApp()
    async with app.run_test():
        window, _ = await setup_window(app, WindowStore(3, segments=1))
        assert window.later.disabled and not window.later.display
        assert window.earlier.disabled == (not window.earlier.display)
        window.close()


@pytest.mark.asyncio
async def test_regression_earlier_control_visible_when_history_exists():
    """The earlier-output button must stay visible when older entries can be loaded."""
    app = WindowApp()
    async with app.run_test():
        window, _ = await setup_window(app, WindowStore(3000))
        assert not window.earlier.disabled and window.earlier.display
        window.close()


@pytest.mark.asyncio
async def test_regression_page_controls_hidden_before_first_load():
    """Users must not see a flash of inert load buttons while the first history page loads."""
    app = WindowApp()
    async with app.run_test():
        panel = app.query_one(WindowPanel)
        store = WindowStore(3)
        service = SimpleNamespace(store=store, ledger=ResidentLedger(store.policy), generation=1)
        window = TranscriptWindowController(panel, service)
        panel.history_window = window
        assert not window.earlier.display and not window.later.display
        window.close()


@pytest.mark.asyncio
async def test_complete_history_keeps_output_when_user_scrolls():
    """Scrolling a fully loaded session must not replace messages with an empty page."""
    async with WindowApp().run_test() as pilot:
        store = WindowStore(3)
        window, _ = await setup_window(pilot.app, store)
        assert not window.earlier.display and not window.later.display
        original = dict(window.views)
        window.scroll_changed(1, 0)
        await pilot.pause()
        assert window._navigation_task is None
        assert dict(window.views) == original
        assert all(view.is_attached for view in window.views.values())
        window.close()


@pytest.mark.asyncio
async def test_later_control_follows_messages_mounted_after_window_start():
    """Later output belongs below all messages, including new live shells."""
    async with WindowApp().run_test() as pilot:
        window, _ = await setup_window(pilot.app, WindowStore(3000))
        message = Static("synthetic live message")
        await window.panel.mount(message, before=window.panel._live_anchor())
        await window.seek("100")
        children = list(window.panel.children)
        assert window.later.display
        assert children.index(window.later) > children.index(message)
        assert children.index(window.later) > children.index(window.views["100"])
        window.close()


@pytest.mark.asyncio
async def test_reasoning_can_collapse_without_internal_prose_labels():
    """Archive reasoning retains a user-controlled panel without exposing entry kinds."""
    from textual.widgets import Button
    from hermes_cli.tui.transcript.replay import HistoricalSegment
    async with WindowApp().run_test() as pilot:
        store = WindowStore(1, kind="reasoning")
        descriptor = store.descriptor
        store.descriptor = lambda sequence: dict(descriptor(sequence), metadata={"channel": "reasoning", "projection_kind": "prose"})
        window, service = await setup_window(pilot.app, store)
        view = window.views["1"]
        toggle = view.query_one(".history-reasoning-toggle", Button)
        body = view.query_one(HistoricalSegment)
        await pilot.click(toggle)
        assert not body.display
        pilot.app.set_focus(None)
        window.schedule()
        await pilot.pause(0.4)
        await window.task
        view = window.views["1"]
        assert view.collapsed
        assert not list(view.query(HistoricalSegment))
        toggle = view.query_one(".history-reasoning-toggle", Button)
        await pilot.click(toggle)
        pilot.app.set_focus(None)
        window.schedule()
        await pilot.pause()
        await window.task
        view = window.views["1"]
        assert not view.collapsed
        assert view.query_one(HistoricalSegment).display
        assert [str(widget.content) for widget in view.query(Static)] == ['Reasoning']
        assert service.update_overrides.call_args_list == [
            (("1", None, True),), (("1", None, False),)]
        window.close()


@pytest.mark.asyncio
async def test_regression_reasoning_toggle_expands_while_it_holds_focus():
    """A click focuses the toggle. That focus must not block the body it asks for."""
    from textual.widgets import Button
    from hermes_cli.tui.transcript.replay import HistoricalSegment
    async with WindowApp().run_test() as pilot:
        store = WindowStore(1, kind="reasoning")
        descriptor = store.descriptor
        store.descriptor = lambda sequence: dict(descriptor(sequence), metadata={
            "channel": "reasoning", "projection_kind": "prose", "user_collapse_override": True})
        window, service = await setup_window(pilot.app, store)
        # The real service pins a view that contains the focused widget.
        service.pinned = lambda view: view.has_focus or view.has_focus_within
        view = window.views["1"]
        assert view.collapsed and not list(view.query(HistoricalSegment))
        await pilot.click(view.query_one(".history-reasoning-toggle", Button))
        await pilot.pause(0.4)
        await window.task
        view = window.views["1"]
        assert not view.collapsed
        assert view.query_one(HistoricalSegment).display
        await pilot.pause()
        # Keyboard users keep focus on the rebuilt toggle.
        assert pilot.app.focused is view.query_one(".history-reasoning-toggle", Button)
        window.close()


@pytest.mark.asyncio
async def test_assistant_text_omits_internal_prose_heading():
    """The transcript must show assistant content without an internal kind label."""
    async with WindowApp().run_test() as pilot:
        window, _ = await setup_window(pilot.app, WindowStore(1))
        from hermes_cli.tui.transcript.replay import HistoricalSegment, projected_widget_count
        view = window.views["1"]
        assert all(isinstance(child, HistoricalSegment) for child in view.children)
        assert projected_widget_count(view.descriptor, view.segments) == 2
        window.close()


@pytest.mark.asyncio
async def test_history_recovery_surfaces_share_text_without_changing_retry(tmp_path):
    """Read failures must preserve content and allow recovery with one shared label."""
    from unittest.mock import patch
    from hermes_cli.tui.transcript.resources import HISTORY_UNAVAILABLE_TEXT
    from hermes_cli.tui.transcript.copy import copy_archive
    from hermes_cli.tui.transcript.detail import HistoryDetailDialog
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    from tests.tui.test_transcript_copy import environment as copy_environment
    from tests.tui.test_transcript_navigation import environment as navigation_environment
    from tests.tui.test_transcript_store import make_store, batch

    async with WindowApp().run_test() as pilot:
        store = WindowStore(10)
        window, service = await setup_window(pilot.app, store)
        before = (tuple(window.views.values()), window.panel.scroll_y, service.ledger.widgets)
        with patch.object(store, 'page_entries', return_value=Page(status='unavailable')):
            await window.reconcile()
            assert str(window.top.render()) == HISTORY_UNAVAILABLE_TEXT
            assert (tuple(window.views.values()), window.panel.scroll_y, service.ledger.widgets) == before
        await window.reconcile()
        assert not window._failed and not window.top.failed
        await window._drop('10')
        with patch.object(store, 'read_segments', return_value=Page(status='unavailable')):
            await window.reconcile()
            assert window.views['10'].unavailable == HISTORY_UNAVAILABLE_TEXT
        await window.reconcile()
        assert window.views['10'].unavailable is None
        assert window.views['10'].segments[0]['text'] == 'synthetic 10:0\n'
        window.close()
        assert service.ledger.widgets == service.ledger.payload_bytes == 0

    db, store = make_store(tmp_path)
    try:
        store.append_batch('synthetic-capture', 1, batch('Synthetic recovery content'))
        app, service, clipboard, hints = copy_environment(store)
        with patch.object(store, 'read_segments', side_effect=OSError('synthetic copy failure')):
            await copy_archive(app, service, 0)
        assert clipboard == [] and hints == [HISTORY_UNAVAILABLE_TEXT]
        await copy_archive(app, service, 0)
        assert clipboard == ['Synthetic recovery content']
        assert service.ledger.payload_bytes == service.ledger.widgets == 0

        async with WindowApp().run_test() as pilot:
            service, window = await navigation_environment(pilot.app, store)
            detail = HistoryDetailDialog(service, ArchiveLocator(store.session_id, 'entry'))
            before = service.ledger.widgets - detail.charge.widgets
            with patch.object(type(store), 'read_segments', side_effect=OSError('synthetic detail failure')):
                await pilot.app.push_screen(detail)
                await pilot.pause()
                await detail._read_task
                assert str(detail.query_one('#history-detail-body', Static).render()) == HISTORY_UNAVAILABLE_TEXT
            await detail.load_page()
            assert str(detail.query_one('#history-detail-body', Static).render()) == 'Synthetic recovery content'
            await detail.dismiss()
            await pilot.pause()
            assert service.ledger.widgets == before
            window.close()
    finally:
        db.close()


@pytest.mark.asyncio
async def test_regression_earlier_page_keeps_the_later_range():
    """A page of earlier output must still offer the later output.

    A page without a later range counts as the live edge. The panel then pins
    the reader to old output and the newer output cannot be reached.
    """
    app = WindowApp()
    async with app.run_test():
        window, _ = await setup_window(app, WindowStore())
        for _ in range(2):
            await window.load_page("backward")
        last = next(reversed(window.views.values())).descriptor["entry_seq"]
        assert window.cursor is not None and last < window._extent["last_seq"]
        assert not window.at_live_edge and window.later.display
        assert window.bottom.start == last + 1
        window.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("delayed_read", ["lookup_entry", "locate_segment"])
@pytest.mark.parametrize("newer_action", ["seek", "live", "page"])
async def test_delayed_seek_cannot_replace_newer_navigation(delayed_read, newer_action):
    """A slow old lookup must not hide the newer page or move its reading position."""
    async with WindowApp().run_test() as pilot:
        window, service = await setup_window(pilot.app, WindowStore())
        entered, release = threading.Event(), threading.Event()
        original = getattr(service.store, delayed_read)

        def delayed(*args, **kwargs):
            entry_id = args[1] if delayed_read == "lookup_entry" else args[0]
            if entry_id == "10":
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("Synthetic old lookup was not released")
            return original(*args, **kwargs)

        setattr(service.store, delayed_read, delayed)
        older = asyncio.create_task(window.seek("10", source_id="10"))
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            if newer_action == "seek":
                assert await window.seek("900", source_id="900")
            elif newer_action == "live":
                await window.return_to_live_edge()
            else:
                await window.load_page("backward")
            expected = set(window.views)
            release.set()
            assert await older is False
            assert set(window.views) == expected
            assert "10" not in window.views
        finally:
            release.set()
            await asyncio.gather(older, return_exceptions=True)
            window.close()


async def _tpc_cold_pass(window, monkeypatch, trace):
    """Expose each safe work boundary while keeping hidden preparation below its deadline."""
    from dataclasses import replace
    import hermes_cli.tui.transcript.window as module
    window.policy = replace(window.policy, reconcile_slice_ms=1, reveal_group_ms=60_000)
    kept = next(reversed(window.views))
    for entry in tuple(window.views):
        if entry != kept:
            await window._drop(entry)
    await asyncio.sleep(0)
    ticks = iter(range(10**6))
    monkeypatch.setattr(module, 'time', SimpleNamespace(monotonic=lambda: next(ticks) * .002))
    screen = window.panel.screen
    original_paint, original_layout = screen._compositor_refresh, screen._refresh_layout
    original_end = window._end_paint_slice
    def painted(*args, **kwargs):
        if not window.panel.app._batch_count:
            trace.append(('paint', len(window._group_views)))
        return original_paint(*args, **kwargs)
    def layout(*args, **kwargs):
        trace.append(('scroll' if kwargs.get('scroll') else 'layout', len(window._group_views)))
        return original_layout(*args, **kwargs)
    async def ended(*args, **kwargs):
        if kwargs.get('publish', True):
            trace.append(('slice' if kwargs.get('group') else 'final-reveal', len(window._group_views)))
            screen._repaint_required = True
        return await original_end(*args, **kwargs)
    monkeypatch.setattr(screen, '_compositor_refresh', painted)
    monkeypatch.setattr(screen, '_refresh_layout', layout)
    monkeypatch.setattr(window, '_end_paint_slice', ended)
    await window.reconcile()
    import os
    if directory := os.environ.get('TPC_TRACE_DIR'):
        import json
        from pathlib import Path
        output = Path(directory)
        output.mkdir(parents=True, exist_ok=True)
        (output / 'work-layout-paint.json').write_text(json.dumps(trace) + '\n')


@pytest.mark.asyncio
async def test_tpc_hidden_slices_cannot_starve_pending_paint(monkeypatch):
    """Short hidden slices must give dirty animations actual compositor service."""
    async with WindowApp().run_test(size=(160, 48)) as pilot:
        window, _ = await setup_window(pilot.app, WindowStore(200))
        trace = []
        try:
            await _tpc_cold_pass(window, monkeypatch, trace)
            hidden_paints = [i for i, (kind, hidden) in enumerate(trace) if kind == 'paint' and hidden > 1]
            assert len(hidden_paints) >= 3, trace
            assert not any(kind == 'layout' and hidden > 1 for kind, hidden in trace), trace
            assert pilot.app._batch_count == 0
        finally:
            window.close()


@pytest.mark.asyncio
async def test_tpc_final_reveal_paints_before_pass_end_work(monkeypatch):
    """The final group=False reveal must not accumulate with the final restore before painting."""
    async with WindowApp().run_test(size=(160, 48)) as pilot:
        window, _ = await setup_window(pilot.app, WindowStore(200))
        trace = []
        try:
            await _tpc_cold_pass(window, monkeypatch, trace)
            final = next(i for i, event in enumerate(trace) if event[0] == 'final-reveal' and event[1])
            layouts = [i for i in range(final + 1, len(trace)) if trace[i][0] == 'layout']
            assert len(layouts) >= 2, trace
            assert any(kind == 'paint' for kind, _ in trace[final + 1:layouts[0]]), trace
            assert any(kind == 'paint' for kind, _ in trace[layouts[0] + 1:layouts[1]]), trace
        finally:
            window.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('condition', ['clean', 'outer-batch', 'inactive', 'detached'])
async def test_tpc_noop_checkpoint_cannot_claim_a_paint(monkeypatch, condition):
    """A clean, batched, or inactive screen has no forced paint receipt."""
    async with WindowApp().run_test() as pilot:
        window, _ = await setup_window(pilot.app, WindowStore(20))
        await pilot.pause()
        screen, paints = pilot.app.screen, []
        original = screen._compositor_refresh
        monkeypatch.setattr(screen, '_compositor_refresh', lambda: (paints.append(1), original())[1])
        try:
            with monkeypatch.context() as state:
                state.setattr(screen, '_layout_required', False)
                state.setattr(screen, '_layout_widgets', {})
                state.setattr(screen, '_scroll_required', False)
                state.setattr(screen, '_recompose_required', False)
                state.setattr(screen, '_dirty_widgets', set())
                state.setattr(screen, '_repaint_required', condition != 'clean')
                if condition == 'inactive':
                    state.setattr(type(screen), 'is_current', property(lambda self: False))
                if condition == 'outer-batch':
                    pilot.app._begin_batch()
                count = pilot.app._batch_count
                if condition == 'detached':
                    from textual.dom import NoScreen
                    def detached_screen(self):
                        raise NoScreen('Synthetic detached panel')
                    state.setattr(type(window.panel), 'is_attached', property(lambda self: False))
                    state.setattr(type(window.panel), 'screen', property(detached_screen))
                    async def hold():
                        pass
                    window._begin_paint_slice()
                    try:
                        await window._end_paint_slice(hold, publish=False)
                        assert pilot.app._batch_count == count
                    finally:
                        # A failing regression still releases the one batch opened by this test.
                        if pilot.app._batch_count == count + 1:
                            pilot.app._end_batch()
                window._paint_pending()
                assert paints == []
                assert pilot.app._batch_count == count
                if condition == 'outer-batch':
                    pilot.app._end_batch()
        finally:
            window.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['hidden', 'revealed'])
async def test_tpc_cancelled_checkpoint_releases_only_owned_resources(monkeypatch, stage):
    """Cancelling a pass must not reveal stale groups or leak its batches and read charges."""
    async with WindowApp().run_test(size=(160, 48)) as pilot:
        window, _ = await setup_window(pilot.app, WindowStore(200))
        original = window._end_paint_slice
        cancelled, charged = [], []
        reserve = window.ledger.reserve
        def track(*args, **kwargs):
            value = reserve(*args, **kwargs)
            charged.append(value)
            return value
        async def cancel(*args, **kwargs):
            result = await original(*args, **kwargs)
            if kwargs.get('publish', True) and not cancelled and (
                    bool(window._group_views) if stage == 'hidden' else not kwargs.get('group')):
                cancelled.append(1)
                raise asyncio.CancelledError
            return result
        try:
            trace = []
            monkeypatch.setattr(window.ledger, 'reserve', track)
            monkeypatch.setattr(window, '_end_paint_slice', cancel)
            with pytest.raises(asyncio.CancelledError):
                await _tpc_cold_pass(window, monkeypatch, trace)
            assert cancelled and pilot.app._batch_count == 0
            assert not window._group_views
            assert all(c.released for c in charged if c.owner == 'history-read')
        finally:
            window.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('geometry', ['layout', 'scroll', 'recompose'])
async def test_tpc_pending_geometry_cannot_bypass_compensation(monkeypatch, geometry):
    """Paint-only service must preserve geometry requests until their owner compensates them."""
    async with WindowApp().run_test() as pilot:
        window, _ = await setup_window(pilot.app, WindowStore(20))
        await pilot.pause()
        screen, events = pilot.app.screen, []
        flags = dict(layout='_layout_required', scroll='_scroll_required', recompose='_recompose_required')
        original_layout, original_paint = screen._refresh_layout, screen._compositor_refresh
        def layout(*args, **kwargs):
            events.append('scroll' if kwargs.get('scroll') else 'layout')
            return original_layout(*args, **kwargs)
        def painted(*args, **kwargs):
            events.append('paint')
            return original_paint(*args, **kwargs)
        monkeypatch.setattr(screen, '_refresh_layout', layout)
        monkeypatch.setattr(screen, '_compositor_refresh', painted)
        try:
            with monkeypatch.context() as state:
                for flag in flags.values():
                    state.setattr(screen, flag, False)
                state.setattr(screen, flags[geometry], True)
                state.setattr(screen, '_repaint_required', True)
                window._paint_pending()
                assert getattr(screen, flags[geometry])
                assert events == []
                if geometry != 'recompose':
                    window._reading_anchor = (window.capture_anchor(), lambda: True, window._user_scroll_rows)
                    await window._paint_checkpoint()
                    assert 'layout' in events and 'scroll' in events and 'paint' in events, events
                    assert events.index('scroll') < events.index('paint'), events
        finally:
            window._reading_anchor = None
            window.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('when', ['before', 'after'])
@pytest.mark.parametrize('invalid', ['navigation', 'session', 'service', 'follow', 'user-scroll', 'detach', 'controller'])
async def test_tpc_checkpoint_cannot_restore_invalid_reader_intent(tmp_path, monkeypatch, invalid, when):
    """A cold reveal must not publish after invalidation across its checkpoint yield."""
    from tests.tui.test_transcript_frame_continuity import mounted, _tpc_target
    async with mounted(tmp_path, monkeypatch, size=(80, 24), name=f'tpc-invalid-{invalid}-{when}') as ctx:
        old, locator = await _tpc_target(ctx)
        window, panel, service = ctx.window, ctx.app._output_panel, ctx.service
        entry = locator.entry_id
        original = window._paint_checkpoint
        injected, follows, stale_restores = [], [], []
        restore, follow = window._restore_anchor_position, panel._follow_pinned
        valid_intent = invalid in ('follow', 'user-scroll')
        with monkeypatch.context() as changed:
            def invalidate():
                injected.append(1)
                if invalid == 'navigation':
                    window._begin_navigation()
                elif invalid == 'session':
                    changed.setattr(service.store, 'session_id', 'synthetic-successor')
                elif invalid == 'service':
                    changed.setattr(service, 'generation', service.generation + 1)
                elif invalid == 'follow':
                    changed.setattr(panel, '_follow_generation', panel._follow_generation + 1)
                elif invalid == 'user-scroll':
                    changed.setattr(panel, '_user_scroll_token', object())
                elif invalid == 'detach':
                    changed.setattr(type(panel), 'is_attached', property(lambda self: False))
                else:
                    changed.setattr(panel, 'history_window', object())
            async def checkpoint():
                publication = window._seek_publication
                if publication is not None and not publication.published and not injected:
                    if when == 'before':
                        invalidate()
                    else:
                        asyncio.get_running_loop().call_soon(invalidate)
                return await original()
            def restored(*args, **kwargs):
                if injected and not valid_intent:
                    stale_restores.append(1)
                return restore(*args, **kwargs)
            def followed(*args, **kwargs):
                if injected:
                    follows.append(1)
                return follow(*args, **kwargs)
            changed.setattr(window, '_paint_checkpoint', checkpoint)
            changed.setattr(window, '_restore_anchor_position', restored)
            changed.setattr(panel, '_follow_pinned', followed)
            start = len(ctx.recorder.frames)
            result = await service.reveal(locator)
            assert injected
            assert follows == []
            assert stale_restores == []
            if valid_intent:
                assert result.status == 'revealed'
            else:
                assert result.status != 'revealed'
                assert window.views[entry] is old and old.display
                frames = ctx.recorder.frames[start:]
                assert all(not any(view['entry'] == entry and view['identity'] != id(old) and view['display']
                                   for view in frame['views']) for frame in frames)
                # A queued pass must retain the invalid guard until a successor supplies new intent.
                await window.reconcile()
                assert window.views[entry] is old
            assert ctx.app._batch_count == 0 and not window._group_views
            assert window._seek_publication is None


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', ['capacity', 'read', 'cancel', 'source'])
async def test_tpc_failed_seek_retains_old_viewport_and_focus(tmp_path, monkeypatch, fault):
    """A failed seek must terminate shielded work before another reconcile can publish its target."""
    from hermes_cli.tui.transcript.resources import CapacityError
    app = WindowApp()
    async with app.run_test(size=(80, 24)) as pilot:
        window, service = await setup_window(app, WindowStore(200))
        panel = window.panel
        panel.scroll_to(y=max(0, panel.max_scroll_y - 5), animate=False, immediate=True)
        await pilot.pause()
        original_views = {key: view for key, view in window.views.items() if window._visible(view)}
        original_charges = {key: window.reservations[key] for key in original_views}
        old_anchor = window.capture_anchor(store=False)
        old_fields = (window.cursor, window.direction, window.segment_target, window.selected_descriptor)
        focused = app.focused
        entered, release = asyncio.Event(), asyncio.Event()
        original_admit = window._admit_view
        async def admit(descriptor, *args, **kwargs):
            if descriptor['entry_id'] == '10':
                if fault == 'capacity':
                    raise CapacityError('Synthetic admission refusal')
                if fault == 'cancel':
                    entered.set()
                    await release.wait()
            return await original_admit(descriptor, *args, **kwargs)
        read = service.store.read_segments
        def read_body(entry, *args, **kwargs):
            if entry == '10' and fault == 'read':
                raise RuntimeError('Synthetic source read failure')
            page = read(entry, *args, **kwargs)
            if entry == '10' and fault == 'source':
                for segment in page.records:
                    segment['source_ranges'] = []
            return page
        try:
            with monkeypatch.context() as changed:
                changed.setattr(window, '_admit_view', admit)
                changed.setattr(service.store, 'read_segments', read_body)
                task = asyncio.create_task(window.seek('10', source_id='10'))
                if fault == 'cancel':
                    await asyncio.wait_for(entered.wait(), 5)
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                else:
                    assert not await task
            assert not window._requested_anchor and window._seek_publication is None
            assert window._navigation_guard is None
            assert window.task is None or window.task.done()
            assert old_fields == (window.cursor, window.direction, window.segment_target, window.selected_descriptor)
            assert all(window.views.get(key) is view and view.display for key, view in original_views.items())
            assert all(not charge.released for values in original_charges.values() for charge in values)
            assert app.focused is focused
            assert window.capture_anchor(store=False) == old_anchor
            assert not window._refill_pending
            refills = []
            refill = window._refill_soon
            def tracked_refill(*args, **kwargs):
                refills.append(window.anchor.entry_id if window.anchor else None)
                return refill(*args, **kwargs)
            monkeypatch.setattr(window, '_refill_soon', tracked_refill)
            await window.reconcile()
            assert '10' not in window.views
            assert not window._requested_anchor and not window._group_views
            assert '10' not in refills
        finally:
            release.set()
            window.close()

    from tests.tui.test_transcript_frame_continuity import mounted, _tpc_target
    async with mounted(tmp_path, monkeypatch, size=(80, 24), name='tpc-failed-' + fault) as ctx:
        old, locator = await _tpc_target(ctx)
        window, service = ctx.window, ctx.service
        entry = locator.entry_id
        charges = window.reservations[entry]
        focused = ctx.app.focused
        anchor = window.capture_anchor(store=False)
        fields = {name: getattr(window, name) for name in (
            'cursor', 'direction', 'segment_target', 'selected_descriptor', '_requested_anchor', '_live_request', 'at_live_edge')}
        entered = asyncio.Event()
        admit, read = window._admit_view, service.store.read_segments
        async def fault_admit(descriptor, *args, **kwargs):
            if descriptor['entry_id'] == entry:
                if fault == 'capacity':
                    raise CapacityError('Synthetic source admission refusal')
                if fault == 'cancel':
                    entered.set()
                    await asyncio.Event().wait()
            return await admit(descriptor, *args, **kwargs)
        def fault_read(identity, *args, **kwargs):
            if identity == entry and fault == 'read':
                raise RuntimeError('Synthetic source read failure')
            page = read(identity, *args, **kwargs)
            if identity == entry and fault == 'source':
                for segment in page.records:
                    segment['source_ranges'] = []
            return page
        with monkeypatch.context() as changed:
            changed.setattr(window, '_admit_view', fault_admit)
            changed.setattr(service.store, 'read_segments', fault_read)
            task = asyncio.create_task(service.reveal(locator))
            if fault == 'cancel':
                await asyncio.wait_for(entered.wait(), 5)
                task.cancel()
            result = await task
            assert result.status in ('cancelled', 'unavailable')
        assert window.views[entry] is old and old.display
        assert all(not charge.released for charge in charges)
        assert ctx.app.focused is focused
        assert all(getattr(window, name) == value for name, value in fields.items())
        assert window.capture_anchor(store=False) == anchor
        assert window._seek_publication is None and not window._requested_anchor
        assert window.task is None or window.task.done()
        await window.reconcile()
        assert window.views[entry] is old
        assert window.capture_anchor(store=False) == anchor
