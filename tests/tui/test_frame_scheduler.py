"""Frame B: bounded work must preserve required progress and responsive input."""
import gc
import logging
import threading
from collections import deque
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path

import pytest

from hermes_cli.tui.animation import AnimationClock, FRAME_POLICY
from hermes_cli.tui.animation import _GcWatch, _on_gc, _register_gc_watch


class FakeTime:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class Owner:
    def __init__(self, clock=None, cost=0):
        self.is_mounted = self.display = self.visible = self.is_on_screen = True
        self._settled = False
        self.refreshes = []
        self.clock, self.cost = clock, cost

    def refresh(self, *, layout=False):
        self.refreshes.append(layout)
        if self.clock is not None:
            self.clock.advance(self.cost)


@pytest.mark.parametrize('late_periods', [6.01, 60.01])
@pytest.mark.asyncio
async def test_late_screen_update_cannot_skip_an_extra_paint_period(monkeypatch, late_periods):
    """A late screen wake must serve the next dirty frame without a skipped period."""
    import asyncio
    from types import SimpleNamespace
    from textual.screen import UPDATE_PERIOD
    from textual.timer import Timer
    from hermes_cli.tui.frame_screen import _HermesScreen

    now, ticks = FakeTime(), []
    screen = _HermesScreen()
    monkeypatch.setattr(screen, 'set_interval', lambda interval, callback, **kwargs:
                        Timer(screen, interval, callback=callback, pause=True))
    timer = screen._update_timer
    finished = asyncio.Event()

    async def sleep(delay):
        now.advance(delay)
        if not ticks:
            now.value = late_periods * UPDATE_PERIOD
        elif len(ticks) == 1:
            # A second dirty notification wakes the demand-driven screen timer.
            now.value = max(now.value, (late_periods + .01) * UPDATE_PERIOD)
            timer.resume()
        await asyncio.sleep(0)

    async def tick(**kwargs):
        ticks.append(now())
        timer.pause()
        if len(ticks) == 2:
            finished.set()

    monkeypatch.setattr('textual.timer._time', SimpleNamespace(get_time=now))
    monkeypatch.setattr('textual.timer.sleep', sleep)
    monkeypatch.setattr(timer, '_tick', tick)
    timer.resume()
    task = asyncio.create_task(timer._run())
    try:
        await asyncio.wait_for(finished.wait(), 1)
        await asyncio.sleep(0)
        assert len(ticks) == 2, 'A clean screen must park without replaying timer debt'
        assert ticks[1] - ticks[0] < UPDATE_PERIOD, ticks
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
async def test_thinking_overrun_preserves_label_motion_and_restarts_cheaper_braille():
    """An expensive engine must not freeze both thinking progress signals."""
    from textual.app import App
    from unittest.mock import patch
    from hermes_cli.tui.app import _HermesScreen
    from hermes_cli.tui.widgets.thinking import ThinkingWidget

    now = FakeTime()

    class Host(App):
        def __init__(self):
            super().__init__()
            self._anim_clock = AnimationClock(app=self, clock=now)

        def get_default_screen(self):
            return _HermesScreen()

        def _sync_frame_status(self):
            pass

        def compose(self):
            yield ThinkingWidget()

    app = Host()
    async with app.run_test(size=(160, 42)) as pilot:
        widget = app.query_one(ThinkingWidget)
        widget.activate(engine='aurora_ribbon', effect='shimmer')
        await pilot.pause()
        widget._substate = 'WORKING'
        surface = widget._anim_surface
        label = widget._label_line
        with patch.object(surface, 'tick_anim', side_effect=lambda *a, **kw: now.advance(.005)), \
                patch.object(label, 'tick_label', wraps=label.tick_label) as animate_label:
            now.advance(.1)
            app._anim_clock.frame()
            assert widget._anim_timer.suspended
            now.advance(.1)
            app._anim_clock.frame()
            assert surface._engine_key == 'dna'
            assert not widget._anim_timer.suspended
            assert animate_label.call_count >= 1
        before = surface._frame_tick
        now.advance(.1)
        app._anim_clock.frame()
        assert surface._frame_tick > before
        widget.deactivate()


def _thinking_host(now, *, reduced=False, policy=FRAME_POLICY):
    from textual.app import App
    from hermes_cli.tui.app import _HermesScreen
    from hermes_cli.tui.widgets.thinking import ThinkingWidget

    class Host(App):
        def __init__(self):
            super().__init__()
            self._reduced_motion = reduced
            self._anim_clock = AnimationClock(app=self, clock=now, policy=policy)

        def get_default_screen(self):
            return _HermesScreen()

        def _sync_frame_status(self):
            pass

        def compose(self):
            yield ThinkingWidget()

    return Host()


def _label_is_styled(label):
    from rich.text import Text
    content = label.content
    return isinstance(content, Text) and bool(content.spans)


@pytest.mark.asyncio
async def test_thinking_state_tick_does_not_overwrite_label_effect():
    """A plain label write between effect frames shows as flicker and hides the effect.

    The braille tick uses the whole decoration budget, so the label effect runs
    one frame after the state tick. The label must stay styled on every frame.
    """
    from hermes_cli.tui.widgets.thinking import ThinkingWidget

    # Binary fractions keep the fake clock exact at the budget boundary.
    policy = replace(FRAME_POLICY, hz=32, decoration_seconds=1 / 256)
    now = FakeTime()
    app = _thinking_host(now, policy=policy)
    async with app.run_test(size=(160, 42)) as pilot:
        widget = app.query_one(ThinkingWidget)
        widget.activate(engine='dna', effect='shimmer')
        await pilot.pause()
        widget._last_token_time = 0.0
        surface = widget._anim_surface
        tick_anim = surface.tick_anim

        def full_budget_tick(*args, **kwargs):
            now.advance(policy.decoration_seconds)
            return tick_anim(*args, **kwargs)

        surface.tick_anim = full_budget_tick
        frames = []
        for _ in range(60):
            now.advance(1 / policy.hz)
            app._anim_clock.frame()
            frames.append(_label_is_styled(widget._label_line))
        assert not widget._anim_timer.suspended
        assert all(frames[10:]), frames
        widget.deactivate()


@pytest.mark.asyncio
async def test_thinking_state_tick_writes_label_when_effect_cannot_run():
    """Reduced motion stops the label effect; the user must still see the label text."""
    from hermes_cli.tui.widgets.thinking import ThinkingWidget

    now = FakeTime()
    app = _thinking_host(now, reduced=True)
    async with app.run_test(size=(160, 42)) as pilot:
        widget = app.query_one(ThinkingWidget)
        widget.activate(engine='dna', effect='shimmer')
        await pilot.pause()
        for _ in range(10):
            now.advance(1 / FRAME_POLICY.hz)
            app._anim_clock.frame()
        assert widget._label_timer is None
        assert str(widget._label_line.content) == widget._get_label_text()
        widget.deactivate()


def projection(clock, key, records, seen, cost=0):
    def apply():
        seen.append((key, records.popleft()))
        if cost:
            clock.now.advance(cost)
        return bool(records)
    clock.wake_projection(key, apply)


def test_projection_consumers_share_one_budget():
    """Ingress and archived slices must share limits and preserve local order."""
    now = FakeTime()
    clock = AnimationClock(clock=now)
    seen = []
    projection(clock, 'ingress', deque(range(100)), seen)
    projection(clock, 'archive', deque(range(100)), seen)
    assert seen == []
    clock.frame()
    assert len(seen) == clock.policy.projection_events
    assert [key for key, _ in seen[:4]] == ['ingress', 'archive'] * 2
    assert [n for key, n in seen if key == 'archive'] == list(range(32))
    limited = AnimationClock(clock=now)
    seen = []
    projection(limited, 'ingress', deque(range(100)), seen, cost=.002)
    projection(limited, 'archive', deque(range(100)), seen, cost=.002)
    limited.frame()
    assert len(seen) == 2


def test_status_load_cannot_starve_frame_progress():
    """Required lifecycle work must precede a fair bounded status backlog."""
    now = FakeTime()
    clock = AnimationClock(clock=now)
    seen, lifecycle = [], []
    for n in range(1000):
        clock.subscribe(1, lambda n=n: seen.append(n), kind='status', interval=.01)
    projection(clock, 'error', deque(['storage-error']), lifecycle)
    now.advance(.01)
    clock.frame()
    assert lifecycle == [('error', 'storage-error')]
    assert len(seen) == FRAME_POLICY.status_launches
    for _ in range(16):
        clock.frame()
    assert set(seen) == set(range(1000))
    expensive = AnimationClock(clock=now)
    calls = []
    for n in range(100):
        def status(n=n):
            calls.append(n)
            now.advance(.0005)
        expensive.subscribe(1, status, kind='status', interval=0)
    expensive.frame()
    assert len(calls) == 2


def test_many_animations_cannot_exceed_launch_budget():
    """Aggregate decoration time must stop further callback launches."""
    now = FakeTime()
    clock = AnimationClock(clock=now)
    seen = []
    for n in range(100):
        def animate(n=n):
            seen.append(n)
            now.advance(.001)
        clock.subscribe(1, animate, interval=0)
    clock.frame()
    assert len(seen) == 4
    clock.frame()
    assert seen[:8] == list(range(8))


@pytest.mark.asyncio
async def test_input_progress_survives_animation_load():
    """Mounted input must receive keys while 100 decorative owners compete."""
    from textual.app import App, ComposeResult
    from textual.widgets import Input
    class Host(App):
        def compose(self) -> ComposeResult:
            yield Input(id='input')
        def on_mount(self):
            self.clock = AnimationClock()
            for _ in range(100):
                self.clock.subscribe(1, lambda: None, interval=0)
            self.timer = self.set_interval(1 / FRAME_POLICY.hz, self.clock.frame)
        def on_unmount(self):
            self.timer.stop()
            self.clock.dispose()
    app = Host()
    async with app.run_test() as pilot:
        await pilot.click('#input')
        await pilot.press('a', 'b', 'c')
        assert app.query_one(Input).value == 'abc'


def test_legacy_divisors_preserve_cadence():
    """30 Hz scheduling must preserve existing 15 Hz divisor cadence."""
    clock = AnimationClock(clock=FakeTime())
    seen = []
    clock.subscribe(2, lambda: seen.append(clock._frame))
    for _ in range(12):
        clock.frame()
    assert seen == [4, 8, 12]


def test_late_frame_does_not_replay_ticks():
    """A delayed frame must sample present phase without catch-up callbacks."""
    now = FakeTime()
    clock = AnimationClock(clock=now)
    seen = []
    clock.subscribe(1, lambda: seen.append(clock.elapsed), interval=.1)
    now.advance(10)
    clock.frame()
    assert seen == [10]
    clock.frame()
    assert seen == [10]


def test_overrun_freezes_only_decoration():
    """One overrun must freeze decoration while required content still advances."""
    now = FakeTime()
    clock = AnimationClock(clock=now)
    seen = []
    def slow():
        seen.append('slow')
        now.advance(.005)
    handle = clock.subscribe(1, slow, interval=0)
    clock.frame()
    assert clock._metadata[handle._sub_id].suspended
    projection(clock, 'required', deque(['content', 'error']), seen)
    clock.frame()
    assert seen == ['slow', ('required', 'content'), ('required', 'error')]
    crossing = AnimationClock(clock=now)
    crossing.subscribe(1, lambda: now.advance(.003), interval=0)
    other = crossing.subscribe(1, lambda: now.advance(.002), interval=0)
    crossing.frame()
    assert not crossing._metadata[other._sub_id].suspended


def test_idle_scheduler_stops_recurring_work():
    """Hidden future status and ready projection must retain work until drained."""
    now = FakeTime()
    clock = AnimationClock(clock=now)
    owner = Owner()
    owner.is_on_screen = False
    seen = []
    handle = clock.subscribe(1, lambda: seen.append('status'), owner=owner,
                             kind='status', interval=10)
    assert clock.has_work
    clock.frame()
    assert seen == []
    now.advance(10)
    clock.frame()
    assert seen == ['status']
    handle.stop()
    assert not clock.has_work
    records = deque(range(150))
    projected = []
    projection(clock, 'hidden', records, projected)
    assert projected == [] and clock.has_work
    while clock.has_work:
        before = len(projected)
        clock.frame()
        assert len(projected) - before <= FRAME_POLICY.projection_events
    assert [n for _, n in projected] == list(range(150))
    owner.is_on_screen = True
    clock.mark_dirty(owner)
    assert clock.has_work
    clock.frame()
    assert owner.refreshes == [False] and not clock.has_work


def test_settled_focus_and_error_feedback_bypasses_frame_gate():
    """Feedback exemptions must refresh immediately despite a settled frame owner."""
    from hermes_cli.tui.animation import FrameRefreshMixin
    class Base(Owner):
        def refresh(self, *args, **kwargs):
            self.refreshes.append(kwargs.get('layout', False))
            return self
    class FeedbackOwner(FrameRefreshMixin, Base):
        pass
    clock = AnimationClock(clock=FakeTime())
    owner = FeedbackOwner()
    owner.app = SimpleNamespace(_anim_clock=clock)
    owner._settled = True
    from hermes_cli.tui.services.feedback import ToolHeaderAdapter
    adapter = ToolHeaderAdapter(owner)
    owner.refresh()
    clock.in_callback = True
    adapter.apply(SimpleNamespace(message='synthetic error', tone='err-enter', expires_at=1))
    adapter.restore()
    clock.in_callback = False
    assert owner.refreshes == [False, False, False]
    assert not clock._dirty
    # Existing FeedbackService owns tone exemptions and restoration deadlines;
    # its named regression file remains part of the owner verification pass.


@pytest.mark.asyncio
async def test_dirty_flush_obeys_time_and_launch_limits():
    """Deferred dirty owners must receive fair service with layout flags intact."""
    now = FakeTime()
    clock = AnimationClock(clock=now)
    owners = [Owner() for _ in range(1000)]
    for owner in owners:
        clock.mark_dirty(owner, layout=True)
        clock.mark_dirty(owner)
    clock.frame()
    assert sum(len(o.refreshes) for o in owners) == FRAME_POLICY.dirty_launches
    while clock.has_work:
        clock.frame()
        import asyncio
        await asyncio.sleep(0)
    assert all(o.refreshes == [True] for o in owners)
    timed = AnimationClock(clock=now)
    costly = [Owner(now, .0005) for _ in range(10)]
    for owner in costly:
        timed.mark_dirty(owner, layout=True)
    timed.frame()
    assert sum(len(o.refreshes) for o in costly) == 2
    assert len(timed._dirty) == 8


def test_visibility_changes_restart_idle_scheduler():
    """Reveal must wake a stopped owner and flush its retained dirty entry once."""
    clock = AnimationClock(clock=FakeTime())
    owner = Owner()
    owner.is_on_screen = False
    clock.mark_dirty(owner, layout=True)
    assert not clock.has_work
    clock.frame()
    assert owner.refreshes == []
    owner.is_on_screen = True
    clock.visibility_changed()
    assert clock.has_work
    clock.frame()
    assert owner.refreshes == [True]


def test_offscreen_animations_do_no_frame_work():
    """History size must not increase callback work beyond 20 visible owners."""
    clock = AnimationClock(clock=FakeTime())
    owners, calls = [], []
    for n in range(1000):
        owner = Owner()
        owner.is_on_screen = n < 20
        owners.append(owner)
        clock.subscribe(1, lambda n=n: calls.append(n), owner=owner, interval=0)
    clock.frame()
    assert calls == list(range(20))


def test_dirty_widget_refreshes_once():
    """Content and paint causes must merge into one strongest invalidation."""
    clock = AnimationClock(clock=FakeTime())
    owner = Owner()
    clock.mark_dirty(owner)
    clock.mark_dirty(owner, layout=True)
    clock.mark_dirty(owner)
    clock.frame()
    assert owner.refreshes == [True]


def test_paint_motion_cannot_trigger_layout():
    """Pulse decoration must request paint without geometry work."""
    clock = AnimationClock(clock=FakeTime())
    owner = Owner()
    clock.subscribe(1, lambda: clock.mark_dirty(owner), owner=owner, interval=0)
    clock.frame()
    assert owner.refreshes == [False]


def test_reduced_motion_keeps_static_liveness():
    """Reduced motion must retain required status while suppressing decoration."""
    app = SimpleNamespace(_reduced_motion=True)
    clock = AnimationClock(clock=FakeTime(), app=app)
    seen = []
    clock.subscribe(1, lambda: seen.append('motion'), interval=0)
    clock.subscribe(1, lambda: seen.append('static-live'), kind='status', interval=0)
    clock.frame()
    assert seen == ['static-live']


def test_unmount_releases_all_scheduler_ownership():
    """Unmount and successful session replacement must retire delayed ownership."""
    clock = AnimationClock(clock=FakeTime())
    owner = Owner()
    handle = clock.subscribe(1, lambda: None, owner=owner)
    clock.mark_dirty(owner)
    clock.release_owner(owner)
    assert handle._sub_id not in clock._handles and not clock._dirty
    seen = []
    projection(clock, 'old-session', deque(['stale']), seen)
    clock.invalidate_session()
    clock.frame()
    assert seen == [] and not clock.has_work
    projection(clock, 'same-session', deque(['kept']), seen)
    clock.frame()
    assert seen == [('same-session', 'kept')]


def test_owned_widgets_have_no_private_visual_intervals():
    """Owned production families must not add competing recurring visual timers."""
    import ast
    root = Path(__file__).parents[2] / 'hermes_cli/tui'
    for relative in ('app.py', 'tool_blocks/_streaming.py', 'widgets/thinking.py', 'widgets/nameplate.py'):
        calls = [node for node in ast.walk(ast.parse((root / relative).read_text()))
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                 and node.func.attr == 'set_interval']
        assert len(calls) == (1 if relative == 'app.py' else 0), relative


@pytest.mark.asyncio
async def test_textual_layout_and_modal_notifications_reveal_parked_work():
    """Real scroll and modal notifications must restart an idle app frame timer."""
    from textual.app import App, ComposeResult
    from textual.containers import VerticalScroll
    from textual.widgets import Static
    from hermes_cli.tui.app import HermesApp, _HermesScreen
    class Host(App):
        CSS = 'VerticalScroll { height: 8; } #filler { height: 80; } #owner { height: 2; } #modal { layer: overlay; width: 100%; height: 100%; }'
        _sync_frame_timer = HermesApp._sync_frame_timer
        def __init__(self):
            super().__init__()
            self._anim_clock_h = None
            self._modal_stack = []
            self._anim_clock = AnimationClock(app=self, on_work_changed=self._sync_frame_timer)
        def get_default_screen(self):
            return _HermesScreen()
        def _sync_frame_status(self):
            pass
        def compose(self) -> ComposeResult:
            with VerticalScroll(id='scroll'):
                yield Static('filler', id='filler')
                yield Static('owner', id='owner')
        def on_unmount(self):
            if self._anim_clock_h is not None:
                self._anim_clock_h.stop()
            self._anim_clock.dispose()
    app = Host()
    async with app.run_test(size=(80, 20)) as pilot:
        owner = app.query_one('#owner')
        clock = app._anim_clock
        calls = []
        handle = clock.subscribe(1, lambda: calls.append('animation'), owner=owner, interval=.01)
        clock.mark_dirty(owner, layout=True)
        assert not clock.owner_visible(owner)
        assert app._anim_clock_h is None
        app.query_one('#scroll').scroll_end(animate=False)
        await pilot.pause(.1)
        assert clock.owner_visible(owner) and calls
        assert id(owner) not in clock._dirty
        modal = Static('modal', id='modal')
        await app.mount(modal)
        await pilot.pause()
        app._modal_stack.append(modal)
        clock.visibility_changed()
        assert not clock.owner_visible(owner)
        assert app._anim_clock_h is None
        clock.mark_dirty(owner, layout=True)
        app._modal_stack.remove(modal)
        await modal.remove()
        clock.visibility_changed()
        await pilot.pause(.1)
        assert id(owner) not in clock._dirty
        handle.stop()
        assert app._anim_clock_h is None


@pytest.mark.asyncio
async def test_session_invalidation_releases_awaiting_display_without_stale_apply():
    """Session replacement must release waiting readers and discard their old result."""
    import asyncio
    clock = AnimationClock(clock=FakeTime())
    seen = []
    task = asyncio.create_task(clock.apply_projection(lambda: seen.append('stale')))
    await asyncio.sleep(0)
    clock.invalidate_session()
    await task
    assert seen == [] and not clock.has_work


@pytest.fixture
def archive_app(tmp_path):
    """Scheduler app checks need the same archive startup as production."""
    from tests.tui.test_transcript_rollout import make_app
    from tests.tui.test_transcript_store import make_store
    db, store = make_store(tmp_path)
    yield make_app(db, store.session_id)
    db.close()


@pytest.mark.asyncio
async def test_app_status_subscriptions_follow_active_state(archive_app):
    """App status must retain the shared timer while the FPS display needs updates."""
    from tests.tui.test_transcript_rollout import ready
    app = archive_app
    async with app.run_test(size=(120, 40)) as pilot:
        await ready(app)
        app.fps_hud_visible = True
        await pilot.pause(.1)
        assert len(app._frame_status_handles) == 4
        assert app._anim_clock_h is not None
        app.fps_hud_visible = False
        await pilot.pause(.1)
        assert app._frame_status_handles == []
        assert all(meta.kind != 'status' for meta in app._anim_clock._metadata.values())


@pytest.mark.asyncio
async def test_reduced_motion_preserves_thinking_elapsed_without_engine_frames(archive_app):
    """Thinking elapsed state and static liveness must continue after decoration stops."""
    import time
    from tests.tui.test_transcript_rollout import ready
    from hermes_cli.tui.widgets.thinking import ThinkingWidget, ThinkingMode
    app = archive_app
    async with app.run_test(size=(120, 40)) as pilot:
        await ready(app)
        app.motion.set_reduced_motion(True)
        widget = app.query_one(ThinkingWidget)
        widget.activate(mode=ThinkingMode.COMPACT)
        await pilot.pause(.1)
        widget._substate = 'WORKING'
        widget._activate_time = time.monotonic() - 35
        surface = widget._anim_surface
        before = surface._frame_tick if surface is not None else None
        await pilot.pause(.25)
        assert widget._substate == 'LONG_WAIT'
        assert widget._label_line is not None
        assert 'Thinking deeply' in widget._label_line.render().plain
        if surface is not None:
            assert surface._frame_tick == before
        widget.deactivate()


_GC_INFO = {'generation': 2, 'collected': 0, 'uncollectable': 0}


class _CollectionCosts:
    """Turn off automatic collection; each explicit collection costs 0.05 s of fake time."""

    def __init__(self, now):
        self.now = now

    def __enter__(self):
        self.was = gc.isenabled()
        gc.disable()

        def hook(phase, info):
            if phase == 'start':
                self.now.advance(.05)
        # Appended after _on_gc, so the watch reads the time before the collection's cost.
        self.hook = hook
        gc.callbacks.append(hook)
        return self

    def __exit__(self, *exc):
        if self.was:
            gc.enable()
        if self.hook in gc.callbacks:
            gc.callbacks.remove(self.hook)
        _GcWatch.clock = None
        _GcWatch.depth = 0
        _GcWatch.running = None
        _GcWatch.spans.clear()


def _suspended(clock, handle):
    meta = clock._metadata[handle._sub_id]
    return meta.suspended and not meta.eligible


def _running(clock, handle):
    meta = clock._metadata[handle._sub_id]
    return not meta.suspended and meta.eligible


def test_decoration_overrun_excludes_garbage_collection(caplog):
    """Collection overlapping a decoration callback is not charged as its overrun."""
    now, seen = FakeTime(), []
    with caplog.at_level(logging.WARNING, logger='hermes_cli.tui.animation'), _CollectionCosts(now):
        clock = AnimationClock(clock=now)
        def within():
            seen.append(1)
            now.advance(.001)
            gc.collect()
        handle = clock.subscribe(1, within, interval=0)
        clock.frame()
        assert seen == [1] and _running(clock, handle)

        clock = AnimationClock(clock=now)
        def over():
            seen.append(2)
            now.advance(.005)
            gc.collect()
        handle = clock.subscribe(1, over, interval=0)
        clock.frame()
        assert seen[-1] == 2 and _suspended(clock, handle)
        assert '5.000 ms' in caplog.text
        assert _GcWatch.clock is None and _GcWatch.depth == 0 and _GcWatch.spans == []

        clock = AnimationClock(clock=now)
        def other_thread():
            seen.append(4)
            now.advance(.001)
            worker = threading.Thread(target=gc.collect)
            worker.start()
            worker.join()
        handle = clock.subscribe(1, other_thread, interval=0)
        clock.frame()
        assert seen[-1] == 4 and _running(clock, handle)

        _on_gc('start', _GC_INFO)  # a collection that began before the call
        clock = AnimationClock(clock=now)
        def tail_then_over():
            seen.append(5)
            now.advance(.05)
            _on_gc('stop', _GC_INFO)
            now.advance(.005)
        handle = clock.subscribe(1, tail_then_over, interval=0)
        clock.frame()
        assert seen[-1] == 5 and _suspended(clock, handle)
        assert _GcWatch.running is None

        clock = AnimationClock(clock=now)
        def still_running():
            seen.append(6)
            now.advance(.001)
            _on_gc('start', _GC_INFO)
            now.advance(.05)
        handle = clock.subscribe(1, still_running, interval=0)
        clock.frame()
        assert seen[-1] == 6 and _running(clock, handle)
        _GcWatch.running = None


def test_nested_invoke_excludes_inner_collection():
    """A nested frame on the same time source excludes the collection in both calls."""
    now, seen = FakeTime(), []
    with _CollectionCosts(now):
        outer, inner = AnimationClock(clock=now), AnimationClock(clock=now)
        def inner_cb():
            seen.append('b')
            now.advance(.001)
            gc.collect()
        def outer_cb():
            seen.append('a')
            now.advance(.001)
            inner.frame()
        inner_handle = inner.subscribe(1, inner_cb, interval=0)
        outer_handle = outer.subscribe(1, outer_cb, interval=0)
        outer.frame()
        assert seen == ['a', 'b']
        assert _running(outer, outer_handle) and _running(inner, inner_handle)
        assert _GcWatch.clock is None

        other = FakeTime()
        outer, foreign = AnimationClock(clock=now), AnimationClock(clock=other)
        def foreign_cb():
            seen.append('c')
            other.advance(.005)
            gc.collect()
        def outer_cb2():
            seen.append('a2')
            now.advance(.001)
            foreign.frame()
        foreign_handle = foreign.subscribe(1, foreign_cb, interval=0)
        outer_handle = outer.subscribe(1, outer_cb2, interval=0)
        other.value = now.value
        outer.frame()
        assert seen[-2:] == ['a2', 'c']
        assert _suspended(foreign, foreign_handle) and _running(outer, outer_handle)


def test_gc_stop_without_start_is_not_counted():
    """A stop with no recorded start adds no span; registration keeps one watch."""
    now = FakeTime()
    with _CollectionCosts(now):
        now.advance(1.0)
        try:
            _GcWatch.clock = now
            _GcWatch.running = None
            _GcWatch.spans = []
            _on_gc('stop', _GC_INFO)
            assert _GcWatch.spans == []
        finally:
            _GcWatch.clock = None
        _register_gc_watch()
        _register_gc_watch()
        watches = [cb for cb in gc.callbacks
                   if getattr(cb, '__module__', None) == 'hermes_cli.tui.animation'
                   and getattr(cb, '__name__', None) == '_on_gc']
        assert len(watches) == 1
