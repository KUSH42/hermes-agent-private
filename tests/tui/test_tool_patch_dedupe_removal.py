"""PDD — patch dedupe removal and terminal cleanup.

Spec: /home/xush/.hermes/spec_tool_patch_dedupe_removal.md (PDD-1..PDD-5).
Each class covers one issue and lands in its own commit.
"""
from __future__ import annotations

import inspect
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.agent_phase import Phase
from hermes_cli.tui.services.tools import ToolCallState, ToolRenderingService
from tests.tui.test_tool_call_system_audit_round2 import _make_service, _make_view
# Importing the fixture into this namespace makes pytest collect it here.
from tests.tui.test_tool_generation_pairing import _calls, _cli, ctx  # noqa: F401
from tests.tui.test_transcript_panel_integration import produce, settle

_CLI_PY = Path(__file__).resolve().parents[2] / "cli.py"


def _open_call(svc, tool_call_id, tool_name, state=ToolCallState.STREAMING):
    """Seed one open call: a view and its active block (the map carries the count)."""
    view = _make_view(tool_call_id=tool_call_id, tool_name=tool_name, state=state)
    svc._tool_views_by_id[tool_call_id] = view
    svc.app._active_streaming_blocks[tool_call_id] = view.block
    return view


class TestPdd1PatchDedupe:
    def test_regression_pdd_1_second_patch_on_same_path_keeps_block(self, monkeypatch):
        """The second block is the only display of the second edit; removing it loses the edit."""
        import agent.display as display
        inst, tui = _cli(monkeypatch)
        # Lets the pre-fix code reach its remove call; the post-fix code ignores it.
        inst._pending_patch_paths = {}
        args = {"path": "synthetic.py"}
        inst._on_tool_start("call-a", "patch", args)
        inst._on_tool_start("call-b", "patch", args)

        started = [call_args[0] for call_args, _kwargs in _calls(tui, "start_tool_call")]
        assert started == ["call-a", "call-b"]
        assert _calls(tui, "remove_streaming_tool_block") == []

        monkeypatch.setattr(display, "extract_edit_diff",
                            lambda *a, **k: "--- a/synthetic.py\n+++ b/synthetic.py\n@@ -1 +1 @@\n-old\n+new\n")
        tui.call_from_thread.side_effect = lambda fn, *a, **k: fn(*a, **k)
        inst._pending_edit_snapshots["call-b"] = object()
        inst._stream_lines_emitted = {}
        inst.tool_progress_mode = "compact"
        inst._on_tool_complete_body("call-b", "patch", args, '{"success": true}',
                                    attempt="synthetic-attempt")

        tui.complete_tool_call.assert_called_once()
        assert tui.complete_tool_call.call_args.args[0] == "call-b"
        assert tui.complete_tool_call.call_args.kwargs["diff_lines"]

    def test_pdd_1_cli_has_no_patch_path_tracker(self):
        """A per-path tracker is the mechanism that merged distinct calls; this pins its removal."""
        assert "_pending_patch_paths" not in _CLI_PY.read_text(encoding="utf-8")


class TestPdd2RemovePathDeleted:
    def test_pdd_2_remove_streaming_tool_block_is_deleted(self):
        """The method bypassed terminal cleanup; with no caller it must not stay available."""
        from hermes_cli.tui.app import HermesApp
        assert not hasattr(ToolRenderingService, "remove_streaming_tool_block")
        assert not hasattr(HermesApp, "remove_streaming_tool_block")

    def test_pdd_2_ingress_has_no_remove_kind(self):
        """The ingress kind closed attempts and dropped later completions."""
        from hermes_cli.tui.services import stream_ingress
        assert "remove_streaming_tool_block" not in stream_ingress.STREAM_CALLBACKS
        assert "remove_streaming_tool_block" not in Path(stream_ingress.__file__).read_text(encoding="utf-8")


class TestPdd3ActiveBlockRelease:
    def test_regression_pdd_3_cancel_releases_active_block_and_phase(self):
        """A cancelled call that stays counted keeps the status bar in the tool phase."""
        svc = _make_service(agent_running=True)
        view = _open_call(svc, "tid-1", "read_file", ToolCallState.STARTED)
        svc.app.status_phase = Phase.TOOL_EXEC
        svc.app._active_tool_name = "read_file"

        with patch.object(svc, "_panel_for_block", return_value=None):
            svc.cancel_tool_call(tool_call_id="tid-1")

        assert "tid-1" not in svc.app._active_streaming_blocks
        assert svc._open_tool_count == 0
        assert svc.app._active_tool_name == ""
        assert svc.app.status_phase == Phase.REASONING
        assert view.state == ToolCallState.CANCELLED
        view.block.remove.assert_not_called()  # a cancelled block stays mounted

    def test_pdd_3_close_with_diff_releases_active_block_and_tool_name(self):
        """Every patch completion uses this close; it must keep the other call's name."""
        svc = _make_service(agent_running=True)
        view_a = _open_call(svc, "A", "patch")
        _open_call(svc, "B", "read_file")
        svc.app._active_tool_name = "read_file"

        with patch.object(svc, "_get_output_panel", return_value=None):
            svc.close_streaming_tool_block_with_diff(
                "A", duration="1ms", is_error=False, diff_lines=["+x"], header_stats=None)

        assert svc._open_tool_count == 1
        assert "B" in svc.app._active_streaming_blocks
        assert "A" not in svc.app._active_streaming_blocks
        assert svc.app._active_tool_name == "read_file"
        view_a.block.complete.assert_called_once()

        with patch.object(svc, "_get_output_panel", return_value=None):
            svc.close_streaming_tool_block_with_diff(
                "B", duration="1ms", is_error=False, diff_lines=["+y"], header_stats=None)

        assert svc._open_tool_count == 0
        assert svc.app._active_tool_name == ""
        assert svc.app.status_phase == Phase.REASONING

    @pytest.mark.asyncio
    async def test_regression_pdd_3_preemption_counts_one_open_call(self, ctx):  # noqa: F811
        """Count drift per preemption keeps the phase from returning to reasoning."""
        args = {"command": "printf synthetic"}
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "terminal",
                      args, 0, attempt="a1")
        await settle(ctx)
        first = ctx.app._active_streaming_blocks["synthetic-call"]
        p1 = first._tool_panel

        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "terminal",
                      args, 0, attempt="a2")
        await settle(ctx)
        second = ctx.app._active_streaming_blocks["synthetic-call"]
        p2 = second._tool_panel

        assert second is not first
        assert ctx.svc._open_tool_count == 1
        assert ctx.app.status_phase == Phase.TOOL_EXEC
        # Guarantee 8 exception b: the replaced panel stays mounted above its successor.
        assert p1.is_attached
        assert p1.parent.children.index(p1) < p1.parent.children.index(p2)

    def test_pdd_3_cancel_keeps_other_owner_active_tool_name(self):
        """The status bar must keep naming the call that still runs."""
        svc = _make_service(agent_running=True)
        _open_call(svc, "A", "execute_code", ToolCallState.STARTED)
        _open_call(svc, "B", "read_file", ToolCallState.STARTED)
        svc.app._active_tool_name = "read_file"

        with patch.object(svc, "_panel_for_block", return_value=None):
            svc.cancel_tool_call(tool_call_id="A")

        assert svc._open_tool_count == 1
        assert "B" in svc.app._active_streaming_blocks
        assert svc.app._active_tool_name == "read_file"

    def test_pdd_3_complete_after_cancel_does_not_double_release(self):
        """A late completion must not release another call's unit."""
        svc = _make_service(agent_running=True)
        _open_call(svc, "A", "execute_code", ToolCallState.STARTED)
        block_b = _open_call(svc, "B", "read_file", ToolCallState.STARTED).block

        with patch.object(svc, "_panel_for_block", return_value=None):
            svc.cancel_tool_call(tool_call_id="A")
        with patch.object(svc, "_get_output_panel", return_value=None):
            svc.complete_tool_call(
                "A", tool_name="execute_code", args={}, raw_result="",
                is_error=False, summary=None)

        assert svc._open_tool_count == 1
        assert svc.app._active_streaming_blocks == {"B": block_b}

    def test_pdd_3_complete_releases_once_through_close_and_terminalize(self):
        """Guard: completion runs close and terminalize; a second release would end the phase early."""
        svc = _make_service(agent_running=True)
        _open_call(svc, "A", "execute_code", ToolCallState.STARTED)
        _open_call(svc, "B", "read_file", ToolCallState.STARTED)
        svc.app.status_phase = Phase.TOOL_EXEC

        with patch.object(svc, "_get_output_panel", return_value=None), \
                patch.object(svc, "_panel_for_block", return_value=None):
            svc.complete_tool_call(
                "A", tool_name="execute_code", args={}, raw_result="",
                is_error=False, summary=None)

        assert svc._open_tool_count == 1
        assert "B" in svc.app._active_streaming_blocks
        assert svc.app.status_phase == Phase.TOOL_EXEC


class TestPdd4OpenCountOwner:
    def test_pdd_4_open_count_reads_active_blocks(self):
        """A second writable count is how cancel and preemption drifted; the map is the only owner."""
        svc = _make_service(agent_running=True)
        _open_call(svc, "A", "execute_code")
        _open_call(svc, "B", "read_file")
        assert svc._open_tool_count == 2

        with patch.object(svc, "_get_output_panel", return_value=None):
            svc.close_streaming_tool_block("A", duration="1ms", is_error=False)
        assert svc._open_tool_count == 1

        with pytest.raises(AttributeError):
            svc._open_tool_count = 5

    @pytest.mark.asyncio
    async def test_pdd_4_turn_end_clear_zeroes_open_count(self, ctx):  # noqa: F811
        """Between turn end and the next turn start the old count stayed above 0 for vanished blocks."""
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "terminal",
                      {"command": "printf synthetic"}, 0, attempt="a1")
        await settle(ctx)
        assert "synthetic-call" in ctx.app._active_streaming_blocks
        assert ctx.svc._open_tool_count == 1

        ctx.app._svc_lifecycle.lc_clear_streaming_blocks()

        assert ctx.svc._open_tool_count == 0

    def test_pdd_4_streaming_tool_count_reactive_deleted(self):
        """The reactive had no reader; a write-only copy can only drift."""
        from hermes_cli.tui.app import HermesApp
        assert not hasattr(HermesApp, "_streaming_tool_count")


class TestPdd5TerminalizeSignature:
    def test_pdd_5_terminalize_has_no_visual_flags(self):
        """The flags promised a removal the helper never performs; a caller could leave a block mounted."""
        params = inspect.signature(ToolRenderingService._terminalize_tool_view).parameters
        assert "remove_visual" not in params
        assert "delete_view" not in params
