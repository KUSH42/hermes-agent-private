"""Shared constants, helpers, and tiny utilities used by HermesApp and its mixins."""
from __future__ import annotations

import logging
import os as _os_mod

from hermes_cli.tui.env import is_truthy_env


# ── Output queue threading ────────────────────────────────────────────────────

# Always use call_soon_threadsafe for cross-thread queue access.
# asyncio.Queue is not thread-safe: put_nowait from a non-event-loop thread
# won't wake the selector, so the consumer only discovers items on the next
# timer tick rather than immediately.
_CPYTHON_FAST_PATH = False


# ── Helix spinner constants ───────────────────────────────────────────────────

_HELIX_DELAY_S = 3.0
_HELIX_FRAME_COUNT = 24
_HELIX_MIN_CELLS = 6


# ── Diagnostics ──────────────────────────────────────────────────────────────

# L-AL-2: module-level handler reused across calls; avoids opening a new fd per call.
# Double-init race is benign: GIL makes the _LAG_HANDLER assignment atomic on CPython;
# worst case two handlers are added on the very first concurrent call, producing one
# duplicate line. Acceptable for a best-effort diagnostics logger.
_LAG_HANDLER: "logging.FileHandler | None" = None
_lag_logger = logging.getLogger("hermes.lag")


def _log_lag(msg: str) -> None:
    """Append a timestamped lag diagnostic to $HERMES_HOME/logs/lag.log."""
    global _LAG_HANDLER
    try:
        if _LAG_HANDLER is None:
            from hermes_constants import get_hermes_home
            log_dir = get_hermes_home() / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            _LAG_HANDLER = logging.FileHandler(log_dir / "lag.log")  # allow-sync-io: one-time lazy init of lag logger file handle
            _lag_logger.addHandler(_LAG_HANDLER)
            _lag_logger.setLevel(logging.DEBUG)
        _lag_logger.debug(msg)
    except OSError:  # il-ex-1-exempt: best-effort lag logger; OSError on log dir creation skipped
        pass


# ── Animation guards ─────────────────────────────────────────────────────────

def _animations_enabled_check() -> bool:
    """Return False if the user has opted out of animations via env vars."""
    for key in ("NO_ANIMATIONS", "REDUCE_MOTION"):
        if is_truthy_env(key):
            return False
    return True


def _run_effect_sync(effect_name: str, text: str, params: dict | None = None) -> bool:
    """Run a TTE animation synchronously.

    Must be called after the Textual TUI has been suspended (i.e. inside
    ``App.suspend()``).  Runs in a thread-pool executor so it does not
    block the event loop.
    """
    from hermes_cli.tui.tte_runner import run_effect
    print()
    rendered = run_effect(effect_name, text, params=params)
    print()
    return rendered
