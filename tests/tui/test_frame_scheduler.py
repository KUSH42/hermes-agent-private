"""Frame B: bounded work must preserve required progress and responsive input."""
from collections import deque
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path

import pytest

from hermes_cli.tui.animation import AnimationClock, FRAME_POLICY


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


@pytest.mark.asyncio
async def test_app_status_subscriptions_follow_active_state():
    """App status must retain the shared timer while the FPS display needs updates."""
    from hermes_cli.tui.app import HermesApp
    app = HermesApp(cli=None)
    app._svc_transcript.enabled = False
    app._svc_transcript.ready = True
    async with app.run_test(size=(120, 40)) as pilot:
        app.fps_hud_visible = True
        await pilot.pause(.1)
        assert len(app._frame_status_handles) == 4
        assert app._anim_clock_h is not None
        app.fps_hud_visible = False
        await pilot.pause(.1)
        assert app._frame_status_handles == []
        assert all(meta.kind != 'status' for meta in app._anim_clock._metadata.values())


@pytest.mark.asyncio
async def test_reduced_motion_preserves_thinking_elapsed_without_engine_frames():
    """Thinking elapsed state and static liveness must continue after decoration stops."""
    import time
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.widgets.thinking import ThinkingWidget, ThinkingMode
    app = HermesApp(cli=None)
    app._svc_transcript.enabled = False
    app._svc_transcript.ready = True
    async with app.run_test(size=(120, 40)) as pilot:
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
