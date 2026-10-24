"""Backward-compat shim — canonical module is hermes_cli.tui.ansi.  # il-glyph-exempt: pre-DSR literal

ARC2-16: Renamed from _ansi.py → ansi.py. This shim keeps old import paths
working. New code must import from hermes_cli.tui.ansi directly.
"""
# Retire when: all known importers have been updated to use ansi.py.
from hermes_cli.tui.ansi import (  # noqa: F401
    _ANSI_RE,
    _NORM_ORPHAN_RE,
    _ORPHANED_CSI_RE,
    _STRIP_ORPHAN_RE,
    normalize_ansi_for_render,
    strip_ansi,
)
