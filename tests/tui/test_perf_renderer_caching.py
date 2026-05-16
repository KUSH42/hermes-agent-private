"""TAUD-18: performance regression guards — renderer map lookup and _log_lag hoisting."""
from __future__ import annotations

from unittest import mock


def test_render_diff_line_no_payload_allocation() -> None:
    """TB-M6: _render_diff_line must not allocate a ToolPayload."""
    from hermes_cli.tui.tool_blocks._block import ToolBlock

    block = ToolBlock.__new__(ToolBlock)
    with mock.patch("hermes_cli.tui.tool_payload.ToolPayload") as mock_tp:
        result = block._render_diff_line("--- a/foo.py\n")
    assert mock_tp.call_count == 0, (
        f"ToolPayload was called {mock_tp.call_count} time(s); expected 0"
    )


def test_render_diff_line_does_not_call_pick_renderer() -> None:
    """TB-M6: _render_diff_line must use the pre-built renderer map, not pick_renderer."""
    from hermes_cli.tui.tool_blocks._block import ToolBlock

    block = ToolBlock.__new__(ToolBlock)
    with mock.patch("hermes_cli.tui.body_renderers.pick_renderer") as mock_pr:
        result = block._render_diff_line("--- a/foo.py\n")
    assert mock_pr.call_count == 0, (
        f"pick_renderer was called {mock_pr.call_count} time(s); expected 0"
    )
    assert result is not None, (
        "_render_diff_line returned None for a '---' diff header; expected styled Text"
    )


def test_log_lag_imported_at_module_load() -> None:
    """ANIM-9: _log_lag must be bound at module level (not imported per-call)."""
    import hermes_cli.tui.animation as anim

    assert hasattr(anim, "_log_lag"), "_log_lag not found as a module-level name in animation.py"
    assert anim._log_lag is None or callable(anim._log_lag), (
        f"_log_lag is neither None nor callable: {anim._log_lag!r}"
    )
