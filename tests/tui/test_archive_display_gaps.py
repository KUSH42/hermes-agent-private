"""Archive projections must honor the markdown switches and commit reasoning lines at once."""
from __future__ import annotations

import pytest

from tests.tui._archive_stream import reasoning_text, stream, turn_prose
from tests.tui.test_browse_minimap_lifecycle import archive_app_factory
from tests.tui.test_transcript_panel_integration import produce, settle
from tests.tui.test_transcript_rollout import ready


@pytest.mark.asyncio
async def test_regression_markdown_off_1_kill_switch_keeps_raw_markup(monkeypatch, archive_app_factory):
    """HERMES_MARKDOWN=0 promises raw text; the archive must not style it."""
    monkeypatch.setattr("hermes_cli.tui.response_flow.MARKDOWN_ENABLED", False)
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["**bold**\n"])
        assert "**bold**" in turn_prose(ctx)


@pytest.mark.asyncio
async def test_regression_markdown_off_1_markdown_command_off_keeps_raw_markup(archive_app_factory):
    """/markdown off applies to the next line; the archive must follow it."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        app._markdown_enabled = False
        ctx = await stream(app, pilot, ["**bold**\n"])
        assert "**bold**" in turn_prose(ctx)


@pytest.mark.asyncio
async def test_markdown_on_styles_archive_prose(archive_app_factory):
    """Control for the MARKDOWN-OFF-1 tests: default settings still strip the markers."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["**bold**\n"])
        assert "**bold**" not in turn_prose(ctx)
        assert "bold" in turn_prose(ctx)


@pytest.mark.asyncio
async def test_regression_reasoning_lag_1_completed_lines_commit_without_next_line(archive_app_factory):
    """Streaming reasoning must show each completed line now, not when the next line arrives."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [], end=False)
        await produce(ctx, app.open_reasoning, "Reasoning")
        await produce(ctx, app.append_reasoning, "Step 1\n")
        await produce(ctx, app.append_reasoning, "Step 2\n")
        await settle(ctx)
        assert "Step 2" in "".join(reasoning_text(ctx))
