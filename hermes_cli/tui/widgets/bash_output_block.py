"""BashOutputBlock — widget that displays streaming output from a bash command."""
from __future__ import annotations

from hermes_cli.tui.animation import frame_interval

import logging
import time
from typing import TYPE_CHECKING

_log = logging.getLogger(__name__)

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Static

from hermes_cli.tui.widgets.renderers import CopyableRichLog

if TYPE_CHECKING:
    from textual.timer import Timer



class BashOutputBlock(Static):
    """Displays a shell command header + streaming output body.

    Uses CopyableRichLog (not bare RichLog) to avoid the pre-layout width
    collapse bug when the first output line arrives before layout completes.
    """

    DEFAULT_CSS = """
    BashOutputBlock {
        border-left: vkey $chevron-shell 60%;
        margin-bottom: 1;
        height: auto;
    }
    BashOutputBlock > #bash-header {
        height: 1;
    }
    BashOutputBlock > #bash-header > #bash-cmd {
        width: 1fr;
    }
    BashOutputBlock > #bash-header > #bash-status {
        width: auto;
        color: $text-muted;
    }
    BashOutputBlock > VerticalScroll > #bash-body {
        height: auto;
    }
    BashOutputBlock > VerticalScroll {
        height: auto;
        max-height: 30;
    }
    BashOutputBlock.--error > #bash-header {
        color: $error;
    }
    BashOutputBlock.--done > #bash-header > #bash-status {
        color: $success;
        padding-right: 1;
    }
    BashOutputBlock.--done.--error > #bash-header > #bash-status {
        color: $error;
    }
    """

    def __init__(self, cmd: str) -> None:
        super().__init__()
        self._cmd = cmd
        self._start_time: float = 0.0
        self._elapsed_timer: Timer | None = None
        self._body: CopyableRichLog | None = None
        self._status: Static | None = None

    def compose(self) -> ComposeResult:
        with Horizontal(id="bash-header"):
            yield Static(self._cmd_label(), id="bash-cmd")
            yield Static("running…", id="bash-status")
        with VerticalScroll():
            yield CopyableRichLog(id="bash-body", wrap=True, markup=False)

    # il-super-chain-1-exempt: Static base has no lifecycle ops; child queries done here
    def on_mount(self) -> None:
        self._body = self.query_one("#bash-body", CopyableRichLog)
        self._status = self.query_one("#bash-status", Static)
        self._start_time = time.monotonic()
        self.add_class("--running")
        self._elapsed_timer = frame_interval(self, 0.5, self._tick_elapsed, kind='status')  # il-timer-exempt: stored in handle; stopped in on_unmount

    # il-super-chain-1-exempt: Static base has no lifecycle ops; timer+process cleanup done here
    def on_unmount(self) -> None:
        """Stop elapsed timer and kill any running process on widget removal."""
        if self._elapsed_timer is not None:
            self._elapsed_timer.stop()
            self._elapsed_timer = None
        if self.has_class("--running"):
            try:
                self.app._svc_bash.kill()
            except (AttributeError, ProcessLookupError, OSError):  # il-ex-1-exempt: best-effort process teardown; service may be torn down or process already exited
                pass
            except Exception:
                _log.debug("bash_output_block.on_unmount: unexpected kill() failure", exc_info=True)

    def push_line(self, line: str) -> None:
        """Append one output line. Call via app.call_from_thread."""
        from textual._context import NoActiveAppError
        try:
            app = self.app
        except (NoActiveAppError, AttributeError):
            _log.debug("Headless bash output uses the local body", exc_info=True)
            app = None
        history = getattr(app, "_svc_transcript", None)
        if history is not None and history.enabled is True:
            controller = getattr(app._output_panel, "history_window", None)
            if controller is not None:
                controller.schedule()
                return
        if self._body is not None:
            try:
                from rich.text import Text
                self._body.write(Text.from_ansi(line))
            except Exception:
                _log.debug("push_line: line append failed", exc_info=True)

    def push_lines(self, lines: list) -> None:
        """Append multiple output lines in one Rich write. Called on event loop.

        THR2-3: coalesced batch endpoint — avoids per-line event-loop round-trips
        under high-volume output (find /, large logs, etc.).
        """
        history = getattr(self.app, "_svc_transcript", None)
        if history is not None and history.enabled is True:
            controller = getattr(self.app._output_panel, "history_window", None)
            if controller is not None:
                controller.schedule()
                return
        if self._body is None or not lines:
            return
        try:
            from rich.text import Text
            combined = Text("\n").join(Text.from_ansi(line) for line in lines)
            self._body.write(combined)
        except Exception:
            _log.debug("push_lines: batch append failed", exc_info=True)

    def mark_done(self, exit_code: int, elapsed_s: float) -> None:
        """Transition to completed state. Called on event loop via call_from_thread."""
        if self._elapsed_timer is not None:
            self._elapsed_timer.stop()
            self._elapsed_timer = None
        self.remove_class("--running")
        self.add_class("--done")
        if exit_code != 0:
            self.add_class("--error")
        if self._status is not None:
            icon = "✓" if exit_code == 0 else f"✗ exit {exit_code}"  # il-glyph-exempt: pre-DSR literal
            self._status.update(f"{elapsed_s:.2f}s  {icon}")

    def _tick_elapsed(self) -> None:
        elapsed = time.monotonic() - self._start_time
        if self._status is not None:
            self._status.update(f"{elapsed:.1f}s")

    def _cmd_label(self) -> str:
        label = f"$ {self._cmd}"
        return label if len(label) <= 63 else label[:60] + "…"
