"""OSC 52 clipboard write — emits escape sequence to the terminal device.

Write-only: sets the terminal's clipboard without any readback.  Compatible
with kitty, WezTerm, Ghostty, iTerm2, alacritty, xterm ≥203, tmux (requires
set-clipboard on), and Windows Terminal.

SVC6-4 (Spec 38 C4): write() is a test-patchable seam; production OSC 52
emission goes through app._write_osc which builds the sequence itself. Do
not delete write() — multiple tests patch it directly.
"""
from __future__ import annotations

import base64
import logging
import os
import sys
import time as _time
from dataclasses import dataclass

from hermes_cli.tui import _osc_writer

_log = logging.getLogger(__name__)

# Terminals imposing a conservative base64 limit (e.g. xterm default: 74994 bytes).
# 50 000 UTF-8 bytes → ≤ 68 000 base64 bytes — stays under the xterm cap.
_MAX_RAW_BYTES = 50_000

# PRF-17: coalesce truncation WARNING to at most once per 30 s
_last_truncate_warn_at: float = 0.0
_TRUNCATE_WARN_INTERVAL_S: float = 30.0


@dataclass(frozen=True)
class CopyResult:
    """Structured outcome of an OSC 52 or clipboard write attempt."""

    success: bool
    bytes_written: int
    bytes_input: int
    truncated: bool

    @property
    def truncation_ratio(self) -> float:
        """Fraction of input bytes that were written.

        Returns 1.0 when bytes_input == 0 (empty string; nothing to truncate).
        """
        return self.bytes_written / self.bytes_input if self.bytes_input else 1.0


def write(text: str, *, app: object = None) -> CopyResult:
    """Emit OSC 52 clipboard-write sequence for *text*.

    Returns a CopyResult describing success, byte counts, and whether the
    payload was truncated to _MAX_RAW_BYTES.  Never raises.

    When *app* is provided the sequence is routed through _osc_writer.write_osc
    (the serialised WriterThread path). When *app* is None the raw os.write
    fallback is used (headless / pre-startup callers).

    Truncates to _MAX_RAW_BYTES and logs a WARNING if the payload is larger.
    """
    # STR-OSC52-MAX-CAP-MISSING: pre-check character length to avoid encoding
    # a 100 MiB string into a momentary 200 MiB byte buffer. utf-8 is at most
    # 4 bytes/char, so slicing at _MAX_RAW_BYTES chars guarantees the encoded
    # result is ≤ 4 × _MAX_RAW_BYTES bytes; truncation below brings it under cap.
    _pre_slice_bytes = len(text.encode("utf-8", errors="replace"))
    truncated = _pre_slice_bytes > _MAX_RAW_BYTES
    if len(text) > _MAX_RAW_BYTES:
        text = text[:_MAX_RAW_BYTES]
    input_bytes = text.encode("utf-8", errors="replace")
    raw = input_bytes
    if truncated:
        global _last_truncate_warn_at
        now = _time.time()
        if now - _last_truncate_warn_at >= _TRUNCATE_WARN_INTERVAL_S:
            _last_truncate_warn_at = now
            _log.warning(
                "OSC 52 payload truncated: %d bytes → %d (terminal base64 cap)",  # il-glyph-exempt: pre-DSR literal
                _pre_slice_bytes,
                _MAX_RAW_BYTES,
            )
        # Decode with errors="ignore" to drop any incomplete tail codepoint
        # before re-encoding, so the result is valid UTF-8 rather than a
        # byte sequence that straddles a multi-byte character boundary.
        raw = input_bytes[:_MAX_RAW_BYTES].decode("utf-8", errors="ignore").encode("utf-8")

    b64 = base64.b64encode(raw).decode("ascii")
    seq = f"\033]52;c;{b64}\a"

    # tmux requires DCS passthrough so the sequence reaches the outer terminal.
    # Double embedded ESC bytes per tmux passthrough spec (matching osc_progress._tmux_wrap).
    if os.environ.get("TMUX"):
        inner = seq.replace("\x1b", "\x1b\x1b")
        seq = f"\x1bPtmux;{inner}\x1b\\"

    if app is not None:
        # L-ST-8: propagate write_osc success/failure to CopyResult.success
        wrote_ok = _osc_writer.write_osc(seq.encode("ascii"), app=app)
        return CopyResult(
            success=wrote_ok,
            bytes_written=len(raw) if wrote_ok else 0,
            bytes_input=len(input_bytes),
            truncated=truncated,
        )
    try:
        _log.debug("osc52 raw fallback")
        # il-osc-exempt: detached — app=None path; headless / pre-startup caller with no driver available
        os.write(sys.stdout.fileno(), seq.encode("ascii"))
        return CopyResult(
            success=True,
            bytes_written=len(raw),
            bytes_input=len(input_bytes),
            truncated=truncated,
        )
    except OSError:
        # OSC 52 write failures are best-effort; log and report failure to caller.
        _log.debug("OSC 52 write failed", exc_info=True)
        return CopyResult(success=False, bytes_written=0, bytes_input=len(input_bytes), truncated=False)
