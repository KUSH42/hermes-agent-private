"""Thread-to-event-loop marshalling utilities.  # il-glyph-exempt: pre-DSR literal

safe_call_from_thread is the canonical boundary between @work(thread=True)
bodies (or other daemon threads) and the Textual event loop. It replaces
scattered ad-hoc try/except RuntimeError patterns.

All worker→loop call_from_thread sites must either:
  1. use safe_call_from_thread, or
  2. be tagged # il-cft-exempt: <reason>
(enforced by ILCFT-1 in test_invariants.py)
"""
from __future__ import annotations

import logging

_log = logging.getLogger(__name__)


def safe_call_from_thread(app: object, fn: object, *args: object, **kwargs: object) -> None:
    """Marshal a call to the event loop, swallowing shutdown RuntimeError.  # il-glyph-exempt: pre-DSR literal

    Replaces ad-hoc try/except RuntimeError patterns at every worker→loop site.

    Args:
        app: Textual App instance (or None — call is silently dropped).
        fn: Callable to invoke on the event loop.
        *args, **kwargs: Forwarded to fn.
    """
    if app is None:
        return
    try:
        app.call_from_thread(fn, *args, **kwargs)  # type: ignore[attr-defined]
    except RuntimeError as exc:  # il-ex-1-swallow: app shutdown; drop callback is the expected behavior
        msg = str(exc)
        if any(s in msg for s in ("is not running", "has no active app")):
            _log.debug(
                "safe_call_from_thread: app shut down; dropping %s",
                getattr(fn, "__name__", repr(fn)),
                exc_info=True,
            )
        else:
            _log.warning(
                "safe_call_from_thread: unexpected RuntimeError; dropping %s",
                getattr(fn, "__name__", repr(fn)),
                exc_info=True,
            )
