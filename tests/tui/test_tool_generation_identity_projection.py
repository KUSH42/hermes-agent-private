"""Identity decisions must preserve each call's generation panel and archive boundary."""

import asyncio
import collections
import threading
from types import SimpleNamespace

import pytest

from agent.tool_call_identity import ToolCallIdentity
from hermes_cli.tui.services.tools import ToolCallState, select_generation_candidate
from hermes_cli.tui.services.stream_ingress import StreamDeliveryError
from tests.agent.test_tool_blocked_callback import _make_agent
from tests.agent.test_tool_response_identity_lifecycle import _RecordingLock
from tests.tui.test_tool_generation_pairing import (
    _cli, _calls, _repairing_agent, ctx, gen_view, tool_panels,
)
from tests.tui.test_tool_blocked_slot_identity import _live_cli
from tests.tui.test_tool_mount_order import capture, admit, cold, prose
from tests.tui.test_transcript_panel_integration import produce, settle


def identity(call, response="resp-1"):
    return ToolCallIdentity(response, call)


class TestCliIdentitySelection:
    def test_regression_tgp_1_reordered_same_name_calls_keep_own_slots(self, monkeypatch):
        """Reordered executor calls must not swap same-name panels."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-b"))
        inst._on_tool_gen_start(1, "terminal", identity=identity("id-a"))
        for call in ["id-a", "id-b"]:
            inst._on_tool_start(call, "terminal", {}, identity=identity(call))
        calls = _calls(tui, "start_tool_call")
        assert [args[3] for args, _ in calls] == [1, 0]
        assert all(kw["exact_only"] for _, kw in calls)
        assert inst._pending_gen_index == inst._pending_gen_identity == {}

    def test_regression_tgp_1_missing_preview_does_not_consume_other_slot(self, monkeypatch):
        """A missing preview must not steal a known call's generation."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-b"))
        inst._on_tool_start("id-a", "terminal", {}, identity=identity("id-a"))
        (args, kw), = _calls(tui, "start_tool_call")
        assert args[3] is None and kw["exact_only"]
        assert inst._pending_gen_index == {"terminal": collections.deque([0])}
        assert inst._pending_gen_identity == {0: identity("id-b")}

    def test_tgp_1_unresolved_fallback_skips_identified_slots(self, monkeypatch):
        """An unresolved call can use only unidentified compatible generations."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-a"))
        inst._on_tool_gen_start(1, "terminal", identity=identity(None))
        inst._on_tool_start("id-c", "terminal", {}, identity=identity("id-c"))
        assert _calls(tui, "start_tool_call")[0][0][3] == 1
        assert inst._pending_gen_identity == {0: identity("id-a")}

    def test_tgp_1_repaired_name_matches_by_call_id(self, monkeypatch):
        """A repaired name must retain the original generation selected by ID."""
        inst, tui = _cli(monkeypatch, agent=_repairing_agent({"patch"}))
        inst._on_tool_gen_start(0, "Patch_tool", identity=identity("id-a"))
        inst._on_tool_start("id-a", "patch", {}, identity=identity("id-a"))
        (args, kw), = _calls(tui, "start_tool_call")
        assert args[3] == 0 and kw["generated_name"] == "Patch_tool"
        assert kw["exact_only"]

    def test_tgp_1_incompatible_name_match_keeps_slot_and_warns(self, monkeypatch, caplog):
        """An incompatible producer name must not consume the matched generation."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-a"))
        inst._on_tool_start("id-a", "read_file", {}, identity=identity("id-a"))
        assert _calls(tui, "start_tool_call")[0][0][3] is None
        assert 0 in inst._pending_gen_identity
        assert "terminal" in caplog.text and "read_file" in caplog.text
        assert len([r for r in caplog.records if r.levelname == "WARNING"]) == 1

    def test_tgp_1_blocked_identity_cancels_only_its_slot(self, monkeypatch):
        """Blocking the later generation must preserve the earlier call's panel."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-a"))
        inst._on_tool_gen_start(1, "terminal", identity=identity("id-b"))
        inst._on_tool_blocked("id-b", "terminal", {}, identity=identity("id-b"))
        inst._on_tool_start("id-a", "terminal", {}, identity=identity("id-a"))
        assert _calls(tui, "cancel_tool_call") == [((), {"gen_index": 1, "generated_name": "terminal"})]
        assert _calls(tui, "start_tool_call")[0][0][3] == 0

    def test_identity_dispatch_releases_generation_lock_before_ui_admission(self, monkeypatch):
        """Dispatch must release CLI state protection to preserve the shared lock order."""
        inst, tui = _cli(monkeypatch)
        original = tui.call_from_thread.side_effect

        def dispatch(fn, *args, **kwargs):
            assert inst._gen_state_lock.acquire(blocking=False)
            inst._gen_state_lock.release()
            original(fn, *args, **kwargs)

        tui.call_from_thread.side_effect = dispatch
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-a"))
        inst._on_tool_gen_start(1, "terminal", identity=identity("id-b"))
        inst._on_tool_start("id-a", "terminal", {}, identity=identity("id-a"))
        inst._on_tool_blocked("id-b", "terminal", {}, identity=identity("id-b"))
        inst._on_tool_response_closed("resp-1", "executed")
        assert inst._pending_gen_index == inst._pending_gen_identity == {}

    def test_tgp_1_start_without_identity_keeps_gpr_selection(self, monkeypatch):
        """Legacy starts retain FIFO selection while user retries keep all pending slots."""
        inst, tui = _cli(monkeypatch, pending_retry={"retry": object()})
        inst._on_tool_gen_start(0, "terminal")
        inst._on_tool_start("retry-call", "terminal", {}, attempt="retry", identity=identity("id-x"))
        inst._on_tool_start("legacy-call", "terminal", {})
        retry, legacy = _calls(tui, "start_tool_call")
        assert retry[0][3] is None and "exact_only" not in retry[1]
        assert legacy[0][3] == 0 and "exact_only" not in legacy[1]


class TestSelectorExactOnly:
    def test_tgp_2_selector_exact_only_skips_name_fallbacks(self):
        """An exact-only miss must preserve the same-name generation at another slot."""
        view = SimpleNamespace(tool_name="terminal", state=ToolCallState.GENERATED, generation_sequence=3)
        for index in [None, 7]:
            assert select_generation_candidate({0: view}, {"terminal": [0]}, "terminal", index,
                                               exact_only=True) == (None, None)
        assert select_generation_candidate({0: view}, {}, "terminal") == ((0, 3), None)

    def test_tgp_2_selector_exact_only_keeps_exact_index_adoption(self):
        """An exact compatible generation must remain adoptable without name fallback."""
        view = SimpleNamespace(tool_name="terminal", state=ToolCallState.GENERATED, generation_sequence=3)
        assert select_generation_candidate({0: view}, {}, "terminal", 0, exact_only=True) == ((0, 3), None)
        assert select_generation_candidate({0: view}, {}, "terminal", 0, is_retry=True,
                                           exact_only=True) == (None, None)

    @pytest.mark.asyncio
    async def test_regression_tgp_2_service_start_exact_only_opens_fresh_panel(self, ctx):
        """A direct service start with no selected slot must not steal a same-name panel."""
        ctx.app.open_tool_generation(0, "terminal")
        await ctx.pilot.pause()
        original = gen_view(ctx, 0)
        ctx.app.start_tool_call("c1", "terminal", {}, None, exact_only=True)
        await ctx.pilot.pause()
        assert len(tool_panels(ctx)) == 2
        assert original.state == ToolCallState.GENERATED
        assert ctx.svc._tool_views_by_id["c1"] is not original

    def test_tgp_2_ingress_admission_exact_only_keeps_generation_mount(self, capture):
        """A missed identity selection must retain the other generation's ORD anchor."""
        history, ingress = capture
        admit(capture, "open_tool_generation", 0, "terminal")
        before = dict(ingress.generation_mounts)
        item = admit(capture, "start_tool_call", "c1", "terminal", {}, None, exact_only=True)
        assert item.selected_generation is None
        assert ingress.generation_mounts == before


class TestCliDeliveryLiveness:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ["generation", "delta"])
    @pytest.mark.parametrize("accepting", [True, False])
    async def test_tgp_cli_identity_delivery_releases_response_lock_during_shutdown(self, ctx, monkeypatch, kind, accepting):
        """A stalled UI must not hold the response lock during shutdown admission."""
        inst = _live_cli(ctx, monkeypatch)
        ingress = ctx.app._stream_ingress
        monkeypatch.setattr(ingress, "_schedule", lambda: None)
        agent = _make_agent(tool_gen_callback=inst._on_tool_gen_start,
                            tool_gen_args_delta_callback=inst._on_tool_gen_args_delta,
                            tool_response_callback=inst._on_tool_response_closed)
        response = agent._begin_tool_response()
        if kind == "delta":
            agent._fire_tool_gen_started(0, "terminal", response_id=response, call_id="id-a")
        ingress.accepting = accepting
        entered, release = threading.Event(), threading.Event()
        errors = []
        original = agent.tool_gen_callback if kind == "generation" else agent.tool_gen_args_delta_callback

        def paused(*args, identity=None):
            entered.set()
            assert release.wait(5)
            if kind == "generation":
                original(*args, identity=identity)
            else:
                original(*args)

        if kind == "generation":
            agent.tool_gen_callback = paused
            deliver = lambda: agent._fire_tool_gen_started(0, "terminal", response_id=response, call_id="id-a")
        else:
            agent.tool_gen_args_delta_callback = paused
            deliver = lambda: agent._fire_tool_gen_args_delta(0, "terminal", "{}", "{}", response_id=response)
        lock = _RecordingLock(agent._tool_response_lock)
        agent._tool_response_lock = lock

        def run(fn):
            try:
                fn()
            except StreamDeliveryError as error:
                errors.append(error)  # Assert worker errors after both threads finish.

        worker = threading.Thread(target=lambda: run(deliver), daemon=True)
        retire = threading.Thread(target=lambda: run(agent._end_tool_turn), daemon=True)
        worker.start()
        assert await asyncio.to_thread(entered.wait, 5)
        retire.start()
        assert await asyncio.to_thread(lock.blocked.wait, 5)
        release.set()
        await asyncio.to_thread(worker.join, 5)
        await asyncio.to_thread(retire.join, 5)
        assert not worker.is_alive() and not retire.is_alive()
        assert not agent._tool_response_open
        assert bool(errors) is not accepting
        assert ctx.svc._tool_views_by_gen_index == {}
        before = (dict(inst._pending_gen_index), dict(inst._pending_gen_identity), inst._gen_response_id, ingress.sequence)
        deliver()
        assert (inst._pending_gen_index, inst._pending_gen_identity, inst._gen_response_id, ingress.sequence) == before
        ingress.accepting = True


class TestIdentityPlacement:
    @pytest.mark.asyncio
    async def test_tgp_3_identity_keeps_ord_anchors_sparse_slots_and_reload_order(self, ctx, monkeypatch):
        """Sparse slots and reversed starts must preserve panel ownership and archive order."""
        inst = _live_cli(ctx, monkeypatch)
        await produce(ctx, ctx.app.write_output, "A")
        await asyncio.to_thread(inst._on_tool_gen_start, 1, "terminal", identity=identity("id-b"))
        await produce(ctx, ctx.app.write_output, "B")
        await asyncio.to_thread(inst._on_tool_gen_start, 3, "terminal", identity=identity("id-a"))
        await settle(ctx)
        first, second = gen_view(ctx, 1), gen_view(ctx, 3)
        anchors = [v.panel._mount_order_after for v in [first, second]]
        # The real pre-execution boundary resets stream text within the same turn.
        inst._flush_stream = lambda: None
        inst._pause_stream_state = lambda **kwargs: None
        inst._collapser = None
        await asyncio.to_thread(inst._stream_delta, None)
        for call, slot, view in [("id-a", 3, second), ("id-b", 1, first)]:
            await asyncio.to_thread(inst._on_tool_start, call, "terminal", {}, identity=identity(call))
            await settle(ctx)
            assert ctx.svc._tool_views_by_id[call] is view
            await produce(ctx, ctx.app.append_tool_output, call, f"synthetic output {call}")
        assert [v.panel._mount_order_after for v in [first, second]] == anchors
        entries = [first.archive_entry_id, second.archive_entry_id]
        host = await cold(ctx)
        children = list(host.children)
        assert children.index(prose(ctx, "A")) < children.index(ctx.window.views[entries[0]])
        assert children.index(ctx.window.views[entries[0]]) < children.index(prose(ctx, "B"))
        assert children.index(prose(ctx, "B")) < children.index(ctx.window.views[entries[1]])
        assert [ctx.window.views[e].descriptor["metadata"]["mount_order_after"] for e in entries] == anchors

    @pytest.mark.asyncio
    async def test_tgp_3_identity_start_after_blocked_call_keeps_survivor_anchor(self, ctx, monkeypatch):
        """Blocking by ID must keep the survivor's own boundary after archive reload."""
        inst = _live_cli(ctx, monkeypatch)
        await produce(ctx, ctx.app.write_output, "A")
        await asyncio.to_thread(inst._on_tool_gen_start, 1, "terminal", identity=identity("id-a"))
        await produce(ctx, ctx.app.write_output, "B")
        await asyncio.to_thread(inst._on_tool_gen_start, 3, "terminal", identity=identity("id-b"))
        await settle(ctx)
        survivor = gen_view(ctx, 3)
        anchor = survivor.panel._mount_order_after
        await asyncio.to_thread(inst._on_tool_blocked, "id-a", "terminal", {}, identity=identity("id-a"))
        await asyncio.to_thread(inst._on_tool_start, "id-b", "terminal", {}, identity=identity("id-b"))
        await settle(ctx)
        assert ctx.svc._tool_views_by_id["id-b"] is survivor
        assert survivor.panel._mount_order_after == anchor
        host = await cold(ctx)
        archived = ctx.window.views[survivor.archive_entry_id]
        assert archived.descriptor["metadata"]["mount_order_after"] == anchor
        assert list(host.children).index(prose(ctx, "B")) < list(host.children).index(archived)
