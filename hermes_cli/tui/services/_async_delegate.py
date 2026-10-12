"""Shared async subprocess-delegate helper for overlay-paired CLI commands.

Extracted from ``delegate_kanban_async`` (overlays/kanban.py) and
``delegate_curator_async`` (overlays/curator.py) per spec ADEL-1.
"""
from __future__ import annotations

import logging
import subprocess
from typing import Any, Callable, Protocol

from .feedback import WARN as _WARN

_log = logging.getLogger(__name__)


class _BridgeDelegateFn(Protocol):
    def __call__(self, args: list[str]) -> tuple[int, str, str]: ...


def _async_delegate(
    app: Any,
    *,
    kind: str,
    args: list[str],
    delegate_sync: _BridgeDelegateFn,
    refresh_cb: Callable[[], None] | None = None,
    special_case_rc_nonzero: Callable[[str], str | None] | None = None,
) -> None:
    """Spawn a worker that runs ``delegate_sync(args)`` and flashes the result.

    `refresh_cb` is invoked on the app loop (via safe_call_from_thread) when
    the subprocess completes; the caller is responsible for guarding overlay
    visibility / inflight state AND for catching its own exceptions inside the
    callback. The helper does NOT wrap `refresh_cb` in try/except — exceptions
    raised by `refresh_cb` land on the app loop, not the worker thread.
    """
    # Lazy import so test patches of `services._thread_utils.safe_call_from_thread`
    # are honored at call time (matches original kanban/curator import pattern).
    from ._thread_utils import safe_call_from_thread as _scft
    sub_label = args[0] if args else "?"

    def _do() -> None:
        # il-w1: thread worker callable; top-level try wraps full body
        try:
            try:
                rc, _stdout, stderr = delegate_sync(args)
            except subprocess.TimeoutExpired:
                _log.info("%s delegate timed out: %r", kind, args, exc_info=True)
                _scft(app, app._flash_hint, f"{kind} {sub_label}: timeout", 2.5, level=_WARN)
                return
            except FileNotFoundError:
                _log.info("%s delegate: hermes console script not found", kind, exc_info=True)
                _scft(app, app._flash_hint, f"{kind}: hermes CLI not on PATH", 3.0, level=_WARN)
                return
            if rc == 0:
                _scft(app, app._flash_hint, f"{kind} {sub_label}: ok", 2.0)
            else:
                custom = special_case_rc_nonzero(stderr) if special_case_rc_nonzero else None
                if custom is not None:
                    _scft(app, app._flash_hint, custom, 2.5, level=_WARN)
                else:
                    first_err = (stderr.splitlines()[0] if stderr else "").strip() or "see logs"
                    _scft(
                        app, app._flash_hint,
                        f"{kind} {sub_label} failed (rc={rc}): {first_err}",
                        3.0, level=_WARN,
                    )
            if refresh_cb is not None:
                _scft(app, refresh_cb)
        except Exception:  # il-ex-1-exempt: worker catch-all so subprocess delegate never dies silently and leaves the user without feedback
            _log.exception("_async_delegate[%s]: unexpected failure", kind)

    try:
        app.run_worker(_do, thread=True, group=f"{kind}-delegate")
    except Exception:  # il-ex-1-exempt: run_worker startup failure during app teardown is expected race; degrade to flash so caller doesn't crash
        _log.warning("_async_delegate[%s]: run_worker failed", kind, exc_info=True)
        app._flash_hint(f"{kind} delegate could not start", 2.0, level=_WARN)
