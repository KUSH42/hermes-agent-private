"""Tests for L-RAIL-1: ToolPanel accent rail gated on plan entry.

spec_tool_block_chrome.md — accent class must be absent for plan-less tool calls and
present only when tool_call_id is in app.planned_calls.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_app():
    from hermes_cli.tui.app import HermesApp

    return HermesApp(cli=MagicMock())


def _make_planned_call(tool_call_id: str):
    from hermes_cli.tui.plan_types import PlannedCall, PlanState

    return PlannedCall(
        tool_call_id=tool_call_id,
        tool_name="bash",
        label="bash",
        category="shell",
        args_preview="",
        state=PlanState.PENDING,
        started_at=None,
        ended_at=None,
        parent_tool_call_id=None,
        depth=0,
    )


async def _pause(pilot, times: int = 5) -> None:
    for _ in range(times):
        await pilot.pause()


# ---------------------------------------------------------------------------
# TestPlanRailVisibility — L-RAIL-1 gating (3 tests)
# ---------------------------------------------------------------------------


class TestPlanRailVisibility:
    @pytest.mark.asyncio
    async def test_rail_absent_when_not_in_plan(self):
        """tool_call_id not in planned_calls → tool-panel--accent class must be absent."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await _pause(pilot)
            app.agent_running = True
            await _pause(pilot)
            # open_gen_block has no tool_call_id — not linked to planned_calls
            app._svc_tools.open_gen_block("bash")
            await _pause(pilot)

            from hermes_cli.tui.tool_panel import ToolPanel
            from hermes_cli.tui.widgets import OutputPanel

            panel = app.query_one(OutputPanel).query_one(ToolPanel)
            assert not panel.has_class("tool-panel--accent"), (
                "L-RAIL-1: accent rail must be absent for plan-less tool calls"
            )

    @pytest.mark.asyncio
    async def test_rail_present_when_in_plan(self):
        """tool_call_id in planned_calls at mount → tool-panel--accent class must be present."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await _pause(pilot)
            app.agent_running = True
            # Seed a plan entry BEFORE opening the streaming block
            tid = "tcid-rail-test-001"
            app.planned_calls = [_make_planned_call(tid)]
            await _pause(pilot)

            app._svc_tools.open_streaming_tool_block(
                tool_call_id=tid,
                label="bash",
                tool_name="bash",
            )
            await _pause(pilot)

            from hermes_cli.tui.tool_panel import ToolPanel
            from hermes_cli.tui.widgets import OutputPanel

            panels = app.query_one(OutputPanel).query(ToolPanel)
            panel_list = list(panels)
            assert panel_list, "Expected at least one ToolPanel"
            # Find the panel whose _plan_tool_call_id matches
            matched = [p for p in panel_list if getattr(p, "_plan_tool_call_id", None) == tid]
            assert matched, f"No panel has _plan_tool_call_id={tid!r}"
            assert matched[0].has_class("tool-panel--accent"), (
                "L-RAIL-1: accent rail must be present when tool_call_id is in planned_calls"
            )

    @pytest.mark.asyncio
    async def test_rail_added_when_plan_arrives_late(self):
        """Mount with empty plan, then add plan entry → watcher adds accent class."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await _pause(pilot)
            app.agent_running = True
            tid = "tcid-rail-test-late-002"
            # Empty plan at creation time
            app.planned_calls = []
            await _pause(pilot)

            app._svc_tools.open_streaming_tool_block(
                tool_call_id=tid,
                label="bash",
                tool_name="bash",
            )
            await _pause(pilot)

            from hermes_cli.tui.tool_panel import ToolPanel
            from hermes_cli.tui.widgets import OutputPanel

            panels = list(app.query_one(OutputPanel).query(ToolPanel))
            matched = [p for p in panels if getattr(p, "_plan_tool_call_id", None) == tid]
            assert matched, f"No panel has _plan_tool_call_id={tid!r}"
            panel = matched[0]

            # Accent absent before plan entry arrives
            assert not panel.has_class("tool-panel--accent"), (
                "L-RAIL-1: accent must be absent before plan entry arrives"
            )

            # Now add the plan entry — reactive watcher should add the class
            app.planned_calls = [_make_planned_call(tid)]
            await _pause(pilot)

            assert panel.has_class("tool-panel--accent"), (
                "L-RAIL-1: accent rail must be added when plan entry arrives via reactive watch"
            )


# ---------------------------------------------------------------------------
# TestPlanEntryAPI — has_plan_entry_for (2 tests)
# ---------------------------------------------------------------------------


class TestPlanEntryAPI:
    def test_has_plan_entry_for_returns_false_when_empty(self):
        """has_plan_entry_for(tid) with empty planned_calls returns False."""
        from hermes_cli.tui.services.tools import ToolRenderingService

        mock_app = MagicMock()
        mock_app.planned_calls = []
        svc = object.__new__(ToolRenderingService)
        svc.app = mock_app

        assert svc.has_plan_entry_for("any-id") is False

    def test_has_plan_entry_for_returns_true_when_present(self):
        """has_plan_entry_for(tid) returns True when tool_call_id is in planned_calls."""
        from hermes_cli.tui.services.tools import ToolRenderingService

        tid = "tcid-plan-api-test-003"
        mock_app = MagicMock()
        mock_app.planned_calls = [_make_planned_call(tid)]
        svc = object.__new__(ToolRenderingService)
        svc.app = mock_app

        assert svc.has_plan_entry_for(tid) is True
        assert svc.has_plan_entry_for("other-id") is False
