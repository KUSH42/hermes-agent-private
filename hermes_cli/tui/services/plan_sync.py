"""PG-1: PlanSyncBroker — mirrors view-state and exposes group-rollup facade.

Two responsibilities:
  1. on_view_state(view, old, new): mirror single-view PHASE transitions
     onto plan rows via ToolRenderingService.mark_plan_*.
  2. bind_children / unbind_children / tick: group rollup facade that
     delegates to tool_group._recompute_group_state.  Synchronous;
     ERR-sticky latching preserved via cached current_state.

Idempotency is enforced by each mark_plan_* method on ToolRenderingService.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState
from hermes_cli.tui.tool_blocks._exhaustive import assert_exhaustive
from hermes_cli.tui.tool_group import (
    ToolGroupState,
    _recompute_group_state,
)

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
        self._bound: "dict[str, list]" = {}
        self._last_group_state: "dict[str, ToolGroupState]" = {}

    def on_view_state(
        self,
        view: ToolCallViewState,
        old: ToolCallState,
        new: ToolCallState,
    ) -> None:
        tid = view.tool_call_id
        if not tid:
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
            case ToolCallState.PENDING:
                pass  # L-5: alloc-only sentinel; no renderer mount or plan row
            case ToolCallState.REMOVED:
                pass  # L-5: post-preemption archive; no further plan writes
            case _:
                assert_exhaustive(new)  # type: ignore[arg-type]

    # ---- group rollup facade (concept §ToolGroup / PlanSyncBroker) ----

    def bind_children(self, parent_tool_call_id: str, children: list) -> None:
        """Register parent → children for group rollup.

        Raises ValueError on empty children, empty parent_id, or nested
        registration (a child already registered as a parent elsewhere).
        """
        if not parent_tool_call_id:
            raise ValueError("PlanSyncBroker.bind_children: empty parent_tool_call_id")
        if not children:
            raise ValueError("PlanSyncBroker.bind_children: empty children list")
        # Nesting check: no child may itself be a registered parent.
        for c in children:
            cid = getattr(getattr(c, "_view_state", None), "tool_call_id", None)
            if cid is not None and cid in self._bound:
                raise ValueError(
                    f"PlanSyncBroker.bind_children: nested group rejected — "
                    f"child {cid!r} is already registered as a parent "
                    f"(cross-group nesting not allowed)"
                )
        self._bound[parent_tool_call_id] = list(children)

    def unbind_children(self, parent_tool_call_id: str) -> None:
        self._bound.pop(parent_tool_call_id, None)
        self._last_group_state.pop(parent_tool_call_id, None)

    def tick(self, parent_tool_call_id: str) -> ToolGroupState:
        """Synchronous group-state recompute. ERR-sticky preserved via cache.

        Note: see v3.7 concept bump spec — debounce row in §"ToolGroup /
        PlanSyncBroker" is being removed there, not added here.
        """
        children = self._bound.get(parent_tool_call_id)
        if children is None:
            raise KeyError(
                f"PlanSyncBroker.tick: unbound parent {parent_tool_call_id!r}"
            )
        prev = self._last_group_state.get(parent_tool_call_id)
        new_state = _recompute_group_state(children, current_state=prev)
        self._last_group_state[parent_tool_call_id] = new_state
        return new_state
