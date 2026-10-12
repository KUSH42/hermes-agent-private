"""Optional worker failure must preserve required transcript capture."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from hermes_cli.tui.animation_workers import AnimationWorkerController, Result
from tests.tui.test_animation_worker_isolation import ADAPTERS, overlay, sample, snapshot, stop, wait_for
from tests.tui.test_animation_worker_publication import ROWS, deliver


@pytest.mark.asyncio
async def test_unmount_invalidates_late_worker_result(monkeypatch):
    """Late released or old-session frames cannot retain publication slots."""
    widget, app, controller = overlay(monkeypatch)
    widget.update = Mock()
    owner = widget._worker_owner
    command = deliver(widget, controller)
    widget._stop_anim()
    with controller.lock:
        controller.receive(Result(command, ROWS))
    assert not controller.results and not controller.row_slots
    controller.close()
    controller.release(owner)
    assert not controller.queues[owner.process].items or owner.released
    widget._start_anim()
    assert widget._worker_owner is None
    app._svc_transcript = SimpleNamespace(store=SimpleNamespace(session_id='new'), session_generation=1)
    widget._tick()
    widget.update.assert_not_called()

    # Exercise the actual app hook, with unrelated teardown surfaces isolated.
    import threading
    from hermes_cli.tui.app import HermesApp
    live = AnimationWorkerController(adapters=ADAPTERS)
    live_owner = live.create(snapshot())
    wait_for(lambda: live.states[live_owner.process] == 'live')
    process = live.processes[live_owner.process][0]
    original_join = process.join
    joined = []
    def join(*args, **kwargs):
        joined.append(threading.current_thread().name)
        assert threading.current_thread() is not threading.main_thread()
        return original_join(*args, **kwargs)
    monkeypatch.setattr(process, 'join', join)
    calls = []
    async def prepare():
        assert not live.closed
        calls.append('archive')
    teardown = SimpleNamespace(
        _svc_transcript=SimpleNamespace(prepare_close=prepare), _animation_workers=live,
        _theme_manager=SimpleNamespace(stop_hot_reload=Mock()), _app_timers=[],
        shutdown_services=Mock(side_effect=lambda: calls.append('services')),
        query=Mock(return_value=[]),
    )
    close = live.close
    def close_after_archive():
        assert calls == ['archive']
        close()
        calls.append('workers')
    monkeypatch.setattr(live, 'close', close_after_archive)
    monkeypatch.setattr('hermes_cli.tui.app_utils.log_app_failure', Mock())
    monkeypatch.setattr('hermes_cli.tui.app_utils.shutdown_lag_logger', Mock())
    monkeypatch.setattr('hermes_cli.tui.io_boundary.cancel_all', Mock())
    try:
        await HermesApp.on_unmount(teardown)
        assert calls == ['archive', 'workers', 'services']
        wait_for(lambda: not live.thread.is_alive())
        assert joined == ['animation-controller'] and not process.is_alive()
        live.release(live_owner)
    finally:
        monkeypatch.setattr(process, 'join', original_join)
        # close_after_archive asserts order only for the actual hook invocation.
        monkeypatch.setattr(live, 'close', close)
        stop(live)


def test_unchanged_generation_keeps_samples_and_reshow_renews_generation(monkeypatch):
    """Same-session resume preserves work; re-show creates a fresh engine owner."""
    widget, _, controller = overlay(monkeypatch)
    widget.update = Mock()
    owner = widget._worker_owner
    deliver(widget, controller)
    widget._tick()
    assert widget._worker_owner is owner and widget.update.call_count == 1
    widget._stop_anim()
    widget._start_anim()
    assert widget._worker_owner.command.owner_generation > owner.command.owner_generation
    assert owner.released


def test_reduced_motion_stops_expensive_sampling(monkeypatch):
    """Reduced motion releases compute while B retains its independent status signal."""
    from hermes_cli.tui.messages import ReducedMotionChanged
    widget, app, controller = overlay(monkeypatch)
    owner = widget._worker_owner
    widget.on_reduced_motion_changed(ReducedMotionChanged(enabled=True))
    assert owner.released and widget._anim_handle is None
    assert not controller.running
    app.motion = Mock(should_animate=Mock(return_value=False))
    widget._start_anim()
    assert widget._worker_owner is None
    widget.on_reduced_motion_changed(ReducedMotionChanged(enabled=False))
    app.motion.should_animate.return_value = True
    widget._start_anim()
    assert widget._worker_owner is not None


def test_consecutive_engine_failures_keep_existing_disable_rule(monkeypatch, caplog):
    """Only consumed current outcomes count; admission drops never reset failures."""
    widget, _, controller = overlay(monkeypatch)
    widget.update = Mock()
    owner = widget._worker_owner
    for _ in range(3):
        deliver(widget, controller, failure=('SyntheticError', 'anonymous.py:1:sample'))
    widget._tick()
    assert widget._engine_failure_count == 1
    deliver(widget, controller, failure=('SyntheticError',))
    deliver(widget, controller)
    deliver(widget, controller, failure=('SyntheticError',))
    widget._tick()
    assert widget._engine_failure_count == 2
    deliver(widget, controller)
    widget._tick()
    assert widget._engine_failure_count == 0
    deliver(widget, controller)
    widget._tick()
    assert widget.update.call_count == 1
    for index in range(3):
        if index == 1:
            deliver(widget, controller, ((('invalid', '#abcdef'),),))
        else:
            deliver(widget, controller, failure=('SyntheticError', 'anonymous.py:1:sample'))
        widget._tick()
    assert widget._failsafe_disable and owner.released and widget._worker_owner is None
    assert not controller.results and not controller.row_slots
    assert controller.retained_bytes == 19
    count = controller.next_id
    widget._stop_anim()
    widget._start_anim()
    assert controller.next_id == count
    assert 'anonymous.py:1:sample' in caplog.text
    widget._tick()
    assert widget.update.call_count == 1


def test_worker_crash_keeps_stream_capture_alive(monkeypatch):
    """Process death disables only bound owners and cannot reorder required ingress."""
    controller = AnimationWorkerController(adapters=ADAPTERS)
    widget, _, _ = overlay(monkeypatch, controller)
    owner = widget._worker_owner
    survivor = controller.create(snapshot())
    from tests.tui.test_stream_ingress import make_live, callback, wait_worker, finish
    stream_app, history, ingress = make_live()
    try:
        wait_for(lambda: controller.states == ['live', 'live'])
        controller.processes[owner.process][0].terminate()
        wait_for(lambda: controller.states[owner.process] == 'dead')
        seen = []
        for value in ('a', 'b', 'c'):
            assert ingress.deliver(callback('append_reasoning', seen), value).accepted
        wait_worker(ingress)
        assert ingress.retained == 3
        assert [item.event.sequence for item in ingress.projection] == [1, 2, 3]
        stream_app._event_loop.run()
        assert [item[1][0] for item in seen] == ['a', 'b', 'c']
        widget._tick()
        assert widget._failsafe_disable and widget._worker_owner is None
        assert controller.states[survivor.process] == 'live'
        new = controller.create(snapshot())
        assert new.process == survivor.process
        assert not survivor.released
    finally:
        finish(ingress)
        stop(controller)
