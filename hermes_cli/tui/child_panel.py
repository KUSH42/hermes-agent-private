"""Backward-compat shim — ChildPanel now lives in tool_panel/_child.py."""
# NOTE: still referenced by sub_agent_panel.py (3 sites) and widgets/message_panel.py:623 — do not delete
from hermes_cli.tui.tool_panel._child import ChildPanel

__all__ = ["ChildPanel"]
