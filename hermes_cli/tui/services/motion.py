"""MotionService — animation budget and reduced-motion policy layer."""
from __future__ import annotations
import logging
import threading
from enum import StrEnum, IntEnum
from typing import TYPE_CHECKING

from .base import AppService

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

_log = logging.getLogger(__name__)


class Channel(StrEnum):
    SPINNER = "spinner"
    SHIMMER = "shimmer"
    CURSOR = "cursor"
    TTE = "tte"
    CROSSFADE = "crossfade"
    PULSE = "pulse"
    DRAWBRAILLE = "drawbraille"


class Tier(IntEnum):
    ESSENTIAL = 0   # spinner during run — always allowed
    EXPRESSIVE = 1  # shimmer, cursor — allowed when budget available
    AMBIENT = 2     # TTE, crossfade — first-suppressed under budget


class MotionService(AppService):
    """Policy layer for animation budget and reduced-motion gating.

    Does NOT manage AnimOrchestrator (drawbraille tactic); that remains
    a separate concern in anim_orchestrator.py.
    """

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        self._active: set[Channel] = set()
        self._budget: int = 3
        self._reduced_motion: bool = False

    def should_animate(self, ch: Channel, tier: Tier) -> bool:
        """Return True if channel ch is allowed to animate right now.

        Caller protocol:
          1. Call should_animate(ch, tier) before scheduling any animation.
          2. If True, call register(ch) immediately before the animation starts.
          3. Call unregister(ch) when the animation stops (use try/finally).

        Budget check uses the current _active count (pre-registration), so
        should_animate must be called before register to get an accurate answer.
        Double-registration is idempotent (set semantics) but should_animate
        will still reflect the pre-existing entry in _active.
        """
        if self._reduced_motion and tier > Tier.ESSENTIAL:
            return False
        if tier == Tier.ESSENTIAL:
            return True
        if len(self._active) >= self._budget:
            return False
        return True

    def should_animate_widget(self, widget: object, ch: Channel, tier: Tier) -> bool:
        """Like should_animate but also gates on widget visibility.

        Returns False if widget.region.area == 0 (off-screen or zero-size).
        Falls back to should_animate(ch, tier) if region is unavailable.
        """
        try:
            region = getattr(widget, "region", None)
            if region is not None and getattr(region, "area", 1) == 0:
                return False
        except Exception:  # il-ex-1-swallow: widget region probe is best-effort; fall through, intentional_fire_and_forget
            pass
        return self.should_animate(ch, tier)

    def set_reduced_motion(self, enabled: bool) -> None:
        """SKN2-13: single chokepoint for reduced-motion state.

        Syncs the internal flag, toggles the CSS class on the app, and posts
        ReducedMotionChanged. All callers must go through here — do NOT call
        app.add_class/remove_class("reduced-motion") directly elsewhere.
        """
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError(
                "MotionService.set_reduced_motion must be called from the event loop thread"
            )
        self._reduced_motion = enabled
        clock = getattr(self.app, "_anim_clock", None)
        if clock is not None:
            self.app._reduced_motion = enabled
            clock.visibility_changed()
        try:
            app = getattr(self, "app", None)
            if app is not None:
                app._reduced_motion = enabled  # SKN6-4 (Spec 38 B6): keep App attr in sync with service
        except Exception:  # il-ex-1-exempt: app may be a teardown stub; safe to ignore, intentional_fire_and_forget
            pass
        try:
            if enabled:
                self.app.add_class("reduced-motion")
            else:
                self.app.remove_class("reduced-motion")
        except Exception:  # il-ex-1-exempt: swallow — app may not be mounted yet, intentional_fire_and_forget
            pass
        try:
            from hermes_cli.tui.messages import ReducedMotionChanged
            self.app.post_message(ReducedMotionChanged(enabled=enabled))
        except Exception:  # il-ex-1-exempt: swallow — message bus may not be running, intentional_fire_and_forget
            pass

    def set_budget(self, n: int) -> None:
        """Set the max concurrent non-ESSENTIAL channels. Clamps to [1, 10]."""
        self._budget = max(1, min(10, n))

    def register(self, ch: Channel) -> None:
        """Mark channel ch as actively animating.

        Idempotent — calling register for an already-active channel does not
        raise and does not inflate the count (set semantics). ESSENTIAL channels
        may be registered even when budget is full; the budget limit is enforced
        only in should_animate, not here.
        """
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("MotionService.register must be called from the event loop thread")
        self._active.add(ch)

    def unregister(self, ch: Channel) -> None:
        """Mark channel ch as no longer animating.

        Safe to call even if ch was never registered (discard — no KeyError).
        """
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("MotionService.unregister must be called from the event loop thread")
        self._active.discard(ch)

    def teardown(self) -> None:
        """Clear active set on shutdown."""
        self._active.clear()
