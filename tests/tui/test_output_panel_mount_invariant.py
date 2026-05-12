"""ILOP-1 invariant gate: OutputPanel compose order + dead ToolPendingLine removal.

Spec: /home/xush/.hermes/2026-05-12-output-panel-spec-reconcile-spec.md
"""
from __future__ import annotations

import pathlib


class TestOutputPanelComposeOrder:
    """ILOP-1: OutputPanel compose() yields widgets in the correct fixed order."""

    def _compose_types(self):
        from hermes_cli.tui.widgets.output_panel import OutputPanel
        panel = OutputPanel()
        return [type(w) for w in panel.compose()]

    def test_output_panel_last_two_children_order(self):
        from hermes_cli.tui.widgets.renderers import LiveLineWidget
        from hermes_cli.tui.widgets.thinking import ThinkingWidget
        types = self._compose_types()
        assert types[-2] is LiveLineWidget, (
            f"Expected LiveLineWidget at [-2], got {types[-2]}"
        )
        assert types[-1] is ThinkingWidget, (
            f"Expected ThinkingWidget at [-1], got {types[-1]}"
        )

    def test_output_panel_startup_banner_is_first_composed_child(self):
        from hermes_cli.tui.widgets.startup_banner import StartupBannerWidget
        types = self._compose_types()
        assert types[0] is StartupBannerWidget, (
            f"Expected StartupBannerWidget at [0], got {types[0]}"
        )

    def test_ilop_1_compose_order_invariant(self):
        from hermes_cli.tui.widgets.output_panel import OutputPanel
        from hermes_cli.tui.widgets.renderers import LiveLineWidget
        from hermes_cli.tui.widgets.thinking import ThinkingWidget

        for factory in (OutputPanel, lambda: OutputPanel(id="test")):
            panel = factory()
            types = [type(w) for w in panel.compose()]
            assert types[-2:] == [LiveLineWidget, ThinkingWidget], (
                f"ILOP-1 violated: trailing pair {types[-2:]} != "
                f"[LiveLineWidget, ThinkingWidget]"
            )


class TestDeadToolPendingLineRemoved:
    """LIFE-M4: ToolPendingLine must not appear anywhere in app.py."""

    def test_no_tool_pending_line_import_in_app(self):
        app_path = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "app.py"
        source = app_path.read_text()
        assert "ToolPendingLine" not in source, (
            "ToolPendingLine still referenced in app.py — dead import must be removed"
        )


class TestSpecDocAlignment:
    """Spec docs must not reference the removed ToolPendingLine contract."""

    def test_output_panel_spec_doc_has_no_tool_pending_line(self):
        doc_path = pathlib.Path(__file__).parents[2] / "docs" / "project_output_pane_spec.md"
        source = doc_path.read_text()
        assert "ToolPendingLine" not in source, (
            "docs/project_output_pane_spec.md still references ToolPendingLine"
        )
