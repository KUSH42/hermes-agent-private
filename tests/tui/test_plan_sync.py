"""PlanSyncBroker tests — AXIS-V2-2 adoption ordering."""
from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest


class TestGroupAdoption:
    """AXIS-V2-2: gen_view adoption populates parent_tool_call_id before broker fires."""

    def _make_svc(self, parent_id=None, depth=0):
        """Return a ToolRenderingService-shaped stub with a real PlanSyncBroker."""
        from hermes_cli.tui.services.tools import ToolRenderingService
        import threading as _threading

        svc = MagicMock(spec=ToolRenderingService)
        svc._state_lock = _threading.RLock()
        svc._tool_views_by_id = {}
        svc._tool_views_by_gen_index = {}
        svc._tool_views_history_by_id = {}
        svc._open_tool_count = 0
        svc._agent_stack = []
        svc._turn_tool_calls = {}

        # Configure MagicMock method return values directly (instance shadow takes
        # precedence over class-level patch.object when using spec=).
        svc._compute_parent_depth.return_value = (parent_id, depth)
        svc._make_view_category.return_value = "shell"
        svc._pop_pending_gen_for.return_value = None  # overridden per test
        svc._wire_args.return_value = None

        # Real PlanSyncBroker so group-state logic runs
        from hermes_cli.tui.services.plan_sync import PlanSyncBroker
        broker = PlanSyncBroker(svc)
        svc._plan_broker = broker

        # Wire _set_view_state to the real implementation so the broker fires
        svc._set_view_state = lambda v, new: ToolRenderingService._set_view_state(svc, v, new)

        # App stubs
        svc.app = MagicMock()
        svc.app._active_streaming_blocks = {}
        svc.app._streaming_tool_count = 0
        svc.app._active_tool_name = ""
        svc.app.agent_running = False
        svc.app._turn_start_monotonic = None
        svc.app._explicit_parent_map = {}
        svc.app.planned_calls = []

        return svc

    def _make_gen_view(self, gen_index):
        from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState
        return ToolCallViewState(
            tool_call_id=None,
            gen_index=gen_index,
            tool_name="bash",
            label="Bash",
            args={},
            state=ToolCallState.GENERATED,
            block=None,
            panel=None,
            parent_tool_call_id=None,
            category="shell",
            depth=0,
            start_s=0.0,
        )

    def test_parent_tool_call_id_set_before_broker_callback(self):
        """gen_view.parent_tool_call_id is set BEFORE on_view_state fires (AXIS-V2-2)."""
        from hermes_cli.tui.services.tools import ToolCallState, ToolRenderingService

        svc = self._make_svc(parent_id="parent-tc1", depth=1)
        gen_view = self._make_gen_view(5)
        svc._tool_views_by_gen_index[5] = gen_view
        svc._pop_pending_gen_for.return_value = gen_view

        # Capture parent_tool_call_id at on_view_state call time
        captured_parent_id_at_broker = []
        real_on_view_state = svc._plan_broker.on_view_state

        def spy_on_view_state(view, old, new):
            captured_parent_id_at_broker.append(view.parent_tool_call_id)
            real_on_view_state(view, old, new)

        svc._plan_broker.on_view_state = spy_on_view_state

        ToolRenderingService.start_tool_call(svc, "tc-adopted", "bash", {}, gen_index=5)

        assert captured_parent_id_at_broker, "_set_view_state was never called via broker"
        assert captured_parent_id_at_broker[0] == "parent-tc1", (
            f"parent_tool_call_id was not set before broker callback; "
            f"got {captured_parent_id_at_broker[0]!r}"
        )

    def test_broker_on_view_state_called_with_generated_to_started(self):
        """on_view_state is called with old=GENERATED, new=STARTED on adoption."""
        from hermes_cli.tui.services.tools import ToolCallState, ToolRenderingService

        svc = self._make_svc()
        gen_view = self._make_gen_view(6)
        svc._tool_views_by_gen_index[6] = gen_view
        svc._pop_pending_gen_for.return_value = gen_view

        broker_calls = []
        svc._plan_broker.on_view_state = lambda v, old, new: broker_calls.append((old, new))

        ToolRenderingService.start_tool_call(svc, "tc-adopted2", "bash", {}, gen_index=6)

        started_calls = [(old, new) for old, new in broker_calls if new == ToolCallState.STARTED]
        assert started_calls, f"Expected GENERATED→STARTED broker call; got {broker_calls}"
        assert started_calls[0][0] == ToolCallState.GENERATED, (
            f"Expected old=GENERATED; got {started_calls[0][0]}"
        )

    def test_mark_plan_running_invoked_after_adoption(self):
        """PlanSyncBroker.on_view_state → mark_plan_running is called for adopted tool."""
        from hermes_cli.tui.services.tools import ToolCallState, ToolRenderingService
        from hermes_cli.tui.plan_types import PlannedCall, PlanState

        svc = self._make_svc()
        svc.app.planned_calls = [
            PlannedCall(
                tool_call_id="tc-mark",
                tool_name="bash",
                label="Bash",
                category="shell",
                args_preview="",
                state=PlanState.PENDING,
                started_at=None,
                ended_at=None,
                parent_tool_call_id=None,
                depth=0,
            )
        ]

        gen_view = self._make_gen_view(7)
        gen_view.tool_call_id = None  # not yet adopted
        svc._tool_views_by_gen_index[7] = gen_view
        svc._pop_pending_gen_for.return_value = gen_view

        # Wire mark_plan_running to actually update planned_calls
        def real_mark_plan_running(tid):
            items = list(svc.app.planned_calls)
            for i, c in enumerate(items):
                if c.tool_call_id == tid and c.state == PlanState.PENDING:
                    items[i] = c.as_running()
                    break
            svc.app.planned_calls = items

        svc.mark_plan_running = real_mark_plan_running

        ToolRenderingService.start_tool_call(svc, "tc-mark", "bash", {}, gen_index=7)

        updated = [c for c in svc.app.planned_calls if c.tool_call_id == "tc-mark"]
        assert updated, "Plan entry for tc-mark not found"
        assert updated[0].state == PlanState.RUNNING, (
            f"Expected RUNNING after adoption; got {updated[0].state}"
        )
