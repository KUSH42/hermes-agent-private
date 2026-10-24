"""WIRE-9/10: app F1 opens help; ToolPanel ? opens help and ctrl+space opens the menu.

Help must stay reachable from F1 (concept.md: F1 pinned) and from the focused
block via ?; the context menu moved off ? to ctrl+space (57a245003a8).
"""
from __future__ import annotations

from textual.binding import Binding

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.tool_panel import ToolPanel


def _actions(owner) -> dict[str, str]:
    return {b.key: b.action for b in owner.BINDINGS if isinstance(b, Binding)}


def test_question_mark_bound_to_show_help_on_tool_panel():
    assert _actions(ToolPanel).get("question_mark") == "show_help"


def test_ctrl_space_bound_to_show_context_menu_on_tool_panel():
    assert _actions(ToolPanel).get("ctrl+space") == "show_context_menu"


def test_f1_bound_to_show_help_on_app():
    assert _actions(HermesApp).get("f1") == "show_help"
