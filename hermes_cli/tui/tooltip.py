"""Tooltip widget and TooltipMixin for hover hints in the Hermes TUI."""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING, Any

from textual.widget import Widget

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    pass


class Tooltip(Widget):
    """Ephemeral hover tooltip, mounted on the screen tooltip layer."""

    can_focus = False  # L-OV2-10: ephemeral hover element, never receives focus

    DEFAULT_CSS = """
    Tooltip {
        layer: tooltip;
        background: $tooltip-bg;
        border: tall $tooltip-border;
        padding: 0 1;
        width: auto;
        height: auto;
        max-width: 60%;
        color: $tooltip-fg;
    }
    """

    def __init__(self, text: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._text = text

    def render(self) -> str:
        """Return plain text. Markup is NOT parsed — callers must pre-render."""
        return self._text


class TooltipMixin:
    """Mixin for Widget subclasses that want a hover tooltip after a short delay.

    Usage::

        class MyWidget(TooltipMixin, Widget):
            _tooltip_text = "Hover hint"
    """

    # Configuration (intentional class-level knob; subclasses set this)
    _tooltip_text: str = ""
    _TOOLTIP_DELAY: float = 0.5

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # CMO4-15: per-instance init (structural contract — subclasses must not
        # share a class-level timer reference). _ensure_tooltip_state remains as
        # defence-in-depth for callers that bypass super().__init__().
        self._tooltip_timer: Any = None
        self._tooltip_widget: "Tooltip | None" = None
        self._tooltip_inflight: bool = False
        self._tooltip_dismiss_pending: bool = False  # H-OV2-3: leave during mid-mount

    def _ensure_tooltip_state(self) -> None:
        """Idempotent runtime-state init; defence-in-depth for subclasses that
        skip super().__init__() (e.g. test fakes constructed via __new__)."""
        if "_tooltip_timer" not in self.__dict__:
            self._tooltip_timer: Any = None
        if "_tooltip_widget" not in self.__dict__:
            self._tooltip_widget: "Tooltip | None" = None
        if "_tooltip_inflight" not in self.__dict__:
            self._tooltip_inflight: bool = False
        if "_tooltip_dismiss_pending" not in self.__dict__:
            self._tooltip_dismiss_pending: bool = False  # H-OV2-3

    def on_mouse_enter(self, _event: Any) -> None:
        self._ensure_tooltip_state()
        if not self._tooltip_text:
            return
        if self._tooltip_timer is not None:
            try:
                self._tooltip_timer.stop()
            except Exception:
                _log.debug("tooltip timer already stopped (enter)", exc_info=True)
            self._tooltip_timer = None
        self._tooltip_timer = self.set_timer(  # type: ignore[attr-defined]  # il-timer-exempt: TooltipMixin.on_unmount stops timer
            self._TOOLTIP_DELAY, self._show_tooltip
        )

    def on_mouse_leave(self, _event: Any) -> None:
        self._ensure_tooltip_state()
        if self._tooltip_timer is not None:
            try:
                self._tooltip_timer.stop()
            except Exception:
                _log.debug("tooltip timer already stopped (leave)", exc_info=True)
            self._tooltip_timer = None
        if self._tooltip_inflight:
            # H-OV2-3: mount is mid-flight; defer dismiss to the finally block
            self._tooltip_dismiss_pending = True
            return
        self._dismiss_tooltip()

    def _show_tooltip(self) -> None:
        self._tooltip_timer = None
        if not self.is_mounted:  # type: ignore[attr-defined]
            return
        if self._tooltip_inflight:
            return
        self._dismiss_tooltip()
        self._tooltip_inflight = True
        try:
            # COMP-AUDIT-M5: compute offset and assign to widget BEFORE mounting so that
            # a raise during offset calculation does not leak a mounted widget into the DOM.
            region = self.content_region  # type: ignore[attr-defined]
            app_w = self.app.size.width  # type: ignore[attr-defined]
            app_h = self.app.size.height  # type: ignore[attr-defined]
            est_w = min(len(self._tooltip_text) + 4, max(1, int(app_w * 0.6)))
            wrap_lines = math.ceil(len(self._tooltip_text) / max(1, est_w - 4)) + 2
            x = min(region.x, max(0, app_w - est_w - 1))
            y = min(region.y + region.height, app_h - wrap_lines)
            t = Tooltip(self._tooltip_text)
            t.styles.offset = (x, y)
            # WID2-17: assign _tooltip_widget before mount to prevent straggler if mount raises
            self._tooltip_widget = t
            try:
                self.app.screen.mount(t)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: DuplicateIds or other mount failure; widget reference already stored
                _log.debug("TooltipMixin._show_tooltip: screen.mount failed", exc_info=True)
                self._tooltip_widget = None
                return  # M-OV-6: don't fall through to stale-ref state after mount failure
            # M-OV-6: verify widget is actually in the DOM after mount (race: Textual may
            # unmount it immediately); clear stale reference so _dismiss_tooltip doesn't raise.
            if not t.is_mounted:
                _log.debug("TooltipMixin._show_tooltip: tooltip detached immediately after mount")
                self._tooltip_widget = None
        except Exception:
            _log.debug("TooltipMixin._show_tooltip: tooltip mount failed", exc_info=True)
        finally:
            self._tooltip_inflight = False
            if self._tooltip_dismiss_pending:
                # H-OV2-3: leave fired during mount; resolve queued dismiss now
                self._tooltip_dismiss_pending = False
                self._dismiss_tooltip()

    def _dismiss_tooltip(self) -> None:
        if self._tooltip_widget is not None:
            try:
                self._tooltip_widget.remove()
            except Exception:
                _log.debug("tooltip widget already detached", exc_info=True)
            self._tooltip_widget = None

    def on_unmount(self) -> None:
        """Clean up tooltip when host widget is removed from DOM."""
        timer = getattr(self, "_tooltip_timer", None)
        if timer is not None:
            try:
                timer.stop()
            except Exception:
                _log.debug("tooltip timer stop on unmount", exc_info=True)
            self._tooltip_timer = None
        self._dismiss_tooltip()
        # Chain to next on_unmount in MRO if present. Textual's base Widget does
        # not define on_unmount as a method, so guard with getattr.
        parent_fn = getattr(super(), "on_unmount", None)
        if callable(parent_fn):
            parent_fn()

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        from textual.widget import Widget
        mro = cls.__mro__
        if Widget in mro and mro.index(TooltipMixin) > mro.index(Widget):
            raise TypeError(
                f"{cls.__name__}: TooltipMixin must appear before Widget in MRO"
            )
