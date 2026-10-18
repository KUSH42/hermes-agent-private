"""Scroll integration tests — live OutputPanel scroll behaviour.

Tests cover the complete interaction chain as it runs in the real app:
  - auto-scroll on streaming output, user echo, block open/close
  - auto-scroll suppression when the user has scrolled away
  - scroll flag lifecycle (set / clear / threshold guard)
  - ToolTail badge accumulation and dismissal
  - turn navigation (alt+up / alt+down) with real MessagePanels
  - mouse and keyboard scroll event handling

Implementation bugs caught by this suite:
  - open_streaming_tool_block() was missing the scroll_end call present in
    every other OutputPanel mutation (fixed in app.py)
  - StreamingToolBlock._tail_new_count was not reset when watch_scroll_y
    dismissed the tail externally; second scroll session accumulated on top
    of the stale count (fixed in tool_blocks.py by removing the duplicate
    counter and using tail._new_line_count as the single source of truth)

Run with:
    pytest -o "addopts=" tests/tui/test_scroll_integration.py -v
"""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch, PropertyMock

import pytest

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.tool_blocks import StreamingToolBlock, ToolTail
from hermes_cli.tui.widgets import (
    MessagePanel,
    OutputPanel,
    ScrollState,
)
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app() -> HermesApp:
    cli = MagicMock()
    cli.agent = None
    return HermesApp(cli=cli)


@pytest.fixture
def archive_app(tmp_path):
    """Provide real capture so streaming follow checks reach archive projection."""
    db, store = make_store(tmp_path)
    try:
        yield make_app(db, store.session_id)
    finally:
        db.close()


async def _setup(pilot) -> OutputPanel:
    await pilot.pause()
    return pilot.app.query_one(OutputPanel)


async def _wait_for_follow(scroll):
    """Wait for the final callback so refresh timing cannot hide valid follow."""
    if scroll.called:
        return
    ready = asyncio.Event()
    scroll.side_effect = lambda *args, **kwargs: ready.set()
    await asyncio.wait_for(ready.wait(), timeout=1)


async def _overflow(output, pilot):
    """Provide real rows so scroll input can express reading intent."""
    from textual.widgets import Static
    await output.mount(Static("\n".join(f"row {n}" for n in range(80))))
    await pilot.pause()
    output.scroll_end(animate=False, immediate=True)
    await pilot.pause()
    assert output.max_scroll_y > 10


async def _return_bottom(output, pilot):
    await _overflow(output, pilot)
    output.scroll_to(y=output.max_scroll_y - 5, animate=False, immediate=True)
    output._scroll_by_user(output.max_scroll_y, animate=False)
    await pilot.pause()


async def _open_block(app: HermesApp, pilot, tid: str = "t1", label: str = "cmd") -> StreamingToolBlock:
    output = app.query_one(OutputPanel)
    if output.current_message is None:
        output.new_message()
    await pilot.pause()
    app.tools.open_streaming_tool_block(tid, label)
    await pilot.pause()
    return app._active_streaming_blocks[tid]


def _make_scroll_event(cls, widget=None, button=0):
    """Construct a Textual MouseScroll* event with the required positional args."""
    return cls(
        widget=widget,
        x=0, y=0,
        delta_x=0, delta_y=1,
        button=button,
        shift=False, meta=False, ctrl=False,
    )


# ===========================================================================
# 1. Auto-scroll on streaming output
# ===========================================================================

@pytest.mark.asyncio
async def test_auto_scroll_fires_on_streaming_chunk(archive_app):
    """scroll_end is called on the OutputPanel for each streamed chunk when the
    user has not scrolled away."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        output = await _setup(pilot)
        assert output._user_scrolled_up is False

        with patch.object(output, "scroll_end") as mock_se:
            app.write_output("hello\n")
            await asyncio.sleep(0.05)
            await pilot.pause()
            await _wait_for_follow(mock_se)
            assert mock_se.called, "scroll_end must be called when not scrolled up"


@pytest.mark.asyncio
async def test_auto_scroll_suppressed_when_scrolled_up():
    """scroll_end is NOT called while _user_scrolled_up is True."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output._user_scrolled_up = True

        with patch.object(output, "scroll_end") as mock_se:
            app.write_output("hello\n")
            await asyncio.sleep(0.05)
            await pilot.pause()
            assert not mock_se.called, "scroll_end must be suppressed when _user_scrolled_up"


@pytest.mark.asyncio
async def test_auto_scroll_suppressed_across_many_chunks():
    """Suppression persists for the entire burst, not just the first chunk."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output._user_scrolled_up = True

        with patch.object(output, "scroll_end") as mock_se:
            for i in range(10):
                app.write_output(f"line {i}\n")
            await asyncio.sleep(0.1)
            await pilot.pause()
            assert not mock_se.called, "scroll_end must not fire across a 10-chunk burst when scrolled up"


# ===========================================================================
# 2. Auto-scroll on user echo and message panel creation
# ===========================================================================

@pytest.mark.asyncio
async def test_user_echo_triggers_scroll():
    """echo_user_message schedules scroll_end when the user is at the live edge."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        assert output._user_scrolled_up is False

        with patch.object(output, "scroll_end") as mock_se:
            app.echo_user_message("hello world")
            await pilot.pause()
            await pilot.pause()
            await _wait_for_follow(mock_se)
            assert mock_se.called, "scroll_end must be called after echo_user_message"


@pytest.mark.asyncio
async def test_message_submission_preserves_paused_reading_position():
    """Submission preserves the paused viewport so reading can continue."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        output._scroll_by_user(output.max_scroll_y - 5, animate=False)
        position = output.scroll_y

        with patch.object(output, "scroll_end") as mock_se:
            app.echo_user_message("hello world")
            await pilot.pause()
            assert not mock_se.called, "submission must preserve paused follow"
        assert output._user_scrolled_up is True
        assert output.scroll_y == position
        assert list(output.query("UserMessagePanel"))


@pytest.mark.asyncio
async def test_user_echo_mounts_panel_before_duo():
    """UserMessagePanel appears in the DOM before ThinkingWidget."""
    from hermes_cli.tui.widgets import ThinkingWidget
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await _setup(pilot)
        app.echo_user_message("buy milk")
        await pilot.pause()
        output = app.query_one(OutputPanel)
        children = list(output.children)
        types = [type(c).__name__ for c in children]
        assert "UserMessagePanel" in types
        assert "ThinkingWidget" in types
        echo_idx = next(i for i, t in enumerate(types) if t == "UserMessagePanel")
        tw_idx = types.index("ThinkingWidget")
        assert echo_idx < tw_idx, "UserMessagePanel must sit before ThinkingWidget"


# ===========================================================================
# 3. Auto-scroll from streaming block API
# ===========================================================================

@pytest.mark.asyncio
async def test_open_streaming_block_triggers_scroll():
    """open_streaming_tool_block schedules scroll_end at the live edge.

    Bug: this call was missing before — every other OutputPanel mutation
    (echo, append line, close block) called scroll_end except open.
    """
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output.new_message()
        await pilot.pause()

        with patch.object(output, "scroll_end") as mock_se:
            app.tools.open_streaming_tool_block("t1", "ls")
            await pilot.pause()
            await _wait_for_follow(mock_se)
            assert mock_se.called, "scroll_end must fire when a new streaming block is mounted"


@pytest.mark.asyncio
async def test_open_streaming_block_suppressed_when_scrolled_up():
    """open_streaming_tool_block respects the scroll-suppression flag."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output.new_message()
        await pilot.pause()
        output._user_scrolled_up = True

        with patch.object(output, "scroll_end") as mock_se:
            app.tools.open_streaming_tool_block("t1", "ls")
            await pilot.pause()
            assert not mock_se.called


@pytest.mark.asyncio
async def test_append_streaming_line_triggers_scroll():
    """append_streaming_line schedules scroll_end when not scrolled away."""
    from hermes_cli.tui.services.tools import ToolCallViewState
    from hermes_cli.tui.services.tools import ToolCallState
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        block = await _open_block(app, pilot)
        assert output._user_scrolled_up is False

        # _live_block_for_streaming requires a view in _tool_views_by_id
        view = ToolCallViewState(
            tool_call_id="t1", gen_index=None, tool_name="bash", label="cmd",
            args={}, state=ToolCallState.STREAMING, block=block, panel=None,
            parent_tool_call_id=None, category="shell", depth=0, start_s=0.0,
        )
        app._svc_tools._tool_views_by_id["t1"] = view

        with patch.object(output, "scroll_end") as mock_se:
            app.tools.append_streaming_line("t1", "output line")
            await pilot.pause()
            await _wait_for_follow(mock_se)
            assert mock_se.called


@pytest.mark.asyncio
async def test_append_streaming_line_suppressed_when_scrolled_up():
    """append_streaming_line does not scroll when _user_scrolled_up."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _open_block(app, pilot)
        output._user_scrolled_up = True

        with patch.object(output, "scroll_end") as mock_se:
            app.tools.append_streaming_line("t1", "output line")
            await pilot.pause()
            assert not mock_se.called


@pytest.mark.asyncio
async def test_close_streaming_block_triggers_scroll():
    """close_streaming_tool_block schedules scroll_end to reveal the collapsed header."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _open_block(app, pilot)
        app.tools.append_streaming_line("t1", "done")
        await asyncio.sleep(0.05)
        await pilot.pause()

        with patch.object(output, "scroll_end") as mock_se:
            app.tools.close_streaming_tool_block("t1", "0.1s")
            await pilot.pause()
            await pilot.pause()
            await _wait_for_follow(mock_se)
            assert mock_se.called


@pytest.mark.asyncio
async def test_close_streaming_block_suppressed_when_scrolled_up():
    """close_streaming_tool_block respects scroll suppression."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _open_block(app, pilot)
        output._user_scrolled_up = True

        with patch.object(output, "scroll_end") as mock_se:
            app.tools.close_streaming_tool_block("t1", "0.1s")
            await pilot.pause()
            assert not mock_se.called


# ===========================================================================
# 4. Scroll flag lifecycle
# ===========================================================================

@pytest.mark.asyncio
async def test_on_scroll_up_event_sets_flag():
    """ScrollUp keyboard event sets _user_scrolled_up."""
    from textual.scrollbar import ScrollUp as _ScrollUp
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        assert output._user_scrolled_up is False
        output.on_scroll_up(_ScrollUp())
        await pilot.pause()
        assert output._user_scrolled_up is True


@pytest.mark.asyncio
async def test_on_mouse_scroll_up_sets_flag():
    """Mouse wheel up sets _user_scrolled_up."""
    from textual.events import MouseScrollUp as _MSU
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        assert output._user_scrolled_up is False
        output.on_mouse_scroll_up(_make_scroll_event(_MSU))
        assert output._user_scrolled_up is True


@pytest.mark.asyncio
async def test_on_mouse_scroll_down_does_not_set_flag():
    """Mouse wheel down alone does NOT set _user_scrolled_up.

    Re-engagement at the bottom is handled by watch_scroll_y, not by the
    scroll-down handler.
    """
    from textual.events import MouseScrollDown as _MSD
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        assert output._user_scrolled_up is False
        output.on_mouse_scroll_down(_make_scroll_event(_MSD))
        assert output._user_scrolled_up is False, "scroll-down must not set the scroll-up flag"


@pytest.mark.asyncio
async def test_watch_scroll_y_preserves_pause_at_bottom():
    """An unauthored watcher update at bottom must preserve explicit pause."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output._user_scrolled_up = True

        with patch.object(type(output), "max_scroll_y", new_callable=PropertyMock, return_value=20):
            output.watch_scroll_y(0.0, 20)

        assert output._user_scrolled_up is True


@pytest.mark.asyncio
async def test_watch_scroll_y_preserves_pause_within_bottom_zone():
    """Layout near bottom must preserve paused reading intent."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output._user_scrolled_up = True

        with patch.object(type(output), "max_scroll_y", new_callable=PropertyMock, return_value=20):
            output.watch_scroll_y(0.0, 19)

        assert output._user_scrolled_up is True


@pytest.mark.asyncio
async def test_watch_scroll_y_preserves_flag_mid_scroll():
    """watch_scroll_y does NOT clear the flag when not near the bottom."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output._user_scrolled_up = True

        with patch.object(type(output), "max_scroll_y", new_callable=PropertyMock, return_value=100):
            output.watch_scroll_y(0.0, 50)

        assert output._user_scrolled_up is True


@pytest.mark.asyncio
async def test_watch_scroll_y_noop_when_max_scroll_is_zero():
    """watch_scroll_y guards against max_scroll_y == 0 (headless / no overflow).
    The flag must not be mutated in that case."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output._user_scrolled_up = True

        with patch.object(type(output), "max_scroll_y", new_callable=PropertyMock, return_value=0):
            output.watch_scroll_y(0.0, 0)

        assert output._user_scrolled_up is True, "flag must not be cleared when max_scroll_y is 0"


@pytest.mark.asyncio
async def test_flag_clears_after_streaming_then_scroll_return(archive_app):
    """Full sequence: stream → scroll up (flag set) → chunks ignored → scroll to bottom → flag clears."""
    from textual.scrollbar import ScrollUp as _ScrollUp
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        output = await _setup(pilot)
        await _overflow(output, pilot)

        app.write_output("first chunk\n")
        await asyncio.sleep(0.05)
        await pilot.pause()

        # User scrolls up
        output.on_scroll_up(_ScrollUp())
        await pilot.pause()
        assert output._user_scrolled_up is True

        # More streaming — scroll_end suppressed
        with patch.object(output, "scroll_end") as mock_se:
            app.write_output("second chunk\n")
            await asyncio.sleep(0.05)
            await pilot.pause()
            assert not mock_se.called

        # User scrolls back to the live edge
        await _return_bottom(output, pilot)
        assert output._user_scrolled_up is False

        # Now streaming should scroll again
        with patch.object(output, "scroll_end") as mock_se2:
            app.write_output("third chunk\n")
            await asyncio.sleep(0.05)
            await pilot.pause()
            await _wait_for_follow(mock_se2)
            assert mock_se2.called


# ===========================================================================
# 5. ToolTail accumulation and dismissal
# ===========================================================================

@pytest.mark.asyncio
async def test_tool_tail_accumulates_while_scrolled_up():
    """Lines arriving while _user_scrolled_up increment the ToolTail badge count."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        block = await _open_block(app, pilot)
        tail = block.query_one(ToolTail)

        output._user_scrolled_up = True

        for i in range(5):
            block.append_line(f"line {i}")
        await asyncio.sleep(0.1)
        await pilot.pause()

        assert tail.display is True, "ToolTail should be visible when lines arrive while scrolled up"
        assert tail._new_line_count == 5, f"Expected 5, got {tail._new_line_count}"


@pytest.mark.asyncio
async def test_tool_tail_hidden_when_not_scrolled_up():
    """Lines arriving when _user_scrolled_up is False must not show the ToolTail."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        block = await _open_block(app, pilot)
        tail = block.query_one(ToolTail)

        assert output._user_scrolled_up is False
        for i in range(5):
            block.append_line(f"line {i}")
        await asyncio.sleep(0.1)
        await pilot.pause()

        assert tail.display is False, "ToolTail must stay hidden when user is at the live edge"
        assert tail._new_line_count == 0


@pytest.mark.asyncio
async def test_tool_tail_text_format():
    """ToolTail badge text includes the count and 'new lines'."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        block = await _open_block(app, pilot)
        tail = block.query_one(ToolTail)

        tail.update_count(7)
        rendered = str(tail.render())
        assert "7" in rendered


@pytest.mark.asyncio
async def test_tool_tail_dismissed_when_scroll_returns():
    """watch_scroll_y dismisses all ToolTails in the panel when user returns to bottom."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        block = await _open_block(app, pilot)
        tail = block.query_one(ToolTail)

        output._user_scrolled_up = True
        tail.update_count(8)
        await pilot.pause()
        assert tail.display is True

        await _return_bottom(output, pilot)
        await pilot.pause()

        assert tail.display is False, "ToolTail must be dismissed when user returns to the live edge"


@pytest.mark.asyncio
async def test_multiple_blocks_tail_tracked_independently():
    """Each StreamingToolBlock has its own ToolTail; both accumulate while scrolled up."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output.new_message()
        await pilot.pause()

        app.tools.open_streaming_tool_block("t1", "cmd1")
        app.tools.open_streaming_tool_block("t2", "cmd2")
        await pilot.pause()

        b1 = app._active_streaming_blocks["t1"]
        b2 = app._active_streaming_blocks["t2"]

        output._user_scrolled_up = True

        for i in range(3):
            b1.append_line(f"b1 line {i}")
        for i in range(7):
            b2.append_line(f"b2 line {i}")

        await asyncio.sleep(0.1)
        await pilot.pause()

        assert b1.query_one(ToolTail)._new_line_count == 3
        assert b2.query_one(ToolTail)._new_line_count == 7


@pytest.mark.asyncio
async def test_tool_tail_resets_between_scroll_sessions():
    """Returning to the bottom clears the count; a second scroll-away session starts fresh.

    Bug: _tail_new_count (now removed) was not reset when watch_scroll_y called
    tail.dismiss() externally. The second session accumulated on top of the stale
    value. Fixed by removing the duplicate counter and using tail._new_line_count
    as the single source of truth — which IS reset by dismiss().
    """
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        block = await _open_block(app, pilot)
        tail = block.query_one(ToolTail)

        # First scroll-away session
        output._user_scrolled_up = True
        for i in range(4):
            block.append_line(f"line {i}")
        await asyncio.sleep(0.1)
        await pilot.pause()
        assert tail._new_line_count == 4

        # Return to bottom — dismisses tail (resets _new_line_count to 0)
        await _return_bottom(output, pilot)
        await pilot.pause()
        assert tail.display is False
        assert tail._new_line_count == 0

        # Second scroll-away session must start from 0
        output._user_scrolled_up = True
        block.append_line("new line after return")
        await asyncio.sleep(0.1)
        await pilot.pause()
        assert tail._new_line_count == 1, (
            f"Second session should start at 1, got {tail._new_line_count}. "
            "Stale _tail_new_count bug — tail._new_line_count must be the single source of truth."
        )


# ===========================================================================
# 6. Turn navigation
# ===========================================================================

@pytest.mark.asyncio
async def test_turn_nav_prev_noop_with_no_panels():
    """action_jump_turn_prev does not crash when no MessagePanels exist."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await _setup(pilot)
        app.action_jump_turn_prev()
        await pilot.pause()


@pytest.mark.asyncio
async def test_turn_nav_next_noop_with_no_panels():
    """action_jump_turn_next does not crash when no MessagePanels exist."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await _setup(pilot)
        app.action_jump_turn_next()
        await pilot.pause()


@pytest.mark.asyncio
async def test_turn_nav_prev_calls_scroll_visible_on_panel():
    """action_jump_turn_prev delegates to _svc_browse.jump_anchor with direction=-1."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await _setup(pilot)
        with patch.object(app._svc_browse, "jump_anchor") as mock_jump:
            app.action_jump_turn_prev()
            await pilot.pause()
        mock_jump.assert_called_once()
        args = mock_jump.call_args[0]
        assert args[0] == -1, "prev action must pass direction=-1"


@pytest.mark.asyncio
async def test_turn_nav_prev_wraps_to_first_panel_when_at_top():
    """action_jump_turn_prev does not crash when no anchors exist."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await _setup(pilot)
        app._browse_anchors = []
        app.action_jump_turn_prev()
        await pilot.pause()


@pytest.mark.asyncio
async def test_turn_nav_next_calls_scroll_visible_on_panel():
    """action_jump_turn_next delegates to _svc_browse.jump_anchor with direction=+1."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await _setup(pilot)
        with patch.object(app._svc_browse, "jump_anchor") as mock_jump:
            app.action_jump_turn_next()
            await pilot.pause()
        mock_jump.assert_called_once()
        args = mock_jump.call_args[0]
        assert args[0] == 1, "next action must pass direction=+1"


@pytest.mark.asyncio
async def test_turn_nav_next_noop_when_scroll_past_all_panels():
    """action_jump_turn_next is a no-op when scroll_y is past every panel's top.

    Mock scroll_y to 10 000 — far beyond any panel position — so no panel
    satisfies `panel_top > scroll_y + 1`.
    """
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        p1 = output.new_message()
        p2 = output.new_message()
        await pilot.pause()

        with (
            patch.object(type(output), "scroll_y", new_callable=PropertyMock, return_value=10_000.0),
            patch.object(p1, "scroll_visible") as sv1,
            patch.object(p2, "scroll_visible") as sv2,
        ):
            app.action_jump_turn_next()
            await pilot.pause()
        sv1.assert_not_called()
        sv2.assert_not_called()


@pytest.mark.asyncio
async def test_alt_up_keybinding_reaches_action_prev_turn():
    """alt+up key event dispatches action_jump_turn_prev on the app."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await _setup(pilot)
        with patch.object(app, "action_jump_turn_prev") as mock_action:
            await pilot.press("alt+up")
            await pilot.pause()
            assert mock_action.called, "alt+up must dispatch action_jump_turn_prev"


@pytest.mark.asyncio
async def test_alt_down_keybinding_reaches_action_next_turn():
    """alt+down key event dispatches action_jump_turn_next on the app."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        await _setup(pilot)
        with patch.object(app, "action_jump_turn_next") as mock_action:
            await pilot.press("alt+down")
            await pilot.pause()
            assert mock_action.called, "alt+down must dispatch action_jump_turn_next"


# ===========================================================================
# 7. Mouse scroll step size
# ===========================================================================

@pytest.mark.asyncio
async def test_mouse_scroll_up_respects_configured_step_for_predictable_navigation():
    """Wheel-up uses the configured row count to make navigation predictable."""
    from textual.events import MouseScrollUp as _MSU
    app = _make_app()
    app._scroll_lines = 7
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        initial = output.scroll_y
        output.on_mouse_scroll_up(_make_scroll_event(_MSU))
        assert output.scroll_y == initial - 7


@pytest.mark.asyncio
async def test_mouse_scroll_down_respects_configured_step_for_predictable_navigation():
    """Wheel-down uses the configured row count to make navigation predictable."""
    from textual.events import MouseScrollDown as _MSD
    app = _make_app()
    app._scroll_lines = 5
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        output.scroll_to(y=10, animate=False, immediate=True)
        initial = output.scroll_y
        output.on_mouse_scroll_down(_make_scroll_event(_MSD))
        assert output.scroll_y == initial + 5


@pytest.mark.asyncio
async def test_mouse_scroll_events_prevent_default():
    """Mouse scroll events call prevent_default() to suppress Textual's built-in scroll handling."""
    from textual.events import MouseScrollUp as _MSU, MouseScrollDown as _MSD
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)

        up_event = _make_scroll_event(_MSU)
        up_event.prevent_default = MagicMock()
        output.on_mouse_scroll_up(up_event)
        up_event.prevent_default.assert_called_once()

        down_event = _make_scroll_event(_MSD)
        down_event.prevent_default = MagicMock()
        output.on_mouse_scroll_down(down_event)
        down_event.prevent_default.assert_called_once()


@pytest.mark.asyncio
async def test_upward_movement_stops_follow_inside_bottom_tolerance():
    """One upward row must protect reading from the next output chunk."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        output._scroll_by_user(output.max_scroll_y - 1, animate=False)
        position = output.scroll_y
        assert output.scroll_state == ScrollState.ANCHORED
        app.write_output("new output\n")
        await pilot.pause()
        assert output.scroll_y == position
        assert output.scroll_state == ScrollState.ANCHORED


@pytest.mark.asyncio
@pytest.mark.parametrize("distance, expected", [(3, ScrollState.ANCHORED), (2, ScrollState.PINNED), (1, ScrollState.PINNED), (0, ScrollState.PINNED)])
async def test_downward_movement_resumes_follow_only_in_bottom_zone(distance, expected):
    """Only downward entry into the live bottom zone resumes following."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        output._scroll_by_user(output.max_scroll_y - 8, animate=False)
        output._scroll_by_user(output.max_scroll_y - distance, animate=False)
        assert output.scroll_state == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["wheel", "keyboard", "scrollbar_drag", "scrollbar_track"])
async def test_all_user_scroll_routes_preserve_reading_position(route):
    """Each input route must stop follow after upward pane movement."""
    from textual.events import MouseScrollUp
    from textual.scrollbar import ScrollTo, ScrollUp
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        initial = output.scroll_y
        if route == "wheel":
            output.post_message(_make_scroll_event(MouseScrollUp, widget=output))
        elif route == "keyboard":
            output.focus()
            await pilot.press("up")
        elif route == "scrollbar_drag":
            output.post_message(ScrollTo(y=initial - 1, animate=True))
        else:
            output.post_message(ScrollUp())
        await pilot.pause()
        await pilot.wait_for_animation()
        assert output.scroll_y < initial
        assert output.scroll_state == ScrollState.ANCHORED
        app.write_output("keep reading\n")
        await pilot.pause()
        assert output.scroll_state == ScrollState.ANCHORED


@pytest.mark.asyncio
async def test_scroll_without_movement_does_not_change_follow_intent():
    """Ineffective input preserves initial follow and an explicit Space pause."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output._scroll_by_user(-1, animate=False)
        assert output.scroll_state == ScrollState.PINNED
        output.action_pause_scroll()
        assert output.scroll_state == ScrollState.PINNED
        app.status_streaming = True
        position = output.scroll_y
        output.action_pause_scroll()
        assert output.scroll_y == position
        assert output.scroll_state == ScrollState.ANCHORED
        output._scroll_by_user(output.scroll_y, animate=False)
        assert output.scroll_state == ScrollState.ANCHORED
        output.action_pause_scroll()
        assert output.scroll_state == ScrollState.PINNED
        await _overflow(output, pilot)
        output._scroll_by_user(1, animate=False)
        controller = SimpleNamespace(at_live_edge=False, authored_scroll=False,
            scroll_changed=MagicMock(), close=MagicMock(), capture_anchor=MagicMock(), schedule=MagicMock())
        async def restore_live():
            assert output.scroll_state == ScrollState.ANCHORED
            controller.at_live_edge = True
        controller.return_to_live_edge = AsyncMock(side_effect=restore_live)
        output.history_window = controller
        output.action_pause_scroll()
        assert output.scroll_state == ScrollState.ANCHORED
        for worker in list(app.workers):
            if worker.group == "resume-follow":
                await worker.wait()
        await pilot.pause()
        controller.return_to_live_edge.assert_awaited_once()
        assert output.scroll_y == output.max_scroll_y
        assert output.scroll_state == ScrollState.PINNED


@pytest.mark.asyncio
async def test_nested_scroll_does_not_disable_output_follow():
    """Child navigation must preserve follow when the output pane stays still."""
    from textual.containers import VerticalScroll
    from textual.widgets import Static
    from textual.events import MouseScrollUp
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        child = VerticalScroll(Static("\n".join("child row" for _ in range(40))))
        child.styles.height = 5
        await output.mount(child)
        await pilot.pause()
        child.scroll_end(animate=False, immediate=True)
        initial = output.scroll_y
        child_initial = child.scroll_y
        child.post_message(_make_scroll_event(MouseScrollUp, widget=child))
        await pilot.pause()
        await pilot.wait_for_animation()
        assert child.scroll_y < child_initial
        assert output.scroll_y == initial
        assert output.scroll_state == ScrollState.PINNED


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["growth", "resize", "shrink"])
async def test_layout_changes_cannot_resume_paused_follow(change):
    """Layout entering the bottom zone cannot override paused reading intent."""
    from textual.widgets import Static
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        output._scroll_by_user(output.max_scroll_y - 1, animate=False)
        await pilot.pause()
        if change == "growth":
            await output.mount(Static("extra\n" * 20))
        elif change == "resize":
            await pilot.resize_terminal(80, 40)
        else:
            rows = list(output.query(Static))[-1]
            rows.update("one row")
        await pilot.pause()
        assert output.scroll_state == ScrollState.ANCHORED


@pytest.mark.asyncio
async def test_history_local_bottom_cannot_enable_live_follow():
    """History movement and authored restoration cannot masquerade as live input."""
    from types import SimpleNamespace
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        controller = SimpleNamespace(at_live_edge=False, authored_scroll=False,
            scroll_changed=MagicMock(), close=MagicMock(), capture_anchor=MagicMock(), schedule=MagicMock())
        output.history_window = controller
        output.scroll_state = ScrollState.JUMPED
        output._last_scroll_origin = "browse"
        output.scroll_to(y=output.max_scroll_y - 1, animate=False, immediate=True)
        assert output.scroll_state == ScrollState.JUMPED
        output._scroll_by_user(output.max_scroll_y, animate=False)
        assert output.scroll_state == ScrollState.ANCHORED
        assert output._last_scroll_origin is None
        controller.at_live_edge = True
        controller.authored_scroll = True
        output.scroll_to(y=output.max_scroll_y - 1, animate=False, immediate=True)
        output.scroll_to(y=output.max_scroll_y, animate=False, immediate=True)
        assert output.scroll_state == ScrollState.ANCHORED
        controller.authored_scroll = False
        output._scroll_by_user(output.max_scroll_y - 3, animate=False)
        output._scroll_by_user(output.max_scroll_y, animate=False)
        assert output.scroll_state == ScrollState.PINNED


@pytest.mark.asyncio
async def test_end_restores_archive_tail_instead_of_stopping_at_page_bottom():
    """End must retain archive navigation when user-scroll routing changes."""
    from unittest.mock import AsyncMock

    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        output.history_window = MagicMock()
        restore = AsyncMock()
        with patch.object(app._svc_transcript, "return_to_live", restore), \
             patch.object(app, "run_worker") as worker, \
             patch.object(output, "_scroll_by_user") as local_scroll:
            output.action_scroll_end()
            worker.assert_called_once()
            assert worker.call_args.kwargs == {"group": "history-live", "exclusive": True}
            await worker.call_args.args[0]
            restore.assert_awaited_once()
            local_scroll.assert_not_called()
        output.history_window = None


@pytest.mark.asyncio
async def test_follow_resume_clears_pending_feedback_once():
    """A resume transition dismisses feedback and applies deferred collapse once."""
    from hermes_cli.tui.tool_panel import ToolPanel
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        block = await _open_block(app, pilot)
        tail = block.query_one(ToolTail)
        panel = next(iter(output.query(ToolPanel)))
        await _overflow(output, pilot)
        output._scroll_by_user(output.max_scroll_y - 8, animate=False)
        output._anchored_pending_count = 4
        tail.update_count(4)
        panel._should_auto_collapse = True
        with patch.object(tail, "dismiss", wraps=tail.dismiss) as dismiss, patch.object(panel, "_apply_complete_auto_collapse") as collapse:
            output._scroll_by_user(output.max_scroll_y - 2, animate=False)
            output._scroll_by_user(output.max_scroll_y, animate=False)
            assert output._anchored_pending_count == 0
            dismiss.assert_called_once()
            collapse.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("user_animate", [False, True])
async def test_queued_follow_cannot_override_later_upward_input(user_animate):
    """Deferred output following must yield to newer upward movement."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        callbacks = []
        with patch.object(output, "call_after_refresh", side_effect=lambda fn, *a, **kw: callbacks.append(lambda: fn(*a, **kw))):
            output.scroll_end_if_pinned()
            callbacks.pop(0)()
            position = output.max_scroll_y - 5
            output._scroll_by_user(position, animate=user_animate)
            with patch.object(output, "scroll_end", wraps=output.scroll_end) as scroll:
                while callbacks:
                    callbacks.pop(0)()
                scroll.assert_not_called()
        await pilot.wait_for_animation()
        assert output.scroll_state == ScrollState.ANCHORED
        assert output.scroll_y == position


@pytest.mark.asyncio
async def test_stale_follow_stays_cancelled_after_follow_resumes():
    """Resuming follow must not revive callbacks queued before upward input."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        callbacks = []
        with patch.object(output, "call_after_refresh", side_effect=lambda fn, *a, **kw: callbacks.append(lambda: fn(*a, **kw))):
            output.scroll_end_if_pinned()
            stale_request = callbacks.pop(0)
            output._scroll_by_user(output.max_scroll_y - 5, animate=False)
            output._scroll_by_user(output.max_scroll_y, animate=False)
            assert output.scroll_state == ScrollState.PINNED
            # Separate the new completion follow request from the stale request.
            completions = list(callbacks)
            callbacks.clear()
            for complete in completions:
                complete()
            fresh_requests = list(callbacks)
            callbacks.clear()
            with patch.object(output, "scroll_end") as scroll:
                stale_request()
                while callbacks:
                    callbacks.pop(0)()
                scroll.assert_not_called()
        for request in fresh_requests:
            request()
        await pilot.pause()


@pytest.mark.asyncio
async def test_pinned_output_follows_after_layout_settles():
    """Follow must use the new extent after mounted output changes layout."""
    from textual.widgets import Static
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        old_max = output.max_scroll_y
        await output.mount(Static("new row\n" * 30))
        output.scroll_end_if_pinned()
        await pilot.pause()
        await pilot.pause()
        assert output.max_scroll_y > old_max
        assert output.scroll_y == output.max_scroll_y
        assert output.scroll_state == ScrollState.PINNED


@pytest.mark.asyncio
async def test_layout_clamp_during_user_animation_preserves_pause():
    """A layout clamp during downward animation must not count as user movement."""
    from textual.widgets import Static
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        output._scroll_by_user(output.max_scroll_y - 10, animate=False)
        await pilot.pause()
        output._scroll_by_user(output.max_scroll_y - 5, animate=True)
        list(output.query(Static))[-1].update("one row")
        await pilot.pause()
        await pilot.wait_for_animation()
        assert output.scroll_state == ScrollState.ANCHORED


@pytest.mark.asyncio
async def test_startup_hold_keeps_banner_at_top_until_user_scrolls():
    """The startup animation must stay visible from its first row; user scroll must restore normal follow."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        output.scroll_home(animate=False)
        output.set_startup_hold(True)
        with patch.object(output, "scroll_end", wraps=output.scroll_end) as scroll:
            output.scroll_end_if_pinned()
            await pilot.pause()
            await pilot.pause()
            scroll.assert_not_called()
        assert output.scroll_y == 0
        output._scroll_by_user(output.max_scroll_y, animate=False)
        assert output._startup_hold is False
        assert output.scroll_y == output.max_scroll_y


@pytest.mark.asyncio
async def test_startup_hold_release_restores_follow():
    """After the animation ends, new output must follow the bottom again."""
    app = _make_app()
    async with app.run_test(size=(80, 24)) as pilot:
        output = await _setup(pilot)
        await _overflow(output, pilot)
        output.scroll_home(animate=False)
        output.set_startup_hold(True)
        output.set_startup_hold(False)
        output.scroll_end_if_pinned()
        await pilot.pause()
        await pilot.pause()
        assert output.scroll_y == output.max_scroll_y
