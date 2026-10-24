"""C1a contracts keep optional computation off the UI and preserve command order."""
from dataclasses import replace
from types import SimpleNamespace
import sys
import threading
import time
from unittest.mock import Mock

import pytest

from hermes_cli.tui.animation_workers import (
    AnimationWorkerController, Command, CommandQueue, ENGINE_ADAPTERS,
    EngineAdapter, PARAM_FIELDS, SNAPSHOT_FIELDS, WORKER_POLICY, WorkerEngine,
)
from hermes_cli.tui.anim_engines import AnimParams, ENGINES


class CountingEngine:
    def __init__(self):
        self.times = []

    def next_frame(self, params):
        self.times.append(params.t)
        import multiprocessing
        if multiprocessing.current_process().name != 'MainProcess':
            assert not any(name == 'hermes_cli.tui.app' or name == 'hermes_cli.tui.widgets'
                           or name.startswith('hermes_cli.tui.widgets.') for name in sys.modules)
        return chr(0x2800 + len(self.times))


class SlowEngine(CountingEngine):
    def next_frame(self, params):
        time.sleep(0.3)
        return super().next_frame(params)


class FailureEngine:
    def next_frame(self, params):
        exec(compile("raise RuntimeError('synthetic failure')",
                     "API_KEY=synthetic-worker-value", "exec"))


ADAPTERS = {'fake': EngineAdapter(True, True, CountingEngine)}


def snapshot(**changes):
    values = dict(engine_key='fake', trail_decay=0.0, color='#abcdef',
                  color_b='#123456', multi_colors=(), gradient=False, hue_shift_speed=0.0)
    values.update(changes)
    return tuple((key, values[key]) for key in SNAPSHOT_FIELDS)


def sample(owner, tick=1, t=0.0, **changes):
    values = dict(vars(AnimParams(20, 12, t=t, dt=0.1)))
    values.update(changes.pop('params', {}))
    return replace(owner.command, kind='sample', snapshot=(),
                   params=tuple((key, values[key]) for key in PARAM_FIELDS), tick=tick,
                   render_t=values['t'] + values['dt'], **changes)


class FrozenController(AnimationWorkerController):
    """Leave transport queued so tests can inspect replacement and binding."""
    def request_spawn(self, slot):
        self.states[slot] = 'pending'


def overlay(monkeypatch, controller=None, **cfg_values):
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay, DrawbrailleOverlayCfg
    from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
    from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer
    controller = controller or FrozenController(adapters=ADAPTERS)
    app = SimpleNamespace(animation_workers=lambda: controller, _anim_clock=Mock(), motion=None)
    monkeypatch.setattr(DrawbrailleOverlay, 'app', property(lambda self: app))
    monkeypatch.setattr('hermes_cli.tui.animation_workers.ENGINE_ADAPTERS', ADAPTERS)
    widget = DrawbrailleOverlay()
    widget._cfg = DrawbrailleOverlayCfg(enabled=True, animation='fake', **cfg_values)
    widget._orchestrator = AnimOrchestrator(widget)
    widget._renderer = DrawbrailleRenderer()
    widget._anim_params = AnimParams(20, 12, dt=0.1)
    widget._visibility_state = 'active'
    widget._classes.add('-visible')
    widget._start_anim()
    return widget, app, controller


def wait_for(predicate):
    deadline = time.monotonic() + 8
    while not predicate():
        assert time.monotonic() < deadline, 'controller did not become ready'
        time.sleep(0.01)


def stop(controller):
    controller.close()
    if controller.thread:
        controller.thread.join(8)
        assert not controller.thread.is_alive()


def test_command_slots_keep_release_always_queueable(monkeypatch):
    controller = FrozenController(adapters=ADAPTERS)
    owner = controller.create(snapshot())
    queue = controller.queues[owner.process]
    while len(queue.items) < WORKER_POLICY.command_slots:
        assert queue.put(sample(owner))
    assert not queue.put(replace(owner.command, kind='update'))
    assert queue.put(replace(owner.command, kind='release', snapshot=()))
    assert queue.put(Command('stop'))
    assert Command('stop').to_wire() == {'kind':'stop'}
    with pytest.raises(ValueError):
        Command.from_wire({'kind':'stop', 'owner_id':owner.command.owner_id})
    with pytest.raises(ValueError):
        sample(owner, params={'heat':'invalid'}).validate()
    assert set(replace(owner.command, kind='release', snapshot=()).to_wire()) == {
        'kind', 'owner_id', 'session_id', 'session_generation', 'owner_generation', 'config_revision'}
    assert WORKER_POLICY.reserved_slots == WORKER_POLICY.owner_limit + 1
    widget, _, controller = overlay(monkeypatch, controller)
    queue = controller.queues[widget._worker_owner.process]
    while len(queue.items) < WORKER_POLICY.command_slots:
        queue.put(sample(widget._worker_owner))
    widget._tick()
    assert widget._worker_owner is None and widget._engine_failure_count == 0
    assert len(controller.owners) >= 1  # releases remain counted until acknowledged


def test_spawn_failure_moves_owner_to_static_uncounted(monkeypatch):
    controller = AnimationWorkerController(adapters=ADAPTERS)
    context = controller.context
    class Context:
        attempts = 0
        def Pipe(self):
            return context.Pipe()
        def Process(self, **kwargs):
            self.attempts += 1
            if self.attempts == 1:
                return SimpleNamespace(start=Mock(side_effect=OSError('synthetic spawn failure')))
            return context.Process(**kwargs)
    controller.context = Context()
    try:
        widget, _, _ = overlay(monkeypatch, controller)
        owner = widget._worker_owner
        wait_for(lambda: controller.states[owner.process] == 'dead')
        widget._tick()
        assert widget._worker_owner is None and widget._engine_failure_count == 0
        second = controller.create(snapshot())
        assert second.process == 1 and controller.states[0] == 'dead'
        wait_for(lambda: controller.states[1] == 'live')
        assert controller.context.attempts == WORKER_POLICY.process_count
    finally:
        stop(controller)


def test_slow_engine_cannot_block_ui_or_reader():
    controller = AnimationWorkerController(adapters={'fake': EngineAdapter(True, True, SlowEngine)})
    try:
        owner = controller.create(snapshot())
        controller.submit(owner, sample(owner))
        wait_for(lambda: bool(controller.begins))
        from tests.tui.test_stream_ingress import make_live, callback, wait_worker, finish
        _, history, ingress = make_live()
        try:
            seen = []
            before = time.monotonic()
            for index in range(20):
                assert ingress.deliver(callback('append_reasoning', seen), str(index)).accepted
                assert controller.submit(owner, sample(owner, tick=index + 2))
            assert time.monotonic() - before < 0.2
            wait_worker(ingress)
            assert ingress.retained == 20
        finally:
            finish(ingress)
    finally:
        stop(controller)


def test_many_engines_keep_pool_and_slots_bounded(monkeypatch):
    controller = FrozenController(adapters=ADAPTERS)
    owners = [controller.create(snapshot()) for _ in range(100)]
    assert sum(owner is not None for owner in owners) == WORKER_POLICY.owner_limit
    assert set(owner.process for owner in owners if owner) == {0, 1}
    widget, _, _ = overlay(monkeypatch, controller)
    assert widget._worker_owner is None
    widget._completion_burst_frames = 1
    widget._burst_counter = 1
    widget._renderer.start_fade_out(replace(widget._cfg, fade_out_frames=1))
    widget._do_hide = Mock()
    widget._update_heat_and_burst = Mock(return_value=False)
    controller.read = Mock(side_effect=AssertionError('static must not read slots'))
    controller.submit = Mock(side_effect=AssertionError('static must not send commands'))
    widget._tick()
    widget._update_heat_and_burst.assert_called_once()
    widget._do_hide.assert_called_once()
    assert widget._anim_params.t == pytest.approx(0.1) and widget._worker_tick == 0


def test_pending_sample_replacement_cannot_reorder_config():
    controller = FrozenController(adapters=ADAPTERS)
    owner = controller.create(snapshot())
    queue = controller.queues[0]
    assert queue.pop().kind == 'create'
    s1 = sample(owner)
    update = replace(owner.command, kind='update', config_revision=1, snapshot=snapshot(color='#fedcba'))
    s2 = sample(owner, tick=2, config_revision=1)
    for command in (s1, update, s2):
        assert controller.submit(owner, command)
    assert list(queue.items)[0] is None
    assert [queue.pop(), queue.pop()] == [update, s2]
    u1 = replace(update, config_revision=2)
    u2 = replace(update, config_revision=3, snapshot=snapshot(color='#fedcba', gradient=True))
    queue.put(u1)
    queue.put(u2)
    assert queue.pop() == u2
    other = replace(u1, owner_id=owner.command.owner_id + 1)
    for command in (u1, other, u2):
        queue.put(command)
    assert [queue.pop(), queue.pop()] == [u2, other]
    for command in (u1, s1, u2):
        queue.put(command)
    assert [queue.pop(), queue.pop(), queue.pop()] == [u1, s1, u2]
    engine = WorkerEngine(owner.command, ADAPTERS)
    engine.configure(u1)
    assert engine.sample(s1).rows[0][0][1] == '#fedcba'
    engine.configure(u2)
    assert engine.snapshot['gradient'] and engine.snapshot['color'] == '#fedcba'


def test_stateful_engine_has_one_mutation_owner():
    controller = AnimationWorkerController(adapters=ADAPTERS)
    try:
        owner = controller.create(snapshot())
        assert controller.submit(owner, sample(owner))
        wait_for(lambda: owner.command.owner_id in controller.results)
        state, result = controller.read(owner)
        assert state == 'live' and not result.failure
        assert result.rows[0][0][0] == chr(0x2801)
        assert controller.submit(owner, sample(owner, tick=2, t=0.1))
        wait_for(lambda: owner.command.owner_id in controller.results)
        assert controller.read(owner)[1].rows[0][0][0] == chr(0x2802)
    finally:
        stop(controller)


def test_stateful_catchup_cannot_create_frame_storm():
    controller = FrozenController(adapters=ADAPTERS)
    owner = controller.create(snapshot())
    engine = WorkerEngine(owner.command, ADAPTERS)
    engine.sample(sample(owner, tick=100, t=10.0))
    assert engine.orchestrator._current_engine_instance.times == [10.0]
    engine.sample(sample(owner, tick=200, t=20.0))
    assert engine.orchestrator._current_engine_instance.times[1:] == pytest.approx([19.7, 19.8, 19.9, 20])
    assert engine.last_tick == 200
    engine.configure(replace(owner.command, kind='update'))
    assert engine.last_tick == 200
    for tick in range(1, WORKER_POLICY.command_slots):
        controller.submit(owner, sample(owner, tick=tick))
    items = list(controller.queues[0].items)
    assert sum(item is not None and item.kind == 'sample' for item in items) == 1
    assert len(items) <= WORKER_POLICY.command_slots
    invalid = sample(owner, tick=WORKER_POLICY.command_slots, params={'dt':0})
    assert not controller.submit(owner, invalid) and owner.released


def test_spawn_never_runs_on_ui_thread():
    controller = AnimationWorkerController(adapters=ADAPTERS)
    records = []
    assert controller.thread is None and controller.states == ['unattempted'] * WORKER_POLICY.process_count
    from hermes_cli.tui.app import HermesApp
    app = SimpleNamespace()
    lazy = HermesApp.animation_workers(app)
    assert HermesApp.animation_workers(app) is lazy and lazy.thread is None
    lazy.close()
    context = controller.context
    class Context:
        def Pipe(self):
            records.append(threading.current_thread().name)
            return context.Pipe()
        def Process(self, **kwargs):
            records.append(threading.current_thread().name)
            return context.Process(**kwargs)
    controller.context = Context()
    try:
        owner = controller.create(snapshot())
        controller.submit(owner, sample(owner))
        wait_for(lambda: bool(controller.results))
        assert records and set(records) == {'animation-controller'}
    finally:
        stop(controller)


def test_ineligible_overlay_stays_synchronous(monkeypatch):
    assert set(ENGINE_ADAPTERS) == set(ENGINES)
    assert all(adapter.factory is ENGINES[key] for key, adapter in ENGINE_ADAPTERS.items())
    widget, app, controller = overlay(monkeypatch)
    for changes in ({'carousel':True}, {'layer_b':'dna'}, {'animation':'sdf_morph'}, {'animation':'unknown'}):
        widget._stop_anim()
        widget._cfg = replace(replace(widget._cfg, carousel=False, layer_b='', animation='fake'), **changes)
        widget._start_anim()
        assert not widget._worker_mode and widget._worker_owner is None
        widget._orchestrator.get_engine = Mock(return_value=Mock(next_frame=Mock(return_value='frame')))
        widget._orchestrator.apply_external_trail = Mock(side_effect=lambda frame, *args: frame)
        widget.update = Mock()
        widget._tick()
        widget._orchestrator.get_engine.assert_called_once()
        widget.update.assert_called_once()


def test_eligibility_redecided_when_config_changes_while_shown(monkeypatch):
    widget, _, controller = overlay(monkeypatch)
    first = widget._worker_owner
    for changes in ({'carousel':True}, {'layer_b':'dna'}):
        first = widget._worker_owner
        widget._cfg = replace(widget._cfg, **changes)
        widget._tick()
        assert not widget._worker_mode and first.released
        widget._cfg = replace(widget._cfg, carousel=False, layer_b='')
        widget._tick()
        assert widget._worker_mode and widget._worker_owner is not None
    next_owner = widget._worker_owner
    ADAPTERS['other'] = EngineAdapter(True, False, CountingEngine)
    try:
        widget._cfg = replace(widget._cfg, animation='other')
        widget._tick()
        assert widget._worker_owner is next_owner and widget._worker_revision == 1
        widget._release_worker_owner()
        widget._cfg = replace(widget._cfg, animation='fake')
        widget._tick()
        assert widget._worker_owner is not None and widget._worker_owner is not next_owner
    finally:
        ADAPTERS.pop('other')


def test_ambient_transition_keeps_sampling_cfg_animation_engine(monkeypatch):
    widget, _, controller = overlay(monkeypatch, ambient_enabled=True)
    widget._orchestrator.set_ambient_engine = Mock(side_effect=AssertionError('UI cannot create engine'))
    widget._transition_to_ambient()
    widget._tick()
    assert widget._worker_sent_snapshot[0] == ('engine_key', 'fake')
    assert not widget._orchestrator._carousel_engines
    assert widget._orchestrator._current_engine_instance is None


def test_no_clock_fallback_uses_same_tick_path(monkeypatch):
    widget, app, _ = overlay(monkeypatch)
    widget._stop_anim()
    app._anim_clock = None
    widget.set_interval = Mock(return_value=Mock())
    widget._register_timer = Mock(side_effect=lambda handle: handle)
    widget._start_anim()
    assert widget.set_interval.call_args.args[1] == widget._tick
    widget.set_interval.call_args.args[1]()
    assert widget._worker_tick == 1


def test_motion_gate_denial_creates_no_worker_engine(monkeypatch):
    widget, app, controller = overlay(monkeypatch)
    widget._stop_anim()
    count = controller.next_id
    app.motion = Mock(should_animate=Mock(return_value=False))
    widget._start_anim()
    assert widget._anim_handle is None and controller.next_id == count
    app.motion.register.assert_not_called()


def test_tick_step_order_and_session_change_recreate_owner(monkeypatch):
    from hermes_cli.tui.animation_workers import Result
    widget, app, controller = overlay(monkeypatch)
    app._svc_transcript = SimpleNamespace(store=SimpleNamespace(session_id='synthetic'), session_generation=1)
    old = widget._worker_owner
    widget._tick()
    owner = widget._worker_owner
    assert owner is not old and old.released
    assert widget._worker_tick == 1 and owner.command.session_generation == 1
    for failure in ((), ('SyntheticError',)):
        stale = sample(owner, params={'width':18})
        controller.results[owner.command.owner_id] = Result(stale, rows=((('old', '#abcdef'),),), failure=failure)
        widget._tick()
        assert widget._worker_rows is None and widget._engine_failure_count == 0
    def disable(owner, **kwargs):
        widget._failsafe_disable = True
        return 'live', None
    controller.read = disable
    before = widget._anim_params.t
    widget._tick()
    assert widget._anim_params.t == before


def test_worker_failure_payload_is_redacted(monkeypatch):
    controller = AnimationWorkerController(adapters={'fake':EngineAdapter(True, False, FailureEngine)})
    from agent.redact import redact_sensitive_text
    seen = []
    def redact(value, **kwargs):
        seen.append(value)
        assert kwargs == {'force':True}
        return redact_sensitive_text(value, **kwargs)
    monkeypatch.setattr('agent.redact.redact_sensitive_text', redact)
    try:
        owner = controller.create(snapshot())
        controller.submit(owner, sample(owner))
        wait_for(lambda: bool(controller.results))
        result = controller.read(owner)[1]
        assert result.failure and any('synthetic-worker-value' in value for value in seen)
        assert 'synthetic-worker-value' not in repr(result.failure)
        assert result.geometry == (20, 12)
    finally:
        stop(controller)
