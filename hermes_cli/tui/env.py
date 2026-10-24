"""Shared environment-variable helpers for the TUI layer."""
from __future__ import annotations
import os

_TRUTHY = frozenset({"1", "true", "yes", "on"})


def is_truthy_env(name: str, default: bool = False) -> bool:
    """Return True when env var *name* is set to a truthy value (1/true/yes/on, case-insensitive)."""
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in _TRUTHY
