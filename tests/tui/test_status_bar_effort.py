"""Status bar shows the active reasoning effort between model and ctx.

Why: /reasoning gave no visible feedback, so users could not tell which
effort level was active. The label must sit after the model name.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.app import HermesApp


def _make_app() -> HermesApp:
    cli = MagicMock()
    cli.session_start = None
    return HermesApp(cli=cli, clipboard_available=True)


@pytest.mark.asyncio
async def test_effort_label_rendered_after_model_full_width() -> None:
    from hermes_cli.tui.widgets import StatusBar
    async with _make_app().run_test(size=(140, 40)) as pilot:
        pilot.app.status_model = "qwen3.8-27b"
        pilot.app.status_reasoning_effort = "xhigh"
        await pilot.pause()
        rendered = str(pilot.app.query_one(StatusBar).render())
        assert "effort xhigh" in rendered
        assert rendered.index("qwen3.8-27b") < rendered.index("effort xhigh")


@pytest.mark.asyncio
async def test_effort_label_hidden_when_unset() -> None:
    from hermes_cli.tui.widgets import StatusBar
    async with _make_app().run_test(size=(140, 40)) as pilot:
        pilot.app.status_model = "qwen3.8-27b"
        await pilot.pause()
        assert "effort" not in str(pilot.app.query_one(StatusBar).render())


def test_effort_is_alias_of_reasoning_command() -> None:
    from hermes_cli.commands import resolve_command
    cmd = resolve_command("effort")
    assert cmd is not None and cmd.name == "reasoning"
