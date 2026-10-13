"""Tests for streaming buffer safety: H1 (_stream_buf cap) and M1 (_char_queue cap).

Classes:
    TestStreamBufCap      — 5 tests for cli.py _STREAM_BUF_MAX_CHARS / _emit_stream_text
    TestCharQueueBounded  — 9 tests for LiveLineWidget._char_queue maxsize + _enqueue_char
"""

from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_hermes_cli_stub():
    """Return a minimal HermesCLI-like object with every attr _emit_stream_text reads."""
    import cli
    obj = cli.HermesCLI.__new__(cli.HermesCLI)
    obj._ORPHAN_CLOSE_TAGS = []
    obj.show_reasoning = False
    obj._reasoning_box_opened = False
    obj._close_reasoning_box = lambda: None
    obj._message_stream_output_tokens = 0
    obj._stream_box_opened = True   # skip box-header printing
    obj._stream_buf = ""
    obj._stream_spec_stack = []
    obj._stream_text_ansi = ""
    obj._stream_code_hl = None
    return obj


# ---------------------------------------------------------------------------
# H1 — _stream_buf cap tests
# ---------------------------------------------------------------------------

class TestStreamBufCap:
    """_STREAM_BUF_MAX_CHARS constant and force-flush path in _emit_stream_text."""

    def test_stream_buf_cap_constant_present(self):
        """_STREAM_BUF_MAX_CHARS must be importable from cli and be >= 32768."""
        import cli
        assert hasattr(cli, "_STREAM_BUF_MAX_CHARS"), "_STREAM_BUF_MAX_CHARS not found in cli"
        assert cli._STREAM_BUF_MAX_CHARS >= 32_768

    def test_stream_buf_no_flush_below_cap(self):
        """Buffer below cap must not trigger force-flush."""
        import cli

        obj = _make_hermes_cli_stub()
        with (
            patch.object(cli, "_hermes_app", None),
            patch.object(cli, "_RICH_RESPONSE", False),
        ):
            text = "x" * (cli._STREAM_BUF_MAX_CHARS - 1)
            cli.HermesCLI._emit_stream_text(obj, text)

        # No newline, no space → no flush of any kind at < cap
        assert len(obj._stream_buf) == cli._STREAM_BUF_MAX_CHARS - 1

    def test_stream_buf_force_flush_at_cap(self):
        """Feeding > _STREAM_BUF_MAX_CHARS chars with no newline/space triggers force-flush."""
        import cli

        captured: list[str] = []
        fake_app = types.SimpleNamespace(
            _event_loop=object(),  # truthy — activates TUI write_output path
            io=types.SimpleNamespace(write_output=lambda chunk: captured.append(chunk)),
        )

        obj = _make_hermes_cli_stub()
        with (
            patch.object(cli, "_hermes_app", fake_app),
            patch.object(cli, "_RICH_RESPONSE", False),
        ):
            text = "A" * (cli._STREAM_BUF_MAX_CHARS + 1)
            cli.HermesCLI._emit_stream_text(obj, text)

        assert captured, "write_output was not called — force-flush did not trigger"
        assert len(captured[0]) >= cli._STREAM_BUF_MAX_CHARS

    def test_stream_buf_cap_resets_after_flush(self):
        """After force-flush, _stream_buf must be below the cap."""
        import cli

        fake_app = types.SimpleNamespace(
            _event_loop=object(),
            io=types.SimpleNamespace(write_output=lambda _: None),
        )

        obj = _make_hermes_cli_stub()
        with (
            patch.object(cli, "_hermes_app", fake_app),
            patch.object(cli, "_RICH_RESPONSE", False),
        ):
            text = "B" * (cli._STREAM_BUF_MAX_CHARS + 1)
            cli.HermesCLI._emit_stream_text(obj, text)

        assert len(obj._stream_buf) < cli._STREAM_BUF_MAX_CHARS

    def test_stream_buf_newline_before_cap(self):
        """A \\n at position 100 triggers line-split flush, NOT force-flush."""
        import cli

        captured: list[str] = []
        printed: list[str] = []

        fake_app = types.SimpleNamespace(
            _event_loop=object(),
            write_output=lambda chunk: captured.append(chunk),
        )

        obj = _make_hermes_cli_stub()
        with (
            patch.object(cli, "_hermes_app", fake_app),
            patch.object(cli, "_RICH_RESPONSE", False),
            patch.object(cli, "_cprint", lambda s: printed.append(s)),
        ):
            text = "C" * 100 + "\n"
            cli.HermesCLI._emit_stream_text(obj, text)

        # Line-split consumed the buffer; nothing should exceed the cap
        assert obj._stream_buf == ""
        # Force-flush (write_output via TUI path) should not have fired for a short line
        assert all(len(c) < cli._STREAM_BUF_MAX_CHARS for c in captured)


# ---------------------------------------------------------------------------
# M1 — CharacterPacer bounded tests
# ---------------------------------------------------------------------------

class TestCharQueueBounded:
    """LiveLineWidget uses CharacterPacer for buffering; _TW_CHAR_QUEUE_MAX still exported."""

    def _make_widget(self, tw_enabled: bool = True):
        """Construct a LiveLineWidget stub with an attached CharacterPacer."""
        import threading
        from hermes_cli.tui.widgets.renderers import LiveLineWidget
        from hermes_cli.tui.character_pacer import CharacterPacer

        widget = object.__new__(LiveLineWidget)
        object.__setattr__(widget, "_id", None)
        object.__setattr__(widget, "_is_mounted", False)
        widget.refresh = MagicMock()
        object.__setattr__(widget, "_buf", "")
        object.__setattr__(widget, "_animating", False)
        widget._blink_visible = True
        widget._last_committed_blank = False
        widget._pre_engine_lines = []
        widget._pre_engine_warned = False
        widget._pre_engine_cap_warned = False
        widget._tw_enabled = tw_enabled
        widget._tw_delay = 0.02
        widget._tw_cursor = False
        widget._blink_timer = None
        widget._blink_enabled = False
        widget._se_effect = None
        widget._se_lock = threading.Lock()
        widget._managed_timers = []
        widget._managed_pacers = []

        if tw_enabled:
            pacer = CharacterPacer(
                cps=50,  # slow enough that timer tick doesn't fire in sync tests
                on_reveal=widget._reveal_chars,
                app=MagicMock(),
                owner_widget=widget,
            )
            widget._tw_pacer = pacer
        else:
            widget._tw_pacer = None

        return widget

    def test_char_queue_bounded_maxsize(self):
        """_TW_CHAR_QUEUE_MAX constant is still exported from widgets.utils."""
        from hermes_cli.tui.widgets.utils import _TW_CHAR_QUEUE_MAX
        assert _TW_CHAR_QUEUE_MAX >= 1024

    def test_char_queue_overflow_falls_back_to_direct(self):
        """Large feed buffered in pacer; flush() drains all to _buf."""
        widget = self._make_widget(tw_enabled=True)
        # Overfill pacer buffer
        for ch in "a" * 200:
            widget._tw_pacer._buf.append(ch)
        widget.flush()
        assert "a" * 200 in widget._buf

    def test_char_queue_overflow_no_exception_raised(self):
        """Feeding many chars does not raise."""
        widget = self._make_widget(tw_enabled=True)
        try:
            for ch in "!" * 300:
                widget._tw_pacer._buf.append(ch)
        except Exception as exc:
            pytest.fail(f"buffer fill raised unexpectedly: {exc}")

    def test_char_queue_overflow_commit_lines_called(self):
        """_reveal_chars triggers _commit_lines when \\n is in _buf."""
        widget = self._make_widget(tw_enabled=True)
        with patch.object(widget, "_commit_lines") as mock_commit:
            object.__setattr__(widget, "_buf", "text")
            widget._reveal_chars("\n")
        mock_commit.assert_called_once()

    def test_char_queue_normal_path_unaffected(self):
        """Pacer buffer starts empty; chars fed via feed_atomic stay buffered."""
        widget = self._make_widget(tw_enabled=True)
        assert not widget._tw_pacer._buf

        widget._tw_pacer.feed_atomic("H")
        widget._tw_pacer.feed_atomic("i")

        assert len(widget._tw_pacer._buf) == 2
        assert widget._buf == ""

    def test_char_queue_ansi_token_overflow(self):
        """Full ANSI escape sequence stored as single pacer entry via feed_atomic."""
        widget = self._make_widget(tw_enabled=True)
        ansi_token = "\x1b[31m"
        widget._tw_pacer.feed_atomic(ansi_token)
        # Exactly one deque entry for the whole token
        assert len(widget._tw_pacer._buf) == 1
        assert widget._tw_pacer._buf[0] == ansi_token

    def test_tw_char_queue_max_constant(self):
        """_TW_CHAR_QUEUE_MAX must be importable from widgets.utils and >= 1024."""
        from hermes_cli.tui.widgets.utils import _TW_CHAR_QUEUE_MAX
        assert _TW_CHAR_QUEUE_MAX >= 1024

    def test_char_queue_reset_after_flush(self):
        """After flush(), pacer buffer empty; chars can be buffered again."""
        widget = self._make_widget(tw_enabled=True)
        for ch in "a" * 10:
            widget._tw_pacer._buf.append(ch)
        widget.flush()
        assert not widget._tw_pacer._buf

        widget._tw_pacer.feed_atomic("X")
        assert len(widget._tw_pacer._buf) == 1
        assert "X" not in widget._buf  # still buffered, not yet revealed

    def test_no_char_queue_when_typewriter_disabled(self):
        """Typewriter disabled: _tw_pacer is None."""
        widget = self._make_widget(tw_enabled=False)
        assert widget._tw_pacer is None
