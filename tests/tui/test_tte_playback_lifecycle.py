"""SET protects replacement frames and retains terminal ownership through cleanup."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rich.text import Text
from textual.app import App
from textual.widgets import Static

from hermes_cli.tui.services.io import IOService
from hermes_cli.tui.widgets.tte_widget import TTEWidget


async def _event(event):
    assert await asyncio.to_thread(event.wait, 2), "producer did not reach its barrier"


class _InlineHost(App):
    def compose(self):
        yield TTEWidget(id="effect")


class _Frames:
    def __init__(self, label, *, fail=False):
        self.label = label
        self.fail = fail
        self.entered = threading.Event()
        self.release = threading.Event()
        self.closed = threading.Event()
        self.calls = 0

    def __iter__(self):
        return self

    def __next__(self):
        self.calls += 1
        self.entered.set()
        assert self.release.wait(2)
        if self.fail:
            raise RuntimeError("synthetic setup failure")
        return self.label

    def close(self):
        self.closed.set()


@pytest.mark.asyncio
async def test_set_stopped_iterator_cannot_overwrite_replacement():
    """A blocked next must not publish after B takes ownership."""
    a, b = _Frames("A"), _Frames("B")
    b.release.set()
    with patch("hermes_cli.tui.tte_runner.iter_frames", side_effect=lambda name, text, **kw: a if text == "A" else b):
        async with _InlineHost().run_test() as pilot:
            widget = pilot.app.query_one(TTEWidget)
            widget.play("matrix", "A")
            old = widget._playback
            await _event(a.entered)
            widget.stop()
            done = threading.Event()
            widget.play("matrix", "B", done_event=done)
            await _event(b.entered)
            await pilot.pause()
            a.release.set()
            await _event(old.producer_exited)
            assert widget.query_one(Static).content.plain == "B"
            assert widget.has_class("active") and not done.is_set()
            current = widget._playback
            widget.stop()
            await _event(current.producer_exited)
            assert a.calls == 1 and a.closed.is_set()


@pytest.mark.asyncio
async def test_set_stale_cleanup_cannot_complete_new_playback():
    """Old completion and an old queued drain cannot clear B's frame or event."""
    async with _InlineHost().run_test() as pilot:
        widget = pilot.app.query_one(TTEWidget)
        with patch.object(widget, "_run_animation"):
            old_done, new_done = threading.Event(), threading.Event()
            widget.play("matrix", "A", done_event=old_done)
            old = widget._playback
            widget._latest_frame = (old, Text("A"))
            widget._drain_identity = old.identity
            widget.play("matrix", "B", done_event=new_done)
            new = widget._playback
            widget._latest_frame = (new, Text("B"))
            widget._drain_frame(old)
            widget._finish_playback(old)
            widget._complete_playback(old)
            await pilot.pause()
            assert old_done.is_set() and not new_done.is_set()
            assert widget.has_class("active")
            assert widget.query_one(Static).content.plain == "B"
            widget.stop()


@pytest.mark.asyncio
async def test_set_setup_failure_logs_and_retires_own_playback(caplog):
    """Failure before importing the marshaller still completes and logs a traceback."""
    async with _InlineHost().run_test() as pilot:
        widget = pilot.app.query_one(TTEWidget)
        with patch("hermes_cli.tui.tte_runner.iter_frames", side_effect=RuntimeError("synthetic setup failure")):
            done = threading.Event()
            widget.play("matrix", "A", done_event=done)
            playback = widget._playback
            await _event(playback.producer_exited)
            assert done.is_set() and not widget.has_class("active")
            assert any(record.exc_info for record in caplog.records if "animation error" in record.message)
        # Exercise the earlier failure before app and marshaller acquisition.
        from hermes_cli.tui.widgets.tte_widget import _Playback
        detached = TTEWidget()
        playback = _Playback(1, threading.Event())
        with patch.object(TTEWidget, "app", new_callable=lambda: property(lambda self: (_ for _ in ()).throw(RuntimeError("no app")))):
            TTEWidget._produce_frames(detached, "matrix", "A", None, playback.done_event, playback)
        assert playback.producer_exited.is_set() and playback.done_event.is_set()


@pytest.mark.asyncio
async def test_set_latest_frame_slot_bounds_pending_ui_work():
    """A slow UI retains one frame and one drain while production continues."""
    frames = _Frames("frame")
    frames.release.set()
    queued = []
    with patch("hermes_cli.tui.tte_runner.iter_frames", return_value=frames), patch(
        "hermes_cli.tui.services._thread_utils.safe_call_from_thread",
        side_effect=lambda app, fn, *args: queued.append((fn, args)),
    ):
        async with _InlineHost().run_test() as pilot:
            widget = pilot.app.query_one(TTEWidget)
            widget.play("matrix", "A")
            playback = widget._playback
            async with asyncio.timeout(2):
                while frames.calls < 4:
                    await asyncio.sleep(0)
            assert len(queued) == 1
            assert widget._latest_frame[0] is playback
            assert widget._drain_identity == playback.identity
            widget.stop()
            await _event(playback.producer_exited)
            for fn, args in queued:
                fn(*args)
            assert widget._latest_frame is None and not widget.has_class("active")


@pytest.mark.asyncio
async def test_set_stop_and_unmount_release_responsive_producers():
    """Stop interrupts pacing and 100 cycles leave no frame or live producer."""
    baseline = {thread.ident for thread in threading.enumerate() if thread.name.startswith("tte-")}
    with patch("hermes_cli.tui.tte_runner.iter_frames", side_effect=lambda *a, **kw: iter(["frame"] * 1000)):
        async with _InlineHost().run_test() as pilot:
            widget = pilot.app.query_one(TTEWidget)
            for _ in range(100):
                done = threading.Event()
                widget.play("matrix", "A", done_event=done)
                playback = widget._playback
                # Yield to the worker without relying on a sleep duration.
                await asyncio.sleep(0)
                started = time.monotonic()
                widget.stop()
                await _event(playback.producer_exited)
                assert time.monotonic() - started < .1
                assert done.is_set() and widget._latest_frame is None
            widget.play("matrix", "A")
            playback = widget._playback
            await widget.remove()
            await _event(playback.producer_exited)
            assert widget._playback is None and widget._latest_frame is None
            async with asyncio.timeout(.1):
                while {thread.ident for thread in threading.enumerate() if thread.name.startswith("tte-")} != baseline:
                    await asyncio.sleep(0)


class _SuspendedHost:
    def __init__(self):
        self._suspend_busy = False
        self._suspend_lock = asyncio.Lock()
        self._event_loop = asyncio.get_running_loop()
        self.events = []

    @contextmanager
    def suspend(self):
        self.events.append("suspend")
        yield
        self.events.append("resume")


class _Runner:
    def __init__(self, app, *, fail=False):
        self.app = app
        self.fail = fail
        self.entered = threading.Event()
        self.release = threading.Event()
        self.stopped = threading.Event()
        self.restored = threading.Event()
        self.token = None

    def __call__(self, *args, stop_token, producer_exited):
        self.token = stop_token
        self.entered.set()
        assert self.release.wait(2)
        if stop_token.is_set():
            self.stopped.set()
        try:
            if self.fail:
                raise RuntimeError("synthetic runner failure")
            return True
        finally:
            self.app.events.append("restore")
            self.restored.set()
            producer_exited.set()


@pytest.mark.asyncio
async def test_set_suspended_cancel_waits_for_terminal_restoration():
    """Repeated caller cancellation cannot release a blocked terminal writer."""
    app = _SuspendedHost()
    service = IOService(app)
    runner = _Runner(app, fail=True)
    with patch("hermes_cli.tui.services.io._run_effect_sync", runner):
        task = asyncio.create_task(service.play_effects_async("matrix", "A"))
        await _event(runner.entered)
        for _ in range(3):
            task.cancel()
            await asyncio.sleep(0)
        assert runner.token.is_set() and app._suspend_busy
        assert app._suspend_lock.locked() and app.events == ["suspend"]
        assert not await service.play_effects_async("matrix", "B")
        started = time.monotonic()
        runner.release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert time.monotonic() - started < .1
        assert app.events == ["suspend", "restore", "resume"]
        assert not app._suspend_busy and not app._suspend_lock.locked()


@pytest.mark.asyncio
async def test_set_blocking_timeout_keeps_replacement_busy_until_exit():
    """A blocking caller can time out while its producer still owns suspension."""
    app = _SuspendedHost()
    service = IOService(app)
    runner = _Runner(app)
    with patch("hermes_cli.tui.services.io._run_effect_sync", runner):
        result = asyncio.create_task(asyncio.to_thread(service.play_effects_blocking, "matrix", "A", timeout=.02))
        await _event(runner.entered)
        task = service._effect_task
        assert not await result
        await asyncio.sleep(0)
        assert app._suspend_busy and not await service.play_effects_async("matrix", "B")
        runner.release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert app.events == ["suspend", "restore", "resume"]


@pytest.mark.asyncio
async def test_set_suspended_failure_and_shutdown_restore_terminal(caplog):
    """Normal completion, failure, and mounted shutdown all restore before teardown."""
    for fail in (False, True):
        app = _SuspendedHost()
        service = IOService(app)
        runner = _Runner(app, fail=fail)
        with patch("hermes_cli.tui.services.io._run_effect_sync", runner):
            task = asyncio.create_task(service.play_effects_async("matrix", "A"))
            await _event(runner.entered)
            drain = asyncio.create_task(service.drain_effects())
            await asyncio.sleep(0)
            drain.cancel()
            await asyncio.sleep(0)
            assert not drain.done() and not task.done()
            assert not await service.play_effects_async("matrix", "B")
            runner.release.set()
            assert await task is (not fail)
            with pytest.raises(asyncio.CancelledError):
                await drain
            assert app.events == ["suspend", "restore", "resume"]
    assert any(r.exc_info for r in caplog.records if "effect 'matrix' failed" in r.message)

    from hermes_cli.tui.app import HermesApp

    class _ShutdownHost(HermesApp, inherit_css=False):
        CSS_PATH = []

        def __init__(self):
            from unittest.mock import MagicMock
            cli = MagicMock()
            cli.config = {}
            cli._cfg = {}
            super().__init__(cli=cli)
            self._suspend_busy = False
            self._suspend_lock = asyncio.Lock()
            self._svc_io = IOService(self)
            self.events = []

        suspend = _SuspendedHost.suspend

        def compose(self):
            return iter(())

        get_default_screen = App.get_default_screen

        def on_mount(self, event):
            event.prevent_default()

        async def on_unmount(self, event):
            event.prevent_default()

        def on_resize(self, event):
            event.prevent_default()

        def on_key(self, event):
            event.prevent_default()

    host = _ShutdownHost()
    runner = _Runner(host)
    with patch("hermes_cli.tui.services.io._run_effect_sync", runner):
        async with host.run_test() as pilot:
            task = asyncio.create_task(host._svc_io.play_effects_async("matrix", "A"))
            await _event(runner.entered)
            host.exit()
            async with asyncio.timeout(2):
                while not host._svc_io._effects_closed:
                    await asyncio.sleep(0)
            assert host._running and host.events == ["suspend"]
            assert not await host._svc_io.play_effects_async("matrix", "B")
            runner.release.set()
            assert await task
        assert host.events == ["suspend", "restore", "resume"]


@pytest.mark.parametrize("phase", ("before_next", "after_next", "during_write"))
def test_set_runner_stop_prevents_late_writes_and_acknowledges_wrapper_exit(phase):
    """Runner stop guards and iterator cleanup must precede wrapper exit acknowledgement."""
    from hermes_cli.tui.app_utils import _run_effect_sync
    stop = threading.Event()
    events = []

    class ExitEvent(threading.Event):
        def set(self):
            events.append("exited")
            super().set()

    class Effect:
        effect_config = SimpleNamespace()
        terminal_config = SimpleNamespace(frame_rate=30)

        def __iter__(self):
            return self

        def __next__(self):
            events.append("next")
            if phase == "after_next":
                stop.set()
            return "frame"

        def close(self):
            events.append("close")

        @contextmanager
        def terminal_output(self):
            events.append("enter")
            if phase == "before_next":
                stop.set()
            try:
                yield self
            finally:
                events.append("restore")

        def print(self, frame):
            events.append("write")
            stop.set()

    module = SimpleNamespace(Matrix=lambda text: Effect(), Color=lambda color: color)
    skin = SimpleNamespace(get_color=lambda key, default: default)
    exited = ExitEvent()
    with patch("hermes_cli.tui.tte_runner._get_tte_module", return_value=module), patch(
        "hermes_cli.skin_engine.get_active_skin", return_value=skin,
    ), patch("builtins.print", side_effect=lambda *args: events.append("wrapper")):
        assert _run_effect_sync("matrix", "Agent", stop_token=stop, producer_exited=exited)
    assert exited.is_set() and events[-1] == "exited"
    assert events.count("wrapper") == 1 and events.count("restore") == 1
    assert events.count("next") == (0 if phase == "before_next" else 1)
    assert events.count("write") == (1 if phase == "during_write" else 0)
    assert events.index("restore") < events.index("exited")
    assert events.index("close") < events.index("exited")
