"""Tests for H-HY-1: lint comment in _HEADER_CHIPS string literal.

Spec: /home/xush/.hermes/spec_aud_f_hygiene_coverage.md
"""
from __future__ import annotations

import subprocess
import sys
import warnings


class TestLegacyOverlayLintLeak:
    """H-HY-1: _HEADER_CHIPS must not contain the lint-comment text."""

    def test_header_chips_no_lint_comment(self) -> None:
        """The il-glyph-exempt comment must not appear inside the string value."""
        from hermes_cli.tui.overlays._legacy import ToolPanelHelpOverlay
        assert "il-glyph-exempt" not in ToolPanelHelpOverlay._HEADER_CHIPS

    def test_header_chips_starts_with_markup(self) -> None:
        """_HEADER_CHIPS must begin with Rich markup, not a comment or whitespace."""
        from hermes_cli.tui.overlays._legacy import ToolPanelHelpOverlay
        assert ToolPanelHelpOverlay._HEADER_CHIPS.startswith("[bold]")

    def test_no_deprecation_warnings_from_legacy_overlay(self) -> None:
        """Importing _legacy.py must not trigger DeprecationWarning."""
        result = subprocess.run(
            [
                sys.executable,
                "-W", "error::DeprecationWarning",
                "-c",
                "import hermes_cli.tui.overlays._legacy",
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, (
            f"DeprecationWarning on import of overlays._legacy:\n{result.stderr}"
        )
