"""Shim — re-exports PlanPanel as PlanPanelStub for v2 layout.

# Retire when: v2 layout directly imports PlanPanel.
"""
from hermes_cli.tui.widgets.plan_panel import PlanPanel as PlanPanelStub

__all__ = ["PlanPanelStub"]
