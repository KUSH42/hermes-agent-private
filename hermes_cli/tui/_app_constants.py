"""Backward-compat shim — canonical module is hermes_cli.tui.app_constants.  # il-glyph-exempt: pre-DSR literal

ARC2-16: Renamed from _app_constants.py → app_constants.py. This shim keeps
old import paths working. New code must import from hermes_cli.tui.app_constants.
"""
# Retire when: all known importers have been updated to use app_constants.py.
from hermes_cli.tui.app_constants import (  # noqa: F401
    KNOWN_SKILLS,
    KNOWN_SLASH_COMMANDS,
    _KNOWN_SLASH_BARE,
    _KNOWN_SKILLS_LOCK,
    _build_known_slash_commands,
    get_known_skills,
    refresh_known_skills,
)
