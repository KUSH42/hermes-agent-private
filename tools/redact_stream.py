"""Per-line ANSI strip + redaction for live-stream callbacks.

Pure functional layer over tools.ansi_strip.strip_ansi and
agent.redact.redact_sensitive_text so the per-line live stream
applies the same hygiene the final JSON blob does.
"""
from __future__ import annotations

from typing import Callable, Optional  # noqa: F401  (used in string annotation)


def make_safe_on_line(
    cb: "Callable[[str], None] | None",
) -> "Callable[[str], None] | None":
    """Wrap ``cb`` so each line is ANSI-stripped and redacted before
    being passed to ``cb``. Returns None when ``cb`` is None.

    The wrapped callable preserves the original signature
    (``Callable[[str], None]``) so all existing call sites keep
    working without changes beyond swapping the captured callback for
    the wrapped one.
    """
    if cb is None:
        return None
    # Imports kept lazy: the strip/redact dependencies pull in
    # compiled regex tables we don't want to pay for in non-streaming
    # callers.
    from tools.ansi_strip import strip_ansi
    from agent.redact import redact_sensitive_text

    def _safe(line: str) -> None:
        # strip_ansi first (redaction regexes don't account for ANSI
        # escapes interrupting a secret).
        clean = strip_ansi(line)
        clean = redact_sensitive_text(clean)
        cb(clean)

    return _safe
