"""Hermes Screen: focus routing and separate deferred frame cost measurements."""
from __future__ import annotations

from textual import events
from textual.screen import Screen
from textual.css.query import NoMatches


class _HermesScreen(Screen):
    """Custom Screen that prevents focus stealing on right-click.

    Textual's default Screen._forward_event calls set_focus() on ANY
    MouseDown, including right-click (button=3).  This steals focus from
    the input bar and loses text selection before the context menu appears.
    Override: skip the focus change for right-click.
    """

    @property
    def _update_timer(self):
        timer = super()._update_timer
        # Skipping an overdue deadline can sleep for two update periods.
        # Screen pauses after each callback, so clean frames do not replay debt.
        timer._skip = False
        return timer

    def _refresh_layout(self, size=None, scroll=False) -> None:
        from .perf import measure_frame
        with measure_frame('layout_ms'):
            super()._refresh_layout(size, scroll)
        clock = getattr(self.app, '_anim_clock', None)
        if clock is not None:
            self.app._sync_frame_status()
            clock.visibility_changed()

    def _compositor_refresh(self) -> None:
        from .perf import measure_frame
        with measure_frame('compositor_ms'):
            super()._compositor_refresh()

    def on_screen_resume(self) -> None:
        clock = getattr(self.app, '_anim_clock', None)
        if clock is not None:
            clock.visibility_changed()

    def on_screen_suspend(self) -> None:
        clock = getattr(self.app, '_anim_clock', None)
        if clock is not None:
            clock.visibility_changed()

    def _forward_event(self, event: events.Event) -> None:
        if (
            isinstance(event, events.MouseDown)
            and getattr(event, "button", None) == 3
            and not self.app.mouse_captured
        ):
            # Right-click: forward the event but skip Textual's focus-on-click.
            # Reproduce the non-focus parts of Screen._forward_event.
            if event.is_forwarded:
                return
            event._set_forwarded()
            try:
                widget, region = self.get_widget_at(event.x, event.y)
            except (NoMatches, RuntimeError, AttributeError):  # il-ex-1-exempt: right-click DOM miss; next click retries
                return
            event.style = self.get_style_at(event.screen_x, event.screen_y)
            if widget.loading:
                return
            if widget is self:
                event._set_forwarded()
                self.post_message(event)
            else:
                widget._forward_event(event._apply_offset(-region.x, -region.y))
            return
        super()._forward_event(event)
