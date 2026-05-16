"""Tests for TAUD-13: submit-time slash command validation.

Covers COMP-10 (single source of truth: widget registry) and
COMP-8 (subcommand validation at submit).
"""
from __future__ import annotations

from unittest.mock import MagicMock

from hermes_cli.tui.services.keys import _is_known_slash_command


def _make_inp(slash_commands=None, slash_subcommands=None) -> MagicMock:
    """Build a minimal HermesInput stub with the two relevant fields."""
    inp = MagicMock()
    inp._slash_commands = slash_commands if slash_commands is not None else []
    inp._slash_subcommands = slash_subcommands if slash_subcommands is not None else {}
    return inp


# ---------------------------------------------------------------------------
# COMP-10 — single source of truth
# ---------------------------------------------------------------------------


class TestComp10SingleSourceOfTruth:
    def test_completion_and_submit_agree(self):
        """Widget registry containing /testcmd → validation returns (True, None)."""
        inp = _make_inp(slash_commands=["/testcmd"], slash_subcommands={})
        result = _is_known_slash_command("/testcmd", inp)
        assert result == (True, None)

    def test_unknown_command_uses_widget_registry(self):
        """Empty widget registry → /help is flagged unknown regardless of global registry."""
        inp = _make_inp(slash_commands=[], slash_subcommands={})
        ok, msg = _is_known_slash_command("/help", inp)
        assert ok is False
        assert msg == "Unknown command: /help"

    def test_plugin_command_accepted_after_register(self):
        """Plugin command in widget registry is accepted at submit time."""
        inp = _make_inp(slash_commands=["/myplugin"], slash_subcommands={})
        result = _is_known_slash_command("/myplugin", inp)
        assert result == (True, None)


# ---------------------------------------------------------------------------
# COMP-8 — subcommand validation
# ---------------------------------------------------------------------------


class TestComp8SubcommandValidation:
    _SKILLS_INP = None

    @classmethod
    def _skills_inp(cls):
        return _make_inp(
            slash_commands=["/skills"],
            slash_subcommands={"/skills": ["search", "browse", "inspect", "install"]},
        )

    def test_unknown_subcommand_flagged(self):
        """/skills nonsense → (False, 'Unknown subcommand: nonsense')."""
        ok, msg = _is_known_slash_command("/skills nonsense", self._skills_inp())
        assert ok is False
        assert msg == "Unknown subcommand: nonsense"

    def test_known_subcommand_passes(self):
        """/skills search → (True, None)."""
        result = _is_known_slash_command("/skills search", self._skills_inp())
        assert result == (True, None)

    def test_command_without_subcommands_unchanged(self):
        """/help anything → (True, None) when no subcommands registered for /help."""
        inp = _make_inp(slash_commands=["/help"], slash_subcommands={})
        result = _is_known_slash_command("/help anything", inp)
        assert result == (True, None)
