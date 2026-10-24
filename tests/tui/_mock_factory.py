"""Constrained mock factories for the three most-common TUI types.

Each factory uses lazy imports (class imported at call time, not module level)
to avoid pulling in Textual's full widget hierarchy during test collection.

Phase A: HermesApp, OutputPanel, HermesInput.
Phase B (follow-up spec): sweep remaining unconstrained MagicMock() calls.
"""
from __future__ import annotations

from unittest.mock import MagicMock


def mock_app() -> MagicMock:
    """Return MagicMock(spec=HermesApp)."""
    from hermes_cli.tui.app import HermesApp
    return MagicMock(spec=HermesApp)


def mock_panel() -> MagicMock:
    """Return MagicMock(spec=OutputPanel)."""
    from hermes_cli.tui.widgets.output_panel import OutputPanel
    return MagicMock(spec=OutputPanel)


def mock_input() -> MagicMock:
    """Return MagicMock(spec=HermesInput)."""
    from hermes_cli.tui.input.widget import HermesInput
    return MagicMock(spec=HermesInput)
