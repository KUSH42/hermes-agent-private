"""Frame B deterministic load: content correctness is independent of motion."""
from collections import deque
from types import SimpleNamespace
import asyncio

import pytest

from hermes_cli.tui.animation import AnimationClock, FRAME_POLICY
from hermes_cli.tui.perf import (
    FRAME_METRIC_KEYS, PerfRegistry, frame_metric_snapshot,
    record_frame_metric, summarize_frame_metrics, _frame_registry,
)
from tests.tui.test_frame_scheduler import FakeTime, Owner, projection


def run_load(*, reduced=False, burst=False):
    """100 calls, 20 animated owners, 1,000 settled owners, 698 exact chunks."""
    now = FakeTime()
    clock = AnimationClock(clock=now)
    seen, frames = [], []
    owners = [Owner() for _ in range(1020)]
    for n, owner in enumerate(owners):
        owner._settled = n >= 20
        clock.subscribe(1, lambda n=n: frames.append(n), owner=owner, interval=1 / 30)
    if reduced:
        clock.app = SimpleNamespace(_reduced_motion=True)
        # Existing owners are settled or already resolved by layout notifications.
        for meta in clock._metadata.values():
            meta.eligible = False
    records = deque()
    chunks = [[] for _ in range(100)]
    phases = [[] for _ in range(100)]
    def apply():
        kind, call, payload = records.popleft()
        if kind == 'args':
            chunks[call].append(payload)
        else:
            phases[call].append(kind)
        seen.append((kind, call, payload))
        return bool(records)
    events = [('generated', n, '') for n in range(100)]
    events += [('args', n % 100, f'chunk-{n:04d};') for n in range(698)]
    events += [('started', n, '') for n in range(100)]
    events += [('completed', n, '') for n in range(100)]
    for event in events:
        records.append(event)
        clock.wake_projection('load', apply)
        if not burst:
            now.advance(19.18 / len(events))
            before = len(seen)
            clock.frame()
            assert len(seen) - before <= FRAME_POLICY.projection_events
    while records:
        now.advance(1 / FRAME_POLICY.hz)
        before = len(seen)
        clock.frame()
        assert len(seen) - before <= FRAME_POLICY.projection_events
    clock.dispose()
    return chunks, phases, seen, frames


def test_load_preserves_arguments_and_phase_order():
    """The full paced fixture must preserve exact arguments and lifecycle order."""
    chunks, phases, _, _ = run_load()
    for n in range(100):
        assert ''.join(chunks[n]) == ''.join(f'chunk-{i:04d};' for i in range(n, 698, 100))
        assert phases[n] == ['generated', 'started', 'completed']


def test_history_size_does_not_multiply_active_frames():
    """1,000 settled historical owners must add zero animation callbacks."""
    _, _, _, frames = run_load()
    assert set(frames) == set(range(20))
    counts = [frames.count(n) for n in range(20)]
    assert len(set(counts)) == 1


@pytest.mark.asyncio
async def test_metrics_include_composition_cost():
    """Deferred Textual composition must be measured separately from callbacks."""
    from textual.app import App, ComposeResult
    from textual.widgets import Static
    from hermes_cli.tui.app import _HermesScreen
    class Host(App):
        def get_default_screen(self):
            return _HermesScreen()
        def _sync_frame_status(self):
            pass
        def compose(self) -> ComposeResult:
            yield Static('synthetic')
    _frame_registry.clear()
    app = Host()
    async with app.run_test() as pilot:
        app.query_one(Static).update('synthetic replacement')
        await pilot.pause()
        assert _frame_registry.samples('compositor_ms')
        assert all(value >= 0 for value in _frame_registry.samples('compositor_ms'))
        assert not _frame_registry.samples('decoration_ms')


@pytest.mark.asyncio
async def test_metrics_cannot_retain_source_payloads():
    """Metrics must retain fixed numeric keys and bounded samples for any load."""
    _frame_registry.clear()
    for _ in range(1000):
        for key in FRAME_METRIC_KEYS:
            record_frame_metric(key, 1)
    assert set(_frame_registry.all_labels()) == FRAME_METRIC_KEYS
    assert all(len(_frame_registry.samples(key)) == PerfRegistry._MAX_SAMPLES for key in FRAME_METRIC_KEYS)
    result = await asyncio.to_thread(summarize_frame_metrics, frame_metric_snapshot())
    assert set(result) == FRAME_METRIC_KEYS
    assert all(isinstance(value, (int, float)) for stats in result.values() for value in stats.values())
    with pytest.raises(ValueError):
        record_frame_metric('synthetic source payload', 1)
    with pytest.raises(ValueError):
        record_frame_metric('projection_ms', 'synthetic source payload')


def test_burst_queue_remains_bounded():
    """An unslept provider burst must obey A's admission and preview capacity."""
    from tests.tui.test_stream_ingress import make_live, wait_worker, callback, finish
    app, history, ingress = make_live()
    clock = app._anim_clock = AnimationClock(clock=FakeTime())
    seen = []
    ingress.deliver(callback('open_tool_generation', seen), 0, 'synthetic-tool')
    for n in range(698):
        ingress.deliver(callback('append_generation_args_delta', seen), 0, 'synthetic-tool', f'{n};', f'{n};')
    exact = {'text': ''.join(f'{n};' for n in range(698))}
    ingress.deliver(callback('start_tool_call', seen), 'synthetic-call', 'synthetic-tool', exact, 0)
    wait_worker(ingress)
    assert ingress.retained <= history.policy.stream_ingress_events
    assert history.ledger.payload_bytes <= history.policy.resident_payload_bytes
    app._event_loop.run()
    assert seen == []
    while clock.has_work:
        clock.frame()
    assert next(row for row in seen if row[0] == 'start_tool_call')[1][2] == exact
    assert history.ledger.payload_bytes == 0
    finish(ingress)
    assert run_load(burst=True)[:3] == run_load()[:3]


def test_reduced_motion_uses_same_content_pipeline():
    """Motion preference must not change arguments, phases, or content order."""
    full = run_load()
    reduced = run_load(reduced=True)
    assert full[:3] == reduced[:3]
    assert full[3] and reduced[3] == []


@pytest.mark.asyncio
async def test_committed_window_preparation_joins_frame_budget():
    """Archive body preparation must use the same owner before independent mounts."""
    from hermes_cli.tui.app import _HermesScreen
    from hermes_cli.tui.transcript.window import TranscriptWindowController
    from hermes_cli.tui.transcript.resources import ResidentLedger
    from tests.tui.test_transcript_window import WindowApp, WindowPanel, WindowStore
    class Host(WindowApp):
        def __init__(self):
            super().__init__()
            self._anim_clock = AnimationClock(app=self)
        def get_default_screen(self):
            return _HermesScreen()
        def _sync_frame_status(self):
            pass
        def on_mount(self):
            self._timer = self.set_interval(1 / FRAME_POLICY.hz, self._anim_clock.frame)
        def on_unmount(self):
            self._timer.stop()
            self._anim_clock.dispose()
    app = Host()
    async with app.run_test() as pilot:
        store = WindowStore(100)
        service = SimpleNamespace(app=app, store=store, ledger=ResidentLedger(store.policy), generation=1)
        window = TranscriptWindowController(app.query_one(WindowPanel), service)
        app.query_one(WindowPanel).history_window = window
        await window.start()
        await asyncio.wait_for(window.task, 3)
        assert window.views and app._anim_clock._frame > 0
        assert not app._anim_clock._projection
        window.close()
        assert service.ledger.payload_bytes == 0


@pytest.mark.asyncio
async def test_retired_source_read_cannot_publish_into_new_session():
    """A delayed archive read must not advance the new session's display cursor."""
    import threading
    from hermes_cli.tui.services.transcript import TranscriptService
    from hermes_cli.tui.transcript.store import Page
    started, release = threading.Event(), threading.Event()
    def old_read(*args):
        started.set()
        assert release.wait(3)
        return Page(records=({'text': 'synthetic old'},), cursor=13)
    def new_read(*args):
        return Page(records=({'text': 'synthetic new'},), cursor=17)
    service = TranscriptService.__new__(TranscriptService)
    service.app = SimpleNamespace(_output_panel=SimpleNamespace(history_window=None))
    service.closed = False
    service.generation = 1
    service.store = SimpleNamespace(session_id='synthetic-old', read_source=old_read,
                                   policy=SimpleNamespace(read_page_bytes=1024))
    service._display_sources = deque(['old-source'])
    service._display_source = None
    service._display_cursor = 0
    service._display_sealed = {}
    service._display_condition = threading.Condition()
    task = asyncio.create_task(service.next_display())
    assert await asyncio.to_thread(started.wait, 3)
    service.generation = 2
    service.store = SimpleNamespace(session_id='synthetic-new', read_source=new_read,
                                   policy=SimpleNamespace(read_page_bytes=1024))
    service._display_sources = deque(['new-source'])
    service._display_source = None
    service._display_cursor = 0
    release.set()
    assert await asyncio.wait_for(task, 3) == 'synthetic new'
    assert service._display_cursor == 17
