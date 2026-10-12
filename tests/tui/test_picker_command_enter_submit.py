"""Typing a picker command and pressing Enter must run it.

Why it matters: upstream `99faac212e` fixed a classic-CLI bug where Enter on
"/model" applied a completion with a trailing space, so the command never ran.
The Textual input has its own completion path. These tests prove the same
symptom does not exist here, using real key presses (not `action_submit`).
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.input import HermesInput
from hermes_cli.tui.overlays import ConfigOverlay


def _make_app() -> HermesApp:
    cli = MagicMock()
    agent = MagicMock()
    agent.model = "claude-sonnet-4-6"
    agent.provider = "anthropic"
    agent.base_url = None
    agent.session_input_tokens = 1000
    agent.session_output_tokens = 500
    agent.session_cache_read_tokens = 200
    agent.session_cache_write_tokens = 100
    agent.session_total_tokens = 1800
    agent.session_api_calls = 3
    agent.context_compressor = MagicMock(
        last_prompt_tokens=8000, context_length=200000, compression_count=0
    )
    agent.get_rate_limit_state.return_value = None
    cli.agent = agent
    return HermesApp(cli=cli)


@pytest.mark.asyncio
async def test_typed_slash_model_then_enter_opens_picker():
    """Enter on a fully typed picker command opens the picker, not a no-op."""
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        # A MagicMock CLI fails the archive preflight, which gates all input.
        # Open the gate so the test exercises only the key-to-command path.
        app._svc_transcript.permit_input = lambda text=None: True
        inp = app.query_one(HermesInput)
        inp.focus()
        await pilot.press(*"/model")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        overlay = app.query_one(ConfigOverlay)
        assert overlay.has_class("--visible")
        assert overlay.active_tab == "model"
        assert inp.text.strip() != "/model "  # no stuck trailing-space completion
