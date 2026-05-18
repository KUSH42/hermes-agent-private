"""Tests for AUD7-ARG: args-row restate suppression.

Covers M-ARG-3: _build_args_row_text now consults _arg_summary_skip_keys so
that keys already shown in the body renderer are suppressed from the args row.
"""
from __future__ import annotations

import importlib
import types
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.tool_blocks._arg_restate import (
    _BODY_RESTATES_ARG,
    _arg_summary_skip_keys,
)
from hermes_cli.tui.tool_blocks._shared import _build_args_row_text


# ---------------------------------------------------------------------------
# Helper: make a minimal ToolSpec-like object
# ---------------------------------------------------------------------------

def _spec(name: str, primary_arg: str | None = None) -> object:
    s = MagicMock()
    s.name = name
    s.primary_arg = primary_arg
    return s


# ---------------------------------------------------------------------------
# TestArgRestateRelocation: verify module exists and exports are accessible
# ---------------------------------------------------------------------------

class TestArgRestateRelocation:
    def test_arg_restate_module_relocation_imports_resolve(self) -> None:
        mod = importlib.import_module("hermes_cli.tui.tool_blocks._arg_restate")
        assert hasattr(mod, "_BODY_RESTATES_ARG")
        assert hasattr(mod, "_arg_summary_skip_keys")

    def test_completion_module_still_imports_from_new_location(self) -> None:
        import ast
        import pathlib
        src = pathlib.Path(
            "hermes_cli/tui/tool_panel/_completion.py"
        ).read_text()
        tree = ast.parse(src)
        found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if (node.module or "").endswith("_arg_restate"):
                    found = True
                    break
        assert found, "_completion.py must import from _arg_restate (lazy or top-level)"


# ---------------------------------------------------------------------------
# TestBuildArgsRowSuppression
# ---------------------------------------------------------------------------

class TestBuildArgsRowSuppression:
    def test_browser_scroll_direction_arg_suppressed(self) -> None:
        spec = _spec("browser_scroll")
        result = _build_args_row_text(spec, {"direction": "down"})
        assert result is None or "direction" not in (result or "")

    def test_browser_scroll_amount_arg_shown(self) -> None:
        spec = _spec("browser_scroll")
        result = _build_args_row_text(spec, {"direction": "down", "amount": 3})
        assert result is not None
        assert "amount" in result
        assert "direction" not in result

    def test_build_args_row_consults_skip_set_for_known_tools(self) -> None:
        for tool_name, skip_keys in _BODY_RESTATES_ARG.items():
            spec = _spec(tool_name)
            tool_input = {k: "value" for k in skip_keys}
            result = _build_args_row_text(spec, tool_input)
            assert result is None or result == "", (
                f"{tool_name}: expected empty row but got {result!r}"
            )

    def test_build_args_row_does_not_consult_skip_for_unknown_tools(self) -> None:
        spec = _spec("nonexistent_tool_xyz")
        result = _build_args_row_text(spec, {"direction": "down", "foo": "bar"})
        assert result is not None
        assert "direction" in result
        assert "foo" in result

    def test_primary_key_still_takes_precedence(self) -> None:
        # "amount" is primary (suppressed), "direction" is in skip set (suppressed),
        # "extra" is neither — must appear in output to confirm function ran.
        spec = _spec("browser_scroll", primary_arg="amount")
        result = _build_args_row_text(spec, {"amount": 5, "direction": "up", "extra": "shown"})
        assert result is not None
        assert "amount" not in result
        assert "direction" not in result  # also in skip set
        assert "extra" in result


# ---------------------------------------------------------------------------
# TestRegression
# ---------------------------------------------------------------------------

class TestRegression:
    def test_regression_m_arg_3_scroll_direction_not_in_rendered_text(self) -> None:
        """M-ARG-3: direction key must not appear in args-row for browser_scroll."""
        spec = _spec("browser_scroll")
        result = _build_args_row_text(spec, {"direction": "down", "amount": 2})
        assert result is not None
        assert "direction" not in result
        assert "amount" in result
