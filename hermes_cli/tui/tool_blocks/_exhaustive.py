"""Enum exhaustiveness helper — DA-C.

assert_exhaustive() is called in the else branch of every ToolCallState
if/match chain so that adding a new state member raises at runtime instead
of silently falling through.
"""
from __future__ import annotations

from typing import Never


def assert_exhaustive(x: Never) -> Never:
    """Raise AssertionError for an unhandled enum case.

    Usage::

        else:
            assert_exhaustive(state)   # type: ignore[arg-type]
    """
    raise AssertionError(f"Unhandled case: {x!r}")
