"""Tests for /resume session banner and state reset (spec §A1).

5 tests covering handle_session_resume:
  1. Clears OutputPanel and leaves exactly one _SessionResumedBanner child
  2. Banner text contains the session title when provided
  3. Banner shows last-8-chars of session_id when title is empty
  4. Banner text contains the turn count
  5. app.session_label is updated to the title (or short id)
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock

from hermes_cli.tui.app import HermesApp
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store
from hermes_cli.tui.overlays import _SessionResumedBanner
from hermes_cli.tui.widgets import MessagePanel, OutputPanel, ThinkingWidget


@pytest.fixture
def archive_app(tmp_path):
    """Resume tests use the same archive startup as production."""
    db, store = make_store(tmp_path)
    yield make_app(db, store.session_id)
    db.close()




# ---------------------------------------------------------------------------
# 1. handle_session_resume clears OutputPanel
# ---------------------------------------------------------------------------



# ---------------------------------------------------------------------------
# 2. Banner text contains the session title
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_resume_banner_shows_title(archive_app):
    """Banner render output contains the provided session title."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()

        app.handle_session_resume("sess-abc12345", "fix login bug", 3)
        await pilot.pause()

        output = app.query_one(OutputPanel)
        banner = next(c for c in output.children if isinstance(c, _SessionResumedBanner))
        text = banner.render()
        assert "fix login bug" in text


# ---------------------------------------------------------------------------
# 3. Banner shows short session_id when title is empty
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_resume_banner_shows_short_id_when_no_title(archive_app):
    """When title is empty, banner shows last 8 chars of session_id."""
    session_id = "abcdef1234567890"
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()

        app.handle_session_resume(session_id, "", 2)
        await pilot.pause()

        output = app.query_one(OutputPanel)
        banner = next(c for c in output.children if isinstance(c, _SessionResumedBanner))
        text = banner.render()
        # short_id = last 8 chars
        assert session_id[-8:] in text


# ---------------------------------------------------------------------------
# 4. Banner shows the turn count
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_resume_banner_shows_turn_count(archive_app):
    """Banner text contains the numeric turn count."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()

        app.handle_session_resume("sess-xyz", "some session", 17)
        await pilot.pause()

        output = app.query_one(OutputPanel)
        banner = next(c for c in output.children if isinstance(c, _SessionResumedBanner))
        text = banner.render()
        assert "17" in text


# ---------------------------------------------------------------------------
# 5. session_label reactive is updated
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_resume_sets_session_label(archive_app):
    """handle_session_resume updates app.session_label."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()

        app.handle_session_resume("sess-xyz", "fix history UX", 4)
        await pilot.pause()

        assert app.session_label == "fix history UX"


@pytest.mark.asyncio
async def test_resume_sets_session_label_short_id_when_no_title(archive_app):
    """When title is empty, session_label is set to last-8 chars of session_id."""
    session_id = "xxxxxxxxxxABCDEFGH"
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()

        app.handle_session_resume(session_id, "", 1)
        await pilot.pause()

        assert app.session_label == session_id[-8:]


@pytest.mark.asyncio
async def test_regression_resume_keeps_live_line_and_thinking_for_recap_output(archive_app):
    """After /resume the recap and later turns need #live-line/#thinking; wiping them lost all output."""
    from types import SimpleNamespace
    from tests.tui.test_transcript_panel_integration import produce, settle
    from hermes_cli.tui.widgets import LiveLineWidget

    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()
        app.handle_session_resume("sess-abc12345", "my session", 5)
        await pilot.pause()
        output = app.query_one(OutputPanel)
        assert output.query(LiveLineWidget)
        assert output.query(ThinkingWidget)

        ctx = SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                              window=output.history_window)
        await produce(ctx, app.echo_user_message, "Synthetic question")
        await produce(ctx, app.io.write_output, "RECAP-LINE-XYZ\n")
        await produce(ctx, app.flush_output)
        await settle(ctx)
        assert "RECAP-LINE-XYZ" in app.export_screenshot()
