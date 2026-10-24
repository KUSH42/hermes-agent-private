"""Textual widgets for the Hermes TUI.

All widgets follow these conventions (from the migration spec):
- Widget.render() returns Text objects, never plain str (plain str = literal, no markup)
- RichLog.write() has no markup kwarg — set markup= at construction
- query_one() raises NoMatches — use _safe_widget_call during teardown
- self.size.width is 0 during compose() — don't use for layout math
- set_interval callbacks must be def, not async def (unless they contain await)
- Reactive mutable defaults use factory form: reactive(list) not reactive([])

This module is a PEP 562 lazy re-export shim (HYG3-4): heavy submodules are
loaded only on first attribute access. The actual implementations live in:
  - utils.py         — pure utility functions (eager)
  - _events.py       — event constants (eager)
  - renderers.py     — CopyableRichLog, CopyableBlock, etc.
  - message_panel.py — MessagePanel, ThinkingWidget, etc.
  - status_bar.py    — HintBar, StatusBar, AnimatedCounter, etc.
  - overlays.py      — TurnCandidate, TurnResultItem, KeymapOverlay, etc.
  - output_panel.py  — ScrollState, OutputPanel, OutputPanelScrollBadge
  - fps_counter.py   — FPSCounter
  - tte_widget.py    — TTEWidget
  - startup_banner.py — StartupBannerWidget
  - nameplate.py     — AssistantNameplate
  - _events.py       — STARTUP_BANNER_READY, OUTPUT_PANEL_WIDTH_READY, STARTUP_TTE_SKIP
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Eager imports — zero cost, needed at module import time by multiple consumers
# ---------------------------------------------------------------------------

from .utils import (  # noqa: F401
    _ANSI_RE,
    _ANSI_SEQ_RE,
    _PRENUMBERED_LINE_RE,
    _animate_counters_enabled,
    _apply_span_style,
    _boost_layout_caches,
    boost_layout_caches,
    _cursor_blink_enabled,
    _format_compact_tokens,
    _format_elapsed_compact,
    format_elapsed_compact,
    format_elapsed_short,
    _fps_hud_enabled,
    _prewrap_code_line,
    _pulse_enabled,
    _safe_widget_call,
    _skin_branding,
    _skin_color,
    _strip_ansi,
    _typewriter_burst_threshold,
    _typewriter_cursor_enabled,
    _typewriter_delay_s,
    _typewriter_enabled,
)

from ._events import (  # noqa: F401
    OUTPUT_PANEL_WIDTH_READY,
    STARTUP_BANNER_READY,
    STARTUP_TTE_SKIP,
)

# HYG4-17: clear_hint_cache moved to _LAZY_MAP so status_bar isn't eagerly loaded.
# (Previously: from .status_bar import clear_hint_cache  # noqa: F401)
# HYG5-17: measure moved to _LAZY_MAP so perf isn't eagerly loaded.

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp
    from textual.app import RenderResult

_LOG = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# PEP 562 lazy-import map (HYG3-4): name -> submodule relative to this package
# Heavy modules are loaded only on first attribute access.
# ---------------------------------------------------------------------------

_LAZY_MAP: dict[str, str] = {
    # renderers (public names only — HYG4-6 strips all underscore keys)
    "CopyableBlock": "renderers",
    # overlay aliases — re-exported for test compat (tests import from widgets)
    "ApprovalWidget": "overlays",
    "ClarifyWidget": "overlays",
    "SecretWidget": "overlays",
    "SudoWidget": "overlays",
    "UndoConfirmOverlay": "overlays",
    # private test-visible symbols — re-exported so tests don't need submodule paths
    "_NPChar": "nameplate",
    "_NPIdleBeat": "nameplate",
    "_NPState": "nameplate",
    "_NP_POOL": "nameplate",
    "_NP_IDLE_COLOR": "nameplate",
    "_NP_ACTIVE_COLOR": "nameplate",
    "_NP_ERROR_COLOR": "nameplate",
    "_lerp_hex": "nameplate",
    "_EchoBullet": "message_panel",
    "_extract_domain": "status_bar",
    "_truncate": "status_bar",
    "_TurnEntry": "overlays",
    "CopyableRichLog": "renderers",
    "LiveLineWidget": "renderers",
    "PlainRule": "renderers",
    "TitledRule": "renderers",
    # code_blocks
    "CodeBlockFooter": "code_blocks",
    "StreamingCodeBlock": "code_blocks",
    # inline_media
    "AttachmentBar": "inline_media",
    "ChipPlan": "inline_media",
    "InlineImage": "inline_media",
    "InlineImageBar": "inline_media",
    "InlineThumbnail": "inline_media",
    "OverflowChip": "inline_media",
    # prose
    "InlineProseLog": "prose",
    "MathBlockWidget": "prose",
    # message_panel
    "MessagePanel": "message_panel",
    "ReasoningPanel": "message_panel",
    "UserMessagePanel": "message_panel",
    # thinking
    "ThinkingWidget": "thinking",
    # status_bar — public names only; clear_hint_cache moved here (HYG4-17)
    "AnimatedCounter": "status_bar",
    "AttachmentChip": "status_bar",
    "HintBar": "status_bar",
    "KindOverrideChanged": "status_bar",
    "KindOverrideChip": "status_bar",
    "StatusBar": "status_bar",
    "VoiceStatusBar": "status_bar",
    "SourcesBar": "status_bar",
    "KEY_ENTER": "status_bar",
    "KEY_TAB": "status_bar",
    "KEY_SPACE": "status_bar",
    "KEY_ESC": "status_bar",
    "KEY_UP": "status_bar",
    "KEY_DOWN": "status_bar",
    "KEY_CTRL_C": "status_bar",
    "KEY_CTRL_F": "status_bar",
    "KEY_CTRL_SHIFT_H": "status_bar",
    "KEY_CTRL_J": "status_bar",
    "KEY_CTRL_Z": "status_bar",
    "HINT_MAX_PRIMARY": "status_bar",
    "clear_hint_cache": "status_bar",
    # overlays — public names only
    "HistorySearchOverlay": "overlays",
    "KeymapOverlay": "overlays",
    "TurnCandidate": "overlays",
    "TurnResultItem": "overlays",
    # media
    "InlineMediaWidget": "media",
    "SeekBar": "media",
    # image_bar
    "ImageBar": "image_bar",
    # output_panel — public names only
    "OutputPanel": "output_panel",
    "OutputPanelScrollBadge": "output_panel",
    "ScrollState": "output_panel",
    # fps_counter
    "FPSCounter": "fps_counter",
    # tte_widget
    "TTEWidget": "tte_widget",
    # startup_banner
    "StartupBannerWidget": "startup_banner",
    # turn_warning_banner
    "TurnWarningBanner": "turn_warning_banner",
    # nameplate — public names only
    "AssistantNameplate": "nameplate",
    # plan_panel_stub (ARC2-1) — entry removed (HYG5-9); import directly from hermes_cli.tui.widgets.plan_panel_stub
    # perf utilities — absolute module path (HYG5-17: no longer eagerly imported)
    "measure": "hermes_cli.tui.perf",
}


def __getattr__(name: str) -> Any:
    # ARC2-17 + HYG4-1: package-level access only resolves public names (those in
    # __all__) plus explicitly listed private re-exports in _LAZY_MAP. Private names
    # not in _LAZY_MAP must be imported from the owner submodule directly so
    # ARC2-3 / IL gates can see them.
    if name.startswith("_") and name not in __all__ and name not in _LAZY_MAP:
        raise AttributeError(
            f"module {__name__!r} has no attribute {name!r}; "
            f"underscore-prefixed names are private — import from the "
            f"owner submodule (e.g. hermes_cli.tui.widgets.renderers)"
        )
    submod = _LAZY_MAP.get(name)
    if submod is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib
    # HYG5-17: absolute module path when submod contains a dot (cross-package ref)
    if "." in submod:
        mod = importlib.import_module(submod)
    else:
        mod = importlib.import_module(f"{__name__}.{submod}")
    # For submodule re-exports (e.g. plan_panel_stub), return the module itself
    if submod == name:
        value = mod
    else:
        value = getattr(mod, name)
    globals()[name] = value  # cache for next access
    return value


# HYG3-5: ARC2-17 — public surface of hermes_cli.tui.widgets.
# No underscore names. Private-name consumers must use the owner module directly.
__all__ = [
    # renderers
    "CopyableRichLog", "CopyableBlock", "LiveLineWidget",
    "TitledRule", "PlainRule",
    # code_blocks
    "CodeBlockFooter", "StreamingCodeBlock",
    # inline_media
    "AttachmentBar", "ChipPlan", "InlineImage", "InlineImageBar",
    "InlineThumbnail", "OverflowChip",
    # prose
    "InlineProseLog", "MathBlockWidget",
    # message_panel
    "MessagePanel", "ReasoningPanel", "UserMessagePanel",
    # thinking
    "ThinkingWidget",
    # status_bar
    "AnimatedCounter", "AttachmentChip", "HintBar",
    "KindOverrideChanged", "KindOverrideChip", "StatusBar",
    "VoiceStatusBar", "SourcesBar",
    "HINT_MAX_PRIMARY",
    "KEY_ENTER", "KEY_TAB", "KEY_SPACE", "KEY_ESC",
    "KEY_UP", "KEY_DOWN", "KEY_CTRL_C", "KEY_CTRL_F",
    "KEY_CTRL_SHIFT_H", "KEY_CTRL_J", "KEY_CTRL_Z",
    # overlays
    "HistorySearchOverlay", "KeymapOverlay",
    "TurnCandidate", "TurnResultItem",
    # media
    "InlineMediaWidget", "SeekBar",
    # image_bar
    "ImageBar",
    # output_panel
    "OutputPanel", "OutputPanelScrollBadge", "ScrollState",
    # fps_counter / tte / banner / nameplate
    "FPSCounter", "TTEWidget", "StartupBannerWidget", "TurnWarningBanner",
    "AssistantNameplate",
    # public utility names from ARC2-13 renames + HYG3-2 promotions
    "format_elapsed_short", "format_elapsed_compact",
    "boost_layout_caches",
    "clear_hint_cache",
    "measure",
    # _events constants (re-export)
    "OUTPUT_PANEL_WIDTH_READY", "STARTUP_BANNER_READY", "STARTUP_TTE_SKIP",
    # overlay aliases — re-exported for test compat (HYG3-16 note: production code
    # should import from hermes_cli.tui.overlays directly)
    "ApprovalWidget", "ClarifyWidget", "SecretWidget", "SudoWidget", "UndoConfirmOverlay",
]
# NOTE: overlay aliases above are included for test collection compat; production
# consumers should prefer hermes_cli.tui.overlays for these symbols.
