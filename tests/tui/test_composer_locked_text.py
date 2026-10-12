"""LIT-3: LOCKED placeholder and legend name Esc, the key that closes the state.

Spec: /home/xush/.hermes/2026-10-12-composer-locked-interrupt-text-spec.md
"""
from __future__ import annotations

import pytest
from textual.app import App, ComposeResult

from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
from tests.tui.test_composer_single_hint import _make_stub


def test_locked_placeholder_names_esc_and_not_ctrl_c():
    """Users must see a key that works: plain Ctrl+C does nothing while locked."""
    stub = _make_stub(disabled=True)
    stub._refresh_placeholder()
    text = stub._placeholder_written[-1]
    assert text == "locked  ·  Esc to close"
    assert "Ctrl+C" not in text
    assert "running" not in text


class _App(App):
    def compose(self) -> ComposeResult:
        yield InputLegendBar()


@pytest.mark.asyncio
async def test_locked_legend_is_esc_close():
    """The locked legend must advertise Esc, not the dead ⌃C interrupt key."""
    assert InputLegendBar.LEGEND_ENTRIES["locked"] == [("Esc", "close")]
    async with _App().run_test(size=(80, 24)) as pilot:
        legend = pilot.app.query_one(InputLegendBar)
        legend.show_legend("locked")
        await pilot.pause()
        rendered = str(legend.render())
        assert "Esc close" in rendered
        assert "⌃C" not in rendered
