"""GPR — tool generation pairing.

Spec: /home/xush/.hermes/spec_tool_generation_pairing.md (GPR-1..GPR-5).
One tool call must show one panel: generation and start pair by slot, an
unstarted generation leaves no panel, top-level calls render flat, and a
placed block is never replaced by a static diff.

Note: ``delegate_task`` classifies as UNKNOWN in ``TOOL_REGISTRY``; the AGENT
seed ``delegate`` is the name that builds a ``SubAgentPanel`` and that pushed
the old agent stack, so the delegate tests use it.
"""
from __future__ import annotations

import threading

import ast
import collections
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import pytest_asyncio

from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState, ToolRenderingService
from tests.tui.test_transcript_panel_integration import produce, settle
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store

_CLI_PY = Path(__file__).resolve().parents[2] / "cli.py"


# ---------------------------------------------------------------------------
# Pilot fixture (archive display) and helpers
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_REDUCED_MOTION", "1")
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test(size=(100, 40)) as pilot:
        await ready(app)
        context = SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                                  window=app._output_panel.history_window, svc=app._svc_tools)
        await produce(context, app.echo_user_message, "Synthetic question")
        app.agent_running = True
        await settle(context)
        context.shell = app._output_panel.current_message
        assert context.shell is not None
        yield context
    db.close()


async def until(ctx, predicate, timeout=3.0):
    """Poll the event loop until predicate() holds (discard runs in a worker)."""
    for _ in range(int(timeout / 0.02)):
        if predicate():
            return
        await ctx.pilot.pause(0.02)
    assert predicate()


def tool_panels(ctx):
    from hermes_cli.tui.tool_panel import ToolPanel
    return list(ctx.shell.query(ToolPanel))


def subagent_panels(ctx):
    from hermes_cli.tui.sub_agent_panel import SubAgentPanel
    return list(ctx.shell.query(SubAgentPanel))


def gen_view(ctx, index):
    return ctx.svc._tool_views_by_gen_index[index]


def ledger_state(ctx):
    ledger = ctx.service.ledger
    return ledger.payload_bytes, ledger.widgets, ledger.metadata


def generation_shell_gone(view):
    widget = view.panel or view.block
    return (not widget.is_attached and getattr(widget, "_history_live_lease", None) is None
            and getattr(view.block, "_history_generation_reservation", None) is None)


# ---------------------------------------------------------------------------
# CLI stub helpers
# ---------------------------------------------------------------------------


def _cli(monkeypatch, *, pending_retry=None, agent=None):
    """HermesCLI without __init__, a recording TUI, and no streaming registry."""
    import cli as cli_module
    import tools.terminal_tool as terminal_tool
    tui = MagicMock()
    tui._svc_tools._pending_retry = {} if pending_retry is None else pending_retry
    tui.calls = []

    def record(fn, *args, **kwargs):
        tui.calls.append((fn, args, kwargs))

    tui.call_from_thread.side_effect = record
    monkeypatch.setattr(cli_module, "_hermes_app", tui)
    monkeypatch.setattr(terminal_tool, "register_streaming_callback", lambda *a, **k: None)
    inst = cli_module.HermesCLI.__new__(cli_module.HermesCLI)
    inst._pending_gen_index = {}
    inst._pending_gen_identity = {}
    inst._gen_state_lock = threading.Lock()
    inst._gen_response_id = None
    inst._last_closed_response_id = None
    inst._gen_boundary_pending = False
    inst._stream_box_opened = False
    inst._close_reasoning_box = lambda: None
    inst._pending_edit_snapshots = {}
    inst._stream_start_times = {}
    inst._active_stream_tool_ids = set()
    inst.agent = agent
    return inst, tui


def _calls(tui, method):
    fn = getattr(tui, method)
    return [(args, kwargs) for f, args, kwargs in tui.calls if f is fn]


def _repairing_agent(valid):
    from agent.agent_runtime_helpers import repair_tool_call
    agent = SimpleNamespace(valid_tool_names=set(valid))
    agent._repair_tool_call = lambda name: repair_tool_call(agent, name)
    return agent


# ---------------------------------------------------------------------------
# GPR-1 — generation panels whose call never starts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestOrphanGeneration:
    async def test_regression_gpr_1_index_reuse_removes_orphan_generation_panel(self, ctx):
        """An unstarted call must not leave a spinning header when its slot is reused."""
        await produce(ctx, ctx.app.open_tool_generation, 0, "frobnicate_widget")
        await settle(ctx)
        orphan = gen_view(ctx, 0)
        lease = orphan.panel._history_live_lease
        assert lease is not None
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal")
        await settle(ctx)
        await until(ctx, lambda: generation_shell_gone(orphan))
        panels = tool_panels(ctx)
        assert [p._tool_name for p in panels] == ["terminal"]
        assert lease.reservation.released

    async def test_gpr_1_new_response_discards_all_generated_views(self, ctx):
        """Slots from an earlier response never start, so their panels must go."""
        await produce(ctx, ctx.app.open_tool_generation, 1, "read_file")
        await produce(ctx, ctx.app.open_tool_generation, 2, "search_files")
        await settle(ctx)
        stale = [gen_view(ctx, 1), gen_view(ctx, 2)]
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal", new_response=True)
        await settle(ctx)
        await until(ctx, lambda: all(generation_shell_gone(v) for v in stale))
        assert [p._tool_name for p in tool_panels(ctx)] == ["terminal"]
        assert set(ctx.svc._tool_views_by_gen_index) == {0}
        assert dict(ctx.svc._pending_gen_by_name) == {"terminal": collections.deque([0])}

    async def test_gpr_1_turn_end_removes_unstarted_generation_panel(self, ctx):
        """A turn must not end with a live-looking header for a call that never ran."""
        await produce(ctx, ctx.app.open_tool_generation, 0, "frobnicate_widget")
        await settle(ctx)
        orphan = gen_view(ctx, 0)
        ctx.svc.lc_clear_turn_state()
        await until(ctx, lambda: generation_shell_gone(orphan))
        assert tool_panels(ctx) == []
        assert ctx.svc._tool_views_by_gen_index == {}
        assert ctx.svc._pending_gen_by_name == {}

    async def test_gpr_1_discard_releases_live_shell_lease(self, ctx):
        """Both the shell lease and the preview charge consume history capacity."""
        baseline = ledger_state(ctx)
        ctx.svc.open_tool_generation(0, "terminal")
        await ctx.pilot.pause()
        view = gen_view(ctx, 0)
        arguments = '{"command": "printf synthetic"}'
        ctx.svc.append_generation_args_delta(0, "terminal", arguments, arguments)
        assert view.block._history_generation_reservation is not None
        assert ledger_state(ctx) != baseline
        ctx.svc.cancel_tool_call(gen_index=0)
        await until(ctx, lambda: generation_shell_gone(view))
        assert ledger_state(ctx) == baseline

    async def test_gpr_1_discard_before_mount_ack_leaves_no_shell_or_charge(self, ctx):
        """Discarding before the mount finishes must not leave a shell or a charge."""
        baseline = ledger_state(ctx)
        ctx.svc.open_tool_generation(0, "terminal")
        view = gen_view(ctx, 0)
        arguments = '{"command": "printf synthetic"}'
        ctx.svc.append_generation_args_delta(0, "terminal", arguments, arguments)
        ctx.svc.cancel_tool_call(gen_index=0)
        await until(ctx, lambda: generation_shell_gone(view))
        await ctx.pilot.pause()
        assert tool_panels(ctx) == []
        assert ledger_state(ctx) == baseline

    async def test_gpr_1_adopted_generation_not_discarded(self, ctx):
        """The discard targets unstarted views only; a started call keeps its panel."""
        await produce(ctx, ctx.app.open_tool_generation, 0, "terminal")
        await settle(ctx)
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "terminal",
                      {"command": "printf synthetic"}, 0, attempt="synthetic-attempt")
        await settle(ctx)
        started = ctx.svc._tool_views_by_id["synthetic-call"]
        await produce(ctx, ctx.app.open_tool_generation, 0, "read_file")
        await settle(ctx)
        await ctx.pilot.pause(0.1)
        assert started.panel.is_attached
        assert started.state == ToolCallState.STARTED
        assert sorted(p._tool_name for p in tool_panels(ctx)) == ["read_file", "terminal"]


# ---------------------------------------------------------------------------
# GPR-2 — the CLI keeps stale generation indices
# ---------------------------------------------------------------------------


class TestCliSlotIndices:
    def test_regression_gpr_2_rejected_batch_slots_do_not_pair_next_response(self, monkeypatch):
        """A stale slot from a rejected batch would adopt the wrong panel."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "frobnicate_widget")
        inst._on_tool_gen_start(1, "terminal")
        # The batch is rejected: no start and no stream-end signal.
        inst._on_tool_gen_start(0, "terminal")
        inst._on_tool_start("synthetic-call", "terminal", {"command": "true"})
        (args, _kwargs), = _calls(tui, "start_tool_call")
        assert args[3] == 0
        gens = _calls(tui, "open_tool_generation")
        assert gens[-1] == ((0, "terminal"), {"new_response": True})

    def test_gpr_2_start_marks_next_generation_as_new_response(self, monkeypatch):
        """Rule (a): a start between generations marks a response boundary."""
        inst, tui = _cli(monkeypatch)
        inst._on_tool_gen_start(0, "frobnicate_widget")
        inst._on_tool_gen_start(1, "terminal")
        inst._on_tool_start("synthetic-call", "terminal", {"command": "true"})
        inst._on_tool_gen_start(2, "read_file")
        gens = _calls(tui, "open_tool_generation")
        assert [kwargs["new_response"] for _args, kwargs in gens] == [False, False, True]
        assert inst._pending_gen_index == {"read_file": collections.deque([2])}

    def test_gpr_2_retry_start_does_not_mark_boundary(self, monkeypatch):
        """A user retry during streaming must not discard that response's generations."""
        inst, tui = _cli(monkeypatch, pending_retry={"retry-attempt": object()})
        inst._on_tool_gen_start(0, "read_file")
        inst._on_tool_start("synthetic-call", "terminal", {"command": "true"}, attempt="retry-attempt")
        assert inst._gen_boundary_pending is False
        (_args, kwargs), = _calls(tui, "start_tool_call")
        assert kwargs["is_retry"] is True

    def test_gpr_2_same_name_retry_preserves_generation_queue(self, monkeypatch):
        """Retry adoption must not consume a streamed call's slot or race projection."""
        pending = {"retry-attempt": object()}
        inst, tui = _cli(monkeypatch, pending_retry=pending)

        def dispatch(fn, *args, **kwargs):
            tui.calls.append((fn, args, kwargs))
            if fn is tui.start_tool_call:
                pending.clear()  # projection removes retry membership during dispatch

        tui.call_from_thread.side_effect = dispatch
        inst._on_tool_gen_start(0, "terminal")
        inst._on_tool_start("synthetic-call", "terminal", {"command": "true"}, attempt="retry-attempt")
        (args, kwargs), = _calls(tui, "start_tool_call")
        assert args[3] is None
        assert "generated_name" not in kwargs
        assert kwargs["is_retry"] is True
        assert inst._pending_gen_index == {"terminal": collections.deque([0])}
        assert inst._gen_boundary_pending is False

    def test_gpr_2_stream_end_keeps_pending_indices_and_turn_start_clears_them(self, monkeypatch):
        """Starts arrive after the stream ends; indices from a finished turn never pair."""
        inst, _tui = _cli(monkeypatch)
        inst._flush_stream = lambda: None
        inst._pause_stream_state = lambda **_kw: None
        inst._reset_stream_state = lambda: None
        inst._on_tool_gen_start(0, "terminal")
        inst._stream_delta(None)
        assert inst._pending_gen_index == {"terminal": collections.deque([0])}
        assert inst._gen_boundary_pending is True
        # The turn-start reset lives inside chat(); pin that it clears both.
        chat = next(n for n in ast.walk(ast.parse(_CLI_PY.read_text(encoding="utf-8")))
                    if isinstance(n, ast.FunctionDef) and n.name == "chat")
        body = next(n.body for n in ast.walk(chat) if isinstance(getattr(n, "body", None), list)
                    and any(ast.unparse(s) == "self._reset_stream_state()" for s in n.body))
        following = [ast.unparse(s) for s in body]
        start = following.index("self._reset_stream_state()")
        reset = next(n for n in ast.walk(body[start + 1]) if isinstance(n, ast.With))
        assert ast.unparse(reset.items[0].context_expr) == "self._gen_state_lock"
        operations = [ast.unparse(n) for n in reset.body]
        assert "self._pending_gen_index.clear()" in operations
        assert "self._gen_boundary_pending = False" in operations
        assert "self._pending_gen_identity.clear()" in operations


# ---------------------------------------------------------------------------
# GPR-3 — a repaired tool name breaks generation pairing
# ---------------------------------------------------------------------------


class TestRepairedNamePairing:
    @pytest.mark.asyncio
    async def test_regression_gpr_3_repaired_name_adopts_generation_panel(self, ctx):
        """A repaired call is still one call: one panel with the canonical name."""
        from hermes_cli.tool_icons import get_display_name
        await produce(ctx, ctx.app.open_tool_generation, 0, "Patch_tool")
        await settle(ctx)
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "patch", {}, 0,
                      attempt="synthetic-attempt", generated_name="Patch_tool")
        await settle(ctx)
        view = ctx.svc._tool_views_by_id["synthetic-call"]
        panels = tool_panels(ctx)
        assert panels == [view.panel]
        assert view.block._header._label == get_display_name("patch")
        assert view.block._tool_name == "patch"
        assert view.panel._tool_name == "patch"
        assert view.state == ToolCallState.STARTED

    def test_gpr_3_cli_sends_generated_name_for_repaired_start(self, monkeypatch):
        """Pairing must use the agent's own deterministic repair."""
        inst, tui = _cli(monkeypatch, agent=_repairing_agent({"patch"}))
        inst._on_tool_gen_start(0, "Patch_tool")
        inst._on_tool_start("synthetic-call", "patch", {})
        (args, kwargs), = _calls(tui, "start_tool_call")
        assert args[3] == 0
        assert kwargs["generated_name"] == "Patch_tool"

    def test_gpr_3_smallest_slot_wins_between_exact_and_repaired_names(self, monkeypatch):
        """Outputs must not swap panels when exact and repaired names share a batch."""
        inst, tui = _cli(monkeypatch, agent=_repairing_agent({"patch"}))
        inst._on_tool_gen_start(0, "Patch_tool")
        inst._on_tool_gen_start(1, "patch")
        inst._on_tool_start("first-call", "patch", {})
        inst._on_tool_start("second-call", "patch", {})
        starts = _calls(tui, "start_tool_call")
        assert [(args[3], kwargs.get("generated_name")) for args, kwargs in starts] == [
            (0, "Patch_tool"), (1, None)]

    @pytest.mark.asyncio
    async def test_gpr_3_block_class_change_opens_fresh_block(self, ctx):
        """A repaired name can need a different block class; no generic panel remains."""
        from hermes_cli.tui.write_file_block import WriteFileBlock
        await produce(ctx, ctx.app.open_tool_generation, 0, "Write_File")
        await settle(ctx)
        generic = gen_view(ctx, 0)
        assert not isinstance(generic.block, WriteFileBlock)
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "write_file",
                      {"path": "synthetic.txt", "content": "synthetic"}, 0,
                      attempt="synthetic-attempt", generated_name="Write_File")
        await settle(ctx)
        await until(ctx, lambda: generation_shell_gone(generic))
        view = ctx.svc._tool_views_by_id["synthetic-call"]
        assert isinstance(view.block, WriteFileBlock)
        assert tool_panels(ctx) == [view.panel]

    def test_gpr_3_exact_index_name_mismatch_without_generated_name_still_rejected(self):
        """L-TB2-2: an unrelated name at the slot must not pair or fall back."""
        svc = ToolRenderingService.__new__(ToolRenderingService)
        other = ToolCallViewState(
            tool_call_id=None, gen_index=0, tool_name="read_file", label="read", args={},
            state=ToolCallState.GENERATED, block=None, panel=None, parent_tool_call_id=None,
            category="file", depth=0, start_s=0.0, generation_sequence=-1)
        same_name = ToolCallViewState(
            tool_call_id=None, gen_index=1, tool_name="terminal", label="terminal", args={},
            state=ToolCallState.GENERATED, block=None, panel=None, parent_tool_call_id=None,
            category="shell", depth=0, start_s=0.0, generation_sequence=-2)
        svc._tool_views_by_gen_index = {0: other, 1: same_name}
        svc._pending_gen_by_name = {"read_file": collections.deque([0]),
                                    "terminal": collections.deque([1])}
        assert svc._pop_pending_gen_for("terminal", gen_index=0) is None
        assert svc._tool_views_by_gen_index == {0: other, 1: same_name}

    @pytest.mark.asyncio
    async def test_gpr_3_original_name_slot_reusable_after_repaired_start(self, ctx):
        """Sealing belongs to one response; a later response's preview must render."""
        await produce(ctx, ctx.app.open_tool_generation, 0, "Patch_tool")
        await settle(ctx)
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "patch", {}, 0,
                      attempt="synthetic-attempt", generated_name="Patch_tool")
        await settle(ctx)
        await produce(ctx, ctx.app.open_tool_generation, 0, "Patch_tool", new_response=True)
        arguments = '{"path": "synthetic.txt"}'
        await produce(ctx, ctx.app.append_generation_args_delta, 0, "Patch_tool", arguments, arguments)
        await settle(ctx)
        later = gen_view(ctx, 0)
        assert later.generation_sequence > 0
        assert getattr(later.block, "_history_generation_bytes", 0) > 0

    @pytest.mark.asyncio
    async def test_gpr_3_exact_delegate_adoption_keeps_subagent_panel(self, ctx):
        """Ordinary delegate starts adopt without touching category state."""
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        await produce(ctx, ctx.app.open_tool_generation, 0, "delegate")
        await settle(ctx)
        generated = gen_view(ctx, 0).panel
        assert isinstance(generated, SubAgentPanel)
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "delegate",
                      {"task": "synthetic"}, 0, attempt="synthetic-attempt")
        await settle(ctx)
        view = ctx.svc._tool_views_by_id["synthetic-call"]
        assert view.panel is generated
        assert subagent_panels(ctx) == [generated]
        assert not ctx.app._stream_ingress.failure

    @pytest.mark.asyncio
    async def test_gpr_3_repaired_delegate_opens_correct_panel_type(self, ctx):
        """Block-class equality alone does not prove panel compatibility."""
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        await produce(ctx, ctx.app.open_tool_generation, 0, "Delegate_tool")
        await settle(ctx)
        generic = gen_view(ctx, 0)
        assert not isinstance(generic.panel, SubAgentPanel)
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "delegate",
                      {"task": "synthetic"}, 0, attempt="synthetic-attempt",
                      generated_name="Delegate_tool")
        await settle(ctx)
        await until(ctx, lambda: generation_shell_gone(generic))
        view = ctx.svc._tool_views_by_id["synthetic-call"]
        assert isinstance(view.panel, SubAgentPanel)
        assert subagent_panels(ctx) == [view.panel]
        assert tool_panels(ctx) == []

    @pytest.mark.asyncio
    async def test_gpr_3_repaired_terminal_updates_icon_and_shell_output_policy(self, ctx):
        """A repaired call uses canonical rendering: shell icon and cwd stripping."""
        from agent.display import get_tool_icon
        await produce(ctx, ctx.app.open_tool_generation, 0, "Terminal_tool")
        await settle(ctx)
        generated = gen_view(ctx, 0)
        assert generated.block._header._tool_icon != get_tool_icon("terminal")
        assert generated.block._should_strip_cwd is False
        await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "terminal",
                      {"command": "printf synthetic"}, 0, attempt="synthetic-attempt",
                      generated_name="Terminal_tool")
        await settle(ctx)
        view = ctx.svc._tool_views_by_id["synthetic-call"]
        assert view.panel is generated.panel
        assert view.block._header._tool_icon == get_tool_icon("terminal")
        assert view.block._should_strip_cwd is True


# ---------------------------------------------------------------------------
# GPR-4 — parallel top-level calls nest under a running delegate
# ---------------------------------------------------------------------------


def _ancestors(widget):
    node = widget.parent
    while node is not None:
        yield node
        node = node.parent


@pytest.mark.asyncio
class TestTopLevelParent:
    async def test_regression_gpr_4_parallel_call_not_nested_under_delegate(self, ctx):
        """Provider choice must not change the tree: a parallel call stays top-level."""
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        await produce(ctx, ctx.app.start_tool_call, "delegate-call", "delegate",
                      {"task": "synthetic"}, attempt="delegate-attempt")
        await produce(ctx, ctx.app.start_tool_call, "terminal-call", "terminal",
                      {"command": "ls"}, attempt="terminal-attempt")
        await settle(ctx)
        panel = ctx.svc._tool_views_by_id["terminal-call"].panel
        assert panel.parent is ctx.shell
        assert not any(isinstance(node, SubAgentPanel) for node in _ancestors(panel))

    async def test_gpr_4_adopted_and_non_adopted_render_the_same_tree(self, ctx):
        """One call sequence has one rendering, with or without generation events."""
        app = ctx.app
        await produce(ctx, app.start_tool_call, "plain-delegate", "delegate",
                      {"task": "synthetic"}, attempt="plain-delegate-attempt")
        await produce(ctx, app.start_tool_call, "plain-terminal", "terminal",
                      {"command": "ls"}, attempt="plain-terminal-attempt")
        await produce(ctx, app.open_tool_generation, 0, "delegate", new_response=True)
        await produce(ctx, app.open_tool_generation, 1, "terminal")
        await produce(ctx, app.start_tool_call, "gen-delegate", "delegate",
                      {"task": "synthetic"}, 0, attempt="gen-delegate-attempt")
        await produce(ctx, app.start_tool_call, "gen-terminal", "terminal",
                      {"command": "ls"}, 1, attempt="gen-terminal-attempt")
        await settle(ctx)
        views = ctx.svc._tool_views_by_id

        def tree(delegate, terminal):
            return [(type(views[c].panel).__name__, views[c].panel.parent) for c in (delegate, terminal)]

        assert tree("plain-delegate", "plain-terminal") == tree("gen-delegate", "gen-terminal")
        assert tree("plain-delegate", "plain-terminal") == [
            ("SubAgentPanel", ctx.shell), ("ToolPanel", ctx.shell)]


# ---------------------------------------------------------------------------
# GPR-5 — a non-file edit diff replaces the placed block
# ---------------------------------------------------------------------------


class TestDiffInPlace:
    def test_regression_gpr_5_skill_manage_diff_injected_in_place(self, monkeypatch):
        """A completing tool must not be replaced by another widget (UX guarantee 8)."""
        import agent.display as display
        import cli as cli_module
        diff = "--- a/SKILL.md\n+++ b/SKILL.md\n@@ -1 +1 @@\n-old line\n+new line\n"
        monkeypatch.setattr(display, "extract_edit_diff", lambda *a, **k: diff)
        tui = MagicMock()
        tui.call_from_thread.side_effect = lambda fn, *args, **kwargs: fn(*args, **kwargs)
        monkeypatch.setattr(cli_module, "_hermes_app", tui)
        inst = cli_module.HermesCLI.__new__(cli_module.HermesCLI)
        inst._pending_edit_snapshots = {"synthetic-call": object()}
        inst._active_stream_tool_ids = {"synthetic-call"}
        inst._stream_start_times = {}
        inst._stream_lines_emitted = {}
        inst.tool_progress_mode = "compact"
        inst._on_tool_complete_body(
            "synthetic-call", "skill_manage", {"name": "synthetic-skill"},
            '{"success": true}', attempt="synthetic-attempt",
        )
        tui.mount_tool_block.assert_not_called()
        tui.complete_tool_call.assert_called_once()
        assert tui.complete_tool_call.call_args.kwargs["diff_lines"]
