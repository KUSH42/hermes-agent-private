# RETIRE-2026-06-01
# _browse_types.py — shim. Retire when: 2026-06-01.
from hermes_cli.tui.browse_types import *  # noqa: F401,F403
# Backward-compat alias: old name before HYG3-18 rename.
from hermes_cli.tui.browse_types import _BROWSE_TYPE_GLYPH_WIDE as _BROWSE_TYPE_GLYPH  # noqa: F401
