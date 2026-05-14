"""AppHooksService — stateless lifecycle hook bodies extracted from app.py."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

_log = logging.getLogger(__name__)

from .base import AppService


class AppHooksService(AppService):
    """
    Stateless lifecycle hook implementations extracted from HermesApp._lc_* methods.
    Each method is registered via AgentLifecycleHooks in _register_lifecycle_hooks().
    """

    def lc_reset_turn_state(self) -> None:
        app = self.app
        app._svc_tools._turn_tool_calls = {}
        app._svc_tools._agent_stack = []
        app._svc_tools._open_tool_count = 0
        app._turn_start_monotonic = None
        app._current_turn_tool_count = 0
        import time as _time
        app._turn_start_time = _time.monotonic()
        app._response_metrics_active = False
        app._response_wall_start_time = None
        app._response_segment_start_time = None
        app._response_token_window.clear()

    def lc_clear_output_dropped(self, **_: object) -> None:
        app = self.app
        if app._io_dropped_chunks_this_turn > 0:
            _log.warning(
                "turn ended with %d chunk(s) dropped by output queue overflow",
                app._io_dropped_chunks_this_turn,
            )
            app._io_dropped_chunks_this_turn = 0
        app.status_output_dropped = False

    def lc_clear_spinner_label(self, **_: object) -> None:
        self.app.spinner_label = ""

    def lc_clear_active_file(self, **_: object) -> None:
        self.app.status_active_file = ""
        self.app.status_active_file_offscreen = False

    def lc_reset_response_metrics(self, **_: object) -> None:
        app = self.app
        app._response_metrics_active = False
        app._response_wall_start_time = None
        app._response_segment_start_time = None
        app._response_token_window.clear()

    def lc_clear_streaming_blocks(self, **_: object) -> None:
        from textual.css.query import NoMatches
        from hermes_cli.tui.widgets import OutputPanel
        app = self.app
        app._active_streaming_blocks.clear()
        try:
            msg = app.query_one(OutputPanel).current_message
            if msg is not None:
                msg._last_file_tool_block = None
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            pass

    def lc_desktop_notify(self, **_: object) -> None:
        self.app._maybe_notify()

    def lc_restore_input_placeholder(self, **_: object) -> None:
        app = self.app
        try:
            widget = app.query_one("#input-area")
            if hasattr(widget, "placeholder"):
                if app.status_error:
                    err_snippet = app.status_error[:60]
                    widget.placeholder = f"Error: {err_snippet}…  (Esc to clear)"
                else:
                    widget.placeholder = getattr(widget, "_idle_placeholder", "")
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            pass

    def lc_chevron_done_pulse(self, **_: object) -> None:
        app = self.app
        try:
            from textual.widgets import Static as _Static
            chevron = app.query_one("#input-chevron", _Static)
            if not chevron.has_class("--phase-error"):
                app._svc_spinner.set_chevron_phase("--phase-done")
                app._track_timer(0.4, lambda: app._svc_spinner.set_chevron_phase(""), name="hooks.chevron_clear")
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            pass

    def lc_auto_title(self, **_: object) -> None:
        app = self.app
        if not app._auto_title_done:
            app._svc_commands.try_auto_title()

    def lc_reset_compact_flags(self, **_: object) -> None:
        app = self.app
        app.context_pct = 0.0
        app._compaction_warned = False
        app._compaction_warn_99 = False

    def lc_schedule_error_autoclear(self, error: str = "", **_: object) -> None:
        app = self.app
        _timer = getattr(app, "_status_error_timer", None)
        if _timer is not None:
            try:
                _timer.stop()
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                pass
            app._status_error_timer = None
        if error:
            app._status_error_timer = app._track_timer(
                10.0, lambda v=error: app._svc_watchers.auto_clear_status_error(v),
                name="hooks.status_error_autoclear",
            )

    def lc_cancel_error_timer(self, **_: object) -> None:
        app = self.app
        _timer = getattr(app, "_status_error_timer", None)
        if _timer is not None:
            try:
                _timer.stop()
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                pass
            app._status_error_timer = None

    def lc_dismiss_info_overlays(self, **_: object) -> None:
        self.app.ctx.dismiss_all_info_overlays()
