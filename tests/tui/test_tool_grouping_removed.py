"""GRP-1..GRP-3: tool grouping removed; ToolPanels reserve their gutter column.

Spec: ~/.hermes/spec_tool_group_adjacency.md. Concept: docs/concept.md v3.11,
UX guarantee 8 (Placement stability).
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from tests.tui.test_browse_minimap_lifecycle import archive_app_factory
from tests.tui.test_transcript_rollout import ready
from textual.widgets import Static

from hermes_cli.tui.tool_category import ToolCategory
from hermes_cli.tui.tool_panel import ToolPanel
from hermes_cli.tui.tool_panel._core import BodyPane
from hermes_cli.tui.widgets.message_panel import UserMessagePanel
from hermes_cli.tui.tool_result_parse import ResultSummaryV4


async def _pause(pilot, n: int = 3) -> None:
    for _ in range(n):
        await pilot.pause()




def _error_summary() -> ResultSummaryV4:
    return ResultSummaryV4(
        primary="fail",
        exit_code=1,
        chips=(),
        stderr_tail="boom",
        actions=(),
        artifacts=(),
        is_error=True,
        error_kind="shell",
    )


def _shell_panel(label: str) -> ToolPanel:
    panel = ToolPanel(block=Static(label), tool_name="Bash")
    panel.add_class("category-shell")
    panel._category = ToolCategory.SHELL  # the old shell-batch rule reads this
    return panel


class TestNoGrouping:
    @pytest.mark.asyncio
    async def test_regression_grp_1_second_shell_call_not_reparented(self, archive_app_factory):
        """Placement stability: a placed tool panel must keep its parent and order."""
        app = archive_app_factory()
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            mp = app.query_one("OutputPanel").new_message(user_text="hi")
            await _pause(pilot)
            first, second = _shell_panel("one"), _shell_panel("two")
            mp._mount_nonprose_block(first)
            await pilot.pause(0.1)
            mp._mount_nonprose_block(second)
            await _pause(pilot, 5)
            assert first.parent is mp and second.parent is mp
            kids = list(mp.children)
            assert kids.index(first) < kids.index(second)

    @pytest.mark.asyncio
    async def test_grp_1_prose_between_tools_stays_between(self, archive_app_factory):
        """Grouping used to pull the second tool above text written before it."""
        app = archive_app_factory()
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            mp = app.query_one("OutputPanel").new_message(user_text="hi")
            await _pause(pilot)
            first, prose, second = _shell_panel("one"), Static("prose"), _shell_panel("two")
            mp._mount_nonprose_block(first)
            await _pause(pilot)
            mp.mount(prose)
            await _pause(pilot)
            mp._mount_nonprose_block(second)
            await _pause(pilot, 5)
            kids = list(mp.children)
            assert kids.index(first) < kids.index(prose) < kids.index(second)


class TestGutterReserve:
    @pytest.mark.asyncio
    async def test_regression_grp_2_error_completion_does_not_shift_body(self, archive_app_factory):
        """A completing tool must not move: ERR tint only changes the gutter colour."""
        app = archive_app_factory()
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            mp = app.query_one("OutputPanel").new_message(user_text="hi")
            await _pause(pilot)
            panel = _shell_panel("one")
            mp._mount_nonprose_block(panel)
            await _pause(pilot, 5)
            body = panel.query_one(BodyPane)
            x0 = body.content_region.x
            panel.add_class("tool-panel--accent")
            await _pause(pilot)
            x1 = body.content_region.x
            panel.set_result_summary(_error_summary())
            await _pause(pilot)
            x2 = body.content_region.x
            assert panel.has_class("tool-panel--error")
            assert x0 == x1 == x2
            user = UserMessagePanel("hi")
            await mp.parent.mount(user, before=mp)
            await _pause(pilot)
            assert x0 == user.content_region.x

    @pytest.mark.asyncio
    async def test_grp_2_late_plan_accent_does_not_shift_body(self, archive_app_factory):
        """A late plan batch adds the accent after mount; a placed tool must not move."""
        app = archive_app_factory()
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            mp = app.query_one("OutputPanel").new_message(user_text="hi")
            await _pause(pilot)
            panel = _shell_panel("one")
            mp._mount_nonprose_block(panel)
            await _pause(pilot, 5)
            body = panel.query_one(BodyPane)
            before = body.content_region.x
            panel.add_class("tool-panel--accent")
            await _pause(pilot)
            assert body.content_region.x == before

    @pytest.mark.asyncio
    async def test_grp_2_child_panel_accent_and_error_keep_body_column(self, archive_app_factory):
        """The reserved gutter contract includes ChildPanel inside a SubAgentPanel."""
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        from hermes_cli.tui.tool_panel._child import ChildPanel

        app = archive_app_factory()
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            mp = app.query_one("OutputPanel").new_message(user_text="hi")
            await _pause(pilot)
            sub = SubAgentPanel(depth=0)
            mp._mount_nonprose_block(sub)
            await _pause(pilot, 5)
            child = ChildPanel(Static("c"), tool_name="Bash", depth=1, parent_subagent=sub)
            child.add_class("category-shell")
            await sub._body.mount(child)
            await _pause(pilot, 5)
            body = child.query_one(BodyPane)
            x0 = body.content_region.x
            child.add_class("tool-panel--accent")
            await _pause(pilot)
            x1 = body.content_region.x
            child.set_result_summary(_error_summary())
            await _pause(pilot)
            x2 = body.content_region.x
            assert child.has_class("tool-panel--error")
            assert x0 == x1 == x2


class TestModuleRemoved:
    def test_grp_3_tool_group_module_removed(self):
        """A stray import of the grouping code would revive a dead path."""
        import ast
        import importlib.util
        from pathlib import Path

        import hermes_cli

        assert importlib.util.find_spec("hermes_cli.tui.tool_group") is None
        banned = {"ToolGroup", "GroupBody", "GroupHeader"}
        offenders: list[str] = []
        for path in Path(hermes_cli.__file__).parent.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Name):
                    names = [node.id]
                elif isinstance(node, ast.Attribute):
                    names = [node.attr]
                elif isinstance(node, ast.alias):
                    names = [node.name.split(".")[-1], node.asname or ""]
                if banned.intersection(names):
                    offenders.append(f"{path.name}:{getattr(node, 'lineno', '?')}")
        assert not offenders, offenders
