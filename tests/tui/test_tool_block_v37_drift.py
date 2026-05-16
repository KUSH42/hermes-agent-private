"""Spec J (TBD-1 + TBD-2): v3.7 micro-drift fixups for error-category surface."""
from __future__ import annotations

from unittest.mock import MagicMock

from hermes_cli.tui.services.error_taxonomy import ErrorCategory
from hermes_cli.tui.tool_blocks._header import _REMEDIATION_BY_CATEGORY, ToolHeader


class TestTBD1:
    def test_timeout_chip_uppercase(self):
        assert ErrorCategory.TIMEOUT.value == "TIMEOUT"

        # Wire up a minimal ToolHeader with _panel._view_state.error_category set.
        view_state = MagicMock()
        view_state.error_category = ErrorCategory.TIMEOUT

        panel = MagicMock()
        panel._view_state = view_state

        header = ToolHeader.__new__(ToolHeader)
        header._panel = panel

        assert header._error_category_text() == "TIMEOUT"

    def test_other_posix_chips_uppercase_unchanged(self):
        # Regression: ensure the five previously-correct categories are unaffected.
        assert ErrorCategory.ENOENT.value == ErrorCategory.ENOENT.name
        assert ErrorCategory.EACCES.value == ErrorCategory.EACCES.name
        assert ErrorCategory.ENOTDIR.value == ErrorCategory.ENOTDIR.name
        assert ErrorCategory.EINVAL.value == ErrorCategory.EINVAL.name
        assert ErrorCategory.ENETUNREACH.value == ErrorCategory.ENETUNREACH.name


class TestTBD2:
    def test_enetunreach_has_remediation_hint(self):
        hint = _REMEDIATION_BY_CATEGORY.get("ENETUNREACH")
        assert hint is not None
        assert "Retry" in hint
