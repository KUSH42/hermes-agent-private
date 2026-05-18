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
