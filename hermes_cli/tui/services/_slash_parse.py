"""Slash command parser for TUI commands.

Single shared parse helper to replace ad-hoc split(None, 1) calls.
"""
from __future__ import annotations

import logging
import shlex

_log = logging.getLogger(__name__)


def parse_slash_command(raw: str) -> tuple[str, list[str]]:
    """Parse a slash command string into (command, args).

    Returns ``(command_without_slash, args_list)``.

    - ``"/title a b c"`` → ``("title", ["a", "b", "c"])``
    - ``'/title "a b c"'`` → ``("title", ["a b c"])``
    - ``"/"`` alone → ``("", [])``; logs a warning.
    - Non-slash strings passed in → treated as ``("", [])``.
    """
    stripped = raw.strip()
    if not stripped or not stripped.startswith("/"):
        return ("", [])
    body = stripped[1:]  # drop the leading /
    if not body:
        _log.warning("parse_slash_command: bare '/' with no command name")
        return ("", [])
    try:
        parts = shlex.split(body)
    except ValueError:  # il-ex-1-exempt: ValueError expected for unclosed quotes in user input; whitespace fallback is correct
        # Unclosed quote etc. — fall back to whitespace split
        _log.warning("parse_slash_command: shlex.split failed on %r; falling back to split", body)
        parts = body.split()
    if not parts:
        return ("", [])
    return (parts[0], parts[1:])
