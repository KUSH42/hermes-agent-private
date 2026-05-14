"""Backward-compat shim — canonical module is hermes_cli.tui.app_utils.  # il-glyph-exempt: pre-DSR literal

ARC2-16: Renamed from _app_utils.py → app_utils.py. This shim keeps old
import paths working. New code must import from hermes_cli.tui.app_utils.
"""
# Retire when: all known importers have been updated to use app_utils.py.
from hermes_cli.tui.app_utils import (  # noqa: F401
    _CPYTHON_FAST_PATH,
    _HELIX_DELAY_S,
    _HELIX_FRAME_COUNT,
    _HELIX_MIN_CELLS,
    _animations_enabled_check,
    _log_lag,
    _run_effect_sync,
)
