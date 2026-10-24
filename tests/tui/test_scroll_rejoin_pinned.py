"""SRJ-1: a downward user scroll from PINNED keeps PINNED at the live edge.

Owner spec: specs/2026-10-17-scroll-rejoin-pinned-downward-spec.md

Run with:
    pytest -o "addopts=" tests/tui/test_scroll_rejoin_pinned.py -v
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.widgets import OutputPanel, ScrollState


def _make_app() -> HermesApp:
    cli = MagicMock()
    cli.agent = None
    return HermesApp(cli=cli)


async def _overflowing_output(pilot) -> OutputPanel:
    from textual.widgets import Static
    await pilot.pause()
    output = pilot.app.query_one(OutputPanel)
    await output.mount(Static("\n".join(f"row {n}" for n in range(80))))
    await pilot.pause()
    output.scroll_end(animate=False, immediate=True)
    await pilot.pause()
    assert output.max_scroll_y > 10
    return output


def _lag_behind_bottom(output: OutputPanel, rows: int) -> None:
    """Place the pane `rows` above the bottom, as if the stream grew by `rows`.

    `scroll_to` is programmatic, so it clears the user scroll token and
    leaves `scroll_state` alone.
    """
    output.scroll_to(y=output.max_scroll_y - rows, animate=False, immediate=True)


class TestSRJ1PinnedDownward:
    @pytest.mark.asyncio
    async def test_regression_srj_1_downward_tick_from_pinned_stays_pinned(self):
        """A pane that follows the stream must not leave follow when a late wheel tick lands after growth."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            output = await _overflowing_output(pilot)
            output.scroll_state = ScrollState.PINNED
            _lag_behind_bottom(output, 6)
            output._scroll_by_user(output.scroll_y + 3, animate=False)
            assert output.max_scroll_y - output.scroll_y == 3  # more than the two-row zone
            assert output.scroll_state == ScrollState.PINNED

    @pytest.mark.asyncio
    async def test_srj1_downward_from_anchored_beyond_zone_stays_anchored(self):
        """A reader who scrolled up must not be pinned by a partial downward move."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            output = await _overflowing_output(pilot)
            output._scroll_by_user(output.max_scroll_y - 8, animate=False)
            assert output.scroll_state == ScrollState.ANCHORED
            output._scroll_by_user(output.scroll_y + 1, animate=False)
            assert output.max_scroll_y - output.scroll_y > 2
            assert output.scroll_state == ScrollState.ANCHORED

    @pytest.mark.asyncio
    async def test_srj1_downward_from_jumped_beyond_zone_stays_anchored(self):
        """Browse jumps keep the SL-1 rule: a partial downward move ends in ANCHORED."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            output = await _overflowing_output(pilot)
            _lag_behind_bottom(output, 8)
            output.scroll_state = ScrollState.JUMPED
            output._scroll_by_user(output.scroll_y + 1, animate=False)
            assert output.max_scroll_y - output.scroll_y > 2
            assert output.scroll_state == ScrollState.ANCHORED

    @pytest.mark.asyncio
    async def test_srj1_pinned_off_live_edge_downward_becomes_anchored(self):
        """A historical page must never hold live follow."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            output = await _overflowing_output(pilot)
            _lag_behind_bottom(output, 8)
            output.scroll_state = ScrollState.PINNED
            output.history_window = SimpleNamespace(
                at_live_edge=False, authored_scroll=False,
                scroll_changed=MagicMock(), close=MagicMock(),
                capture_anchor=MagicMock(), schedule=MagicMock(),
            )
            output._scroll_by_user(output.scroll_y + 1, animate=False)
            assert output.max_scroll_y - output.scroll_y > 2
            assert output.scroll_state == ScrollState.ANCHORED
