"""SLI — blocked tool generation-slot identity.

Spec: /home/xush/.hermes/spec_tool_blocked_slot_identity.md (SLI-2, SLI-3).
If policy blocks the first of two same-name calls, the survivor must keep its
own generation panel. The blocked call consumes its slot in the CLI, and a
generation-only cancellation removes only the blocked, unstarted panel.

Integration gate: ``test_sli_3_ord_survivor_retains_own_anchor_after_block_and_reload``
passes in ``tests/tui/test_tool_mount_order.py`` with ORD admission records.
"""
from __future__ import annotations

import asyncio
import collections
import json
from dataclasses import replace

import pytest

import run_agent
from hermes_cli.tui.services.stream_ingress import StreamDeliveryError
from hermes_cli.tui.services.tools import ToolCallState
from tests.agent.test_tool_blocked_callback import PATHS, _block_by_plugin, _make_agent
from tests.tui.test_tool_generation_pairing import (  # noqa: F401 - ctx is a fixture
    _calls,
    _cli,
    _repairing_agent,
    ctx,
    gen_view,
    generation_shell_gone,
    ledger_state,
    tool_panels,
    until,
)
from tests.tui.test_transcript_panel_integration import produce, settle

ARGS_A = {"command": "printf synthetic-a"}
ARGS_B = {"command": "printf synthetic-b"}


def _run_executor(monkeypatch, agent, path, calls):
    """Run a real executor entry point with tool execution mocked out."""
    agent._invoke_tool = lambda *a, **k: json.dumps({"output": "synthetic", "exit_code": 0})
    monkeypatch.setattr(run_agent, "handle_function_call",
                        lambda *a, **k: json.dumps({"output": "synthetic", "exit_code": 0}))
    from types import SimpleNamespace
    message = SimpleNamespace(content="", tool_calls=[
        SimpleNamespace(id=call_id, function=SimpleNamespace(name="terminal", arguments=json.dumps(args)))
        for call_id, args in calls])
    getattr(agent, path)(message, [], "synthetic-task")


def _cancels(tui):
    return [kwargs for args, kwargs in _calls(tui, "cancel_tool_call") if not args]


# ---------------------------------------------------------------------------
# SLI-2 — the CLI consumes blocked slots with the start rule
# ---------------------------------------------------------------------------


class TestBlockedSlotCLI:
    @pytest.mark.parametrize("path", PATHS)
    def test_gpr_3_blocked_same_name_call_does_not_consume_allowed_slot(self, monkeypatch, path):
        """The deferred GPR gap: the survivor must not adopt the blocked call's panel."""
        inst, tui = _cli(monkeypatch)
        _block_by_plugin(monkeypatch, {ARGS_A["command"]})
        agent = _make_agent(tool_start_callback=inst._on_tool_start,
                            tool_blocked_callback=inst._on_tool_blocked)
        inst.agent = agent
        inst._on_tool_gen_start(0, "terminal")
        inst._on_tool_gen_start(1, "terminal")
        _run_executor(monkeypatch, agent, path, [("call-0", ARGS_A), ("call-1", ARGS_B)])
        assert _cancels(tui) == [{"gen_index": 0, "generated_name": "terminal"}]
        (args, kwargs), = _calls(tui, "start_tool_call")
        assert (args[0], args[3]) == ("call-1", 1)
        assert "generated_name" not in kwargs
        assert inst._pending_gen_index == {}

    def test_sli_2_repaired_block_consumes_original_name_slot(self, monkeypatch):
        """A repaired block cancels its original-name slot; the exact-name queue stays."""
        inst, tui = _cli(monkeypatch, agent=_repairing_agent({"patch"}))
        inst._on_tool_gen_start(2, "Patch_tool")
        inst._on_tool_gen_start(5, "patch")
        inst._on_tool_blocked("blocked-call", "patch", {})
        inst._on_tool_start("allowed-call", "patch", {})
        assert _cancels(tui) == [{"gen_index": 2, "generated_name": "Patch_tool"}]
        (args, kwargs), = _calls(tui, "start_tool_call")
        assert args[3] == 5 and "generated_name" not in kwargs

    def test_sli_2_sparse_generation_indices_are_not_batch_ordinals(self, monkeypatch):
        """Slot numbers come from the provider; a batch ordinal would cancel the wrong panel."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(2, "terminal")
        inst._on_tool_gen_start(5, "terminal")
        inst._on_tool_blocked("blocked-call", "terminal", ARGS_A)
        inst._on_tool_start("allowed-call", "terminal", ARGS_B)
        assert _cancels(tui) == [{"gen_index": 2, "generated_name": "terminal"}]
        (args, _kwargs), = _calls(tui, "start_tool_call")
        assert args[3] == 5

    def test_sli_2_unmatched_block_does_not_cancel_another_name(self, monkeypatch):
        """No guessed cancellation: another tool's panel must survive an unmatched block."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "read_file")
        inst._on_tool_blocked("blocked-call", "terminal", ARGS_A)
        assert _calls(tui, "cancel_tool_call") == []
        assert inst._pending_gen_index == {"read_file": collections.deque([0])}
        assert inst._gen_boundary_pending is True

    def test_sli_2_blocks_only_response_marks_next_generation_boundary(self, monkeypatch):
        """A response whose calls were all blocked must not leave stale slots for the next."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal")
        inst._on_tool_gen_start(1, "terminal")
        inst._on_tool_gen_start(2, "read_file")
        inst._on_tool_blocked("call-0", "terminal", ARGS_A)
        inst._on_tool_blocked("call-1", "terminal", ARGS_B)
        inst._on_tool_gen_start(5, "search_files")
        (_args, kwargs), = [c for c in _calls(tui, "open_tool_generation") if c[0][0] == 5]
        assert kwargs["new_response"] is True
        assert inst._pending_gen_index == {"search_files": collections.deque([5])}

    def test_sli_2_retry_preserves_pending_generation_after_block(self, monkeypatch):
        """A user retry is not a streamed call; it must not take the survivor's slot."""
        inst, tui = _cli(monkeypatch, pending_retry={"retry-attempt": object()})
        inst._on_tool_gen_start(0, "terminal")
        inst._on_tool_gen_start(1, "terminal")
        inst._on_tool_blocked("call-0", "terminal", ARGS_A)
        boundary = inst._gen_boundary_pending
        inst._on_tool_start("earlier-call", "terminal", ARGS_A, attempt="retry-attempt")
        assert inst._pending_gen_index == {"terminal": collections.deque([1])}
        assert inst._gen_boundary_pending is boundary
        inst._on_tool_start("call-1", "terminal", ARGS_B, attempt="survivor-attempt")
        retry, survivor = _calls(tui, "start_tool_call")
        assert retry[0][3] is None and retry[1]["is_retry"] is True
        assert survivor[0][3] == 1

    @pytest.mark.parametrize("path", PATHS)
    def test_sli_2_block_dispatch_failure_prevents_later_wrong_pairing(self, monkeypatch, path):
        """A lost cancellation must stop the turn, not let the survivor take slot 0."""
        inst, tui = _cli(monkeypatch)
        record = tui.call_from_thread.side_effect

        def fail_cancel(fn, *args, **kwargs):
            if fn is tui.cancel_tool_call:
                raise RuntimeError("synthetic dispatch failure")
            record(fn, *args, **kwargs)

        tui.call_from_thread.side_effect = fail_cancel
        _block_by_plugin(monkeypatch, {ARGS_A["command"]})
        agent = _make_agent(tool_start_callback=inst._on_tool_start,
                            tool_blocked_callback=inst._on_tool_blocked)
        inst.agent = agent
        inst._on_tool_gen_start(0, "terminal")
        inst._on_tool_gen_start(1, "terminal")
        with pytest.raises(StreamDeliveryError) as raised:
            _run_executor(monkeypatch, agent, path, [("call-0", ARGS_A), ("call-1", ARGS_B)])
        assert raised.value.reason == "projection"
        assert isinstance(raised.value.__cause__, RuntimeError)
        assert _calls(tui, "start_tool_call") == []
        assert agent._interrupt_requested


# ---------------------------------------------------------------------------
# SLI-3 — generation-only cancellation crosses ingress and releases ownership
# ---------------------------------------------------------------------------


def _live_cli(ctx, monkeypatch, agent=None):  # noqa: F811
    """HermesCLI without __init__, wired to the mounted app's production ingress."""
    import cli as cli_module
    inst, _tui = _cli(monkeypatch, agent=agent)
    monkeypatch.setattr(cli_module, "_hermes_app", ctx.app)
    return inst


def _tool_entries(ctx):  # noqa: F811
    return [entry for entry in ctx.service._entries.values() if entry["kind"] == "tool"]


def _cancel_event(ctx, gen_index, generated_name):  # noqa: F811
    ingress = ctx.app._stream_ingress
    return ingress.event("cancel_tool_call", (), dict(gen_index=gen_index, generated_name=generated_name),
                         ctx.app.cancel_tool_call)


@pytest.mark.asyncio
class TestBlockedSlotIngress:
    async def test_sli_3_ingress_admits_generation_cancel_without_started_attempt(self, ctx):  # noqa: F811
        """A blocked call has no attempt; required admission must not reject its cancel."""
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal")
        await settle(ctx)
        view = gen_view(ctx, 0)
        event = _cancel_event(ctx, 0, "terminal")
        assert (event.source_id, event.attempt, event.generation_index, event.tool_name) == (
            None, None, 0, "terminal")
        await produce(ctx, ctx.app.cancel_tool_call, gen_index=0, generated_name="terminal")
        await settle(ctx)
        await until(ctx, lambda: generation_shell_gone(view))
        assert ctx.app._stream_ingress.failure is None
        assert ctx.svc._tool_views_by_gen_index == {}
        assert tool_panels(ctx) == []

    async def test_sli_3_generation_cancel_writes_no_terminal_archive_entry(self, ctx):  # noqa: F811
        """An unstarted blocked call never executed, so the archive must not record it."""
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal")
        await settle(ctx)
        view = gen_view(ctx, 0)
        tool_entries, live_entries = _tool_entries(ctx), dict(ctx.service._tool_entries)
        await produce(ctx, ctx.app.cancel_tool_call, gen_index=0, generated_name="terminal")
        await settle(ctx)
        # The cancel took effect; it was admitted, not rejected before capture.
        await until(ctx, lambda: generation_shell_gone(view))
        assert _tool_entries(ctx) == tool_entries == []
        assert dict(ctx.service._tool_entries) == live_entries

    async def test_sli_3_blocked_panel_removed_survivor_keeps_widget_identity(self, ctx, monkeypatch):  # noqa: F811
        """Execution output must land in the survivor's own placed panel."""
        inst = _live_cli(ctx, monkeypatch)
        arguments = json.dumps(ARGS_A)
        for index in (0, 1):
            await asyncio.to_thread(inst._on_tool_gen_start, index, "terminal")
            await asyncio.to_thread(inst._on_tool_gen_args_delta, index, "terminal", arguments, arguments)
        await settle(ctx)
        blocked, survivor = gen_view(ctx, 0), gen_view(ctx, 1)
        survivor_panel = survivor.panel
        assert blocked.block._history_generation_reservation is not None

        def block_then_start():
            inst._on_tool_blocked("call-0", "terminal", ARGS_A)
            inst._on_tool_start("call-1", "terminal", ARGS_B, attempt="attempt-1")

        await asyncio.to_thread(block_then_start)
        await settle(ctx)
        await until(ctx, lambda: generation_shell_gone(blocked))
        started = ctx.svc._tool_views_by_id["call-1"]
        assert started.panel is survivor_panel and started.state == ToolCallState.STARTED
        assert tool_panels(ctx) == [survivor_panel]
        assert survivor_panel._history_live_lease is not None
        assert "call-0" not in ctx.svc._tool_views_by_id
        assert [e["metadata"]["tool_call_id"] for e in _tool_entries(ctx)] == ["call-1"]

    async def test_sli_3_cancel_before_mount_ack_releases_only_blocked_capacity(self, ctx, monkeypatch):  # noqa: F811
        """No pause before the cancel: a scheduled mount must not leak the blocked shell."""
        inst = _live_cli(ctx, monkeypatch)
        arguments = json.dumps(ARGS_A)

        def whole_batch():
            for index in (0, 1):
                inst._on_tool_gen_start(index, "terminal")
                inst._on_tool_gen_args_delta(index, "terminal", arguments, arguments)
            inst._on_tool_blocked("call-0", "terminal", ARGS_A)
            inst._on_tool_start("call-1", "terminal", ARGS_B, attempt="attempt-1")

        browse = ctx.app._browse_total
        await asyncio.to_thread(whole_batch)
        await settle(ctx)
        started = ctx.svc._tool_views_by_id["call-1"]
        panels = tool_panels(ctx)
        assert panels == [started.panel]
        assert started.panel._history_live_lease is not None
        assert ctx.svc._tool_views_by_gen_index == {}
        # Two generation blocks opened, the blocked one was released, the survivor adopted.
        assert ctx.app._browse_total == browse + 1

    async def test_sli_3_duplicate_cancel_does_not_release_twice(self, ctx):  # noqa: F811
        """Repeated, absent, adopted, or wrong-name cancels must not touch other panels."""
        for index, name in ((0, "terminal"), (1, "terminal"), (2, "read_file")):
            await produce(ctx, ctx.app.open_tool_generation, index, name)
        await produce(ctx, ctx.app.start_tool_call, "call-1", "terminal", ARGS_B, 1, attempt="attempt-1")
        await settle(ctx)
        blocked, other = gen_view(ctx, 0), gen_view(ctx, 2)
        started = ctx.svc._tool_views_by_id["call-1"]
        browse = ctx.app._browse_total
        await produce(ctx, ctx.app.cancel_tool_call, gen_index=0, generated_name="terminal")
        await settle(ctx)
        await until(ctx, lambda: generation_shell_gone(blocked))
        released = ledger_state(ctx)
        for index, name in ((0, "terminal"), (1, "terminal"), (2, "terminal"), (7, "terminal")):
            await produce(ctx, ctx.app.cancel_tool_call, gen_index=index, generated_name=name)
        await settle(ctx)
        await ctx.pilot.pause(0.1)
        assert ctx.app._browse_total == browse - 1
        assert ledger_state(ctx) == released
        assert started.panel.is_attached and started.state == ToolCallState.STARTED
        assert gen_view(ctx, 2) is other and other.panel.is_attached
        assert sorted(p._tool_name for p in tool_panels(ctx)) == ["read_file", "terminal"]

    async def test_sli_3_cancel_seals_preview_and_allows_next_response_reuse(self, ctx):  # noqa: F811
        """Late deltas for a blocked slot are dropped; the next response's preview still renders."""
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal")
        await settle(ctx)
        ingress = ctx.app._stream_ingress
        first, second = '{"command": ', '"printf synthetic"}'
        # Submitted from the event loop: nothing projects until the test awaits.
        early = ingress.submit(ingress.event("append_generation_args_delta", (0, "terminal", first, first),
                                             {}, ctx.app.append_generation_args_delta))
        cancel = _cancel_event(ctx, 0, "terminal")
        ingress.submit_required(cancel)
        late = ingress.submit(ingress.event("append_generation_args_delta",
                                            (0, "terminal", second, first + second),
                                            {}, ctx.app.append_generation_args_delta))
        assert early.accepted
        assert (late.accepted, late.reason) == (False, "preview-omitted")
        await settle(ctx)
        assert cancel.preview_key not in ingress.sealed and cancel.preview_key not in ingress.omitted
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal", new_response=True)
        arguments = json.dumps(ARGS_B)
        await produce(ctx, ctx.app.append_generation_args_delta, 0, "terminal", arguments, arguments)
        await settle(ctx)
        assert getattr(gen_view(ctx, 0).block, "_history_generation_bytes", 0) > 0

    async def test_sli_3_runtime_cancel_and_stale_generation_cancel_keep_existing_rules(self, ctx):  # noqa: F811
        """Runtime cancels keep attempt checks; stale generation cancels stay rejected."""
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal")
        await produce(ctx, ctx.app.open_tool_generation, 1, "terminal")
        await produce(ctx, ctx.app.start_tool_call, "call-0", "terminal", ARGS_A, 0)
        await settle(ctx)
        started = ctx.svc._tool_views_by_id["call-0"]
        waiting = gen_view(ctx, 1)
        await produce(ctx, ctx.app.cancel_tool_call, "call-0", attempt="stale-attempt")
        await settle(ctx)
        assert started.state == ToolCallState.STARTED
        await produce(ctx, ctx.app.cancel_tool_call, "call-0")
        await settle(ctx)
        assert started.state == ToolCallState.CANCELLED
        (entry,) = _tool_entries(ctx)
        assert entry["metadata"]["phase"] == "CANCELLED"
        ingress = ctx.app._stream_ingress
        event = _cancel_event(ctx, 1, "terminal")
        for stale in (replace(event, turn_id="stale-turn"),
                      replace(event, session_generation=event.session_generation + 1)):
            assert ingress.submit(stale).reason == "stale"
        await settle(ctx)
        assert gen_view(ctx, 1) is waiting and waiting.panel.is_attached

    async def test_sli_3_repaired_incompatible_block_discards_without_replacement(self, ctx, monkeypatch):  # noqa: F811
        """A blocked repaired call needs no WriteFileBlock; only the generic panel goes."""
        from hermes_cli.tui.write_file_block import WriteFileBlock
        inst = _live_cli(ctx, monkeypatch, agent=_repairing_agent({"write_file"}))
        await asyncio.to_thread(inst._on_tool_gen_start, 0, "Write_File")
        await settle(ctx)
        generic = gen_view(ctx, 0)
        assert not isinstance(generic.block, WriteFileBlock)
        await asyncio.to_thread(inst._on_tool_blocked, "call-0", "write_file",
                                {"path": "synthetic.txt", "content": "synthetic"})
        await settle(ctx)
        await until(ctx, lambda: generation_shell_gone(generic))
        assert tool_panels(ctx) == []
        assert list(ctx.shell.query(WriteFileBlock)) == []
        assert ctx.svc._tool_views_by_id == {} and ctx.svc._tool_views_by_gen_index == {}
        assert inst._pending_gen_index == {}
