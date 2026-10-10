"""ManagedTimerMixin — lifecycle-safe timer and pacer tracking for Textual widgets.

All registered timers and pacers are stopped atomically on _stop_all_managed() or
on_unmount. Already-stopped entries are skipped (idempotent). Callers that stop a
timer early (e.g. in complete()) should call _stop_all_managed() so the mixin
marks entries as stopped and skips them on unmount.
"""
from __future__ import annotations

import logging

_log = logging.getLogger(__name__)


class ManagedTimerMixin:
    """Tracks every timer/pacer the widget owns; on_unmount stops them all.

    Usage::

        class MyWidget(ManagedTimerMixin, Widget):
            def on_mount(self):
                self._t = self._register_timer(self.set_interval(0.1, self._tick))
                self._p = self._register_pacer(CharacterPacer(...))

            def on_unmount(self):
                # Extra cleanup first if needed, then chain:
                super().on_unmount()
    """

    def _register_timer(self, timer: object) -> object:
        """Register *timer* and return it so ``self.t = self._register_timer(...)`` works."""
        if not hasattr(self, "_managed_timers"):
            self._managed_timers: list[dict] = []
        self._managed_timers.append({"timer": timer, "stopped": False})
        return timer

    def _replace_timer(self, old: object, new: object) -> object:
        """TB3-19: stop and deregister *old*, then register *new*. Returns *new*.

        Prevents dead timer handle accumulation on repeated speed transitions.
        Use as: ``self._t = self._replace_timer(self._t, self.set_interval(...))``
        """
        if not hasattr(self, "_managed_timers"):
            self._managed_timers = []
        if old is not None:
            try:
                old.stop()  # type: ignore[union-attr]
            except Exception:
                _log.exception("ManagedTimerMixin._replace_timer: old.stop failed")
            # Remove the entry whose .timer field matches old.
            self._managed_timers = [
                e for e in self._managed_timers if e.get("timer") is not old
            ]
        self._managed_timers.append({"timer": new, "stopped": False})
        return new

    def _register_pacer(self, pacer: object) -> object:
        """Register *pacer* and return it so ``self.p = self._register_pacer(...)`` works."""
        if not hasattr(self, "_managed_pacers"):
            self._managed_pacers: list[dict] = []
        self._managed_pacers.append({"pacer": pacer, "stopped": False})
        return pacer

    def _deregister_timer(self, timer: "object") -> None:
        """TB4-15: remove a timer entry from _managed_timers without replacement.

        Use when a timer is stopped early (e.g. one-shot fired, skeleton
        dismissed) and there is no successor. _replace_timer requires a real
        new timer; this helper does not.
        """
        if timer is None:
            return
        try:
            timer.stop()  # type: ignore[union-attr]
        except Exception:  # il-ex-1-exempt: timer may already be stopped; deregister is idempotent
            pass
        if hasattr(self, "_managed_timers"):
            self._managed_timers = [
                e for e in self._managed_timers if e.get("timer") is not timer
            ]

    def _stop_all_managed(self) -> None:
        """Stop all registered timers and pacers; mark each stopped=True (idempotent)."""
        for entry in getattr(self, "_managed_timers", []):
            if not entry["stopped"]:
                try:
                    entry["timer"].stop()
                    entry["stopped"] = True
                except Exception:
                    _log.debug("managed timer stop failed", exc_info=True)
        for entry in getattr(self, "_managed_pacers", []):
            if not entry["stopped"]:
                try:
                    entry["pacer"].stop()
                    entry["stopped"] = True
                except Exception:
                    _log.debug("managed pacer stop failed", exc_info=True)
        self._managed_timers = []
        self._managed_pacers = []

    def on_unmount(self) -> None:  # type: ignore[override]
        """Stop all managed resources, then chain to the next on_unmount in MRO."""
        self._stop_all_managed()
        from .animation import widget_clock
        clock = widget_clock(self)
        if clock is not None:
            clock.release_owner(self)
        parent_fn = getattr(super(), "on_unmount", None)
        if callable(parent_fn):
            parent_fn()

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        from textual.widget import Widget
        mro = cls.__mro__
        if Widget in mro and mro.index(ManagedTimerMixin) > mro.index(Widget):
            raise TypeError(
                f"{cls.__name__}: ManagedTimerMixin must appear before Widget in MRO"
            )
