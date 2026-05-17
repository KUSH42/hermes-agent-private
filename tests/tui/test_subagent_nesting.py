"""Spec C — nested subagent rendering inside SubAgentPanel.

Tests ``ToolRenderingService.handle_subagent_event`` end-to-end:
SANR-1 panel mount; SANR-2 nested ChildPanels; SANR-3 reasoning region;
SANR-4 response region; SANR-5 completion; SANR-6 concurrent subagents.

Tests use the real HermesApp via ``app.run_test()`` because the handlers
mount real Textual widgets and exercise `is_mounted` / `_body` semantics
that pure mocks cannot replicate faithfully.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.sub_agent_panel import SubAgentPanel
from hermes_cli.tui.sub_agent_reasoning import (
    SubAgentReasoningRegion,
    SubAgentResponseRegion,
)
from hermes_cli.tui.tool_panel._child import ChildPanel
from hermes_cli.tui.services.tools import _build_subagent_v4_summary


# ─────────────────────────────────────────────────────────────────────────────
# Harness
# ─────────────────────────────────────────────────────────────────────────────


async def _pause(pilot, n: int = 3) -> None:
    for _ in range(n):
        await pilot.pause()


async def _start_app():
    """Construct and start a HermesApp; return (app, pilot_ctx)."""
    from hermes_cli.tui.app import HermesApp
    app = HermesApp(cli=MagicMock())
    return app


def _fake_streaming_block(tool_call_id: str):
    """Build a fake `_active_streaming_blocks` entry whose
    ``_tool_panel._body_pane`` is a real container that can mount widgets."""
    from textual.containers import Vertical
    from types import SimpleNamespace
    body_pane = Vertical()
    tool_panel = SimpleNamespace(_body_pane=body_pane)
    block = SimpleNamespace(_tool_panel=tool_panel)
    return block, body_pane


def _start_kwargs(tool_call_id="parent-tc-1", subagent_id="sub-1", depth=0):
    return {
        "tool_call_id": tool_call_id,
        "subagent_id": subagent_id,
        "depth": depth,
    }


# ─────────────────────────────────────────────────────────────────────────────
# SANR-1 — Panel mount on subagent.start
# ─────────────────────────────────────────────────────────────────────────────


class TestSANR1Mount:
    """SANR-1 — subagent.start mounts a SubAgentPanel keyed by subagent_id."""

    @pytest.mark.asyncio
    async def test_subagent_start_mounts_panel_under_delegate_block(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            block, body_pane = _fake_streaming_block("parent-tc-1")
            await app.mount(body_pane)
            app._active_streaming_blocks["parent-tc-1"] = block
            await _pause(pilot)

            svc = app._svc_tools
            svc.handle_subagent_event(
                "subagent.start", "delegate_task", None, None,
                _start_kwargs(),
            )
            await _pause(pilot)

            assert "sub-1" in svc._subagent_panels
            panel = svc._subagent_panels["sub-1"]
            assert isinstance(panel, SubAgentPanel)
            assert panel.parent is body_pane

    @pytest.mark.asyncio
    async def test_subagent_start_indexed_by_subagent_id(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            block, body_pane = _fake_streaming_block("parent-tc-1")
            await app.mount(body_pane)
            app._active_streaming_blocks["parent-tc-1"] = block
            await _pause(pilot)

            svc = app._svc_tools
            svc.handle_subagent_event(
                "subagent.start", None, None, None,
                _start_kwargs(subagent_id="abc"),
            )
            await _pause(pilot)
            assert "abc" in svc._subagent_panels

    @pytest.mark.asyncio
    async def test_subagent_start_propagates_depth(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            block, body_pane = _fake_streaming_block("parent-tc-1")
            await app.mount(body_pane)
            app._active_streaming_blocks["parent-tc-1"] = block
            await _pause(pilot)

            svc = app._svc_tools
            svc.handle_subagent_event(
                "subagent.start", None, None, None,
                _start_kwargs(depth=2),
            )
            await _pause(pilot)
            assert svc._subagent_panels["sub-1"]._depth == 2

    @pytest.mark.asyncio
    async def test_subagent_start_no_block_falls_back_to_message_panel(self):
        """No streaming block for the tool_call_id → mount under current_message."""
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            # No entry in _active_streaming_blocks. Make sure current_message exists.
            output = svc._get_output_panel()
            assert output is not None
            output.new_message()  # creates current_message
            await _pause(pilot)

            svc.handle_subagent_event(
                "subagent.start", None, None, None,
                _start_kwargs(tool_call_id="ghost", subagent_id="sub-fb"),
            )
            await _pause(pilot)
            assert "sub-fb" in svc._subagent_panels

    @pytest.mark.asyncio
    async def test_subagent_start_no_identity_dropped(self):
        """Missing tool_call_id or subagent_id → no mount, no exception."""
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            await _pause(pilot)
            svc.handle_subagent_event(
                "subagent.start", None, None, None,
                {"tool_call_id": None, "subagent_id": "x"},
            )
            svc.handle_subagent_event(
                "subagent.start", None, None, None,
                {"tool_call_id": "x", "subagent_id": None},
            )
            assert "x" not in svc._subagent_panels
            assert None not in svc._subagent_panels

    @pytest.mark.asyncio
    async def test_subagent_tool_before_panel_mounted_dropped(self):
        """Race-guard: subagent.tool arriving before the panel finishes
        compose() must not crash. The _lookup_ready_panel guard returns
        None until is_mounted is True and _body is populated."""
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            # Insert a not-mounted panel into the index to simulate the race.
            stub_panel = SubAgentPanel()
            svc._subagent_panels["sub-race"] = stub_panel
            # Helper must reject: panel is not mounted yet.
            assert svc._lookup_ready_panel({"subagent_id": "sub-race"}) is None
            # Dispatch tool event — should be a no-op, not a crash.
            svc.handle_subagent_event(
                "subagent.tool", "read_file", "x", {"path": "x"},
                {"subagent_id": "sub-race", "tool_call_id": "child-tc"},
            )
            assert "child-tc" not in svc._nested_child_panels_by_tool_call_id


# ─────────────────────────────────────────────────────────────────────────────
# SANR-2 — Nested ChildPanels on subagent.tool / subagent.tool_complete
# ─────────────────────────────────────────────────────────────────────────────


async def _mount_panel(app, pilot, subagent_id="sub-1", depth=0):
    """Helper: emit subagent.start with a real streaming block; return panel."""
    block, body_pane = _fake_streaming_block(f"parent-tc-{subagent_id}")
    await app.mount(body_pane)
    app._active_streaming_blocks[f"parent-tc-{subagent_id}"] = block
    await _pause(pilot)
    svc = app._svc_tools
    svc.handle_subagent_event(
        "subagent.start", None, None, None,
        {
            "tool_call_id": f"parent-tc-{subagent_id}",
            "subagent_id": subagent_id,
            "depth": depth,
        },
    )
    await _pause(pilot)
    return svc._subagent_panels[subagent_id]


class TestSANR2NestedChildren:
    """SANR-2 — child tool calls render as nested ChildPanels."""

    @pytest.mark.asyncio
    async def test_tool_event_mounts_child_panel(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.tool", "read_file", "file.py", {"path": "file.py"},
                {"subagent_id": "sub-1", "tool_call_id": "child-1", "depth": 0},
            )
            await _pause(pilot)
            assert "child-1" in svc._nested_child_panels_by_tool_call_id
            child = svc._nested_child_panels_by_tool_call_id["child-1"]
            assert isinstance(child, ChildPanel)

    @pytest.mark.asyncio
    async def test_tool_complete_sets_result_summary_with_correct_dur_ms(self):
        """`duration` in seconds must become `dur_ms` in ms via *1000."""
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.tool", "read_file", None, None,
                {"subagent_id": "sub-1", "tool_call_id": "child-1"},
            )
            await _pause(pilot)
            child = svc._nested_child_panels_by_tool_call_id.get("child-1")
            # Capture child reference before tool_complete pops it.
            assert child is not None
            svc.handle_subagent_event(
                "subagent.tool_complete", None, None, None,
                {
                    "subagent_id": "sub-1", "tool_call_id": "child-1",
                    "duration": 1.5, "is_error": False,
                },
            )
            await _pause(pilot)
            rs = child._result_summary_v4
            assert rs is not None
            assert rs.dur_ms == 1500

    @pytest.mark.asyncio
    async def test_tool_complete_propagates_error_kind(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.tool", "read_file", None, None,
                {"subagent_id": "sub-1", "tool_call_id": "child-1"},
            )
            await _pause(pilot)
            child = svc._nested_child_panels_by_tool_call_id["child-1"]
            svc.handle_subagent_event(
                "subagent.tool_complete", None, None, None,
                {
                    "subagent_id": "sub-1", "tool_call_id": "child-1",
                    "duration": 0.5, "is_error": True, "error_kind": "EACCES",
                },
            )
            await _pause(pilot)
            assert child._result_summary_v4.is_error is True
            assert child._result_summary_v4.error_kind == "EACCES"

    @pytest.mark.asyncio
    async def test_tool_complete_increments_panel_error_count(self):
        """Error completion increments SubAgentPanel.error_count via
        the existing _notify_child_complete path (not a manual call)."""
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.tool", "read_file", None, None,
                {"subagent_id": "sub-1", "tool_call_id": "child-1"},
            )
            await _pause(pilot)
            svc.handle_subagent_event(
                "subagent.tool_complete", None, None, None,
                {
                    "subagent_id": "sub-1", "tool_call_id": "child-1",
                    "duration": 0.1, "is_error": True, "error_kind": "EACCES",
                },
            )
            await _pause(pilot)
            assert panel.error_count == 1

    @pytest.mark.asyncio
    async def test_two_concurrent_children_no_crosstalk(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            for tc in ("c-a", "c-b"):
                svc.handle_subagent_event(
                    "subagent.tool", "read_file", None, None,
                    {"subagent_id": "sub-1", "tool_call_id": tc},
                )
            await _pause(pilot)
            for tc in ("c-a", "c-b"):
                svc.handle_subagent_event(
                    "subagent.tool_complete", None, None, None,
                    {"subagent_id": "sub-1", "tool_call_id": tc,
                     "duration": 0.1, "is_error": False},
                )
            await _pause(pilot)
            assert panel.child_count == 2
            assert panel.error_count == 0

    @pytest.mark.asyncio
    async def test_unknown_subagent_id_dropped(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.tool", "read_file", None, None,
                {"subagent_id": "ghost", "tool_call_id": "child-x"},
            )
            await _pause(pilot)
            assert "child-x" not in svc._nested_child_panels_by_tool_call_id

    @pytest.mark.asyncio
    async def test_tool_complete_does_not_double_count(self):
        """ChildPanel.set_result_summary already calls _notify_child_complete;
        Spec C handler must NOT also call it directly."""
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.tool", "read_file", None, None,
                {"subagent_id": "sub-1", "tool_call_id": "child-1"},
            )
            await _pause(pilot)
            svc.handle_subagent_event(
                "subagent.tool_complete", None, None, None,
                {"subagent_id": "sub-1", "tool_call_id": "child-1",
                 "duration": 0.1, "is_error": True, "error_kind": "EACCES"},
            )
            await _pause(pilot)
            # error_count should be exactly 1, not 2 (double-count regression).
            assert panel.error_count == 1


# ─────────────────────────────────────────────────────────────────────────────
# SANR-3 — Reasoning region
# ─────────────────────────────────────────────────────────────────────────────


class TestSANR3Reasoning:

    @pytest.mark.asyncio
    async def test_reasoning_open_mounts_region_at_top_of_body(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.reasoning_open", None, None, None,
                {"subagent_id": "sub-1"},
            )
            await _pause(pilot)
            assert isinstance(panel._reasoning_region, SubAgentReasoningRegion)
            assert panel._body.children[0] is panel._reasoning_region

    @pytest.mark.asyncio
    async def test_reasoning_delta_appends_and_renders(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.reasoning_open", None, None, None,
                {"subagent_id": "sub-1"},
            )
            await _pause(pilot)
            for chunk in ("hello ", "world", "!"):
                svc.handle_subagent_event(
                    "subagent.reasoning_delta", None, chunk, None,
                    {"subagent_id": "sub-1"},
                )
            await _pause(pilot)
            region = panel._reasoning_region
            assert "".join(region._buffer) == "hello world!"

    @pytest.mark.asyncio
    async def test_reasoning_delta_without_open_dropped(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.reasoning_delta", None, "x", None,
                {"subagent_id": "sub-1"},
            )
            await _pause(pilot)
            assert getattr(panel, "_reasoning_region", None) is None

    @pytest.mark.asyncio
    async def test_reasoning_close_calls_finalize(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.reasoning_open", None, None, None,
                {"subagent_id": "sub-1"},
            )
            await _pause(pilot)
            svc.handle_subagent_event(
                "subagent.reasoning_close", None, None, None,
                {"subagent_id": "sub-1"},
            )
            await _pause(pilot)
            assert panel._reasoning_region._finalized is True

    @pytest.mark.asyncio
    async def test_legacy_thinking_event_ignored(self):
        """subagent.thinking — not rendered by Spec C (legacy consumer event)."""
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.thinking", None, "x", None,
                {"subagent_id": "sub-1"},
            )
            await _pause(pilot)
            assert getattr(panel, "_reasoning_region", None) is None

    @pytest.mark.asyncio
    async def test_reasoning_reopen_after_close_reuses_region(self):
        """Re-open after close: idempotent — same region instance, no duplicate."""
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.reasoning_open", None, None, None,
                {"subagent_id": "sub-1"},
            )
            await _pause(pilot)
            first = panel._reasoning_region
            svc.handle_subagent_event(
                "subagent.reasoning_close", None, None, None,
                {"subagent_id": "sub-1"},
            )
            svc.handle_subagent_event(
                "subagent.reasoning_open", None, None, None,
                {"subagent_id": "sub-1"},
            )
            await _pause(pilot)
            # Same instance: idempotent open guard returned early.
            assert panel._reasoning_region is first


# ─────────────────────────────────────────────────────────────────────────────
# SANR-4 — Response region
# ─────────────────────────────────────────────────────────────────────────────


class TestSANR4Response:

    @pytest.mark.asyncio
    async def test_response_region_mounted_on_complete_with_summary(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "sub-1", "status": "completed",
                 "duration_seconds": 1.0, "summary": "all done"},
            )
            await _pause(pilot)
            responses = [c for c in panel._body.children
                         if isinstance(c, SubAgentResponseRegion)]
            assert len(responses) == 1
            # Verify text content
            assert "all done" in responses[0]._text

    @pytest.mark.asyncio
    async def test_no_response_region_on_error_complete(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "sub-1", "status": "failed",
                 "duration_seconds": 1.0, "summary": "boom"},
            )
            await _pause(pilot)
            responses = [c for c in panel._body.children
                         if isinstance(c, SubAgentResponseRegion)]
            assert responses == []

    @pytest.mark.asyncio
    async def test_no_response_region_on_empty_summary(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "sub-1", "status": "completed",
                 "duration_seconds": 1.0, "summary": ""},
            )
            await _pause(pilot)
            responses = [c for c in panel._body.children
                         if isinstance(c, SubAgentResponseRegion)]
            assert responses == []

    @pytest.mark.asyncio
    async def test_response_region_under_panel_index_cleared(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "sub-1", "status": "completed",
                 "duration_seconds": 1.0, "summary": "ok"},
            )
            await _pause(pilot)
            assert "sub-1" not in svc._subagent_panels


# ─────────────────────────────────────────────────────────────────────────────
# SANR-5 — Completion finalisation
# ─────────────────────────────────────────────────────────────────────────────


class TestSANR5Complete:

    @pytest.mark.asyncio
    async def test_complete_marks_subtree_done_with_no_children(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "sub-1", "status": "completed",
                 "duration_seconds": 1.0, "summary": "x"},
            )
            await _pause(pilot)
            assert panel.subtree_done is True

    @pytest.mark.asyncio
    async def test_complete_clears_index(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "sub-1", "status": "completed",
                 "duration_seconds": 1.0, "summary": "x"},
            )
            await _pause(pilot)
            assert "sub-1" not in svc._subagent_panels

    @pytest.mark.asyncio
    async def test_complete_with_failed_status_sets_panel_error_class(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel = await _mount_panel(app, pilot)
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "sub-1", "status": "failed",
                 "duration_seconds": 1.0, "summary": ""},
            )
            await _pause(pilot)
            # SubAgentHeader.set_error adds class --error to the header.
            assert panel._header.has_class("--error")


# ─────────────────────────────────────────────────────────────────────────────
# SANR-6 — Concurrent sibling subagents
# ─────────────────────────────────────────────────────────────────────────────


class TestSANR6Concurrent:

    @pytest.mark.asyncio
    async def test_two_subagents_no_event_crosstalk(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel_a = await _mount_panel(app, pilot, subagent_id="A")
            panel_b = await _mount_panel(app, pilot, subagent_id="B")
            for sid, tc in (("A", "tc-a"), ("B", "tc-b")):
                svc.handle_subagent_event(
                    "subagent.tool", "read_file", None, None,
                    {"subagent_id": sid, "tool_call_id": tc},
                )
            await _pause(pilot)
            for sid, tc in (("A", "tc-a"), ("B", "tc-b")):
                svc.handle_subagent_event(
                    "subagent.tool_complete", None, None, None,
                    {"subagent_id": sid, "tool_call_id": tc,
                     "duration": 0.1, "is_error": False},
                )
            await _pause(pilot)
            assert panel_a.child_count == 1
            assert panel_b.child_count == 1

    @pytest.mark.asyncio
    async def test_two_subagents_mixed_outcomes(self):
        app = await _start_app()
        async with app.run_test() as pilot:
            svc = app._svc_tools
            panel_a = await _mount_panel(app, pilot, subagent_id="A")
            panel_b = await _mount_panel(app, pilot, subagent_id="B")
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "A", "status": "completed",
                 "duration_seconds": 0.1, "summary": "ok"},
            )
            svc.handle_subagent_event(
                "subagent.complete", None, None, None,
                {"subagent_id": "B", "status": "failed",
                 "duration_seconds": 0.1, "summary": ""},
            )
            await _pause(pilot)
            assert panel_a.subtree_done is True
            assert panel_b.subtree_done is True
            assert panel_b._header.has_class("--error")
            assert not panel_a._header.has_class("--error")


# ─────────────────────────────────────────────────────────────────────────────
# Helper coverage — _build_subagent_v4_summary
# ─────────────────────────────────────────────────────────────────────────────


class TestBuildSubagentV4Summary:
    """Direct unit coverage of the duration/status helper."""

    def test_tool_complete_path_uses_duration_in_seconds(self):
        rs = _build_subagent_v4_summary(
            {"duration": 2.5, "is_error": False},
            duration_key="duration", is_error_from_status=False,
        )
        # dur_ms is a sidecar; is_error/error_kind delegate to inner ResultSummaryV4
        assert rs.dur_ms == 2500
        assert rs.is_error is False
        assert rs.error_kind is None
        # Real ResultSummaryV4 fields must also be present (no AttributeError)
        assert rs.primary is None
        assert rs.chips == ()

    def test_subagent_complete_path_uses_duration_seconds_and_status(self):
        rs = _build_subagent_v4_summary(
            {"duration_seconds": 3.0, "status": "failed"},
            duration_key="duration_seconds", is_error_from_status=True,
        )
        assert rs.dur_ms == 3000
        assert rs.is_error is True
        assert rs.error_kind == "failed"
        assert rs.primary is None
