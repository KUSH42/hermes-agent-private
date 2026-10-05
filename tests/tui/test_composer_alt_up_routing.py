"""TAUD-7 — Composer Alt+Up routing tests.

Verifies that Alt+Up/Alt+Down in the composer proxy to the output-pane turn
jump actions, and that the dead _history_navigate_skip_cmds method and old
action-name references have been removed.
"""
from __future__ import annotations

import ast
import pathlib
from unittest.mock import MagicMock


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_composer_fake() -> object:
    """Minimal fake that satisfies HermesInput.action_jump_turn_*_from_composer."""

    class _FakeComposer:
        def __init__(self):
            self.app = MagicMock()
            # CMO3-12: prod guards on has_focus_capturing_modal() — MagicMock default
            # returns a truthy Mock, which would short-circuit the jump. Force False.
            self.app.has_focus_capturing_modal.return_value = False

    return _FakeComposer()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestAltUpRoutingToOutputPane:

    def test_alt_up_jumps_turn_in_output_pane(self):
        """Alt+Up fires app.action_jump_turn_prev — not history navigation."""
        from hermes_cli.tui.input.widget import HermesInput
        inp = _make_composer_fake()
        HermesInput.action_jump_turn_prev_from_composer(inp)
        inp.app.action_jump_turn_prev.assert_called_once_with()

    def test_alt_down_jumps_turn_forward(self):
        """Alt+Down fires app.action_jump_turn_next — not history navigation."""
        from hermes_cli.tui.input.widget import HermesInput
        inp = _make_composer_fake()
        HermesInput.action_jump_turn_next_from_composer(inp)
        inp.app.action_jump_turn_next.assert_called_once_with()

    def test_history_navigate_skip_cmds_removed(self):
        """_history_navigate_skip_cmds must not appear as a method in _history.py."""
        history_py = pathlib.Path(
            __file__
        ).parent.parent.parent / "hermes_cli" / "tui" / "input" / "_history.py"
        tree = ast.parse(history_py.read_text(encoding="utf-8"))
        method_names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        assert "_history_navigate_skip_cmds" not in method_names, (
            "_history_navigate_skip_cmds still present in _history.py — should have been deleted by TAUD-7"
        )

    def test_no_unbound_action_history_prev_prompt_references(self):
        """No .py file under hermes_cli/ references the old action names."""
        hermes_cli = pathlib.Path(
            __file__
        ).parent.parent.parent / "hermes_cli"
        old_names = {"action_history_prev_prompt", "action_history_next_prompt"}
        found: list[str] = []
        for py_file in hermes_cli.rglob("*.py"):
            text = py_file.read_text(encoding="utf-8", errors="replace")
            for name in old_names:
                if name in text:
                    found.append(f"{py_file}: {name}")
        assert not found, (
            "Old action names still referenced in hermes_cli/:\n" + "\n".join(found)
        )
