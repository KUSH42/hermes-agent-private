"""Integration tests for MessagePanel / OutputPanel mount order and layout.

Covers four surfaces using the real HermesApp via ``app.run_test()``:

1. Child mount order across user/assistant/tool turns.
2. ReasoningPanel placement and the super-before-children invariant.
3. Tool block grouping / anchoring (subagent panels, child buffer flush).
4. Layout/reflow under resize and the OutputPanel mount contract.

Pilot-based because the panel relies on ``mount`` ordering semantics, type-gap
spacer insertion, and ``call_after_refresh`` flushing that a pure-stub harness
cannot replicate. Tests use the real app but synthesise the smallest possible
event sequences to keep each test focused on one observable behaviour.
"""
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from textual.widget import Widget
from textual.widgets import Static


# ─────────────────────────────────────────────────────────────────────────────
# Harness
# ─────────────────────────────────────────────────────────────────────────────


async def _pause(pilot, n: int = 3) -> None:
    for _ in range(n):
        await pilot.pause()


async def _start_app():
    from hermes_cli.tui.app import HermesApp
    from tests.tui._non_archive import make_non_archive_app
    # Legacy output-history mode: paged mode defers eviction to history_window.
    cli = MagicMock()
    cli.config = {"display": {}}
    return make_non_archive_app(cli)


def _output_panel(app):
    from hermes_cli.tui.widgets.output_panel import OutputPanel
    return app.query_one(OutputPanel)


def _children_types(parent: Widget) -> list[str]:
    return [type(c).__name__ for c in parent.children]


class _TypedStub(Static):
    """Minimal mountable child carrying a ``_content_type`` so the type-gap
    spacer logic in ``_mount_nonprose_block`` can be exercised without dragging
    in the full tool-block machinery."""

    def __init__(self, content_type: str, label: str = "", **kw: Any) -> None:
        super().__init__(label, **kw)
        self._content_type = content_type


# ─────────────────────────────────────────────────────────────────────────────
# 1. Mount order across user / assistant / tool turns
# ─────────────────────────────────────────────────────────────────────────────


class TestTurnMountOrder:
    """User echo always precedes its MessagePanel; turns interleave correctly."""

    @pytest.mark.asyncio
    async def test_ump_precedes_message_panel_on_single_turn(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            app.echo_user_message("hello")
            await _pause(pilot)
            op = _output_panel(app)
            op.new_message(user_text="hello")
            await _pause(pilot)

            from hermes_cli.tui.widgets.message_panel import (
                MessagePanel,
                UserMessagePanel,
            )
            kinds = _children_types(op)
            ump_idx = kinds.index("UserMessagePanel")
            mp_idx = kinds.index("MessagePanel")
            assert ump_idx < mp_idx, kinds

    @pytest.mark.asyncio
    async def test_multi_turn_alternates_ump_and_mp(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            for i in range(3):
                app.echo_user_message(f"q{i}")
                await _pause(pilot)
                op.new_message(user_text=f"q{i}")
                await _pause(pilot)

            kinds = [
                k for k in _children_types(op)
                if k in {"UserMessagePanel", "MessagePanel"}
            ]
            assert kinds == [
                "UserMessagePanel", "MessagePanel",
                "UserMessagePanel", "MessagePanel",
                "UserMessagePanel", "MessagePanel",
            ], kinds

    @pytest.mark.asyncio
    async def test_new_message_after_ump_when_echo_lands_first(self):
        """Bug-2 fix: regardless of which order ``echo_user_message`` and
        ``new_message`` are dispatched, the assistant panel must end up after
        the most recent user echo."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            app.echo_user_message("first")
            await _pause(pilot)
            # Then the agent kicks off
            op.new_message(user_text="first")
            await _pause(pilot)
            # A second user message arrives before the prior turn fully wraps
            app.echo_user_message("second")
            await _pause(pilot)
            op.new_message(user_text="second")
            await _pause(pilot)

            kinds = [
                k for k in _children_types(op)
                if k in {"UserMessagePanel", "MessagePanel"}
            ]
            assert kinds == [
                "UserMessagePanel", "MessagePanel",
                "UserMessagePanel", "MessagePanel",
            ], kinds


# ─────────────────────────────────────────────────────────────────────────────
# 2. Reasoning / thinking widget placement
# ─────────────────────────────────────────────────────────────────────────────


class TestReasoningPlacement:
    @pytest.mark.asyncio
    async def test_reasoning_block_mounts_before_response_block_when_no_prose(self):
        """Bootstrap branch in ``_mount_nonprose_block`` puts the first non-prose
        child *before* the (empty) response_block, with a type-gap spacer."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            mp = op.new_message(user_text="hi")
            await _pause(pilot)
            rp = mp.open_thinking_block("Reasoning")
            await _pause(pilot)

            from hermes_cli.tui.widgets.message_panel import ReasoningPanel
            assert isinstance(rp, ReasoningPanel)
            assert rp.parent is mp
            # ReasoningPanel must precede the response_block in mp.children.
            rp_idx = mp.children.index(rp)
            resp_idx = mp.children.index(mp._response_block)
            assert rp_idx < resp_idx, _children_types(mp)
            # Type-gap spacer inserted between reasoning and prose.
            between = mp.children[rp_idx + 1 : resp_idx]
            assert any(
                getattr(c, "_content_type", None) is None and type(c).__name__ == "Static"
                for c in between
            ), [type(c).__name__ for c in mp.children]

    @pytest.mark.asyncio
    async def test_open_thinking_reuses_empty_prior_block(self):
        """If the previous thinking block has no content, ``open_thinking_block``
        reuses it instead of mounting a sibling."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            mp = op.new_message(user_text="hi")
            await _pause(pilot)
            a = mp.open_thinking_block("Reasoning")
            mp.close_thinking_block()
            await _pause(pilot)
            b = mp.open_thinking_block("Reasoning")
            await _pause(pilot)
            assert a is b
            assert len(mp._thinking_blocks) == 1

    @pytest.mark.asyncio
    async def test_open_thinking_creates_new_block_after_content(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            mp = op.new_message(user_text="hi")
            await _pause(pilot)
            a = mp.open_thinking_block("Reasoning")
            mp.append_thinking("first chain of thought\n")
            mp.close_thinking_block()
            await _pause(pilot)
            b = mp.open_thinking_block("Reasoning")
            await _pause(pilot)
            assert a is not b
            assert len(mp._thinking_blocks) == 2
            # b mounted after a in DOM order.
            assert mp.children.index(a) < mp.children.index(b)

    @pytest.mark.asyncio
    async def test_reasoning_panel_super_chain_on_unmount(self):
        """ReasoningPanel.on_unmount must not raise even when mounted/unmounted
        rapidly — regression guard for the super-chain fix (commit cfc277eaf)."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            mp = op.new_message(user_text="hi")
            await _pause(pilot)
            rp = mp.open_thinking_block("Reasoning")
            await _pause(pilot)
            await rp.remove()
            await _pause(pilot)
            # Surviving the round-trip without exception is the assertion.
            assert rp.parent is None


# ─────────────────────────────────────────────────────────────────────────────
# 3. Tool block grouping & anchoring
# ─────────────────────────────────────────────────────────────────────────────


class TestToolBlockGrouping:
    @pytest.mark.asyncio
    async def test_type_gap_spacer_between_differing_content_types(self):
        """When two adjacent non-prose blocks differ in ``_content_type``, a
        height-1 Static spacer is inserted between them."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            mp = op.new_message(user_text="hi")
            await _pause(pilot)
            # Force the bootstrap branch to consume the response_block slot.
            tool_stub = _TypedStub("tool", "T1")
            mp._mount_nonprose_block(tool_stub)
            await _pause(pilot)
            reasoning_stub = _TypedStub("reasoning", "R1")
            mp._mount_nonprose_block(reasoning_stub)
            await _pause(pilot)

            kids = list(mp.children)
            t_idx = kids.index(tool_stub)
            r_idx = kids.index(reasoning_stub)
            assert t_idx < r_idx
            between = kids[t_idx + 1 : r_idx]
            # At least one untyped spacer.
            assert any(
                getattr(c, "_content_type", None) is None for c in between
            ), [type(c).__name__ for c in kids]

    @pytest.mark.asyncio
    async def test_no_spacer_between_same_content_type(self):
        """Once prose exists, the bootstrap branch is skipped and two adjacent
        same-typed tool blocks are mounted with no spacer between them."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            mp = op.new_message(user_text="hi")
            await _pause(pilot)
            # Seed prose so _has_any_prose_content() is True and subsequent
            # _mount_nonprose_block calls take the append-at-end branch.
            mp.response_log.write("seed prose\n")
            await _pause(pilot)
            t1 = _TypedStub("tool", "T1")
            mp._mount_nonprose_block(t1)
            await _pause(pilot)
            t2 = _TypedStub("tool", "T2")
            mp._mount_nonprose_block(t2)
            await _pause(pilot)

            kids = list(mp.children)
            i1, i2 = kids.index(t1), kids.index(t2)
            between = kids[i1 + 1 : i2]
            # Two adjacent same-type tool blocks → no spacer between them.
            assert between == [], [type(c).__name__ for c in kids]

    @pytest.mark.asyncio
    async def test_child_buffer_flushes_under_registered_subagent(self):
        """A child whose parent_tool_call_id is unknown is buffered; once the
        SubAgentPanel is registered before the next refresh, the deferred
        ``_flush_child_buffer`` re-mounts the child under that SAP rather than
        the top-level fallback path."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            mp = op.new_message(user_text="hi")
            await _pause(pilot)

            # Mount and register the SAP first, then issue a child mount.
            from hermes_cli.tui.sub_agent_panel import SubAgentPanel
            sap = SubAgentPanel(depth=0)
            mp._mount_nonprose_block(sap)
            await _pause(pilot)
            mp._subagent_panels["parent-1"] = sap

            child = _TypedStub("tool", "child")
            mp._mount_nonprose_block(child, parent_tool_call_id="parent-1")
            await _pause(pilot)

            # Child must be reparented under the SAP, not under MessagePanel.
            assert child.parent is not mp
            # Walk up to confirm the SAP is an ancestor.
            ancestors = []
            node = child.parent
            while node is not None and node is not mp:
                ancestors.append(node)
                node = node.parent
            assert sap in ancestors, [type(a).__name__ for a in ancestors]

    @pytest.mark.asyncio
    async def test_child_buffered_when_parent_absent_then_flushed_top_level(self):
        """If the parent SAP never arrives, the deferred flush falls back to
        a top-level mount under MessagePanel (graceful degradation)."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            mp = op.new_message(user_text="hi")
            await _pause(pilot)

            child = _TypedStub("tool", "child")
            mp._mount_nonprose_block(child, parent_tool_call_id="ghost-parent")
            # Synchronously buffered before the next refresh fires the flush.
            assert "ghost-parent" in mp._child_buffer
            assert child.parent is None

            await _pause(pilot)  # call_after_refresh fires the flush
            assert "ghost-parent" not in mp._child_buffer
            # Top-level fallback mount.
            assert child.parent is mp


# ─────────────────────────────────────────────────────────────────────────────
# 4. Layout / reflow
# ─────────────────────────────────────────────────────────────────────────────


class TestLayoutReflow:
    @pytest.mark.asyncio
    async def test_resize_preserves_child_order(self):
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            app.echo_user_message("q1")
            await _pause(pilot)
            mp = op.new_message(user_text="q1")
            await _pause(pilot)
            mp.open_thinking_block("Reasoning")
            mp.append_thinking("thought\n")
            mp.close_thinking_block()
            await _pause(pilot)
            before = _children_types(op)

            await pilot.resize_terminal(40, 24)
            await _pause(pilot)
            await pilot.resize_terminal(120, 40)
            await _pause(pilot)

            after = _children_types(op)
            assert before == after, (before, after)

    @pytest.mark.asyncio
    async def test_new_message_inserts_before_live_anchor_when_no_ump(self):
        """When no UserMessagePanel has been mounted yet, ``new_message`` falls
        back to mounting before the live anchor (LiveLineWidget/ThinkingWidget),
        not appending to the end."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            # No echo_user_message call — directly start a new message.
            mp = op.new_message(user_text="")
            await _pause(pilot)
            anchor = op._live_anchor()
            if anchor is None:
                pytest.skip("no live anchor in this app build; suffix invariant N/A")
            kids = list(op.children)
            assert kids.index(mp) < kids.index(anchor), _children_types(op)

    @pytest.mark.asyncio
    async def test_eviction_keeps_recent_turns_in_order(self):
        """After eviction, surviving UMP/MP pairs remain in chronological
        order (oldest evicted first, newest at the end)."""
        app = await _start_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = _output_panel(app)
            # Drop thresholds so we don't have to create 25+ turns.
            op._MAX_TURNS = 2
            op._EVICTION_THRESHOLD = 3

            ids: list[int] = []
            for i in range(5):
                app.echo_user_message(f"q{i}")
                await _pause(pilot)
                mp = op.new_message(user_text=f"q{i}")
                ids.append(mp._msg_id)
                await _pause(pilot)
            op.evict_old_turns()
            await _pause(pilot)

            from hermes_cli.tui.widgets.message_panel import MessagePanel
            surviving = [
                c._msg_id for c in op.children if isinstance(c, MessagePanel)
            ]
            # Surviving IDs are a strictly increasing suffix of the ids we minted.
            assert surviving == sorted(surviving)
            assert surviving == ids[-len(surviving):], (surviving, ids)
            assert len(surviving) <= op._EVICTION_THRESHOLD
