"""PG-1: PlanSyncBroker — mirrors view-state onto plan rows.

Responsibility: on_view_state(view, old, new): mirror single-view PHASE
transitions onto plan rows via ToolRenderingService.mark_plan_*.

Group rollup is owned by tool_group._recompute_group_state; the broker
owns per-view plan-state mirroring only.

Idempotency is enforced by each mark_plan_* method on ToolRenderingService.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState
from hermes_cli.tui.tool_blocks._exhaustive import assert_exhaustive

if TYPE_CHECKING:
    from hermes_cli.tui.plan_types import PlannedCall
    from hermes_cli.tui.services.tools import ToolRenderingService

_log = logging.getLogger(__name__)


class PlanSyncBroker:
    """Mirrors view-state PHASE transitions onto plan rows via ToolRenderingService.

    Idempotency is enforced by each mark_plan_* method on ToolRenderingService.
    This class does not duplicate idempotency guards — it delegates.
    """

    def __init__(self, svc: "ToolRenderingService") -> None:
        self._svc = svc

    def on_view_state(
        self,
        view: ToolCallViewState,
        old: ToolCallState,
        new: ToolCallState,
    ) -> None:
        tid = view.tool_call_id
        if not tid:
            # M-TB-5: GENERATED/REMOVED have no plan row — silent drop is correct.
            # Any other state means adoption order went wrong; warn so bugs surface.
            _SILENT_STATES = {ToolCallState.GENERATED, ToolCallState.REMOVED}
            if new not in _SILENT_STATES:
                _log.warning(
                    "PlanSyncBroker: tool_call_id is None for state=%s view=%r", new, view
                )
            return
        match new:
            case ToolCallState.STARTED | ToolCallState.STREAMING:
                self._svc.mark_plan_running(tid)
            case ToolCallState.DONE:
                self._svc.mark_plan_done(tid, is_error=False, dur_ms=view.dur_ms or 0)
            case ToolCallState.ERROR:
                self._svc.mark_plan_done(tid, is_error=True, dur_ms=view.dur_ms or 0)
            case ToolCallState.CANCELLED:
                self._svc.mark_plan_cancelled(tid)
            case ToolCallState.COMPLETING:
                pass  # H-2/L-5: classifier gate; no plan transition (see concept §PHASE→KIND)
            case ToolCallState.GENERATED:
                pass  # L-5: pre-materialisation; no plan row created yet
            case ToolCallState.REMOVED:
                pass  # L-5: post-preemption archive; no further plan writes
            case _:
                assert_exhaustive(new)  # type: ignore[arg-type]

    # ------------------------------------------------------------------
    # WIRE-7-BROKER-REVERSE: UI → service mutation requests
    #
    # Thread-safety: these methods are event-loop-only, matching the THR2-10
    # contract on mark_plan_* and _set_view_state. Workers must marshal via
    # app.call_from_thread(...). The invariant suite covers marshalling.
    # ------------------------------------------------------------------

    def request_cancel(self, tool_call_id: str) -> bool:
        """Cancel a planned or live call.

        Returns True when the broker observed a live view at call time (the
        cancel actually had a target). False means either an empty id, an
        exception in the service, or no live view (already-complete no-op).
        """
        if not tool_call_id:
            _log.warning("PlanSyncBroker.request_cancel: empty tool_call_id")
            return False
        view_existed = self._svc.live_by_id(tool_call_id) is not None
        try:
            self._svc.cancel_tool_call(tool_call_id=tool_call_id)
        except Exception:
            _log.warning("PlanSyncBroker.request_cancel raised", exc_info=True)
            return False
        return view_existed

    def request_dismiss(self, tool_call_id: str) -> bool:
        """Mark user-deferred without backend cancel.

        UI-only until backend API lands; always returns False so callers can
        flash a "not yet wired" hint.
        """
        if not tool_call_id:
            _log.warning("PlanSyncBroker.request_dismiss: empty tool_call_id")
            return False
        _log.info(
            "PlanSyncBroker.request_dismiss: backend API not implemented "
            "(tool_call_id=%s) — TODO TUI-WIRE-7", tool_call_id,
        )
        return False

    def request_promote(self, tool_call_id: str) -> bool:
        """Raise priority.

        UI-only until backend API lands; always returns False so callers can
        flash a "not yet wired" hint.
        """
        if not tool_call_id:
            _log.warning("PlanSyncBroker.request_promote: empty tool_call_id")
            return False
        _log.info(
            "PlanSyncBroker.request_promote: backend API not implemented "
            "(tool_call_id=%s) — TODO TUI-WIRE-7", tool_call_id,
        )
        return False

    def lookup_planned_call(self, tool_call_id: str) -> "PlannedCall | None":
        """Return the PlannedCall with matching tool_call_id, or None."""
        if not tool_call_id:
            return None
        app = getattr(self._svc, "app", None)
        if app is None:
            return None
        for call in getattr(app, "planned_calls", []) or []:
            if getattr(call, "tool_call_id", None) == tool_call_id:
                return call
        return None

    def planned_calls_pending(self) -> "list[PlannedCall]":
        """Return the list of PENDING planned calls (used by _PlanEntry.action_promote)."""
        from hermes_cli.tui.plan_types import PlanState
        app = getattr(self._svc, "app", None)
        if app is None:
            return []
        return [
            c for c in (getattr(app, "planned_calls", []) or [])
            if getattr(c, "state", None) == PlanState.PENDING
        ]
