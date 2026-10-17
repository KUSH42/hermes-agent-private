"""Integration tests for the full TUI streaming pipeline.

Exercises the end-to-end flow: _cprint → stream ingress → archive entries,
as well as reasoning lifecycle and flush semantics.
"""

from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.widgets import (
    MessagePanel, OutputPanel, PlainRule, UserMessagePanel,
)
from tests.tui._archive_stream import (
    context, reasoning_entries, reasoning_text, source, stored_prose, stream, turn_entries, turn_prose,
)
from tests.tui._non_archive import make_non_archive_app
from tests.tui.test_browse_minimap_lifecycle import archive_app_factory
from tests.tui.test_transcript_panel_integration import produce, settle
from tests.tui.test_transcript_rollout import ready


# ---------------------------------------------------------------------------
# Streaming output: line-by-line commit to the archive
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_complete_line_committed_to_richlog(archive_app_factory):
    """A chunk ending with \\n is committed to the archive once the turn flushes."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["Hello world\n"])
        assert turn_prose(ctx) == "Hello world"


@pytest.mark.asyncio
async def test_partial_line_stays_in_live_buffer(monkeypatch, archive_app_factory):
    """Text without \\n is not committed to the archive until the stream flushes."""
    monkeypatch.setattr("hermes_cli.tui.widgets._typewriter_enabled", lambda: False)
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["partial"], end=False)
        assert "partial" not in turn_prose(ctx)

        await produce(ctx, app.flush_output)
        await settle(ctx)
        assert turn_prose(ctx) == "partial"


@pytest.mark.asyncio
async def test_mixed_complete_and_partial_lines(archive_app_factory):
    """Multiple complete lines followed by a partial are handled correctly."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["line1\nline2\nline3\npartial"])
        assert turn_prose(ctx).split("\n") == ["line1", "line2", "line3", "partial"]


@pytest.mark.asyncio
async def test_streaming_token_by_token(archive_app_factory):
    """Simulates real streaming: small chunks arriving one token at a time."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        tokens = ["Hello", " ", "world", "\n", "Second", " line", "\n"]
        ctx = await stream(app, pilot, tokens)
        assert turn_prose(ctx).split("\n") == ["Hello world", "Second line"]


@pytest.mark.asyncio
async def test_cprint_auto_appends_newline_for_tui(archive_app_factory):
    """_cprint ensures TUI queue receives \\n-terminated text.

    This is the core fix for streaming: _cprint now appends \\n when
    the text doesn't already end with one, matching prompt_toolkit's
    print_formatted_text behavior. We test via the _cprint path directly.
    """
    import cli as cli_mod

    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = context(app, pilot)
        await produce(ctx, app.echo_user_message, "Synthetic question")
        app.agent_running = True

        original_app = cli_mod._hermes_app
        try:
            cli_mod._hermes_app = app
            # _cprint without \n — the fix auto-appends \n in the TUI path
            await produce(ctx, cli_mod._cprint, "no trailing newline")
            await produce(ctx, app.flush_output)
            await settle(ctx)

            # With the fix, \n is auto-appended so the line is committed
            assert turn_prose(ctx) == "no trailing newline"
        finally:
            cli_mod._hermes_app = original_app


# ---------------------------------------------------------------------------
# Flush semantics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_flush_commits_partial_line(archive_app_factory):
    """flush_output commits the pending partial line to the archive."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["partial content"])
        assert turn_prose(ctx) == "partial content"


@pytest.mark.asyncio
async def test_flush_is_idempotent(archive_app_factory):
    """Flushing when buffer is empty does nothing harmful."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = context(app, pilot)

        # Flush without any prior output
        await produce(ctx, app.flush_output)
        await settle(ctx)

        # Should not crash, no archive entry created
        assert turn_entries(ctx) == []


@pytest.mark.asyncio
async def test_flush_after_complete_lines(archive_app_factory):
    """Flush after complete lines doesn't create phantom blank lines."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["line1\nline2\n"])
        assert turn_prose(ctx).split("\n") == ["line1", "line2"]


# ---------------------------------------------------------------------------
# Turn creation: output without a prior turn
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_output_creates_message_panel_on_demand(archive_app_factory):
    """Writing output when no turn exists still shows the output."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = context(app, pilot)
        assert app.query_one(OutputPanel).current_message is None

        await produce(ctx, app.write_output, "auto-create\n")
        await produce(ctx, app.flush_output)
        await settle(ctx)

        assert turn_prose(ctx) == "auto-create"


@pytest.mark.asyncio
async def test_agent_running_creates_new_message_panel(archive_app_factory):
    """Setting agent_running=True creates a new MessagePanel via watcher."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        panel = app.query_one(OutputPanel)
        assert panel.current_message is None

        app.agent_running = True
        await settle(context(app, pilot))

        assert panel.current_message is not None


@pytest.mark.asyncio
async def test_multiple_turns_create_separate_panels(archive_app_factory):
    """Each agent turn gets its own MessagePanel and its own archive text."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        panel = app.query_one(OutputPanel)

        ctx = await stream(app, pilot, ["Turn 1 content\n"])
        first_msg = panel.current_message

        ctx = await stream(app, pilot, ["Turn 2 content\n"])
        second_msg = panel.current_message

        assert first_msg is not second_msg
        assert len(panel.query(MessagePanel)) >= 2
        assert turn_prose(ctx).split("\n") == ["Turn 1 content", "Turn 2 content"]


@pytest.mark.asyncio
async def test_output_immediately_after_turn_start(archive_app_factory):
    """Content arriving right after agent_running=True lands in the new turn."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["Immediate line 1\n", "Immediate line 2\n"])
        assert turn_prose(ctx).split("\n") == ["Immediate line 1", "Immediate line 2"]


# ---------------------------------------------------------------------------
# Reasoning lifecycle
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reasoning_panel_hidden_by_default(archive_app_factory):
    """No reasoning is shown until reasoning is opened."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [], end=False)
        assert reasoning_entries(ctx) == []


@pytest.mark.asyncio
async def test_reasoning_close_flushes_partial(archive_app_factory):
    """close_reasoning commits any remaining partial line to the archive."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [], end=False)
        await produce(ctx, app.open_reasoning, "Reasoning")
        await produce(ctx, app.append_reasoning, "partial thought")
        await settle(ctx)

        # Partial should still be buffered
        assert reasoning_text(ctx) == []

        # Close flushes the partial
        await produce(ctx, app.close_reasoning)
        await settle(ctx)
        assert reasoning_text(ctx) == ["partial thought"]


# ---------------------------------------------------------------------------
# Combined streaming + reasoning
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reasoning_then_response_streaming(archive_app_factory):
    """Reasoning opens, receives content, closes, then the response streams after it."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [], end=False)

        # Reasoning phase
        await produce(ctx, app.open_reasoning, "Thinking")
        await produce(ctx, app.append_reasoning, "Analysis step\n")
        await produce(ctx, app.close_reasoning)
        await settle(ctx)
        assert reasoning_text(ctx) == ["Analysis step"]

        # Response phase
        await produce(ctx, app.write_output, "Response line 1\n")
        await produce(ctx, app.write_output, "Response line 2\n")
        await produce(ctx, app.flush_output)
        await settle(ctx)

        texts = [source(entry) for entry in turn_entries(ctx)]
        assert texts == ["Analysis step", "Response line 1", "Response line 2"]
        assert reasoning_text(ctx) == ["Analysis step"]


@pytest.mark.asyncio
async def test_rapid_streaming_does_not_lose_content(archive_app_factory):
    """Many rapid writes don't lose content under normal conditions."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, [f"Line {i}\n" for i in range(50)])
        # The window unloads old entries, so read the whole turn from the store.
        assert stored_prose(ctx).split("\n") == [f"Line {i}" for i in range(50)]


@pytest.mark.asyncio
async def test_interleaved_output_and_flush(archive_app_factory):
    """Interleaved writes and flushes produce correct output."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["First\n", "partial"], end=False)

        # Write, flush, write more
        await produce(ctx, app.flush_output)   # flushes "partial" and the pending "First"
        await produce(ctx, app.write_output, "Second\n")
        await produce(ctx, app.flush_output)   # drain "Second"
        await settle(ctx)

        assert turn_prose(ctx).split("\n") == ["First", "partial", "Second"]


# ---------------------------------------------------------------------------
# Streaming fix: incremental rendering
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_chunks_render_incrementally_on_new_message(archive_app_factory):
    """Chunks for a newly created turn appear incrementally.

    Regression test: chunks written before the first flush must not wait
    until the queue is fully drained.
    """
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = await stream(app, pilot, ["First line\n"], end=False)

        # Send second chunk — first line is now emitted from StreamingBlockBuffer
        # (setext lookahead: "First line" was pending; "Second line" flushes it)
        await produce(ctx, app.write_output, "Second line\n")
        await settle(ctx)
        assert "First line" in turn_prose(ctx)

        # Flush "Second line" which is still in StreamingBlockBuffer pending
        await produce(ctx, app.flush_output)
        await settle(ctx)

        # Both lines should be committed
        assert turn_prose(ctx).split("\n") == ["First line", "Second line"]


# ---------------------------------------------------------------------------
# User echo panel
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_echo_user_message_mounts_panel(archive_app_factory):
    """echo_user_message mounts a UserMessagePanel into OutputPanel."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = context(app, pilot)

        await produce(ctx, app.echo_user_message, "Hello world")
        await settle(ctx)

        panels = app.query(UserMessagePanel)
        assert len(panels) == 1


@pytest.mark.asyncio
async def test_echo_user_message_before_response(archive_app_factory):
    """UserMessagePanel appears before the response MessagePanel."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = context(app, pilot)

        # Echo user message, then start agent turn
        await produce(ctx, app.echo_user_message, "test message")
        await settle(ctx)
        panel = app.query_one(OutputPanel)
        panel.new_message()
        await settle(ctx)

        # UserMessagePanel should be before MessagePanel in the DOM
        children = list(panel.children)
        echo_idx = next(i for i, c in enumerate(children) if isinstance(c, UserMessagePanel))
        msg_idx = next(i for i, c in enumerate(children) if isinstance(c, MessagePanel))
        assert echo_idx < msg_idx


@pytest.mark.asyncio
async def test_user_echo_has_no_plain_rules(archive_app_factory):
    """UserMessagePanel must have no PlainRule children (UMP-SEP-1: internal rule removed)."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = context(app, pilot)

        await produce(ctx, app.echo_user_message, "test")
        await settle(ctx)

        echo = app.query_one(UserMessagePanel)
        rules = echo.query(PlainRule)
        assert len(rules) == 0, "UMP-SEP-1: no PlainRule children expected"


@pytest.mark.asyncio
async def test_user_echo_does_not_pollute_response_log(archive_app_factory):
    """User echo content should NOT appear in the response text."""
    app = archive_app_factory()
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        ctx = context(app, pilot)

        await produce(ctx, app.echo_user_message, "my question")
        await settle(ctx)
        app.agent_running = True

        # Write response content
        await produce(ctx, app.write_output, "response text\n")
        await produce(ctx, app.flush_output)
        await settle(ctx)

        # The response should only have response text, not user echo
        assert turn_prose(ctx) == "response text"


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_write_output_before_event_loop(archive_app_factory):
    """write_output before the event loop is ready doesn't crash."""
    app = archive_app_factory()
    # Before run_test, _event_loop is None
    app.write_output("should not crash\n")
    app.flush_output()
    # No crash = pass


# ---------------------------------------------------------------------------
# K3 findings — still on the legacy display until the user decides
# ---------------------------------------------------------------------------
# The archive commits a reasoning line only when the next line or the close
# arrives. These tests expect each completed line at once.
# See specs/aod-verification/test-migration.md, "Streaming-integration K3 findings".


def _legacy_cli():
    """Windowed output history drops stream output from a MagicMock session.

    These tests assert direct live-panel routing, so use the legacy display path.
    """
    cli = MagicMock()
    cli.config = {"display": {}}
    return cli


async def _pause(pilot, n=5):
    """Give Textual enough ticks to process queue + layout."""
    for _ in range(n):
        await pilot.pause()


@pytest.mark.asyncio
async def test_reasoning_open_close_lifecycle():
    """Full reasoning lifecycle: open → append → close."""
    app = make_non_archive_app(_legacy_cli())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        app.agent_running = True
        await _pause(pilot)

        msg = app.query_one(OutputPanel).current_message
        rp = msg.reasoning

        # Open
        rp.open_box("Thinking")
        await _pause(pilot)
        assert rp.has_class("visible")

        # Append
        rp.append_delta("Step 1\n")
        rp.append_delta("Step 2\n")
        await _pause(pilot)
        # Both lines committed immediately (ReasoningFlowEngine flushes block buffer)
        assert len(rp._plain_lines) == 2

        # Close (stays visible as history)
        rp.close_box()
        await _pause(pilot)
        assert rp.has_class("visible")


@pytest.mark.asyncio
async def test_reasoning_partial_line_buffering():
    """Partial reasoning lines are buffered until \\n arrives."""
    app = make_non_archive_app(_legacy_cli())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        app.agent_running = True
        await _pause(pilot)

        msg = app.query_one(OutputPanel).current_message
        rp = msg.reasoning
        rp.open_box("Reasoning")
        await _pause(pilot)  # wait for RichLog resize event → _size_known=True

        # Send partial tokens
        rp.append_delta("thinking")
        rp.append_delta(" about")
        rp.append_delta(" this")
        await _pause(pilot)

        # No lines committed; partial stays in buffer (no header)
        assert len(rp._plain_lines) == 0
        assert "thinking about this" in rp._live_buf

        # Complete the line
        rp.append_delta("\n")
        await _pause(pilot)
        assert len(rp._plain_lines) == 1  # completed line (immediate commit)
        assert rp._live_buf == ""


@pytest.mark.asyncio
async def test_reasoning_via_app_helpers():
    """App-level reasoning helpers (open/append/close) route to the panel."""
    app = make_non_archive_app(_legacy_cli())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()

        app.agent_running = True
        await _pause(pilot)

        # Use the app-level helpers (what call_from_thread targets)
        app.tools.open_reasoning("Thinking")
        await _pause(pilot)

        msg = app.query_one(OutputPanel).current_message
        assert msg.reasoning.has_class("visible")

        app.tools.append_reasoning("Step 1\n")
        app.tools.append_reasoning("Step 2\n")
        await _pause(pilot)

        assert len(msg.reasoning._plain_lines) == 2

        app.tools.close_reasoning()
        await _pause(pilot)
        # Panel stays visible as history
        assert msg.reasoning.has_class("visible")
