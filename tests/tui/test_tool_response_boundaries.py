"""Retired responses must lose unstarted panels before the next response projects."""

import ast
import asyncio
from pathlib import Path
import threading
import time
from unittest.mock import MagicMock

import pytest

from agent.tool_call_identity import ToolCallIdentity
from hermes_cli.tui.services.stream_ingress import StreamDeliveryError
from tests.agent.test_tool_blocked_callback import _make_agent
from tests.agent.test_tool_response_identity_lifecycle import _RecordingLock
from tests.agent.test_tool_response_boundaries import scripted_agent, _tools
from tests.run_agent.test_streaming import _make_stream_chunk
from tests.tui.test_tool_generation_pairing import (
    _cli, _calls, ctx, gen_view, generation_shell_gone, tool_panels,
)
from tests.tui.test_tool_blocked_slot_identity import _live_cli
from tests.tui.test_tool_generation_identity_projection import identity
from tests.tui.test_tool_mount_order import cold, prose
from tests.tui.test_stream_ingress import make_live, wait_worker, callback
from tests.tui.test_transcript_panel_integration import produce, settle


def _turn_reset(inst):
    """Execute the real chat generation reset without entering the interactive reader."""
    tree = ast.parse(Path("cli.py").read_text())
    chat = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "chat")
    reset = next(n for n in ast.walk(chat) if isinstance(n, ast.With)
                 and ast.unparse(n.items[0].context_expr) == "self._gen_state_lock")
    exec(compile(ast.fix_missing_locations(ast.Module(body=[reset], type_ignores=[])),
                 "cli.py", "exec"), {"self": inst})


async def _callbacks():
    """Yield until callbacks already queued on the event loop have run."""
    loop = asyncio.get_running_loop()
    ready = loop.create_future()
    loop.call_soon(ready.set_result, None)
    await ready


class TestCliResponseBookkeeping:
    @pytest.mark.parametrize("outcome", ["executed", "rejected", "abandoned", "no_tools"])
    def test_regression_trb_2_rejected_response_panels_cancelled_at_close(self, monkeypatch, outcome):
        """Every close outcome must cancel leftover slots before the next generation."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-a"))
        inst._on_tool_gen_start(1, "frobnicate_widget", identity=identity("id-b"))
        inst._on_tool_response_closed("resp-1", outcome)
        inst._on_tool_gen_start(2, "terminal", identity=identity("id-c", "resp-2"))
        cancels = _calls(tui, "cancel_tool_call")
        assert [kw for _, kw in cancels] == [
            {"gen_index": 0, "generated_name": "terminal"},
            {"gen_index": 1, "generated_name": "frobnicate_widget"},
        ]
        assert tui.calls[-1][0] is tui.open_tool_generation
        assert tui.calls[-1][2]["new_response"]
        assert inst._pending_gen_identity == {2: identity("id-c", "resp-2")}

    def test_trb_2_close_of_other_response_is_ignored(self, monkeypatch):
        """A delayed close must not discard another response's generations."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-a"))
        inst._on_tool_start("id-a", "terminal", {}, identity=identity("id-a"))
        inst._on_tool_response_closed("resp-1", "executed")
        assert not _calls(tui, "cancel_tool_call")
        assert inst._gen_response_id is None
        inst._on_tool_gen_start(2, "terminal", identity=identity("id-b", "resp-2"))
        before = (dict(inst._pending_gen_index), dict(inst._pending_gen_identity), inst._gen_response_id)
        inst._on_tool_response_closed("resp-1", "abandoned")
        assert (inst._pending_gen_index, inst._pending_gen_identity, inst._gen_response_id) == before
        assert inst._last_closed_response_id == "resp-1"

    def test_trb_2_identity_generation_sets_new_response_and_clears_slots(self, monkeypatch):
        """Identity boundaries must replace heuristics even when slot indices never repeat."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "terminal", identity=identity("id-a"))
        inst._gen_boundary_pending = True
        inst._on_tool_gen_start(1, "terminal", identity=identity("id-b"))
        assert not _calls(tui, "open_tool_generation")[-1][1]["new_response"]
        inst._on_tool_gen_start(2, "terminal", identity=identity("id-c", "resp-2"))
        assert _calls(tui, "open_tool_generation")[-1][1]["new_response"]
        assert inst._pending_gen_identity == {2: identity("id-c", "resp-2")}

    @pytest.mark.parametrize("boundary", ["closed", "multiple_closes", "next_turn"])
    def test_trb_2_generation_of_closed_response_is_dropped(self, monkeypatch, boundary):
        """Retired producers must not clear current slots across closes or a new turn."""
        inst, tui = _cli(monkeypatch)
        agent = _make_agent(tool_response_callback=inst._on_tool_response_closed)
        r1 = agent._begin_tool_response()
        entered, release = threading.Event(), threading.Event()
        errors = []

        def deliver(slot, name, *, identity=None):
            entered.set()
            assert release.wait(5)
            inst._on_tool_gen_start(slot, name, identity=identity)

        agent.tool_gen_callback = deliver
        lock = _RecordingLock(agent._tool_response_lock)
        agent._tool_response_lock = lock

        def run(fn):
            try:
                fn()
            except BaseException as error:
                errors.append(error)  # Assert thread failures after joining.

        worker = threading.Thread(target=lambda: run(lambda: agent._fire_tool_gen_started(
            0, "terminal", response_id=r1, call_id="id-a")), daemon=True)
        retire = threading.Thread(target=lambda: run(agent._end_tool_turn), daemon=True)
        worker.start()
        assert entered.wait(5)
        retire.start()
        assert lock.blocked.wait(5)
        release.set()
        worker.join(5)
        retire.join(5)
        assert not worker.is_alive() and not retire.is_alive() and not errors
        if boundary == "multiple_closes":
            agent._begin_tool_response()
            agent._close_tool_response("no_tools")
        if boundary == "next_turn":
            _turn_reset(inst)
        r2 = agent._begin_tool_response()
        agent.tool_gen_callback = inst._on_tool_gen_start
        agent._fire_tool_gen_started(2, "terminal", response_id=r2, call_id="id-b")
        before = (dict(inst._pending_gen_index), dict(inst._pending_gen_identity), inst._gen_response_id, len(tui.calls))
        agent._fire_tool_gen_started(0, "terminal", response_id=r1, call_id="id-a")
        assert (inst._pending_gen_index, inst._pending_gen_identity, inst._gen_response_id, len(tui.calls)) == before
        # The CLI guard itself must also reject without stream or PT-mode side effects.
        inst._on_tool_response_closed(r2, "executed")
        inst._flush_stream = MagicMock()
        inst._close_reasoning_box = MagicMock()
        inst._stream_box_opened = True
        before = len(tui.calls)
        inst._on_tool_gen_start(2, "terminal", identity=ToolCallIdentity(r2, "id-b"))
        assert len(tui.calls) == before
        inst._flush_stream.assert_not_called()
        inst._close_reasoning_box.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("mode", ["stub_failure", "accepting", "stopped"])
    async def test_trb_2_close_delivery_failure_raises_stream_delivery_error(self, ctx, monkeypatch, mode):
        """A close must clear CLI state and expose admission failure without waiting for UI."""
        if mode == "stub_failure":
            inst, tui = _cli(monkeypatch)
            inst._on_tool_gen_start(0, "terminal", identity=identity("id-a"))
            tui.call_from_thread.side_effect = RuntimeError("synthetic dispatch failure")
        else:
            inst = _live_cli(ctx, monkeypatch)
            ingress = ctx.app._stream_ingress
            monkeypatch.setattr(ingress, "_schedule", lambda: None)
            await asyncio.to_thread(inst._on_tool_gen_start, 0, "terminal", identity=identity("id-a"))
            ingress.accepting = mode == "accepting"
        if mode == "accepting":
            await asyncio.to_thread(inst._on_tool_response_closed, "resp-1", "rejected")
            assert ctx.svc._tool_views_by_gen_index == {}
        else:
            with pytest.raises(StreamDeliveryError):
                await asyncio.to_thread(inst._on_tool_response_closed, "resp-1", "rejected")
        assert inst._pending_gen_index == inst._pending_gen_identity == {}
        assert inst._gen_response_id is None
        assert inst._gen_boundary_pending


class TestRemovalBarrier:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("transition", ["none", "abort", "same_session_abort", "rebind", "shutdown"])
    @pytest.mark.parametrize("outcome", ["success", "failure", "cancel"])
    async def test_removal_acknowledgement_preserves_capture_and_single_release(self, transition, outcome):
        """Removal must gate projection through aborts and cannot affect a replacement capture."""
        app, history, ingress = make_live()
        app._output_panel = MagicMock()
        future = asyncio.get_running_loop().create_future()
        seen = []

        def cancel(**kwargs):
            seen.append("cancel")
            return future

        cancel.__name__ = "cancel_tool_call"
        ingress.deliver(cancel, gen_index=0, generated_name="terminal")
        ingress.deliver(callback("open_tool_generation", seen), 2, "terminal")
        wait_worker(ingress)
        app._event_loop.run()
        assert seen == ["cancel"]
        assert ingress.retained == 1
        assert ingress._projection_barrier is future
        wakes = app._event_loop.wakes
        for _ in range(3):
            assert not ingress._project_one()
            ingress._schedule()
            ingress.drain_ui()
        assert app._event_loop.wakes == wakes
        if transition != "none":
            ingress.gate("transition")
        if transition in ["abort", "same_session_abort"]:
            ingress.reopen("transition")
            assert ingress._projection_barrier is future
        if outcome == "success":
            future.set_result(None)
        elif outcome == "failure":
            future.set_exception(RuntimeError("synthetic removal failure"))
        else:
            future.cancel()
        # Completion cannot bypass validation in the done callback.
        assert not ingress._project_one()
        assert len(seen) == 1
        if transition == "rebind":
            history.capture_id = "synthetic-replacement"
            ingress.rebind("transition")
            assert ingress.retained == 0
        elif transition == "shutdown":
            assert await asyncio.to_thread(ingress.close, time.monotonic() + 5)
            assert ingress.retained == 0
        await _callbacks()
        app._event_loop.run()
        if transition in ["rebind", "shutdown"]:
            assert ingress.failure is None
            assert len(seen) == 1
            if transition == "rebind":
                ingress.deliver(callback("open_tool_generation", seen), 3, "terminal")
                wait_worker(ingress)
                app._event_loop.run()
                assert len(seen) == 2
        elif outcome == "success":
            assert len(seen) == 2 and ingress.retained == 0
            assert app._event_loop.wakes == wakes + 1
        else:
            assert len(seen) == 1 and ingress.retained == 1
            assert ingress.failure[1] == "projection"
            assert ingress._projection_barrier is future
        if transition != "shutdown":
            assert await asyncio.to_thread(ingress.close, time.monotonic() + 5)
        await _callbacks()
        assert ingress.retained == ingress.payload_bytes == ingress.queued_sources == 0

    @pytest.mark.asyncio
    async def test_shutdown_rejects_removal_acknowledgement_after_queue_retirement(self):
        """An in-flight cancellation must not install a barrier after shutdown retires its queue."""
        app, history, ingress = make_live()
        assert await asyncio.to_thread(ingress.close, time.monotonic() + 5)
        future = asyncio.get_running_loop().create_future()
        ingress._hold_generation_removal(future)
        await _callbacks()
        assert future.cancelled()
        assert ingress._projection_barrier is None
        assert ingress.failure is None

    @pytest.mark.asyncio
    async def test_failed_removal_reports_exception_and_retains_charges(self, ctx, monkeypatch):
        """A failed detach must not acknowledge removal or free capacity still in use."""
        from hermes_cli.tui.transcript import live
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal")
        await produce(ctx, ctx.app.append_generation_args_delta, 0, "terminal", "{}", "{}")
        await settle(ctx)
        view = gen_view(ctx, 0)
        reservation = view.block._history_generation_reservation
        lease = view.panel._history_live_lease
        original = live.detach_live_shell

        async def fail(widget):
            raise RuntimeError("synthetic detach failure")

        monkeypatch.setattr(live, "detach_live_shell", fail)
        future = ctx.app.cancel_tool_call(gen_index=0, generated_name="terminal")
        with pytest.raises(RuntimeError, match="synthetic detach failure"):
            await future
        assert view.panel.is_attached
        assert not reservation.released and not lease.reservation.released
        assert ctx.app.cancel_tool_call(gen_index=0, generated_name="terminal") is None
        monkeypatch.setattr(live, "detach_live_shell", original)
        # Explicitly retry the saved view so the fixture releases its held capacity.
        done = asyncio.get_running_loop().create_future()
        ctx.svc._discard_generation(0, view, removal_done=done)
        await done
        assert generation_shell_gone(view)
        assert reservation.released and lease.reservation.released

    @pytest.mark.asyncio
    async def test_off_loop_shutdown_cancels_pending_barrier_without_cancelling_cleanup(self):
        """Shutdown must retire the token without waiting for an unresolved removal."""
        app, history, ingress = make_live()
        app._output_panel = MagicMock()
        future = asyncio.get_running_loop().create_future()
        ingress._hold_generation_removal(future)
        assert await asyncio.to_thread(ingress.close, time.monotonic() + 5)
        await _callbacks()
        assert future.cancelled()
        assert ingress._projection_barrier is None
        assert ingress.failure is None


class TestResponseRetirement:
    async def check_retirement(self, ctx, monkeypatch, *, retry=False):
        inst = _live_cli(ctx, monkeypatch)
        responses = None if retry else [
            _tools("terminal", "frobnicate_widget"), _tools("terminal", slots=[2]),
            [_make_stream_chunk(content="synthetic answer", finish_reason="stop")],
        ]
        agent, _ = scripted_agent(monkeypatch, 5 if retry else 2, inst._on_tool_response_closed,
                                  responses=responses)
        agent.tool_gen_callback = inst._on_tool_gen_start
        agent.tool_gen_args_delta_callback = inst._on_tool_gen_args_delta
        agent.tool_start_callback = inst._on_tool_start
        agent.tool_complete_callback = inst._on_tool_complete
        inst.tool_progress_mode = "off"
        inst.agent = agent
        ingress = ctx.app._stream_ingress
        projected = asyncio.Event()
        admitted = threading.Event()
        release = asyncio.get_running_loop().create_future()
        original_open = ctx.svc.open_tool_generation
        original_close = inst._on_tool_response_closed
        originals = []
        survivors = []
        completions = []
        observations = []
        original_complete = ctx.svc.complete_tool_call

        def completion(call, name, args, result, **kwargs):
            view = ctx.svc._tool_views_by_id[call]
            original_complete(call, name, args, result, **kwargs)
            completions.append((view, result))

        monkeypatch.setattr(ctx.svc, "complete_tool_call", completion)

        def opening(slot, name, **kwargs):
            if len(originals) < (1 if retry else 2):
                original_open(slot, name, **kwargs)
                view = gen_view(ctx, slot)
                originals.append(view)
                view.panel._history_mount_ack = release
                if len(originals) == (1 if retry else 2):
                    projected.set()
            else:
                observations.append(all(generation_shell_gone(view) for view in originals))
                original_open(slot, name, **kwargs)
                survivors.append(gen_view(ctx, slot))

        # The first request waits until its panels exist, so delayed acknowledgement is real.
        def generation(slot, name, *, identity=None):
            inst._on_tool_gen_start(slot, name, identity=identity)
            if identity.response_id != "resp-1":
                admitted.set()

        generation.__name__ = "generation"
        agent.tool_gen_callback = generation
        monkeypatch.setattr(ctx.svc, "open_tool_generation", opening)
        gate = threading.Event()

        def close(response, outcome):
            if response == "resp-1":
                assert gate.wait(5)
            original_close(response, outcome)

        agent.tool_response_callback = close
        task = asyncio.create_task(asyncio.to_thread(agent.run_conversation, "synthetic question"))
        await asyncio.wait_for(projected.wait(), 5)
        # Let every first-response generation project before admitting retirement.
        await ctx.pilot.pause()
        gate.set()
        assert await asyncio.to_thread(admitted.wait, 5)
        assert await asyncio.to_thread(ingress.drain, time.monotonic() + 5)
        for _ in range(30):
            if ingress._projection_barrier is not None:
                break
            await ctx.pilot.pause(.01)
        assert ingress._projection_barrier is not None
        assert not observations
        release.set_result(None)
        result = await asyncio.wait_for(task, 10)
        assert not result["interrupted"]
        await settle(ctx)
        assert observations and all(observations)
        assert all(generation_shell_gone(view) for view in originals)
        assert len(tool_panels(ctx)) == 1
        assert ctx.svc._tool_views_by_gen_index == {}
        survivor, = survivors
        assert len(completions) == 1
        assert completions[0][0] is survivor
        assert "synthetic" in completions[0][1]
        return inst, agent

    @pytest.mark.asyncio
    async def test_trb_3_rejected_response_panels_removed_before_next_response(self, ctx, monkeypatch):
        """Rejected panels must leave the DOM before the replacement generation projects."""
        await self.check_retirement(ctx, monkeypatch)

    @pytest.mark.asyncio
    async def test_trb_3_stream_helper_retry_removes_panel_before_restream(self, ctx, monkeypatch):
        """An internal retry must wait for the abandoned generation's actual removal."""
        await self.check_retirement(ctx, monkeypatch, retry=True)

    @pytest.mark.asyncio
    async def test_trb_3_retired_response_keeps_later_ord_anchor(self, ctx, monkeypatch):
        """Retirement must preserve later prose and tool order through archive reload."""
        inst = _live_cli(ctx, monkeypatch)
        await produce(ctx, ctx.app.write_output, "A")
        await asyncio.to_thread(inst._on_tool_gen_start, 0, "frobnicate_widget", identity=identity("id-a"))
        await settle(ctx)
        stale = gen_view(ctx, 0)
        await asyncio.to_thread(inst._on_tool_response_closed, "resp-1", "rejected")
        await produce(ctx, ctx.app.write_output, "B")
        await asyncio.to_thread(inst._on_tool_gen_start, 2, "terminal", identity=identity("id-b", "resp-2"))
        await asyncio.to_thread(inst._on_tool_start, "id-b", "terminal", {}, identity=identity("id-b", "resp-2"))
        await settle(ctx)
        assert generation_shell_gone(stale)
        survivor = ctx.svc._tool_views_by_id["id-b"]
        anchor = survivor.panel._mount_order_after
        host = await cold(ctx)
        archived = ctx.window.views[survivor.archive_entry_id]
        assert archived.descriptor["metadata"]["mount_order_after"] == anchor
        assert list(host.children).index(prose(ctx, "B")) < list(host.children).index(archived)
