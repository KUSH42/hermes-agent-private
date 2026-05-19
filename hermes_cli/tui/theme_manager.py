"""ThemeManager — centralised skin loader with Component Parts support.

Extends the flat ``skin_loader`` contract with:

1.  **Component Variable Layer** — a ``component_vars`` section in skin
    JSON/YAML maps logical UI-part names (e.g. ``cursor-color``,
    ``cursor-selection-bg``) to CSS color values.  These become Textual CSS
    variables consumed by ``hermes.tcss`` via ``$var-name`` references — the
    Textual Component Parts approach without any private-API hacking.

2.  **Fallback Chain** — ``load()`` accepts a list of paths.  Each is tried
    in order; the first successful load wins.  Lets users ship a personal skin
    with a bundled default as fallback::

        manager.load([Path("~/.config/hermes/my_skin.json"), BUNDLED_SKIN])

3.  **Hot Reload** — ``check_for_changes()`` polls the active skin file's
    ``mtime`` (no watchfiles dependency).  Call it from a ``set_interval``
    callback (``_tick_duration`` at 1 Hz) to auto-reload in < 2 s.

Skin file format (JSON or YAML)
--------------------------------
::

    # Standard semantic keys (existing skin_loader contract)
    fg:     "#E0E0E0"
    bg:     "#0F0F23"
    accent: "#7C3AED"

    # Raw Textual CSS variable overrides (wins on conflict)
    vars:
        primary: "#7C3AED"

    # Component-level UI-part variables  ← NEW in ThemeManager
    component_vars:
        cursor-color:        "#FFD700"    # input cursor glyph/block
        cursor-selection-bg: "#1E4080"    # text selection highlight
        cursor-placeholder:  "#666666"    # placeholder text colour

Integration with HermesApp
---------------------------
::

    def get_css_variables(self) -> dict[str, str]:
        base = super().get_css_variables()
        tm = getattr(self, "_theme_manager", None)
        return {**base, **(tm.css_variables if tm else {})}

    def apply_skin(self, skin_vars: dict | Path) -> None:
        if isinstance(skin_vars, dict):
            self._theme_manager.load_dict(skin_vars)
        else:
            self._theme_manager.load([skin_vars])
        self._theme_manager.apply()

Validation plan
---------------
Instrumentation (Textual Console)::

    TEXTUAL_LOG=1 python -m textual run --dev cli.py
    # Look for:  [THEME] loaded <path>
    # Look for:  [THEME] hot-reload triggered  (after editing skin on disk)
    # Look for:  [THEME] refresh_css failed     (bad skin — graceful)

Stress test::

    # Edit cursor-color in your skin file while the TUI is running.
    # Cursor colour must update within 2 s.  No frame drops expected:
    # refresh_css() is O(widgets) and does not remount anything.

Before/After::

    Before: cursor always renders #FFF8DC regardless of skin.
    After:  cursor respects skin component_vars.cursor-color.
            Switching between Neon/Nord/Monokai themes changes all component
            parts without any restart.
"""

from __future__ import annotations

import hashlib
import logging
import re
import sys
import threading
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TYPE_CHECKING

from textual import log

from hermes_cli.tui.skin_loader import SkinError, load_skin_full, _HEX_RE  # SKN2-17: _HEX_RE canonical def in skin_loader

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from textual.app import App


# ---------------------------------------------------------------------------
# VarSpec + migration shim (RX3 §5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VarSpec:
    """Canonical description of a component CSS variable.

    During RX3 migration, COMPONENT_VAR_DEFAULTS values may be either raw
    strings or VarSpec instances. Consumers MUST route through ``_default_of``
    to extract the hex default.
    """

    default: str
    description: str = ""
    since: str | None = None
    optional_in_skin: bool = False
    category: str = "misc"


def _default_of(x: "str | VarSpec") -> str:
    """Unwrap a COMPONENT_VAR_DEFAULTS value to its hex default.

    See RX3 spec §5.1 migration shim.
    """
    return x if isinstance(x, str) else x.default


def is_runtime_css_var(name: str) -> bool:
    """Return True if name is a runtime-only CSS variable (excluded from CSS tokenizer).

    SKN2-14: currently no runtime-only keys exist; returns False for all inputs.
    Reserved for future use if animation keys need excluding from the tokenizer.
    G-4: tool-glyph-* filter removed — no producer in the codebase writes those keys.
    """
    return False


def _defaults_as_strs() -> dict[str, str]:
    """Return COMPONENT_VAR_DEFAULTS with all values coerced to strings."""
    return {k: _default_of(v) for k, v in COMPONENT_VAR_DEFAULTS.items()}


# ---------------------------------------------------------------------------
# Validator (RX3 §8)
# ---------------------------------------------------------------------------


class SkinValidationError(ValueError):
    """Raised when a skin file fails structural or type validation."""


def _validate_hex(path: str, value: Any) -> str:
    """Accept a hex color string; raise with a helpful error path on failure."""
    if not isinstance(value, str) or not _HEX_RE.match(value):
        raise SkinValidationError(
            f"{path}: expected #RRGGBB or #RRGGBBAA hex color, got {value!r}"
        )
    # SKN2-12: warn on 8-digit hex (alpha channel) — alpha is silently stripped
    # by the drawbraille pipeline; authors likely intended a 6-digit value.
    if len(value) == 9:
        warnings.warn(
            f"{path}: 8-digit hex {value!r} has alpha channel — alpha is silently "
            f"stripped at render time; use a 6-digit hex instead.",
            UserWarning,
            stacklevel=3,
        )
    return value


# Per-key type coercion map for non-hex component vars.
# Each value is the expected constructor; validate_skin_payload uses it
# to catch type mismatches before they surface as runtime errors.
# L-5: _NON_HEX_COMPONENT_VARS is derived from this dict so the two
# structures cannot drift. Add new non-hex vars here only.
_NON_HEX_TYPES: dict[str, Callable[[Any], Any]] = {
    "thinking-hue-shift-speed": float,
    "syntax-theme": str,
    "syntax-scheme": str,
}

# Component vars whose values are non-hex string config (Pygments theme names,
# scheme keys), not colors. Skipped by hex validation. See SYN-1 / DM-E.
# L-5: derived from _NON_HEX_TYPES to ensure single source of truth.
_NON_HEX_COMPONENT_VARS: frozenset[str] = frozenset(_NON_HEX_TYPES.keys())


def validate_skin_payload(
    payload: "dict[str, Any]",
    *,
    source: str = "<skin>",
    warn_missing: bool = True,
) -> None:
    """Validate a merged skin dict against COMPONENT_VAR_DEFAULTS.

    Raises ``SkinValidationError`` on structural or hex-format errors.
    Emits ``UserWarning`` for missing/unknown component_vars keys.

    ``source`` is prepended to error paths (e.g. ``"skin_overrides"``,
    ``"skins/matrix.yaml"``) so users can locate the offending edit.
    """
    if not isinstance(payload, dict):
        raise SkinValidationError(f"{source}: top level must be a mapping")

    # TOK-11: alias deprecated spinner-shimmer-dim → shimmer-dim for old skins
    _vars = payload.get("vars", {})
    if isinstance(_vars, dict) and "spinner-shimmer-dim" in _vars and "shimmer-dim" not in _vars:
        _vars["shimmer-dim"] = _vars["spinner-shimmer-dim"]

    cv_raw = payload.get("component_vars", {})
    if isinstance(cv_raw, dict) and "spinner-shimmer-dim" in cv_raw and "shimmer-dim" not in cv_raw:
        cv_raw["shimmer-dim"] = cv_raw["spinner-shimmer-dim"]

    cv = payload.get("component_vars", {})
    if not isinstance(cv, dict):
        raise SkinValidationError(
            f"{source}.component_vars: must be a mapping, got {type(cv).__name__}"
        )
    _GLYPH_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6,8}$")  # SKN2-15: reject 3/4-char shorthand
    for name, value in cv.items():
        if name in _NON_HEX_COMPONENT_VARS:
            expected_ctor = _NON_HEX_TYPES.get(name, str)
            try:
                expected_ctor(value)
            except (ValueError, TypeError) as exc:
                raise SkinValidationError(
                    f"{source}.component_vars[{name!r}] must be coercible to"
                    f" {expected_ctor.__name__}, got {value!r}"
                ) from exc
            if expected_ctor is str and not value:
                raise SkinValidationError(
                    f"{source}.component_vars[{name!r}] must be non-empty str"
                )
            if expected_ctor is str and isinstance(value, str) and _GLYPH_HEX_RE.match(value):
                raise SkinValidationError(
                    f"{source}.component_vars[{name!r}] is a glyph key; "
                    f"got hex color {value!r} — store the Unicode character directly"
                )
            continue
        _validate_hex(f"{source}.component_vars.{name}", value)

    # vars block — also hex-valued when present
    vars_block = payload.get("vars", {})
    if not isinstance(vars_block, dict):
        raise SkinValidationError(
            f"{source}.vars: must be a mapping, got {type(vars_block).__name__}"
        )
    # SKN5-15: hex-validate values; reject $var-ref values (M-SK2-2, L-SK2-3)
    _HEX_SHAPE_RE = re.compile(r"^#[0-9a-fA-F]{3,8}$")
    for vk, vv in vars_block.items():
        if not isinstance(vv, str):
            continue
        if vv.startswith("$"):
            raise SkinValidationError(
                f"{source}.vars.{vk}: $-ref values are not supported in the vars: block "
                f"(got {vv!r}); the merged-dict resolver is single-level and would "
                f"silently fall back to a default. Use a literal hex value, or define "
                f"the cross-reference in component_vars where the resolver runs."
            )
        # Only validate strings that look like they intend to be hex
        if _HEX_SHAPE_RE.match(vv):
            try:
                _validate_hex(f"{source}.vars.{vk}", vv)
            except SkinValidationError:
                raise

    if warn_missing:
        # syntax-theme/syntax-scheme are valid keys but live outside
        # COMPONENT_VAR_DEFAULTS by design (DM-F3); count them as "known".
        known = set(COMPONENT_VAR_DEFAULTS.keys()) | _NON_HEX_COMPONENT_VARS
        present = {str(k) for k in cv.keys()}
        required = {
            k for k, v in COMPONENT_VAR_DEFAULTS.items()
            if not (isinstance(v, VarSpec) and v.optional_in_skin)
        }
        missing = required - present
        unknown = present - known
        if missing:
            warnings.warn(
                f"{source}: missing component_vars keys "
                f"(using defaults): {sorted(missing)}",
                UserWarning,
                stacklevel=2,
            )
        if unknown:
            warnings.warn(
                f"{source}: unknown component_vars keys "
                f"(ignored): {sorted(unknown)}",
                UserWarning,
                stacklevel=2,
            )


# ---------------------------------------------------------------------------
# Defaults — mirror the hardcoded values in hermes.tcss
# These ensure skin files that omit component_vars still render correctly.
# ---------------------------------------------------------------------------

COMPONENT_VAR_DEFAULTS: dict[str, str | VarSpec] = {
    # Global app background — used by HermesApp, chrome widgets, and response
    # content areas so everything renders at the same shade.  Users can override
    # in skin component_vars:  app-bg: "#0F0F0F"
    "app-bg":               "#1e1e1e",
    # HermesInput cursor glyph and block colour
    "cursor-color":         "#FFF8DC",
    # HermesInput text selection highlight
    "cursor-selection-bg":  "#3A5A8C",
    # Tools overlay row selection background (tools_overlay.py highlighted row)
    "overlay-selection-bg": "#333399",
    # HermesInput placeholder text
    "cursor-placeholder":   "#8a8a8a",
    # Ghost text color — used for inline ghost/suggestion text
    "ghost-text-color":     "#555555",
    # Chevron phase colours
    "chevron-base":         "#FFF8DC",
    "chevron-file":         "#FFBF00",
    "chevron-stream":       "#6EA8D4",
    "chevron-shell":        "#A8D46E",
    "chevron-done":         "#4CAF50",
    "chevron-error":        "#E06C75",
    "chevron-rev-search":   "#FFBF00",
    "chevron-completion":   "#5F9FD7",
    "chevron-locked":       "#666666",
    # Fuzzy match highlight in autocomplete list
    "fuzzy-match-color":    "#FFD866",
    # Status / pulse indicators
    "status-running-color": "#FFBF00",
    "status-error-color":   "#ef5350",
    "status-warn-color":    "#FFA726",
    "status-context-color": "#5f87d7",
    # Running indicator dim-color (StatusBar ● pulse trough + shimmer base)
    "running-indicator-dim-color": "#6e6e6e",
    # Running indicator hi-color (StatusBar ● active/bright phase)
    "running-indicator-hi-color":  VarSpec(default="#FFA726", optional_in_skin=True, description="Running indicator bright phase color", category="status"),
    # FPS HUD background
    "fps-hud-bg":           VarSpec(default="#1a1a2e", optional_in_skin=True, description="FPS HUD background color", category="hud"),
    # User echo panel bullet color
    "user-echo-bullet-color": "#FFBF00",
    # Completion list empty-state background
    "completion-empty-bg":  "#2A2A2A",
    # TitledRule / PlainRule separator tones
    "rule-dim-color":       "#888888",
    "rule-bg-color":        "#1e1e1e",
    "rule-accent-color":    "#FFD700",
    "rule-streaming-color": "#5f87d7",   # footer brand glyph while agent runs
    "rule-settled-color":   "#4a7aaa",   # footer brand glyph 2 s after agent stops
    # TitledRule idle glyph — visible but dimmer than primary (#5f87d7) so
    # the pulse animation from idle→active is meaningful.
    # NOT in Textual's default theme vars; must be injected here so
    # _live_colors() get_css_variables() lookup succeeds at runtime.
    "primary-darken-3":     "#4a7aaa",
    # Brand glyph color — dedicated color for the ⟁/⚕ glyph in TitledRule.
    # Allows skins to give the brand glyph its own accent separate from
    # the title text and the idle/active pulse colors.
    "brand-glyph-color":    "#FFD700",
    # Scrollbar thumb color — ThemeManager overrides via component_vars.
    # Named "scrollbar" to match Textual's built-in CSS var.
    "scrollbar": "#5f87d7",
    # Drawbraille overlay braille canvas color (default: bright cyan)
    "drawbraille-canvas-color": "#00d7ff",
    # Animation overlay foreground; skins may override independently of $accent
    "drawbraille-fg": "#00d7ff",
    # Panel border color — used by SourcesBar and other bordered panels
    "panel-border":       VarSpec(default="#333333", optional_in_skin=True, description="Panel border color for SourcesBar and bordered panels", category="panel"),
    # Footnote superscript marker color (in _render_footnote_section)
    "footnote-ref-color": "#888888",
    # MCP tool accent — purple; reserved for future _refresh_gutter_color wiring
    "tool-mcp-accent": VarSpec(default="#9b59b6", optional_in_skin=True, description="MCP tool gutter accent color", category="tool"),
    # Vision tool accent — teal
    "tool-vision-accent": VarSpec(default="#00bcd4", optional_in_skin=True, description="Vision tool gutter accent color", category="tool"),
    # APV-DM-2: denied tool call marker foreground color
    "tool-denied-fg": VarSpec(default="#ff6b6b", optional_in_skin=True, description="Denied tool call marker foreground color", category="tool"),
    # Diff background colors — used by ToolBlock._diff_bg_colors() and DiffRenderer
    "diff-add-bg": "#1a3a1a",
    "diff-del-bg": "#3a1a1a",
    # Body renderer grammar vars — info color (distinct from $primary accent)
    "info": "#58A6FF",
    # syntax-theme is a pygments theme name (not hex) — tracked only in hermes.tcss + skins
    # Citation chip colors — used by SourcesBar
    "cite-chip-bg": VarSpec(default="#1a2030", optional_in_skin=True, description="Citation chip background color", category="chip"),
    "cite-chip-fg": VarSpec(default="#8899bb", optional_in_skin=True, description="Citation chip foreground color", category="chip"),
    # Browse mode visual markers — pip/badge colors per anchor type
    "browse-turn":     VarSpec(default="#d4a017", optional_in_skin=True, description="Browse mode turn anchor color", category="browse"),
    "browse-code":     VarSpec(default="#4caf50", optional_in_skin=True, description="Browse mode code anchor color", category="browse"),
    "browse-tool":     VarSpec(default="#2196f3", optional_in_skin=True, description="Browse mode tool anchor color", category="browse"),
    "browse-diff":     VarSpec(default="#e040fb", optional_in_skin=True, description="Browse mode diff anchor color", category="browse"),
    "browse-media":    VarSpec(default="#00bcd4", optional_in_skin=True, description="Browse mode media anchor color", category="browse"),
    "browse-subagent": VarSpec(default="#9c27b0", optional_in_skin=True, description="Browse mode subagent anchor color", category="browse"),
    # AssistantNameplate animation colors
    "nameplate-idle-color":    "#888888",
    "nameplate-active-color":  "#7b68ee",
    "nameplate-decrypt-color": "#00ff41",
    # TOK-11: unified dim token; old names kept as deprecated aliases
    "shimmer-dim": VarSpec(default="#555555", optional_in_skin=True, description="Unified shimmer dim color (TOK-11)", category="animation"),
    # Spinner shimmer colors — F1: skinnable so light-bg skins stay readable
    "spinner-shimmer-dim":  VarSpec(default="#555555", optional_in_skin=True, description="Spinner shimmer dim color (DEPRECATED: use shimmer-dim)", category="animation"),
    "spinner-shimmer-peak": "#d8d8d8",
    # ThinkingWidget braille-surface gradient colors
    "thinking-spinner-dim":  VarSpec(default="#4a4a4a", optional_in_skin=True, description="ThinkingWidget braille dim color", category="animation"),
    "thinking-spinner-peak": "#d8d8d8",
    "thinking-chroma-a":     "#7b68ee",
    "thinking-chroma-b":     "#00bcd4",
    "thinking-hue-shift-speed": "0.15",
    # Second accent color — used for interactive key badges in HintBar
    "accent-interactive":   "#00bcd4",
    # PlanPanel foreground tokens — SK-2: expose as skinnable vars
    "plan-now-fg":    "#ffb454",
    "plan-pending-fg": "#888888",
    # PlanPanel (R1) colors moved to widget-scoped DEFAULT_CSS (TOK-10)
    # Pane layout border colors — used by PaneContainer in v2 layout
    "pane-border":          VarSpec(default="#333333", optional_in_skin=True, description="Pane layout border color", category="panel"),
    "pane-border-focused":  VarSpec(default="#5f87d7", optional_in_skin=True, description="Pane layout focused border color", category="panel"),
    "pane-title-fg":        "#888888",
    "pane-divider":         "#2a2a2a",
    # Neutral-category tool accent — unknown-category tools get grey gutter accent
    "tool-unknown-accent":  VarSpec(default="#888888", optional_in_skin=True, description="Unknown/neutral category tool gutter accent color", category="tool"),
    # v4 error-kind classification colors (tool_result_parse._ERROR_DISPLAY)
    "error-timeout":        "#f59e0b",
    "error-critical":       "#ef4444",
    "error-auth":           "#eab308",
    "error-network":        "#f97316",
    # SC-1: dim variants for exit-code ok, accessible markers, remediation hints
    "error-dim":    VarSpec(default="#8B2020", optional_in_skin=True, description="Desaturated dim red for error states", category="status"),
    "success-dim":  VarSpec(default="#1E5C1E", optional_in_skin=True, description="Desaturated dim green for success states", category="status"),
    "warning-dim":  VarSpec(default="#5C4A00", optional_in_skin=True, description="Desaturated dim yellow for warning states", category="status"),
    # SC-3: double-dim muted for parse-failure / meta-separator contexts
    "text-muted-dim": VarSpec(default="#3A3A3A", optional_in_skin=True, description="Double-dim muted text for meta-separator contexts", category="status"),
    # SC-4: independently-themable focused-tool-block gutter (default = $accent-interactive)
    "tool-header-gutter-color": VarSpec(default="#00bcd4", optional_in_skin=True, description="Focused tool block header gutter color", category="tool"),
    # TOK-1: canonical tier accent tokens — DA-D adds exec/query (previously undeclared)
    "tool-tier-file-accent":     VarSpec(default="#4DB6AC", optional_in_skin=True, description="File-type tier tool accent color", category="tool"),
    "tool-tier-agent-accent":    VarSpec(default="#CE93D8", optional_in_skin=True, description="Agent/reasoning/sub-agent tier tool accent color", category="tool"),
    # DA-D: exec/query tier accents — previously consumed via css_vars.get() with no declaration
    "tool-tier-exec-accent":     VarSpec(default="#81C784", optional_in_skin=True, description="Exec/shell-type tier tool accent color", category="tool"),
    "tool-tier-query-accent":    VarSpec(default="#64B5F6", optional_in_skin=True, description="Query/browse-type tier tool accent color", category="tool"),
    # DA-D: icon/separator dim tokens — previously consumed in SkinColors.from_app() with no declaration
    "icon-dim":                  VarSpec(default="#6e6e6e", optional_in_skin=True, description="Spinner low-end / dimmed tool icon color", category="tool"),
    "separator-dim":             VarSpec(default="#555555", optional_in_skin=True, description="Header tail separators (chevron slot, meta sep)", category="tool"),
    # SKN2-2: 7× deprecated tool-tier aliases — resolved to canonical tier values
    # (matches hermes.tcss DEPRECATED alias declarations L75-82)
    "tool-tier-read-accent":    "#4DB6AC",   # → tool-tier-file-accent
    "tool-tier-write-accent":   "#4DB6AC",   # → tool-tier-file-accent
    "tool-tier-search-accent":  "#64B5F6",   # → tool-tier-query-accent
    "tool-tier-shell-accent":   "#81C784",   # → tool-tier-exec-accent
    "tool-tier-browse-accent":  "#64B5F6",   # → tool-tier-query-accent
    "tool-tier-thinking-accent": "#CE93D8",  # → tool-tier-agent-accent
    "tool-tier-tooling-accent": "#CE93D8",   # → tool-tier-agent-accent
    # User message rail accent — used by UserMessagePanel border-left vkey.
    # TOK-2: #D4A017 warm gold passes WCAG AA; skins override per brand.
    "user-accent":               "#D4A017",
    # SubAgentBody left border — distinct from pane-border (#333333); brighter
    # so sub-agent nesting is visible against dark bg.
    "sub-agent-border":          "#666666",
    # Spec C SANR-3/4: SubAgentPanel body content surfaces (concept v3.8).
    "sub-agent-reasoning-text-color": VarSpec(default="#888888", optional_in_skin=True, description="SubAgent body reasoning row text colour (italic dim).", category="status"),
    "sub-agent-response-text-color":  VarSpec(default="#d8d8d8", optional_in_skin=True, description="SubAgent body response row text colour.", category="status"),
    # SKN2-2: FPS HUD foreground colors (from hermes.tcss ~L158-160)
    "fps-hud-fg":     VarSpec(default="#d8d8d8", optional_in_skin=True, description="FPS HUD primary foreground color", category="hud"),
    "fps-hud-fg-dim": VarSpec(default="#888888", optional_in_skin=True, description="FPS HUD dim foreground color", category="hud"),
    # SKN2-2: yolo mode foreground (from hermes.tcss ~L162)
    "yolo-fg":                   VarSpec(default="#000000", optional_in_skin=True, description="YOLO mode overlay foreground color", category="overlay"),
    # SKN2-2: tooltip colors (defaults match Textual dark theme $panel / $text / $panel-lighten-2)
    "tooltip-bg":     VarSpec(default="#242F38", optional_in_skin=True, description="Tooltip background color", category="tooltip"),
    "tooltip-fg":     VarSpec(default="#cccccc", optional_in_skin=True, description="Tooltip foreground text color", category="tooltip"),
    "tooltip-border": VarSpec(default="#45505A", optional_in_skin=True, description="Tooltip border color", category="tooltip"),
    # Slash-command suggestion foreground color in InputLegendBar
    "slash-cmd-color": VarSpec(
        default="#5f87d7",
        optional_in_skin=True,
        description="Slash-command suggestion foreground color in InputLegendBar",
        category="input",
    ),
    # SKN2-3: attachment chip skin tokens (from status_bar._ATTACHMENT_CSS_DEFAULTS)
    "attachment-chip-fg":           VarSpec(default="#a0a0a0", optional_in_skin=True, description="Attachment chip foreground color", category="chip"),
    "attachment-chip-bg":           VarSpec(default="#1e1e2e", optional_in_skin=True, description="Attachment chip background color", category="chip"),
    "attachment-chip-shimmer-dim":  VarSpec(default="#6e6e6e", optional_in_skin=True, description="Attachment chip shimmer dim color", category="chip"),
    "attachment-chip-shimmer-peak": VarSpec(default="#cccccc", optional_in_skin=True, description="Attachment chip shimmer peak color", category="chip"),
    "attachment-chip-remove-fg":    VarSpec(default="#ef5350", optional_in_skin=True, description="Attachment chip remove button foreground color", category="chip"),
}


def _builtin_skin_to_css(skin: "Any") -> "dict[str, str]":
    """Convert a SkinPayload to a CSS variable dict.

    Extracts ``css_vars`` from the skin object and returns it as a plain dict.
    Emits ``_log.debug`` if the result contains zero usable color keys so that
    broken or empty skins are diagnosable without a debugger.
    """
    try:
        css_vars = dict(skin.css_vars) if hasattr(skin, "css_vars") else {}
    except Exception:
        _log.debug(
            "_builtin_skin_to_css: could not read css_vars from skin %r",
            getattr(skin, "name", repr(skin)),
            exc_info=True,
        )
        css_vars = {}
    if not css_vars:
        _log.debug(
            "_builtin_skin_to_css: skin %r produced no usable color keys; CSS vars will use defaults",
            getattr(skin, "name", repr(skin)),
        )
    return css_vars


class ThemeManager:
    """Centralised theme manager with Component Parts support and hot reload.

    Parameters
    ----------
    app:
        The ``HermesApp`` instance.  Stored as a weak reference is not needed
        here — ``ThemeManager`` is owned by the app and lives and dies with it.
    """

    def __init__(self, app: "App") -> None:
        self._app = app
        # CSS vars from semantic/raw skin keys (fed to get_css_variables)
        self._css_vars: dict[str, str] = {}
        # Component-part vars (cursor-color, etc.) merged on top
        self._component_vars: dict[str, str] = _defaults_as_strs()
        # Guards both _css_vars and _component_vars against torn reads (S-1, S-9)
        self._component_vars_lock = threading.Lock()
        # Hot-reload tracking
        self._source_path: Path | None = None
        self._source_mtime_ns: int = 0
        self._source_digest: bytes = b""
        # Guards _source_path/_source_mtime_ns/_source_digest atomicity (S-6)
        self._source_lock = threading.Lock()
        self._watcher_thread: threading.Thread | None = None
        self._watcher_stop = threading.Event()
        self._watcher_interval_s: float = 1.0

    def _swap_source(
        self,
        path: "Path | None",
        mtime_ns: "int | None" = None,
        digest: "bytes | None" = None,
    ) -> None:
        """THR2-4 / S-6: atomically rebind _source_path and reset fingerprints.

        Callers on the event loop must go through this setter so the watcher
        thread never sees a path whose mtime/digest were cached against the
        previous path.  All three fields are written under ``_source_lock`` so
        the watcher cannot observe a partial triple (S-6).
        """
        with self._source_lock:
            self._source_path = path
            self._source_mtime_ns = mtime_ns if mtime_ns is not None else 0
            self._source_digest = digest if digest is not None else b""

    def _invalidate_app_css_cache(self) -> None:
        """Clear HermesApp._css_variables_cache so the next get_css_variables()
        returns a freshly merged dict.  Called from every path that mutates
        self._css_vars / self._component_vars.
        """
        app = self._app
        if app is None:
            return
        try:
            # Setting to None is the documented invalidation sentinel
            # (see app.py:2509 — `is not None` re-population guard).
            app._css_variables_cache = None
        except AttributeError:  # il-ex-1-exempt: app stub during early-construction has no slot yet — safe to skip; next get_css_variables call will populate
            pass

    # ------------------------------------------------------------------
    # Public load API
    # ------------------------------------------------------------------

    def load(self, skin: "Path | list[Path]") -> bool:
        """Load from a path or a fallback chain.

        Tries each path in order; stops at the first success. Every load
        path runs through the RX3 validator and, if merged with
        ``display.skin_overrides``, validates the merged output so typos in
        config.yaml surface loud.

        Returns ``True`` if any skin loaded successfully, ``False`` if all
        paths failed (app keeps previous skin / defaults).
        """
        paths: list[Path] = [skin] if isinstance(skin, Path) else skin
        for p in paths:
            # SKN5-13: snapshot state before loading so we can rollback on
            # validator failure mid-overrides without partial state leaking.
            with self._component_vars_lock:
                _snap_css = dict(self._css_vars)
                _snap_comp = dict(self._component_vars)
            with self._source_lock:
                _snap_source = self._source_path
                _snap_mtime = self._source_mtime_ns
                _snap_digest = self._source_digest
            try:
                self._load_path(p)
                log(f"[THEME] loaded {p}")
                try:
                    from hermes_cli.config import read_skin_overrides
                    overrides = read_skin_overrides()
                    # Validate merged (skin ⊕ overrides) — §8.4
                    # S-2: snapshot under lock before splat to avoid torn read
                    with self._component_vars_lock:
                        _base_comp = dict(self._component_vars)
                    validate_skin_payload(
                        {"component_vars": {**_base_comp,
                                            **(overrides.get("component_vars") or {})},
                         "vars": overrides.get("vars", {})},
                        source="skin_overrides",
                        warn_missing=False,
                    )
                    self._apply_overrides(overrides)
                except SkinValidationError:
                    raise  # G-6: escape the outer except Exception swallow below
                except Exception:
                    _log.debug(
                        "[THEME] skin_overrides apply failed — overrides discarded "
                        "(override keys=%s)",
                        sorted(overrides.keys()) if isinstance(overrides, dict) else "<not-dict>",
                        exc_info=True,
                    )
                if not self.apply():  # SKN6-1: push loaded skin to app on every success path
                    _log.warning("[THEME] apply() failed after load; skin loaded but CSS not refreshed")
                return True
            except (SkinError, SkinValidationError) as exc:  # il-ex-1-exempt: swallow
                _log.warning("[THEME] SKIN_LOAD_FAILED: %s: %s", p, exc)
                print(f"SKIN_LOAD_FAILED: {p}: {exc}", file=sys.stderr)
                # SKN5-13: rollback to pre-load state (H-2: both locks)
                with self._component_vars_lock:
                    self._css_vars = _snap_css
                    self._component_vars = _snap_comp
                self._swap_source(_snap_source, _snap_mtime, _snap_digest)
            except OSError as exc:  # il-ex-1-exempt: swallow
                _log.warning("[THEME] SKIN_LOAD_IO_ERROR: %s: %s", p, exc, exc_info=True)
                print(f"SKIN_LOAD_FAILED: {p}: {exc}", file=sys.stderr)
                # SKN5-13: rollback to pre-load state (H-2: both locks)
                with self._component_vars_lock:
                    self._css_vars = _snap_css
                    self._component_vars = _snap_comp
                self._swap_source(_snap_source, _snap_mtime, _snap_digest)
            except Exception as exc:
                _log.warning("[THEME] unexpected error loading %s", p, exc_info=True)
                print(f"SKIN_LOAD_FAILED: {p}: {exc}", file=sys.stderr)
                # SKN5-13: rollback to pre-load state (H-2: both locks)
                with self._component_vars_lock:
                    self._css_vars = _snap_css
                    self._component_vars = _snap_comp
                self._swap_source(_snap_source, _snap_mtime, _snap_digest)
        return False

    def load_with_fallback(
        self,
        configured: "Path | list[Path] | None" = None,
        *,
        bundled_default: "Path | None" = None,
    ) -> str:
        """3-step fallback chain per RX3 §11.4.

        Step 1: configured user skin(s). Step 2: bundled default.yaml.
        Step 3: emergency COMPONENT_VAR_DEFAULTS-only path (always succeeds).

        Returns the tag of the successful step: ``"configured"``,
        ``"default"``, or ``"emergency"``.
        """
        if configured is not None:
            try:
                ok = self.load(configured)
                if ok:
                    return "configured"
            except SkinValidationError as exc:  # il-ex-1-exempt: swallow
                log.warning(f"[THEME] SKIN_LOAD_FAILED: {exc}")
                print(f"SKIN_LOAD_FAILED: {exc}", file=sys.stderr)

        # Reset partial state before falling through
        # H-4: both dict writes inside one lock block
        with self._component_vars_lock:
            self._css_vars = {}
            self._component_vars = _defaults_as_strs()

        if bundled_default is not None and bundled_default.exists():
            try:
                self._load_path(bundled_default)
                return "default"
            except Exception as exc:
                _log.warning("[THEME] SKIN_DEFAULT_FAILED", exc_info=True)
                print(f"SKIN_DEFAULT_FAILED: {exc}", file=sys.stderr)
                # H-4: both dict writes inside one lock block
                with self._component_vars_lock:
                    self._css_vars = {}
                    self._component_vars = _defaults_as_strs()

        # Emergency: bypass YAML entirely; merge skin_overrides onto defaults
        try:
            from hermes_cli.config import read_skin_overrides
            overrides = read_skin_overrides()
            try:
                self._apply_overrides(overrides)
            except Exception:
                _log.debug(
                    "[THEME] skin_overrides apply failed in emergency fallback — overrides discarded "
                    "(override keys=%s)",
                    sorted(overrides.keys()) if isinstance(overrides, dict) else "<not-dict>",
                    exc_info=True,
                )
            # G1: emergency path bypasses apply(); invalidate cache explicitly so
            # the (rare) caller that hits the app after emergency fallback sees the
            # overrides merged in.
            self._invalidate_app_css_cache()
        except Exception:  # il-ex-1-exempt: skin_overrides unavailable during emergency fallback — use bare defaults
            pass
        # SKN5-2: emergency path calls _apply_overrides() directly without going through
        # apply(), so consumers would never be notified.  Walk them explicitly here.
        try:
            from hermes_cli.tui.services.theme import refresh_skin_consumers
            refresh_skin_consumers()
        except Exception:
            _log.warning("[THEME] refresh_skin_consumers in emergency fallback failed", exc_info=True)
        print("SKIN_EMERGENCY_FALLBACK: using COMPONENT_VAR_DEFAULTS only", file=sys.stderr)
        log.warning("[THEME] SKIN_EMERGENCY_FALLBACK")
        return "emergency"

    def load_dict(self, skin_vars: "dict[str, Any]") -> None:
        """Load a pre-built variable dict (bypasses file parsing).

        Callers that pass a ``dict`` to ``HermesApp.apply_skin()`` take this
        path.  If the dict contains a ``"component_vars"`` key it is extracted
        and applied separately; all other keys are treated as CSS variable
        overrides.
        """
        # Shallow-copy so we don't mutate the caller's dict
        d = dict(skin_vars)
        raw_component = d.pop("component_vars", {})
        # SKN2-12: validate before mutating state so type errors abort cleanly.
        # warn_missing=False: dict loads are partial previews, not full skin files.
        validate_skin_payload(
            {"component_vars": raw_component, "vars": d},
            source="<dict>",
            warn_missing=False,
        )
        updated = _defaults_as_strs()
        if isinstance(raw_component, dict):
            updated.update({str(k): str(v) for k, v in raw_component.items()})
        # H-4: both dict writes inside one lock block
        with self._component_vars_lock:
            self._css_vars = {str(k): str(v) for k, v in d.items()}
            self._component_vars = updated
        self._invalidate_app_css_cache()  # G1
        self.stop_hot_reload()   # dict loads cannot hot-reload; stop watcher if running
        self._swap_source(None)

    def list_skins(self) -> list[str]:
        """Return the available skin names for TUI pickers."""
        from hermes_cli.skin_engine import list_skins

        names: list[str] = []
        for entry in list_skins():
            name = entry.get("name") if isinstance(entry, dict) else None
            if isinstance(name, str) and name:
                names.append(name)
        return names

    def load_skin(self, name: str) -> bool:
        """Load a named skin for preview or confirmation in the TUI.

        This bridges the CLI skin registry into ThemeManager so overlays can
        work with skin names instead of only raw paths.
        """
        from hermes_cli.skin_engine import (
            _resolve_skin_path,
            load_skin_payload,
            set_active_skin,
        )

        set_active_skin(name)
        skin_path = _resolve_skin_path(name)

        if skin_path is not None:
            payload = load_skin_payload(skin_path)
            # S-10: validate bundled skin payload before mutation so $-ref component
            # vars surface as SkinValidationError rather than silently landing in
            # _component_vars and poisoning future css_variables calls.
            validate_skin_payload(
                {"component_vars": payload.component_vars, "vars": dict(payload.css_vars)},
                source=str(skin_path),
                warn_missing=False,
            )
            updated_component = _defaults_as_strs()
            updated_component.update(payload.component_vars)
            # H-4: both dict writes inside one lock block
            with self._component_vars_lock:
                self._css_vars = dict(payload.css_vars)
                self._component_vars = updated_component
            self._swap_source(skin_path)
        else:
            self._swap_source(None)

        if not self.apply():  # il-skin-1-exempt: single consumer walk here via refresh_skin_consumers() inside apply()
            _log.warning("[THEME] apply() failed in load_skin; skin loaded but CSS not refreshed")
        return True

    def apply(self) -> bool:
        """Push the loaded skin to the app via ``refresh_css()``.

        Returns True if CSS was refreshed successfully, False otherwise.
        On failure, skin consumers are NOT walked (they would see stale CSS state).

        SKN5-2: also walks all registered skin consumers so caches keyed on
        resolved skin colour are invalidated on every apply() call — covering
        normal load, hot-reload, and any future entry points that call apply()
        directly.
        """
        # G1: clear App-level merged-dict cache BEFORE refresh_css so any
        # synchronous lookup during the CSS rebuild sees a fresh merge.
        self._invalidate_app_css_cache()
        try:
            self._app.refresh_css()
        except Exception:
            _log.error("[THEME] refresh_css failed; skin loaded but CSS not applied", exc_info=True)
            return False
        try:
            from hermes_cli.tui.services.theme import refresh_skin_consumers
            refresh_skin_consumers()
        except Exception:
            _log.warning("[THEME] refresh_skin_consumers in apply() failed", exc_info=True)
        return True

    def start_hot_reload(self, poll_interval_s: float = 1.0) -> None:
        """Start background skin watcher.

        Polling the filesystem from the UI thread can stall Textual on slower
        filesystems. The watcher keeps the blocking ``stat()`` / file-read work
        off the event loop and only schedules the final ``refresh_css()`` back
        onto the app thread.
        """
        self._watcher_interval_s = max(0.1, float(poll_interval_s))
        thread = self._watcher_thread
        if thread is not None and thread.is_alive():
            return
        self._watcher_stop.clear()
        self._watcher_thread = threading.Thread(
            target=self._watch_loop,
            name="hermes-theme-watcher",
            daemon=True,
        )
        self._watcher_thread.start()

    def stop_hot_reload(self) -> None:
        """Stop background skin watcher."""
        self._watcher_stop.set()
        thread = self._watcher_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(0.2, self._watcher_interval_s + 0.1))
        self._watcher_thread = None

    # ------------------------------------------------------------------
    # Hot reload (call from set_interval at ~1 Hz)
    # ------------------------------------------------------------------

    def _is_changed(self, path: Path) -> bool:
        """Return True if `path`'s mtime/digest differ from the last seen.

        Writes `_source_mtime_ns` and `_source_digest` under `_source_lock`.
        Safe to call from `_watch_loop` (watcher thread) or the event loop
        concurrently; the lock serialises the read-modify-write of the
        fingerprint pair against `_swap_source` and `_load_path`.
        Uses nanosecond mtime for precision; falls back to sha256 when mtime
        matches (same-tick writes on slow filesystems).
        """
        stat = path.stat()
        new_mtime = stat.st_mtime_ns
        # Read snapshot under lock before any blocking I/O.
        with self._source_lock:
            cur_mtime = self._source_mtime_ns
            cur_digest = self._source_digest
        if new_mtime > cur_mtime:
            new_digest = hashlib.sha256(path.read_bytes()).digest()
            with self._source_lock:
                # Re-check: _swap_source may have raced us between stat and here.
                if new_mtime > self._source_mtime_ns:
                    self._source_mtime_ns = new_mtime
                    self._source_digest = new_digest
                    return True
                return False
        if new_mtime == cur_mtime:
            new_digest = hashlib.sha256(path.read_bytes()).digest()
            with self._source_lock:
                if (self._source_mtime_ns == new_mtime
                        and new_digest != self._source_digest):
                    self._source_digest = new_digest
                    return True
                return False
        return False

    def check_for_changes(self) -> bool:
        """Poll source mtime only (event-loop safe). Returns True if a reload was triggered.

        PRF-8: uses mtime-only check; no sha256 on the event loop when mtime is equal.
        The sha256 same-tick fallback in _is_changed is retained for _watch_loop use only.
        """
        if self._source_path is None:
            return False
        try:
            stat = self._source_path.stat()
        except OSError:  # il-ex-1-exempt: swallow
            return False
        if stat.st_mtime_ns == self._source_mtime_ns:
            return False   # mtime equal — no sha256 on the event loop
        # SKN2-16: write mtime ONLY after a successful load so a corrupt skin file
        # does not permanently silence itself until its mtime changes again.
        try:
            self._load_path(self._source_path)
            with self._source_lock:  # L-8/S-6: SKN2-16 stamp must be atomic
                self._source_mtime_ns = stat.st_mtime_ns   # stored only on success
            log(f"[THEME] hot-reload triggered: {self._source_path}")
            if not self.apply():  # SKN4-1: refresh_skin_consumers walked transitively via apply()
                _log.warning("[THEME] apply() failed after hot-reload; skin loaded but CSS not refreshed")
            return True  # load succeeded even if CSS refresh was delayed
        except Exception:
            _log.warning("[THEME] hot-reload failed", exc_info=True)
            return False

    def _watch_loop(self) -> None:
        """Background hot-reload poller.

        Does blocking filesystem work off-thread, then schedules final state
        update + ``refresh_css()`` onto Textual's event loop via
        ``call_from_thread``.
        """
        while not self._watcher_stop.wait(self._watcher_interval_s):
            with self._source_lock:
                path = self._source_path
            if path is None:
                continue
            try:
                if not self._is_changed(path):
                    continue
            except OSError:  # il-ex-1-exempt: swallow
                continue
            except Exception:
                _log.exception("[THEME] _watch_loop: unexpected error in _is_changed; continuing")
                continue
            # Double-read is safe: _apply_hot_reload_payload skips payloads whose
            # path != current _source_path (epoch check at L935). Mid-file reads
            # produce SkinError (caught at L912) since writers use atomic replace.
            try:
                css_vars, component_vars = load_skin_full(path)
            except Exception:
                _log.warning("[THEME] hot-reload failed in watcher", exc_info=True)
                continue
            try:
                # SVC5-8: use safe_call_from_thread to guard against _unmounting
                from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                _scft(
                    self._app,
                    self._apply_hot_reload_payload,
                    path,
                    css_vars,
                    component_vars,
                )
            except RuntimeError:  # il-ex-1-exempt: swallow
                return

    def _apply_hot_reload_payload(
        self,
        path: Path,
        css_vars: dict[str, str],
        component_vars: dict[str, str],
    ) -> None:
        """Apply background-loaded skin data on the app thread."""
        with self._source_lock:
            current_source = self._source_path
        if current_source != path:
            _log.debug(
                "_apply_hot_reload_payload: skipping — current_source=%r != path=%r",
                current_source, path,
            )
            return
        updated_component = _defaults_as_strs()
        updated_component.update(component_vars)
        # H-4: both dict writes inside one lock block
        with self._component_vars_lock:
            self._css_vars = css_vars
            self._component_vars = updated_component
        log(f"[THEME] hot-reload triggered: {path}")
        # SKN5-16: apply() now calls refresh_skin_consumers() internally (SKN5-2);
        # the explicit call below is removed to avoid walking consumers twice.
        if not self.apply():  # SKN4-1 covered transitively via apply() → refresh_skin_consumers()
            _log.warning("[THEME] apply() failed in _apply_hot_reload_payload; skin loaded but CSS not refreshed")

    # ------------------------------------------------------------------
    # CSS variable output (consumed by HermesApp.get_css_variables)
    # ------------------------------------------------------------------

    @property
    def css_variables(self) -> dict[str, str]:
        """Merged CSS variable dict: semantic + raw + component parts.  # il-glyph-exempt: pre-DSR literal

        Precedence (highest → lowest):
            component_vars overrides  >  skin vars  >  Textual defaults

        Values must be flat strings or scalars; nested dicts/lists/sets are not
        safe because the merge is shallow and callers could mutate shared internal
        state. If a future component var needs nested structure, wrap with
        MappingProxyType or deep-copy it here before returning.
        """
        # S-1: snapshot both dicts under the same lock so the reader cannot see
        # a _css_vars version from one write cycle and _component_vars from another.
        with self._component_vars_lock:
            css = dict(self._css_vars)
            comp = dict(self._component_vars)
        merged = {**css, **comp}
        # Exclude glyph variables: they contain Nerd Font Unicode characters that
        # Textual's CSS tokenizer cannot parse as CSS variable values.
        merged = {k: v for k, v in merged.items() if not is_runtime_css_var(k)}
        if __debug__:
            for k, v in merged.items():
                if isinstance(v, (dict, list, set, VarSpec)):
                    raise AssertionError(
                        f"ThemeManager.css_variables: non-string value for {k!r} "
                        f"({type(v).__name__}); values must be flat strings — see docstring"
                    )
        return merged

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _apply_overrides(self, overrides: "dict[str, Any]") -> None:
        """Merge skin_overrides on top of currently loaded skin vars.

        Called at the end of ``load()`` only — NOT in ``load_dict()``.
        Dict-based loads are transient live previews; running overrides there
        would overwrite the preview value immediately.
        """
        # S-9: both updates under the same lock so concurrent readers cannot
        # see new _css_vars with old _component_vars.
        with self._component_vars_lock:
            self._css_vars.update(overrides.get("vars", {}))
            self._component_vars.update(overrides.get("component_vars", {}))

    def _load_path(self, path: Path) -> None:
        # DM-H: when given a skin directory, watch <dir>/DESIGN.md only.
        # lint-report.md and tokens.dtcg.json edits do not retrigger reload.
        if path.is_dir():
            path = path / "DESIGN.md"
        # SKN4-12: read bytes once for digest; load_skin_full reads the file again
        # internally (signature unchanged for back-compat).  Two reads total vs
        # three reads pre-fix (two explicit + one in load_skin_full).
        try:
            raw_bytes = path.read_bytes()
        except OSError:  # il-ex-1-swallow: skin file missing/unreadable; empty hash is correct
            raw_bytes = b""
        css_vars, component_vars = load_skin_full(path)
        # Validate against COMPONENT_VAR_DEFAULTS — §8.1
        validate_skin_payload(
            {"component_vars": component_vars, "vars": css_vars},
            source=str(path),
        )
        updated_component = _defaults_as_strs()
        updated_component.update(component_vars)
        # H-4: both dict writes inside one lock block
        with self._component_vars_lock:
            self._css_vars = css_vars
            self._component_vars = updated_component
        # L-7/SKN3-3: compute mtime+digest first, then call _swap_source once with
        # all three args so the watcher never observes the (path, 0, b"") window.
        try:
            _mtime_ns = path.stat().st_mtime_ns
            _digest = hashlib.sha256(raw_bytes).digest() if raw_bytes else b""
        except OSError:  # il-ex-1-exempt: stat race during load — leave fingerprints at 0
            _mtime_ns = 0
            _digest = b""
        self._swap_source(path, _mtime_ns, _digest)
