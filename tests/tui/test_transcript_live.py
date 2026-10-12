"""Live shell capacity gates construction and remains charged through detach."""
from dataclasses import replace, asdict
from types import SimpleNamespace

import pytest
from textual.app import App, ComposeResult
from textual.containers import Vertical

from hermes_cli.tui.transcript.live import (
    reserve_shell, release_live_shell, detach_live_shell, bounded_summary,
    SHELL_SLOTS, reserve_buttons, BudgetButton,
)
from hermes_cli.tui.transcript.resources import ResidentLedger, CapacityError
from hermes_cli.tui.transcript.policy import POLICY, encoded_size


def service(policy=POLICY):
    return SimpleNamespace(enabled=True, ledger=ResidentLedger(policy))


def test_live_capacity_gates_construction_before_widget_factory_runs():
    owner = service(replace(POLICY, mounted_widget_limit=1))
    with pytest.raises(CapacityError):
        reserve_shell(owner, "message")
    assert owner.ledger.widgets == 0


def test_failed_shell_constructor_releases_capacity_for_retry():
    owner = service()
    lease = reserve_shell(owner, "tool")
    def failure():
        assert owner.ledger.widgets == len(SHELL_SLOTS["tool"])
        raise ValueError("synthetic constructor failure")
    with pytest.raises(ValueError):
        lease.construct(failure)
    assert owner.ledger.widgets == 0


@pytest.mark.asyncio
async def test_live_controls_release_only_after_subtree_detaches():
    owner = service()
    lease = reserve_shell(owner, "user")
    root = lease.construct(Vertical)
    class ShellApp(App):
        def compose(self) -> ComposeResult:
            yield root
    async with ShellApp().run_test() as pilot:
        group = reserve_buttons(root, 1, 20)
        button = BudgetButton("control", history_buttons=group)
        await root.mount(button)
        assert owner.ledger.widgets == len(SHELL_SLOTS["user"]) + 1
        await detach_live_shell(root)
        assert owner.ledger.widgets == owner.ledger.payload_bytes == 0


def test_large_summary_releases_full_copy_payload_but_preserves_error_evidence():
    from hermes_cli.tui.tool_result_parse import ResultSummaryV4, Action, Chip
    original = ResultSummaryV4(primary="synthetic error", exit_code=1,
        chips=(Chip("error", "exit", "error", "Retry command"),),
        stderr_tail="synthetic evidence", actions=(Action("JSON", "j", "copy_json", "x" * 100000),),
        artifacts=(), is_error=True)
    bounded = bounded_summary(original, POLICY)
    assert bounded.actions[0].payload is None and bounded.actions[0].payload_truncated
    assert bounded.stderr_tail == original.stderr_tail
    assert bounded.chips == original.chips and bounded.exit_code == 1 and bounded.is_error
    assert encoded_size(asdict(bounded)) <= POLICY.descriptor_metadata_bytes
    assert original.actions[0].payload == "x" * 100000


def test_named_shell_contracts_match_actual_compose_trees_without_estimates():
    from hermes_cli.tui.widgets.message_panel import MessagePanel, UserMessagePanel, ReasoningPanel
    from hermes_cli.tui.tool_panel import ToolPanel
    from hermes_cli.tui.tool_blocks import StreamingToolBlock
    def count(widget):
        return 1 + sum(count(child) for child in widget.compose())
    # Lazy copy and delayed skeleton are the only future slots in these trees.
    assert count(MessagePanel()) + 1 == len(SHELL_SLOTS["message"])
    assert count(UserMessagePanel("synthetic")) == len(SHELL_SLOTS["user"])
    assert count(UserMessagePanel("synthetic", images=1)) == len(SHELL_SLOTS["user"]) + 1
    assert count(ReasoningPanel()) == len(SHELL_SLOTS["reasoning"])
    assert count(ToolPanel(StreamingToolBlock("synthetic", tool_name="terminal"), tool_name="terminal")) + 1 == len(SHELL_SLOTS["tool"])


def test_renderer_capacity_gates_large_diff_before_building_rows():
    from hermes_cli.tui.transcript.live import build_renderer_widget
    owner = service(replace(POLICY, mounted_widget_limit=50))
    lease = reserve_shell(owner, "tool")
    parent = SimpleNamespace(_history_live_lease=lease)
    class DiffRenderer:
        payload = SimpleNamespace(output_raw="+synthetic\n" * 100)
        def build_widget(self):
            pytest.fail("A large diff must not construct rows beyond capacity")
    with pytest.raises(CapacityError):
        build_renderer_widget(parent, DiffRenderer())
    assert owner.ledger.widgets == len(SHELL_SLOTS["tool"])
    lease.release()


def test_unknown_renderer_cannot_bypass_registered_component_contract():
    from hermes_cli.tui.transcript.live import build_renderer_widget
    owner = service()
    lease = reserve_shell(owner, "tool")
    parent = SimpleNamespace(_history_live_lease=lease)
    class UnknownRenderer:
        def build_widget(self):
            pytest.fail("Unknown renderer requires an explicit component contract")
    with pytest.raises(CapacityError):
        build_renderer_widget(parent, UnknownRenderer())
    lease.release()


def test_every_body_renderer_has_a_component_contract():
    """A renderer missing from RENDERER_SLOTS fails the swap under a lease, so an
    approval preview (FileRenderer) would never install."""
    import importlib
    import pkgutil
    import hermes_cli.tui.body_renderers as pkg
    from hermes_cli.tui.body_renderers.base import BodyRenderer
    from hermes_cli.tui.transcript.live import RENDERER_SLOTS
    for m in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"{pkg.__name__}.{m.name}")
    def walk(c):
        for k in c.__subclasses__():
            yield k
            yield from walk(k)
    names = {k.__name__ for k in walk(BodyRenderer) if k.__module__.startswith(pkg.__name__)}
    missing = names - set(RENDERER_SLOTS) - {"DiffRenderer"}
    assert not missing, missing


def test_json_expansion_gates_rendering_before_allocating_pretty_content():
    """Small deeply nested JSON must not bypass the resident payload limit."""
    from hermes_cli.tui.body_renderers.json import JsonRenderer
    from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.transcript.live import build_renderer_widget
    import json
    raw = json.dumps([[["synthetic"] for _ in range(100)]])
    owner = service(replace(POLICY, resident_payload_bytes=POLICY.projection_workspace_bytes(1)))
    lease = reserve_shell(owner, "tool")
    held = owner.ledger.reserve("synthetic-visible", owner.ledger.available_bytes - 16)
    parent = SimpleNamespace(_history_live_lease=lease)
    payload = ToolPayload("synthetic", ToolCategory.MCP, {}, None, raw)
    renderer = JsonRenderer(payload, ClassificationResult(ResultKind.JSON, 1))
    with pytest.raises(CapacityError):
        build_renderer_widget(parent, renderer)
    held.release()
    lease.release()
    assert owner.ledger.payload_bytes == 0
