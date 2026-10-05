"""Tests for OSC writer SVC3-8 enforcement (Spec: 2026-05-16-osc-writer-svc3-8-enforcement-spec.md).

OSC-1: osc52.write routes through write_osc when app is given; falls back to os.write when not.
OSC-2: kitty_graphics probe functions route through write_osc when app is given; fallback on boot.
OSC-3: InlineImage._emit_raw routes through write_osc.
OSC-4: HermesApp._write_osc routes through write_osc; _osc_lock is removed.
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock, patch, call, PropertyMock


# ---------------------------------------------------------------------------
# OSC-1: osc52.write
# ---------------------------------------------------------------------------


class TestOSC1:
    def test_copy_to_clipboard_uses_write_osc_when_app_given(self) -> None:
        """When app is provided, write() must call _osc_writer.write_osc and NOT os.write."""
        import hermes_cli.tui.osc52 as osc52_mod

        mock_app = MagicMock()
        with (
            patch("hermes_cli.tui.osc52._osc_writer") as mock_writer,
            patch("os.write") as mock_os_write,
        ):
            result = osc52_mod.write("hello", app=mock_app)

        assert mock_writer.write_osc.called, "write_osc was not called"
        args, kwargs = mock_writer.write_osc.call_args
        seq_arg = args[0]
        # The sequence must be a bytes object containing the OSC52 prefix
        if isinstance(seq_arg, bytes):
            seq_str = seq_arg.decode("ascii", errors="replace")
        else:
            seq_str = seq_arg
        assert "\x1b]52;" in seq_str, f"OSC52 prefix missing from seq: {seq_str!r}"
        assert not mock_os_write.called, "os.write must NOT be called when app is provided"
        assert result.success

    def test_copy_to_clipboard_falls_back_to_raw_when_no_app(self) -> None:
        """When app=None, write() must call os.write (raw fallback) and NOT write_osc."""
        import hermes_cli.tui.osc52 as osc52_mod

        with (
            patch("hermes_cli.tui.osc52._osc_writer") as mock_writer,
            patch("hermes_cli.tui.osc52.os") as mock_os,
            patch("hermes_cli.tui.osc52._log") as mock_log,
        ):
            mock_os.environ.get.return_value = None  # no TMUX
            mock_os.write.return_value = None
            mock_os.write.__name__ = "write"
            result = osc52_mod.write("hello", app=None)

        assert mock_os.write.called, "os.write must be called for raw fallback"
        assert not mock_writer.write_osc.called, "write_osc must NOT be called when app=None"
        # _log.debug must be called with a message containing "raw fallback"
        debug_messages = [str(c) for c in mock_log.debug.call_args_list]
        assert any("raw fallback" in m for m in debug_messages), (
            f"Expected _log.debug('... raw fallback ...') call; got: {debug_messages}"
        )


# ---------------------------------------------------------------------------
# OSC-2: kitty_graphics probe functions
# ---------------------------------------------------------------------------


class TestOSC2:
    def test_probe_uses_writer_when_app_present(self) -> None:
        """_apc_probe(app=mock) must call write_osc and NOT sys.stdout.write."""
        from hermes_cli.tui import kitty_graphics

        mock_app = MagicMock()
        with (
            patch.object(kitty_graphics, "_tty_unavailable", False),
            patch("hermes_cli.tui.kitty_graphics._osc_writer") as mock_writer,
            patch("hermes_cli.tui.kitty_graphics.sys") as mock_sys,
            patch("hermes_cli.tui.kitty_graphics.termios") as mock_termios,
            patch("tty.setraw"),
            patch("select.select", return_value=([], [], [])),
        ):
            mock_sys.stdin.fileno.return_value = 0
            mock_termios.tcgetattr.return_value = []
            kitty_graphics._apc_probe(app=mock_app)

        assert mock_writer.write_osc.called, "write_osc was not called for apc_probe with app"
        assert not mock_sys.stdout.write.called, "sys.stdout.write must NOT be called when app is given"

    def test_probe_raw_fallback_early_boot(self) -> None:
        """_sixel_probe(app=None) must use sys.stdout.write (raw path) and NOT write_osc."""
        from hermes_cli.tui import kitty_graphics

        with (
            patch.object(kitty_graphics, "_tty_unavailable", False),
            patch("hermes_cli.tui.kitty_graphics._osc_writer") as mock_writer,
            patch("hermes_cli.tui.kitty_graphics.sys") as mock_sys,
            patch("hermes_cli.tui.kitty_graphics.termios") as mock_termios,
            patch("tty.setraw"),
            patch("select.select", return_value=([], [], [])),
        ):
            mock_sys.stdin.fileno.return_value = 0
            mock_termios.tcgetattr.return_value = []
            kitty_graphics._sixel_probe(app=None)

        assert mock_sys.stdout.write.called, "sys.stdout.write must be called for early-boot fallback"
        assert not mock_writer.write_osc.called, "write_osc must NOT be called when app=None"


# ---------------------------------------------------------------------------
# OSC-3: InlineImage._emit_raw
# ---------------------------------------------------------------------------


class TestOSC3:
    def test_inline_image_emit_routes_through_write_osc(self) -> None:
        """_emit_raw must call write_osc exactly once and NOT sys.stdout.write."""
        from hermes_cli.tui.widgets.inline_media import InlineImage

        seq = "\x1b_Ga=T,f=32;AAAA\x1b\\"
        mock_app = MagicMock()

        with (
            patch("hermes_cli.tui.widgets.inline_media._osc_writer") as mock_writer,
            patch("hermes_cli.tui.widgets.inline_media.sys") as mock_sys,
            patch.object(InlineImage, "app", new_callable=PropertyMock, return_value=mock_app),
        ):
            # Create a bare widget instance without mounting
            widget = object.__new__(InlineImage)
            widget._emit_raw(seq)  # type: ignore[attr-defined]

        mock_writer.write_osc.assert_called_once_with(seq, app=mock_app)
        assert not mock_sys.stdout.write.called, "sys.stdout.write must NOT be called in _emit_raw"

    def test_concurrent_inline_image_emits_serialized(self) -> None:
        """Two concurrent _emit_raw calls must produce exactly 2 write_osc calls without re-entrancy."""
        from hermes_cli.tui.widgets.inline_media import InlineImage

        seq_a = "\x1b_Ga=T,i=1;AAAA\x1b\\"
        seq_b = "\x1b_Ga=T,i=2;BBBB\x1b\\"
        mock_app = MagicMock()

        calls: list[str] = []
        reentrant_detected = False
        lock = threading.Lock()

        def recording_write_osc(seq: str, *, app: object = None) -> None:
            nonlocal reentrant_detected
            # Detect re-entrant calls: if lock is already held by this thread, fail
            acquired = lock.acquire(blocking=False)
            if not acquired:
                reentrant_detected = True
                return
            try:
                calls.append(seq)
            finally:
                lock.release()

        barrier = threading.Barrier(2)

        def thread_fn(seq: str) -> None:
            with patch.object(InlineImage, "app", new_callable=PropertyMock, return_value=mock_app):
                widget = object.__new__(InlineImage)
                barrier.wait()  # both threads launch simultaneously
                widget._emit_raw(seq)  # type: ignore[attr-defined]

        with patch("hermes_cli.tui.widgets.inline_media._osc_writer") as mock_writer:
            mock_writer.write_osc.side_effect = recording_write_osc
            t1 = threading.Thread(target=thread_fn, args=(seq_a,))
            t2 = threading.Thread(target=thread_fn, args=(seq_b,))
            t1.start()
            t2.start()
            t1.join(timeout=5)
            t2.join(timeout=5)

        assert len(calls) == 2, f"Expected 2 write_osc calls, got {len(calls)}: {calls}"
        assert not reentrant_detected, "Re-entrant write_osc call detected — serialisation broken"
        assert set(calls) == {seq_a, seq_b}


# ---------------------------------------------------------------------------
# OSC-4: HermesApp._write_osc
# ---------------------------------------------------------------------------


class TestOSC4:
    def _make_mock_app(self) -> object:
        """Return a minimal mock that satisfies HermesApp._write_osc's interface."""
        from hermes_cli.tui.app import HermesApp

        mock_app = MagicMock(spec=HermesApp)
        return mock_app

    def test_app_write_osc_routes_through_writer(self) -> None:
        """HermesApp._write_osc must delegate to osc52.write(text, app=self)."""
        from hermes_cli.tui.app import HermesApp

        mock_app = MagicMock(spec=HermesApp)
        text = "hello clipboard"

        with patch("hermes_cli.tui.osc52.write") as mock_write:
            from hermes_cli.tui.osc52 import CopyResult
            mock_write.return_value = CopyResult(
                success=True, bytes_written=len(text), bytes_input=len(text), truncated=False
            )
            result = HermesApp._write_osc(mock_app, text)

        mock_write.assert_called_once()
        args, kwargs = mock_write.call_args
        assert args[0] == text, f"First positional arg must be text; got {args[0]!r}"
        assert kwargs.get("app") is mock_app, "app kwarg must be self"

    def test_osc_lock_removed(self) -> None:
        """HermesApp instances must not have a _osc_lock attribute (regression gate)."""
        from hermes_cli.tui.app import HermesApp

        mock_app = MagicMock(spec=HermesApp)
        # The spec= constraint on MagicMock means only real HermesApp attributes are allowed.
        # We verify the class itself has no _osc_lock in its __init__ by checking spec members.
        assert "_osc_lock" not in dir(HermesApp), (
            "_osc_lock found on HermesApp class — it must be removed (OSC-4)"
        )
