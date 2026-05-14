# il-mod-1: shared monotonic token primitive for stale-callback gating
"""Monotonic token guard for stale-callback invalidation.

Used by paste (CMO3-3), ContextMenu show coroutine (CMO3-4/19), and
path-batch arrival (CMO3-10) — all share the same pattern:

1. Schedule async work, stamping a token at schedule time.
2. Bump the token when state changes (user re-triggers, overlay dismissed, etc.).
3. When the callback fires, compare captured token to current; bail if mismatch.
"""
from __future__ import annotations


class _OverlayTokenGuard:
    """Monotonic counter that callers can stamp at schedule time and verify on callback.

    Pattern:
        my = guard.stamp()              # schedule time
        ... await/timer ...
        if not guard.is_current(my):    # callback time
            return
    """
    __slots__ = ("_value",)

    def __init__(self) -> None:
        self._value: int = 0

    def stamp(self) -> int:
        self._value += 1
        return self._value

    def is_current(self, captured: int) -> bool:
        return self._value == captured

    def invalidate(self) -> None:
        """Bump without returning; use when an external event invalidates pending work."""
        self._value += 1
