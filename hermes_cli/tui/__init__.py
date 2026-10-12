"""Textual-based TUI for Hermes Agent CLI.

This package replaces the prompt_toolkit Application with a Textual App,
providing reactive rendering, async event loop, and CSS-based theming.
"""

from hermes_cli.tui.state import (
    ChoiceOverlayState,
    OverlayState,
    SecretOverlayState,
)


def __getattr__(name):
    if name == "HermesApp":
        # Configuration imports history policy before the application can load.
        from hermes_cli.tui.app import HermesApp
        globals()[name] = HermesApp
        return HermesApp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "HermesApp",
    "OverlayState",
    "ChoiceOverlayState",
    "SecretOverlayState",
]
