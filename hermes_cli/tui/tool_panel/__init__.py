"""tool_panel subpackage — backward-compatible re-export layer.

All names previously importable from ``hermes_cli.tui.tool_panel`` remain
importable from this package; no callers need to change.
"""
# VOC-3: _format_age removed from _footer.py; kept here as a backward-compat shim.
# Lazy import avoids circular dependency via tool_blocks._shared → _streaming → body_renderers
def _format_age(elapsed_s: int) -> str:
    from hermes_cli.tui.tool_blocks._shared import format_relative_time as _fmt_rel
    return _fmt_rel(float(elapsed_s), verb="completed")


from ._footer import (
    _TONE_STYLES,
    _IMPLEMENTED_ACTIONS,
    _ArtifactButton,
    _build_collapsed_actions_map,
    _get_collapsed_actions,
    _CollapsedActionStrip,
    _artifact_icon,
    BodyPane,
    FooterPane,
)
from ._completion import _ToolPanelCompletionMixin, _DISCOVERY_SHOWN_CATEGORIES
from ._actions import _ToolPanelActionsMixin, _ToolPanelKindMixin
from ._core import ToolPanel
from ._child import ChildPanel
from .layout_resolver import DensityTier

# ARC2-5: __all__ reduced to actually-consumed public names.
# Private names remain importable but are no longer advertised.
# TB3-9: DiffAffordance removed (zero callers of set_diff; dead code deleted).
__all__ = [
    "ToolPanel",
    "FooterPane",
    "BodyPane",
    "ChildPanel",
    "DensityTier",
]
