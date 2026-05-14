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

# Public alias for cross-package import (HYG3-2)
from .status_bar import clear_hint_cache  # noqa: F401

# perf.measure is cheap and used by multiple modules
from hermes_cli.tui.perf import measure  # noqa: E402

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp
    from textual.app import RenderResult

_LOG = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# PEP 562 lazy-import map (HYG3-4): name -> submodule relative to this package
# Heavy modules are loaded only on first attribute access.
# ---------------------------------------------------------------------------

_LAZY_MAP: dict[str, str] = {
    # renderers
    "CopyableBlock": "renderers",
    "CopyableRichLog": "renderers",
    "LiveLineWidget": "renderers",
    "PlainRule": "renderers",
    "TitledRule": "renderers",
    "_CopyBtn": "renderers",
    "_fade_rule": "renderers",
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
    "_layout_chips": "inline_media",
    "_render_attachment_thumb": "inline_media",
    "_size_str_for_path": "inline_media",
    "_size_suffix": "inline_media",
    # prose
    "InlineProseLog": "prose",
    "MathBlockWidget": "prose",
    # message_panel
    "MessagePanel": "message_panel",
    "ReasoningPanel": "message_panel",
    "UserMessagePanel": "message_panel",
    "_EchoBullet": "message_panel",
    # thinking
    "ThinkingWidget": "thinking",
    # status_bar (heavy names only; cheap ones are eager above)
    "AnimatedCounter": "status_bar",
    "AttachmentChip": "status_bar",
    "HintBar": "status_bar",
    "KindOverrideChanged": "status_bar",
    "KindOverrideChip": "status_bar",
    "StatusBar": "status_bar",
    "VoiceStatusBar": "status_bar",
    "SourcesBar": "status_bar",
    "_BAR_EMPTY": "status_bar",
    "_BAR_FILLED": "status_bar",
    "_BAR_WIDTH": "status_bar",
    "_SEP": "status_bar",
    "_STREAMING_PROMOTE_PRIORITY": "status_bar",
    "_ATTACHMENT_CSS_DEFAULTS": "status_bar",
    "_check_attachment_tokens": "status_bar",
    "_get_attachment_css_vars": "status_bar",
    "_build_hints": "status_bar",
    "_build_streaming_hint": "status_bar",
    "_clear_hint_cache": "status_bar",
    "_hint_cache": "status_bar",
    "_hint_to_text": "status_bar",
    "_hints_for": "status_bar",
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
    "_extract_domain": "status_bar",
    "_truncate": "status_bar",
    # overlays (widgets sub-package's overlays shim, not hermes_cli.tui.overlays)
    "HistorySearchOverlay": "overlays",
    "KeymapOverlay": "overlays",
    "TurnCandidate": "overlays",
    "TurnResultItem": "overlays",
    "_CrossSessionResult": "overlays",
    "_ModeBar": "overlays",
    "_SearchResult": "overlays",
    "_TurnEntry": "overlays",
    "_build_cross_session_label": "overlays",
    "_build_result_label": "overlays",
    "_escape_markup": "overlays",
    "_extract_snippet": "overlays",
    "_highlight_spans": "overlays",
    "_substring_search": "overlays",
    "_turn_result_label": "overlays",
    # media
    "InlineMediaWidget": "media",
    "SeekBar": "media",
    # image_bar
    "ImageBar": "image_bar",
    # _stream_effect
    "_stream_effect_cfg": "_stream_effect",
    # output_panel
    "OutputPanel": "output_panel",
    "OutputPanelScrollBadge": "output_panel",
    "ScrollState": "output_panel",
    "_clear_thinking_reserve": "output_panel",
    # fps_counter
    "FPSCounter": "fps_counter",
    # tte_widget
    "TTEWidget": "tte_widget",
    # startup_banner
    "StartupBannerWidget": "startup_banner",
    # turn_warning_banner
    "TurnWarningBanner": "turn_warning_banner",
    # nameplate
    "AssistantNameplate": "nameplate",
    "_NPChar": "nameplate",
    "_NPIdleBeat": "nameplate",
    "_NPState": "nameplate",
    "_lerp_hex": "nameplate",
    "_NP_ACTIVE_COLOR": "nameplate",
    "_NP_DECRYPT_COLOR": "nameplate",
    "_NP_DIM_COLOR": "nameplate",
    "_NP_ERROR_COLOR": "nameplate",
    "_NP_IDLE_COLOR": "nameplate",
    "_NP_POOL": "nameplate",
    # plan_panel_stub (ARC2-1)
    "plan_panel_stub": "plan_panel_stub",
}


def __getattr__(name: str) -> Any:
    submod = _LAZY_MAP.get(name)
    if submod is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib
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
    # _events constants (re-export)
    "OUTPUT_PANEL_WIDTH_READY", "STARTUP_BANNER_READY", "STARTUP_TTE_SKIP",
]
# NOTE: overlay aliases (ApprovalWidget, ClarifyWidget, MergeConfirmOverlay,
# NewSessionOverlay, SecretWidget, SudoWidget, UndoConfirmOverlay) are NOT
# included here. HYG3-16 removes the underlying re-imports from widgets/__init__.py
# and migrates consumers to import directly from hermes_cli.tui.overlays.
