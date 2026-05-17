"""Canonical icon / glyph constants for the Hermes TUI.

Import from here instead of scattering literals across widgets.
All widgets should reference these symbols so a single edit changes
the icon everywhere.
"""

import os as _os
from types import MappingProxyType

from hermes_cli.tui.env import is_truthy_env


def accessibility_mode() -> bool:
    """Return True when the user has requested reduced-unicode / accessible output.

    Checks both HERMES_NO_UNICODE and HERMES_ACCESSIBLE env vars so either
    convention works.  Callers should guard NF icons and braille characters
    behind this function.
    """
    for key in ("HERMES_NO_UNICODE", "HERMES_ACCESSIBLE"):
        if is_truthy_env(key):
            return True
    return False

# ---------------------------------------------------------------------------
# Status glyphs — canonical source; import these, never use literals
# ---------------------------------------------------------------------------
GLYPH_OK      = "✓"
GLYPH_ERR     = "✗"       # U+2717 — canonical error (NOT U+2715)
GLYPH_WARN    = "⚠"
GLYPH_INFO    = "ℹ"
GLYPH_PEND    = "○"
GLYPH_RUNNING = "●"
GLYPH_DISMISS = "✕"       # U+2715 — dismiss button only (NOT error status)

# Stall aliases
GLYPH_STALL_SOFT   = GLYPH_WARN
GLYPH_STALL_LIKELY = GLYPH_WARN
GLYPH_STALL_DEAD   = GLYPH_ERR

# Affordance glyphs
GLYPH_EXPAND        = "▸"
GLYPH_COLLAPSE      = "▾"
GLYPH_CHEVRON       = "❯"
GLYPH_BULLET        = "·"
GLYPH_COLLAPSE_LEFT = "◂"
# M-9: pre-first-chunk skeleton placeholder (DSR-3)
GLYPH_SKELETON      = "· · ·"  # il-glyph-exempt: three-dot skeleton placeholder, intentional literal

# Input prompt
CHEVRON          = GLYPH_CHEVRON   # back-compat alias

# Hermes brand / response separator
CADUCEUS         = "⚕"

# Streaming / reasoning gutter bar
BAR_CURSOR       = "▌"

# Tool block state (legacy names kept for back-compat; prefer GLYPH_* below)
ICON_EXPAND      = "▸"
ICON_COLLAPSE    = "▾"
ICON_COPY        = "⎘"
ICON_COPY_OK     = "✓"

# File / path references (used in StatusBar breadcrumb AND path autocomplete)
ICON_FILE        = "📄"
ICON_ATTACHMENT  = "📎"   # U+1F4CE paperclip — attachment chip
ICON_IMAGE       = "🖼"   # U+1F5BC frame with picture — inline image
ICON_URL         = "🔗"   # U+1F517 link — URL artifact

# Agent state
ICON_RUNNING     = "●"
ICON_ROTATE      = "⟳"

# Severity
ICON_WARNING     = "⚠"

# M-3: browser KIND string constants — first-class KIND vocabulary entries.
# Used as class attributes on browser renderers and as axis-bus KIND values.
KIND_BROWSER_NAVIGATE  = "browser_navigate"
KIND_BROWSER_SNAPSHOT  = "browser_snapshot"
KIND_BROWSER_CONSOLE   = "browser_console"
KIND_SKILL             = "skill"


def _build_kind_icons() -> "MappingProxyType":
    """Lazily build KIND_ICONS to avoid import-time circular dep with tool_payload."""
    from hermes_cli.tui.tool_payload import ResultKind
    return MappingProxyType({
        ResultKind.TEXT:   "▢",
        ResultKind.CODE:   "▷",
        ResultKind.DIFF:   "±",
        ResultKind.SEARCH: "⌕",
        ResultKind.LOG:    "≡",
        ResultKind.JSON:   "{}",
        ResultKind.TABLE:  "▤",
        ResultKind.EMPTY:  "○",
    })


def _get_kind_icons() -> "MappingProxyType":
    global KIND_ICONS
    if KIND_ICONS is None:
        KIND_ICONS = _build_kind_icons()
    return KIND_ICONS


# Populated lazily on first access to avoid circular import with tool_payload
KIND_ICONS: "MappingProxyType | None" = None
