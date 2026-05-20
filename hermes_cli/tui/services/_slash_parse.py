"""Slash command parser for TUI commands.

Single shared parse helper to replace ad-hoc split(None, 1) calls.
"""
from __future__ import annotations

import logging
import shlex
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

_log = logging.getLogger(__name__)


# WIRE-5: first-token completion catalogue for slash heads that ship their own
# sub-vocabulary.  Keyed by slash head (including the leading '/').  Used by
# completion / autosuggest layers to surface valid subs without re-importing
# the dispatcher.  Populated lazily by overlay wire-ups; see
# ``hermes_cli/tui/services/commands.py::_KANBAN_SUBS``.
_SUB_CATALOG: dict[str, tuple[str, ...]] = {}


def register_sub_catalog(slash_head: str, subs: tuple[str, ...]) -> None:
    """Register subs for a slash head.  Idempotent."""
    if slash_head in _SUB_CATALOG:
        return
    _SUB_CATALOG[slash_head] = subs


def parse_slash_command(
    raw: str,
    flash_fn: "Callable[[str, float], None] | None" = None,
) -> tuple[str, list[str]]:
    """Parse a slash command string into (command, args).

    Returns ``(command_without_slash, args_list)``.

    - ``"/title a b c"`` → ``("title", ["a", "b", "c"])``
    - ``'/title "a b c"'`` → ``("title", ["a b c"])``
    - ``"/"`` alone → ``("", [])``;  caller should provide ``flash_fn`` if a
      user-facing hint is desired (e.g. "Type a command after /").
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
        if flash_fn is not None:
            flash_fn("Unclosed quote in command — check your input", 2.0)
        parts = body.split()
    if not parts:
        return ("", [])
    return (parts[0], parts[1:])
