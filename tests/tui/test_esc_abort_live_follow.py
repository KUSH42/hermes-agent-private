"""EAF-1: an Esc abort and a stale scroll replay must keep live follow.

Spec: specs/2026-10-17-esc-abort-live-follow-spec.md (Step 2, Step 3).
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from textual.widgets import Button, Static

from hermes_cli.tui.transcript.window import TranscriptWindowController
from hermes_cli.tui.widgets.output_panel import ScrollState
from tests.tui import test_transcript_panel_integration as integration
from tests.tui.test_transcript_panel_integration import long_reasoning, paragraphs, settle

# Reuse the mounted archive app fixture.
ctx = integration.ctx


def gate_reconcile(gate):
    """Hold each window task before reconcile, as a long window task does live."""
    original = TranscriptWindowController.reconcile

    async def gated(self):
        await gate.wait()
        return await original(self)
    return patch.object(TranscriptWindowController, "reconcile", gated)


def count_calls(calls, name, method):
    async def counted(*args, **kwargs):
        calls.append((name, args))
        return await method(*args, **kwargs)
    return counted


async def hold_first_forward_load(ctx, gate, calls):
    """Start one forward load and wait until its window task waits at the gate."""
    window = ctx.window
    window._queue_scroll("forward")
    for _ in range(100):
        if calls and window.task is not None and not window.task.done():
            break
        await asyncio.sleep(0.01)
    assert calls == [("load_page", ("forward",))]


class _Stub:
    """A widget or a reservation that counts remove and release calls."""

    def __init__(self, gate=None):
        self.gate = gate
        self.removes = self.releases = 0
        self.entered = asyncio.Event()
        self.is_attached = True
        self.display = True
        self.segments = ()
        self.descriptor = {}
        self._styles_cache = MagicMock()

    def walk_children(self):
        return ()

    def refresh(self, **kwargs):
        pass

    def _check_refresh(self):
        pass

    async def remove(self):
        self.removes += 1
        self.entered.set()
        await self.gate.wait()
        self.is_attached = False

    def release(self):
        self.releases += 1


class _Blocker(Static):
    """Keep a history view's removal in flight until the test releases it."""

    def __init__(self, entered, release):
        super().__init__("synthetic blocker")
        self._entered, self._release = entered, release

    async def on_unmount(self):
        self._entered.set()
        await self._release.wait()


class TestEAF1EscAbortFollow:
    @pytest.mark.asyncio
    async def test_regression_eaf_1_esc_abort_keeps_pinned(self, ctx):
        """A user who follows the stream must see the next turn after Esc.

        A direction queued while the pane was anchored must not anchor it
        again after the rejoin (EAF-1-AC2).
        """
        window, panel = ctx.window, ctx.app._output_panel
        assert len(window.views) < window._page_limit()
        panel.scroll_state = ScrollState.ANCHORED
        interrupts = []
        ctx.app.cli.agent = SimpleNamespace(interrupt=lambda: interrupts.append(True))
        gate, calls = asyncio.Event(), []
        with gate_reconcile(gate), patch.object(window, "load_page", count_calls(calls, "load_page", window.load_page)):
            await hold_first_forward_load(ctx, gate, calls)
            window._queue_scroll("forward")
            panel.scroll_state = ScrollState.PINNED
            await ctx.pilot.press("escape")
            gate.set()
            await window._navigation_task
        assert interrupts == [True]
        assert window.at_live_edge
        assert panel.scroll_state == ScrollState.PINNED
        assert calls == [("load_page", ("forward",))]

    @pytest.mark.asyncio
    async def test_eaf_1_esc_abort_keeps_anchored(self, ctx):
        """An anchored pane stays anchored: the abort must not move a user who scrolled up (EAF-1-AC5)."""
        panel = ctx.app._output_panel
        await paragraphs(ctx, 60)
        panel._scroll_by_user(panel.scroll_y - 6, animate=False)
        await ctx.pilot.pause(.1)
        assert panel.scroll_state == ScrollState.ANCHORED
        row = panel.scroll_y
        interrupts = []
        ctx.app.cli.agent = SimpleNamespace(interrupt=lambda: interrupts.append(True))
        await ctx.pilot.press("escape")
        await ctx.pilot.pause(.2)
        assert interrupts == [True]
        assert panel.scroll_state == ScrollState.ANCHORED
        assert panel.scroll_y == row

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ["backward", "sequence"])
    async def test_eaf_1_stale_direction_dropped_when_pinned(self, ctx, kind):
        """A pinned pane follows new output, so a replay must not load an old page or seek (EAF-1-AC3)."""
        window, panel = ctx.window, ctx.app._output_panel
        panel.scroll_state = ScrollState.ANCHORED
        gate, calls = asyncio.Event(), []
        with gate_reconcile(gate), \
                patch.object(window, "load_page", count_calls(calls, "load_page", window.load_page)), \
                patch.object(window, "seek_sequence", count_calls(calls, "seek_sequence", window.seek_sequence)), \
                patch.object(window, "seek", count_calls(calls, "seek", window.seek)):
            await hold_first_forward_load(ctx, gate, calls)
            window._queue_scroll("backward" if kind == "backward" else ("sequence", window._extent["last_seq"]))
            panel.scroll_state = ScrollState.PINNED
            gate.set()
            await window._navigation_task
        assert panel.scroll_state == ScrollState.PINNED
        assert calls == [("load_page", ("forward",))]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("path", ["spacer", "control"])
    async def test_eaf_1_explicit_page_load_anchors(self, ctx, path):
        """A user who asks for earlier output must stay on it, not return to the live tail (EAF-1-AC6)."""
        await long_reasoning(ctx)
        window, panel = ctx.window, ctx.app._output_panel
        await window.seek_sequence(window._extent["last_seq"] - len(window.views) - 8)
        await settle(ctx)
        assert window.top.start is not None and not window.at_live_edge
        panel.scroll_state = ScrollState.PINNED
        calls = []
        with patch.object(window, "load_page", count_calls(calls, "load_page", window.load_page)):
            if path == "spacer":
                await window.top.on_click(SimpleNamespace(stop=lambda: None))
            else:
                window.earlier.set_locator(None)
                await window.earlier.on_button_pressed(Button.Pressed(window.earlier))
        await settle(ctx)
        assert calls == [("load_page", ("backward",))]
        assert panel.scroll_state == ScrollState.ANCHORED

    @pytest.mark.asyncio
    async def test_regression_eaf_1_cancelled_remove_keeps_app_running(self, ctx):
        """A page load during a history reconcile must not end the user's session (EAF-1-AC4)."""
        app, window = ctx.app, ctx.window
        for index in range(64):
            ctx.service.defer(ctx.service.capture_surface, "status", f"Synthetic history {index}")
        await settle(ctx)
        victim = next(reversed(window.views.values()))
        entered, release = asyncio.Event(), asyncio.Event()
        await victim.mount(_Blocker(entered, release))
        disposed = []
        dispose = window._dispose

        async def record(view, reservations):
            disposed.append(view)
            return await dispose(view, reservations)
        with patch.object(window, "_dispose", record):
            seek = asyncio.create_task(window.seek_sequence(1))
            await asyncio.wait_for(entered.wait(), 5)
            assert victim in disposed
            load = asyncio.create_task(window.load_page("forward"))
            await asyncio.sleep(0.05)
            release.set()
            tasks = [*getattr(window, "_shielded_cleanups", ()), load, seek]
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 5)
        assert app._running
        assert not victim.is_attached

    @pytest.mark.asyncio
    @pytest.mark.parametrize("site", ["retire_pending", "clean_cold_turns", "prepare_turn"])
    async def test_eaf_1_cancelled_dispose_releases_once(self, ctx, site):
        """A double release corrupts the history row budget, and a second remove repeats the cancel path (EAF-1-AC7)."""
        window = ctx.window
        gate = asyncio.Event()
        widget, charge = _Stub(gate), _Stub()
        turn = "synthetic-cold-turn"
        if site == "retire_pending":
            item = (widget, [charge])
            window.pending_retirements.append([item])
            task = asyncio.create_task(window.retire_pending())
        elif site == "clean_cold_turns":
            window.cold_turns[turn] = widget
            window.cold_reservations[turn] = charge
            task = asyncio.create_task(window._clean_cold_turns())
        else:
            async def mount(*args):
                pass
            descriptor = {"turn_id": turn, "kind": "reasoning"}
            with patch("hermes_cli.tui.transcript.replay.HistoricalTurn", lambda turn_id: widget), \
                    patch.object(window, "_mount_ordered", mount), \
                    patch.object(window.ledger, "reserve", return_value=charge):
                task = asyncio.create_task(window._prepare_turn(descriptor, lambda: False))
                await asyncio.wait_for(widget.entered.wait(), 5)
        await asyncio.wait_for(widget.entered.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        gate.set()
        await asyncio.wait_for(asyncio.gather(*getattr(window, "_shielded_cleanups", ()), return_exceptions=True), 5)
        if site == "retire_pending":
            await window.retire_pending()
            assert not any(item in region for region in window.pending_retirements)
        elif site == "clean_cold_turns":
            assert turn not in window.cold_turns and turn not in window.cold_reservations
        assert widget.removes == 1
        assert charge.releases == 1
