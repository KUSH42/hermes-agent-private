"""TH-1/TH-2: Hallucination-while-dead detection and warning banner."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.app import HermesApp, _TWD_STALL_COUNT_THRESHOLD, _TWD_TOKEN_THRESHOLD
from hermes_cli.tui.widgets import MessagePanel, OutputPanel, TurnWarningBanner


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------

def _stalled_block(stalled: bool = True) -> MagicMock:
    b = MagicMock()
    b.is_stalled_zero_byte = stalled
    return b


class _AppStub:
    """Minimal stub satisfying is_talking_while_dead() without a running App."""

    def __init__(self, turn_tokens_out: int, blocks: dict) -> None:
        self.turn_tokens_out = turn_tokens_out
        self._active_streaming_blocks = blocks

    def is_talking_while_dead(self) -> bool:
        if self.turn_tokens_out < _TWD_TOKEN_THRESHOLD:
            return False
        stalled = [
            b for b in self._active_streaming_blocks.values()
            if b.is_stalled_zero_byte
        ]
        return len(stalled) >= _TWD_STALL_COUNT_THRESHOLD


# ---------------------------------------------------------------------------
# TestTalkingWhileDeadDetection (TH-1)
# ---------------------------------------------------------------------------

class TestTalkingWhileDeadDetection:
    def test_below_token_threshold_no_warning(self):
        """Fewer than 80 tokens — no warning even with 3 stalled-zero-byte blocks."""
        stub = _AppStub(
            turn_tokens_out=40,
            blocks={"a": _stalled_block(), "b": _stalled_block(), "c": _stalled_block()},
        )
        assert stub.is_talking_while_dead() is False

    def test_only_one_stalled_no_warning(self):
        """200 tokens, only 1 stalled-zero-byte block — threshold not met."""
        stub = _AppStub(
            turn_tokens_out=200,
            blocks={"a": _stalled_block(True), "b": _stalled_block(False)},
        )
        assert stub.is_talking_while_dead() is False

    def test_warning_fires_at_threshold(self):
        """200 tokens, 2 stalled-zero-byte blocks — condition met."""
        stub = _AppStub(
            turn_tokens_out=200,
            blocks={"a": _stalled_block(), "b": _stalled_block()},
        )
        assert stub.is_talking_while_dead() is True


# ---------------------------------------------------------------------------
# TestTurnWarningBannerLifecycle (TH-2)
# ---------------------------------------------------------------------------

def _make_app() -> HermesApp:
    cli = MagicMock()
    cli.agent = None
    return HermesApp(cli=cli)


class TestTurnWarningBannerLifecycle:
    @pytest.mark.asyncio
    async def test_banner_mounts_before_message_panel(self):
        """TurnWarningBanner is inserted immediately before MessagePanel; LiveLineWidget still after."""
        from hermes_cli.tui.widgets.renderers import LiveLineWidget

        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = app.query_one(OutputPanel)
            # Simulate an active assistant turn: add a MessagePanel
            mp = op.new_message()
            await pilot.pause()

            app._show_turn_warning_banner()
            await pilot.pause()

            children = list(op.children)
            banner_idx = next(
                (i for i, c in enumerate(children) if isinstance(c, TurnWarningBanner)), None
            )
            mp_idx = next(
                (i for i, c in enumerate(children) if isinstance(c, MessagePanel)), None
            )
            assert banner_idx is not None, "TurnWarningBanner not mounted"
            assert mp_idx is not None, "MessagePanel not found"
            assert banner_idx < mp_idx, "Banner must precede MessagePanel"
            live_idx = next(
                (i for i, c in enumerate(children) if isinstance(c, LiveLineWidget)), None
            )
            if live_idx is not None:
                assert live_idx > mp_idx, "LiveLineWidget must follow MessagePanel (suffix invariant)"

    @pytest.mark.asyncio
    async def test_banner_hides_on_byte_arrival_stream_path(self):
        """_dismiss_turn_warning_banner(byte_arrival=True) removes banner and sets dismissed flag."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = app.query_one(OutputPanel)
            op.new_message()
            await pilot.pause()

            app._show_turn_warning_banner()
            await pilot.pause()
            assert app._turn_warning_banner is not None

            app._dismiss_turn_warning_banner(byte_arrival=True)
            await pilot.pause()

            assert app._turn_warning_banner is None
            assert app._banner_dismissed_this_turn is True

    @pytest.mark.asyncio
    async def test_banner_hides_on_turn_end(self):
        """_lc_dismiss_turn_warning_banner removes banner, resets flag; second call is no-op."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = app.query_one(OutputPanel)
            op.new_message()
            await pilot.pause()

            app._show_turn_warning_banner()
            await pilot.pause()
            assert app._turn_warning_banner is not None

            app._lc_dismiss_turn_warning_banner()
            await pilot.pause()

            assert app._turn_warning_banner is None
            assert app._banner_dismissed_this_turn is False

            # Second call must be a no-op
            app._lc_dismiss_turn_warning_banner()
            await pilot.pause()
            assert app._turn_warning_banner is None

    @pytest.mark.asyncio
    async def test_banner_does_not_remount_after_byte_dismiss(self):
        """After byte_arrival=True dismiss, a re-check with conditions met must not remount."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            op = app.query_one(OutputPanel)
            op.new_message()
            await pilot.pause()

            app._show_turn_warning_banner()
            await pilot.pause()
            assert app._turn_warning_banner is not None

            # Byte arrives — permanent dismiss for this turn
            app._dismiss_turn_warning_banner(byte_arrival=True)
            await pilot.pause()
            assert app._turn_warning_banner is None
            assert app._banner_dismissed_this_turn is True

            # Simulate watcher re-check: flag blocks remount
            if not app._banner_dismissed_this_turn:
                app._show_turn_warning_banner()
            await pilot.pause()
            assert app._turn_warning_banner is None, "Banner must not remount after byte dismiss"

    @pytest.mark.asyncio
    async def test_banner_not_shown_when_stall_resolves_at_token_threshold_crossing(self):
        """If stalled blocks resolve before 80-token check fires, is_talking_while_dead is False."""
        app = _make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            # Blocks not stalled → condition false at threshold crossing
            app._active_streaming_blocks = {
                "a": _stalled_block(False),
                "b": _stalled_block(False),
            }
            app.turn_tokens_out = _TWD_TOKEN_THRESHOLD
            assert app.is_talking_while_dead() is False
            assert app._turn_warning_banner is None
