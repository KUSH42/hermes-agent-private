"""TimerHandle — auto-deregistering wrapper around Textual app timers.

Replaces ad-hoc ``app._track_timer(...)`` + ``app.set_timer(...)`` patterns
in services/* and app.py. Self-deregisters from ``app._app_timers`` on
natural fire AND on explicit cancel.

Three factory entry points:
- TimerHandle.one_shot(app, delay, callback, *, name)
- TimerHandle.interval(app, interval, callback, *, name)
- TimerHandle.context(app, delay, callback, *, name) — for ``with`` form

Thread safety: stop() is called either explicitly (event-loop thread) or
from the _wrapped callback (also event-loop thread, since Textual's
set_timer fires callbacks on the event loop). _app_timers.remove() is
therefore always called from the event-loop thread — no lock required.
Do NOT call stop() from a worker thread without routing through
call_from_thread.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator


class TimerHandle:
    __slots__ = ("_app", "_timer", "_one_shot", "_stopped")

    def __init__(self, app: Any, timer: Any, *, one_shot: bool) -> None:
        self._app = app
        self._timer = timer
        self._one_shot = one_shot
        self._stopped = False

    @classmethod
    def one_shot(
        cls, app: Any, delay: float, callback: Callable[[], None], *, name: str
    ) -> "TimerHandle":
        # SVC5-13: explicit RuntimeError instead of bare assert for thread-discipline
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("TimerHandle.one_shot must be called from the event loop thread")
        if getattr(app, "_unmounting", False):
            raise RuntimeError("TimerHandle.one_shot called after app._unmounting=True")
        holder: list[TimerHandle] = []

        def _wrapped() -> None:
            try:
                callback()
            finally:
                if holder:
                    holder[0].stop()

        timer = app.set_timer(delay, _wrapped, name=name)  # il-timer-exempt: this IS the managed-timer abstraction
        handle = cls(app, timer, one_shot=True)
        holder.append(handle)
        app._app_timers.append(timer)
        return handle

    @classmethod
    def interval(
        cls, app: Any, interval: float, callback: Callable[[], None], *, name: str
    ) -> "TimerHandle":
        # SVC5-13: explicit RuntimeError instead of bare assert for thread-discipline
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("TimerHandle.interval must be called from the event loop thread")
        if getattr(app, "_unmounting", False):
            raise RuntimeError("TimerHandle.interval called after app._unmounting=True")
        timer = app.set_interval(interval, callback, name=name)  # il-timer-exempt: this IS the managed-timer abstraction
        handle = cls(app, timer, one_shot=False)
        app._app_timers.append(timer)
        return handle

    @classmethod
    @contextmanager
    def context(
        cls, app: Any, delay: float, callback: Callable[[], None], *, name: str
    ) -> Iterator["TimerHandle"]:
        handle = cls.one_shot(app, delay, callback, name=name)
        try:
            yield handle
        finally:
            handle.stop()

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        try:
            self._timer.stop()
        except Exception:  # il-ex-1-exempt: timer may already be stopped at teardown; safe to ignore
            pass
        try:
            self._app._app_timers.remove(self._timer)
        except (ValueError, AttributeError):  # il-ex-1-swallow: timer already removed or app torn down
            pass
