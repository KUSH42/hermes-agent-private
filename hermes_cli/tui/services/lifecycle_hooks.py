"""Agent-state lifecycle hook registry (RX4).  # il-glyph-exempt: pre-DSR literal

Fires transition callbacks in priority order, error-isolated.

Transition names:
  on_turn_start        — agent_running False→True
  on_turn_end_any      — agent_running True→False (always)
  on_turn_end_success  — turn end with no error
  on_turn_end_error    — turn end with error set
  on_interrupt         — turn end caused by user interrupt (ESC/resubmit)
  on_compact_start     — /compact dispatched
  on_compact_complete  — compaction finishes
  on_streaming_start   — first token of assistant response
  on_streaming_end     — last token of assistant message
  on_error_set         — status_error "" → non-empty
  on_error_clear       — status_error non-empty → ""
  on_session_switch    — session_label changes
  on_session_resume    — session loads on startup/resume

Priority ranges (lower = earlier):
  10   — terminal state (OSC progress, desktop notify scheduling)
  50   — buffer flush (flush_live, evict_old_turns)
  100  — default / generic cleanups
  500  — visual chrome (chevron pulses, hint phase)
  900  — input refocus / placeholder restore (runs last)
"""
from __future__ import annotations

import logging
import weakref
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RegistrationHandle:
    """Opaque handle returned by register(); pass to unregister()."""
    _transition: str
    _id: int


@dataclass(order=True)
class _Registration:
    priority: int
    reg_order: int
    name: str = field(compare=False)
    _cb_ref: Any = field(compare=False)  # weakref.WeakMethod or direct callable
    _owner_id: int | None = field(compare=False)


# CORE-14/23: explicit teardown order — iterate directly; feedback MUST be last
# because other services may call feedback.flash() during their own teardown.
# Keys match the exact names passed to app.register_service().
TEARDOWN_ORDER: tuple[str, ...] = (
    "_svc_watchers",
    "_svc_browse",
    "_svc_tools",
    "_svc_context",
    "_svc_io",
    "_svc_theme",
    "_svc_motion",
    "_svc_spinner",
    "_svc_clipboard",
    "_svc_sessions",
    "_svc_commands",
    "_svc_lifecycle",
    "_svc_bash",
    "_svc_keys",
    "feedback",   # LAST — others may flash during shutdown
)


class AgentLifecycleHooks:
    """Registry of transition→callback mappings for agent lifecycle events."""  # il-glyph-exempt: pre-DSR literal

    def __init__(self, app: "HermesApp | None" = None) -> None:
        self._app = app
        self._registrations: dict[str, list[_Registration]] = {}
        self._reg_counter: int = 0
        self._deferred: deque[tuple[str, dict[str, Any]]] = deque()
        self._firing: set[str] = set()  # reentrancy guard — snapshot on entry
        self._shutdown: bool = False

    def register(
        self,
        transition: str,
        callback: Callable[..., None],
        *,
        owner: object | None = None,
        priority: int = 100,
        name: str | None = None,
    ) -> RegistrationHandle:
        """Register *callback* to fire when *transition* occurs."""
        # Use WeakMethod for bound methods to avoid keeping owner alive
        if hasattr(callback, "__self__"):
            cb_ref = weakref.WeakMethod(callback)
        else:
            cb_ref = callback  # plain function — no weak ref needed

        owner_id = id(owner) if owner is not None else None
        n = name or getattr(callback, "__name__", repr(callback))
        self._reg_counter += 1
        reg = _Registration(
            priority=priority,
            reg_order=self._reg_counter,
            name=n,
            _cb_ref=cb_ref,
            _owner_id=owner_id,
        )
        self._registrations.setdefault(transition, []).append(reg)
        self._registrations[transition].sort()
        return RegistrationHandle(_transition=transition, _id=self._reg_counter)

    def unregister(self, handle: RegistrationHandle) -> None:
        """Remove the registration identified by *handle*."""
        bucket = self._registrations.get(handle._transition, [])
        self._registrations[handle._transition] = [
            r for r in bucket if r.reg_order != handle._id
        ]

    def unregister_owner(self, owner: object) -> None:
        """Remove all registrations whose owner is *owner*."""
        oid = id(owner)
        for transition in list(self._registrations):
            self._registrations[transition] = [
                r for r in self._registrations[transition] if r._owner_id != oid
            ]

    def fire(self, transition: str, **ctx: Any) -> None:
        """Fire all callbacks registered for *transition* in priority order."""
        if self._shutdown:
            return
        app = self._app
        if app is not None and not getattr(app, "is_running", True):
            self._deferred.append((transition, ctx))
            return

        # Snapshot current registrations to handle mutations during fire
        bucket = list(self._registrations.get(transition, []))
        # M-AS-7: collect dead WeakMethods in one pass; prune once after the loop
        # so we avoid O(N*K) list-comprehensions when many entries are dead.
        # _Registration is unhashable (contains non-hashable _cb_ref), so we
        # key the dead set by id() and filter by identity below.
        dead: set[int] = set()
        for reg in bucket:
            cb_ref = reg._cb_ref
            # Resolve weak ref
            if isinstance(cb_ref, weakref.WeakMethod):
                cb = cb_ref()
                if cb is None:
                    # Owner GC'd — defer prune to a single pass below
                    dead.add(id(reg))
                    continue
            else:
                cb = cb_ref
            try:
                cb(**ctx)
            except (SystemExit, KeyboardInterrupt):
                raise
            except Exception as exc:
                msg = "AgentLifecycleHooks: %s/%s raised %r"
                args = (transition, reg.name, exc)
                if app is not None:
                    try:
                        app.log.error(msg, *args, exc_info=True)
                    except Exception:
                        _log.error(msg, *args, exc_info=True)
                else:
                    _log.error(msg, *args, exc_info=True)
        # M-AS-7: single prune pass for all dead WeakMethods discovered above
        if dead:
            self._registrations[transition] = [
                r for r in self._registrations[transition] if id(r) not in dead
            ]

    def drain_deferred(self) -> None:
        """Call from app.on_mount() to fire events queued before is_running."""
        while self._deferred:
            transition, ctx = self._deferred.popleft()
            self.fire(transition, **ctx)

    def shutdown(self) -> None:
        """Called from app.on_unmount(). Prevents further firing."""
        self._shutdown = True
        self._registrations.clear()
        self._deferred.clear()

    def snapshot(self) -> dict[str, list[str]]:
        """Debug introspection: transition → list of registration names."""  # il-glyph-exempt: pre-DSR literal
        return {t: [r.name for r in regs] for t, regs in self._registrations.items() if regs}


# ---------------------------------------------------------------------------
# ARC2-6: LifecycleService — merges AppHooksService + AgentLifecycleHooks ownership
# ---------------------------------------------------------------------------

from textual.css.query import NoMatches

from .base import AppService


class LifecycleService(AppService):
    """ARC2-6: Single service owning the AgentLifecycleHooks registry and all lc_* implementations.

    Replaces AppHooksService (registry ownership) + the direct AgentLifecycleHooks
    instantiation in app.__init__. Callers that used self._svc_app_hooks.lc_xxx() or
    app.hooks.fire() continue to work via the .hooks shortcut preserved on HermesApp.
    """

    def __init__(self, app: "HermesApp") -> None:  # type: ignore[name-defined]
        super().__init__(app)
        self.hooks: AgentLifecycleHooks = AgentLifecycleHooks(app)

    # ── hook implementations (previously in AppHooksService) ───────────────

    def lc_reset_turn_state(self, **_: object) -> None:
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
        from hermes_cli.tui.widgets import OutputPanel
        app = self.app
        app._active_streaming_blocks.clear()
        app._streaming_tool_count = 0
        try:
            msg = app.query_one(OutputPanel).current_message
            if msg is not None:
                msg._last_file_tool_block = None
        except NoMatches:
            pass  # il-ex-1-exempt: OutputPanel not mounted; safe to skip
        except Exception:
            _log.warning("lc_clear_streaming_blocks: unexpected exception", exc_info=True)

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
        except NoMatches:
            pass  # il-ex-1-exempt: input-area not mounted; safe to skip
        except Exception:
            _log.warning("lc_restore_input_placeholder: unexpected exception", exc_info=True)

    def lc_chevron_done_pulse(self, **_: object) -> None:
        app = self.app
        try:
            from textual.widgets import Static as _Static
            chevron = app.query_one("#input-chevron", _Static)
            if not chevron.has_class("--phase-error"):
                app._svc_spinner.set_chevron_phase("--phase-done")
                app._track_timer(
                    0.4,
                    lambda: app._svc_spinner.set_chevron_phase("")
                            if not app.agent_running else None,
                    name="lifecycle.chevron_clear",
                )
        except (NoMatches, AttributeError):
            pass  # il-ex-1-exempt: chevron or spinner service not yet mounted during turn-end; pulse is non-critical and safe to skip
        except Exception:
            _log.warning("lc_chevron_done_pulse: unexpected exception", exc_info=True)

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
                _log.debug("lc_schedule_error_autoclear: timer stop failed", exc_info=True)
            app._status_error_timer = None
        if error:
            app._status_error_timer = app._track_timer(
                10.0, lambda v=error: app._svc_watchers.auto_clear_status_error(v),
                name="lifecycle.status_error_autoclear",
            )

    def lc_cancel_error_timer(self, **_: object) -> None:
        app = self.app
        _timer = getattr(app, "_status_error_timer", None)
        if _timer is not None:
            try:
                _timer.stop()
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                _log.debug("lc_cancel_error_timer: timer stop failed", exc_info=True)
            app._status_error_timer = None

    def lc_dismiss_info_overlays(self, **_: object) -> None:
        self.app.ctx.dismiss_all_info_overlays()

    def wire_hooks(self, hooks: "AgentLifecycleHooks") -> None:
        """A-6: register this service's lifecycle hooks with the shared hooks registry."""
        app = self.app
        hooks.register("on_turn_start", self.lc_reset_turn_state, owner=app, priority=100, name="reset_turn_state")
        hooks.register("on_turn_start", self.lc_dismiss_info_overlays, owner=app, priority=50, name="dismiss_info_overlays")
        hooks.register("on_turn_end_any", self.lc_clear_output_dropped, owner=app, priority=100, name="clear_output_dropped_flag")
        hooks.register("on_turn_end_any", self.lc_clear_spinner_label, owner=app, priority=100, name="clear_spinner_label")
        hooks.register("on_turn_end_any", self.lc_clear_active_file, owner=app, priority=100, name="clear_active_file")
        hooks.register("on_turn_end_any", self.lc_reset_response_metrics, owner=app, priority=100, name="reset_response_metrics")
        hooks.register("on_turn_end_any", self.lc_clear_streaming_blocks, owner=app, priority=100, name="clear_streaming_blocks")
        hooks.register("on_turn_end_any", self.lc_desktop_notify, owner=app, priority=10, name="desktop_notify")
        hooks.register("on_turn_end_any", self.lc_restore_input_placeholder, owner=app, priority=900, name="restore_input_placeholder")
        hooks.register("on_turn_end_success", self.lc_chevron_done_pulse, owner=app, priority=500, name="chevron_done_pulse")
        hooks.register("on_turn_end_success", self.lc_auto_title, owner=app, priority=100, name="auto_title_first_turn")
        hooks.register("on_compact_complete", self.lc_reset_compact_flags, owner=app, priority=100, name="reset_compaction_warn_flags")
        hooks.register("on_error_set", self.lc_schedule_error_autoclear, owner=app, priority=100, name="schedule_status_error_autoclear")
        hooks.register("on_error_clear", self.lc_cancel_error_timer, owner=app, priority=100, name="cancel_status_error_timer")

    def teardown(self) -> None:
        """Shutdown the hooks registry on unmount."""
        self.hooks.shutdown()
