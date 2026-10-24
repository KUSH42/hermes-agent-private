"""Tests for DiffAffordance widget — TB3-9: DiffAffordance deleted (zero callers of set_diff).

All tests in this file now verify the deletion is complete.
"""

from __future__ import annotations

import pytest


def test_diff_affordance_module_deleted():
    """TB3-9: diff_affordance module is deleted — import must fail."""
    with pytest.raises(ModuleNotFoundError):
        import hermes_cli.tui.diff_affordance  # noqa: F401


def test_no_diffaffordance_in_footer():
    """TB3-9: FooterPane compose no longer mounts DiffAffordance."""
    import ast
    import inspect
    from hermes_cli.tui.tool_panel._footer import FooterPane
    src = inspect.getsource(FooterPane.compose)
    assert "DiffAffordance" not in src
    assert "diff_affordance" not in src


def test_diff_affordance_not_in_tool_panel_all():
    """TB3-9: DiffAffordance removed from tool_panel.__all__."""
    import hermes_cli.tui.tool_panel as tp
    assert "DiffAffordance" not in tp.__all__
