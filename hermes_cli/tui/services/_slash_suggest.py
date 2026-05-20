"""Fuzzy "did you mean" suggestion for unknown slash/skill commands (WIRE-UNK-C).

Namespace-aware: `/foo` suggests from the slash pool only; `$bar` from the
skills pool only. Returns a formatted string (e.g. ``"/help, /history"``)
or ``""`` when no close match exists.
"""
from __future__ import annotations

import difflib
from typing import Any


def suggest_for_prefix(text: str, inp: Any) -> str:
    """Return a formatted suggestion string, or '' when no matches."""
    if not text or inp is None:
        return ""
    prefix = text[0]
    if prefix not in ("/", "$"):
        return ""
    parts = text.split()
    if not parts:
        return ""
    token = parts[0]
    bare = token.lstrip("/$").lower()
    if not bare:
        return ""
    if prefix == "/":
        pool = [c.lstrip("/") for c in getattr(inp, "_slash_commands", [])]
    else:  # prefix == "$"
        from hermes_cli.tui.app_constants import get_known_skills
        pool = list(get_known_skills())
    matches = difflib.get_close_matches(bare, pool, n=3, cutoff=0.6)
    if not matches:
        return ""
    return ", ".join(f"{prefix}{m}" for m in matches)
