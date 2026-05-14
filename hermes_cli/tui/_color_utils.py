# _color_utils.py — shim. Retire when: 2026-06-01.
from hermes_cli.tui.color_utils import *  # noqa: F401,F403
# Re-export private names not covered by * (for backward compat).
from hermes_cli.tui.color_utils import (  # noqa: F401
    _hex_to_rgb,
    _hue_rotate,
    _lerp_hex,
    _expand_short_hex,
    _rich_to_hex,
    _resolve_color,
    _DRAWBRAILLE_FALLBACK,
)
