"""Shared constants, helpers, and tiny utilities used by HermesApp and its mixins."""
from __future__ import annotations

import logging
import os as _os_mod
import threading

from hermes_cli.tui.env import is_truthy_env


# ── Helix spinner constants ───────────────────────────────────────────────────

_HELIX_DELAY_S = 3.0
_HELIX_FRAME_COUNT = 24
_HELIX_MIN_CELLS = 6


# ── Diagnostics ──────────────────────────────────────────────────────────────

_LAG_HANDLER: "logging.FileHandler | None" = None
_LAG_HANDLER_LOCK = threading.Lock()
_lag_logger = logging.getLogger("hermes.lag")
_log = logging.getLogger(__name__)


def log_app_failure(app) -> None:
    """Preserve Textual's fatal exception when the terminal screen closes."""
    error = getattr(app, "_exception", None)  # il-gal-exempt: Textual App owns this exception field
    if error is not None:
        _log.error("Fatal TUI error", exc_info=(type(error), error, error.__traceback__))


def _log_lag(msg: str) -> None:
    """Append a timestamped lag diagnostic to $HERMES_HOME/logs/lag.log."""
    global _LAG_HANDLER
    try:
        with _LAG_HANDLER_LOCK:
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


def shutdown_lag_logger() -> None:
    """Close and detach the lag log file handler. Idempotent."""
    global _LAG_HANDLER
    with _LAG_HANDLER_LOCK:
        if _LAG_HANDLER is not None:
            try:
                _lag_logger.removeHandler(_LAG_HANDLER)
                _LAG_HANDLER.close()
            except Exception:  # il-ex-1-exempt: best-effort close — intentional swallow during shutdown; errors logged to handler debug
                logging.getLogger(__name__).debug(
                    "shutdown_lag_logger: close failed", exc_info=True
                )
            _LAG_HANDLER = None


# ── Animation guards ─────────────────────────────────────────────────────────

def _animations_enabled_check() -> bool:
    """Return False if the user has opted out of animations via env vars."""
    for key in ("NO_ANIMATIONS", "REDUCE_MOTION"):
        if is_truthy_env(key):
            return False
    return True


def _run_effect_sync(
    effect_name: str, text: str, params: dict | None = None, *,
    stop_token: threading.Event | None = None,
    producer_exited: threading.Event | None = None,
) -> bool:
    """Own wrapper output and acknowledge exit after terminal restoration."""
    try:
        from hermes_cli.tui.tte_runner import run_effect
        if stop_token is None or not stop_token.is_set():
            print()
        rendered = run_effect(effect_name, text, params=params, stop_token=stop_token)
        if stop_token is None or not stop_token.is_set():
            print()
        return rendered
    finally:
        if producer_exited is not None:
            producer_exited.set()
