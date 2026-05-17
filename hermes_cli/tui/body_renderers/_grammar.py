"""Shared visual grammar for all body renderers — glyphs, colors, header/gutter builders."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Final

from rich.style import Style
from rich.text import Text

from hermes_cli.tui.tool_panel.density import DensityTier

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Glyphs
# ---------------------------------------------------------------------------

from hermes_cli.tui.constants import GLYPH_ERR as GLYPH_ERROR    # back-compat alias
from hermes_cli.tui.constants import GLYPH_WARN as GLYPH_WARNING  # back-compat alias
from hermes_cli.tui.constants import GLYPH_EXPAND as GLYPH_HEADER # back-compat alias

GLYPH_GUTTER        = "│"
GLYPH_GUTTER_FOCUSED = "┃"   # GV: focused/active gutter bar (bold box)
GLYPH_META_SEP = "·"
GLYPH_RULE     = "──"
GLYPH_ELLIPSIS = "…"

FOCUS_PREFIX             = "›"    # FS-1: single-cell focus glyph before category chip
WRAP_CONTINUATION        = "↵"    # concept v3.6 §truncation; emission deferred until column-width plumbing lands
GLYPH_GUTTER_GROUP       = "┊"    # group container left bar
GLYPH_GUTTER_CHILD_DIFF  = "╰─"   # child diff lead-in
GLYPH_GUTTER_CHILD_PLAIN = "    " # child / default 4-cell pad
GLYPH_CHIP_OPEN          = "["    # chip key bracket open
GLYPH_CHIP_CLOSE         = "]"    # chip key bracket close
# GLYPH_WARNING and GLYPH_ERROR are imported from constants above (back-compat aliases)
GLYPH_NO_DATA            = "—"    # U+2014 em-dash: no-data-yet placeholder (not truncation)

GUTTER_LINE_NUM_WIDTH = 6
GUTTER_SIGN_WIDTH     = 2

_FOCUS_PREFIX_ASCII = ">"   # FS-1 ASCII fallback for FOCUS_PREFIX

_ERROR_FG_FALLBACK: str = "#E06C75"  # il-hex-1-exempt: module-level fallback constant; used when SkinColors is None

_ASCII_GLYPHS: dict[str, str] = {
    "▸": ">",
    "│": "|",
    "·": "-",
    "──": "--",
    "…": "...",
    # CU-2: gutter glyphs added by GV-1
    "┃": "|",
    "┊": ":",
    "╰─": "\\-",
    # SCT-1: warning glyph
    "⚠": "!",
    # STALL-ESC-1: error glyph
    "✗": "x",   # U+2717 canonical error
}


def glyph(g: str) -> str:
    """Return ASCII fallback when accessibility_mode() is on."""
    from hermes_cli.tui.constants import accessibility_mode
    return _ASCII_GLYPHS[g] if accessibility_mode() and g in _ASCII_GLYPHS else g


def chip(key: str, label: str, *, bracketed: bool = True) -> "Text":
    """Render a `[key] label` chip. Bracket pair and dim/bold styling are vocabulary."""
    out = Text()
    if bracketed:
        out.append(GLYPH_CHIP_OPEN, style="dim")
        out.append(key, style="bold")
        out.append(GLYPH_CHIP_CLOSE, style="dim")
    else:
        out.append(key, style="bold")
    out.append(f" {label}", style="dim")
    return out


# ---------------------------------------------------------------------------
# Tier keys — canonical set for tool-tier-{k}-accent skin vars
# ---------------------------------------------------------------------------

TIER_KEYS: Final[frozenset[str]] = frozenset({"file", "exec", "query", "agent"})

_TIER_ACCENTS_EMPTY: MappingProxyType[str, str] = MappingProxyType({})

# FS-2: canonical tier→gutter glyph map (same shape under focus — only tint changes)
def _build_tier_gutter_glyphs() -> "MappingProxyType[Any, str]":
    return MappingProxyType({
        DensityTier.HERO:    "│",     # boxed surround; outer frame rendered separately
        DensityTier.DEFAULT: f"{GLYPH_HEADER} │",
        DensityTier.COMPACT: GLYPH_HEADER,
        DensityTier.TRACE:   "·",
    })

# Lazily populated on first use — avoids import-time circular dep.
_TIER_GUTTER_GLYPHS_CACHE: "MappingProxyType[Any, str] | None" = None

def get_tier_gutter_glyphs() -> "MappingProxyType[Any, str]":
    """Return tier→gutter-glyph map (FS-2). Cached after first call."""
    global _TIER_GUTTER_GLYPHS_CACHE
    if _TIER_GUTTER_GLYPHS_CACHE is None:
        _TIER_GUTTER_GLYPHS_CACHE = _build_tier_gutter_glyphs()
    return _TIER_GUTTER_GLYPHS_CACHE

# ---------------------------------------------------------------------------
# SkinColors — resolved at widget-mount time, passed into builders
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SkinColors:
    accent:        str  # il-hex-1-exempt: field type annotation example, not a literal
    muted:         str  # hex text-muted
    success:       str  # hex success fg
    error:         str  # hex error fg
    warning:       str  # hex warning fg
    info:          str  # hex info fg (distinct from accent)
    icon_dim:      str  # spinner low-end / dimmed tool icon
    separator_dim: str  # header tail separators (chevron slot, meta sep)
    diff_add_bg:   str  # low-saturation add background
    diff_del_bg:   str  # low-saturation del background
    syntax_theme:  str  # pygments theme name
    syntax_scheme: str  # SYNTAX_SCHEMES key (logical token palette)
    # SC-1: dim variants for exit-code ok, remediation hints
    error_dim:          str = "#8B2020"   # il-hex-1-exempt: SkinColors field default; mirrors $error-dim token
    success_dim:        str = "#1E5C1E"   # il-hex-1-exempt: SkinColors field default; mirrors $success-dim token
    warning_dim:        str = "#5C4A00"   # il-hex-1-exempt: SkinColors field default; mirrors $warning-dim token
    # SC-3: double-dim muted for parse-failure / chevron / meta contexts
    text_muted_dim:     str = "#3A3A3A"   # il-hex-1-exempt: SkinColors field default; mirrors $text-muted-dim token
    # SC-4: independently-themable gutter for focused ToolPanel
    tool_header_gutter: str = "#00bcd4"   # il-hex-1-exempt: SkinColors field default; mirrors $tool-header-gutter-color token
    # PG-4: group terminal state glyphs
    group_done:      str = "✓"
    group_partial:   str = "~"
    group_error:     str = "✗"
    group_cancelled: str = "-"
    # SC-2: per-tier completion icon accents — immutable mapping, excluded from hash/compare
    tier_accents: MappingProxyType = field(
        default_factory=lambda: _TIER_ACCENTS_EMPTY,
        hash=False,
        compare=False,
        repr=False,
    )

    @classmethod
    def _fallback(cls) -> "SkinColors":
        """Single-source hex defaults used when no app/CSS is available. DA-D: replaces default()."""
        _accent = "#0178D4"  # il-hex-1-exempt: canonical fallback palette — single source of truth
        return cls(
            accent=_accent,
            muted="#888888",          # il-hex-1-exempt: canonical fallback palette
            success="#4CAF50",        # il-hex-1-exempt: canonical fallback palette
            error="#E06C75",          # il-hex-1-exempt: canonical fallback palette
            warning="#FEA62B",        # il-hex-1-exempt: canonical fallback palette
            info="#58A6FF",           # il-hex-1-exempt: canonical fallback palette
            icon_dim="#6e6e6e",       # il-hex-1-exempt: canonical fallback palette
            separator_dim="#555555",  # il-hex-1-exempt: canonical fallback palette; visible mid-gray
            diff_add_bg="#1a3a1a",    # il-hex-1-exempt: canonical fallback palette; aligned with diff-add-bg component var default
            diff_del_bg="#3a1a1a",    # il-hex-1-exempt: canonical fallback palette; aligned with diff-del-bg component var default
            syntax_theme="ansi_dark",
            syntax_scheme="hermes",
        )

    @classmethod
    def from_app(cls, app) -> "SkinColors":
        """Resolve skin vars at mount time. Falls back to defaults when unresolved."""
        if app is None:
            return cls._fallback()
        try:
            css_vars: dict[str, str] = app.get_css_variables()
            if not isinstance(css_vars, dict):
                return cls._fallback()
        except Exception:
            _log.debug("SkinColors.from_app: get_css_variables failed", exc_info=True)
            return cls._fallback()
        d = cls._fallback()

        _hex_re = __import__("re").compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
        _NON_HEX_KEYS = {"syntax-theme", "syntax-scheme"}

        def _get(key: str, fallback: str) -> str:
            v = css_vars.get(key, "").strip()
            if not v:
                return fallback
            if key in _NON_HEX_KEYS or fallback == "ansi_dark":
                return v
            if _hex_re.match(v):
                return v
            # STR3-8: surface silent fallback so skin-author typos are debuggable.
            _log.debug("SkinColors: rejected non-hex value for %s: %r", key, v)
            return fallback

        accent = _get("primary", d.accent)
        # SC-4: gutter fallback chain: tool-header-gutter-color → accent-interactive → hex default
        _ai = css_vars.get("accent-interactive", "").strip()
        _gutter_fb = _ai if _hex_re.match(_ai) else d.tool_header_gutter
        return cls(
            accent=accent,
            muted=_get("text-muted",      d.muted),
            success=_get("success",       d.success),
            error=_get("error",           d.error),
            warning=_get("warning",       d.warning),
            info=_get("info",             d.info),
            icon_dim=_get("icon-dim",           d.icon_dim),
            separator_dim=_get("separator-dim", d.separator_dim),
            diff_add_bg=_get("diff-add-bg", d.diff_add_bg),
            diff_del_bg=_get("diff-del-bg", d.diff_del_bg),
            syntax_theme=_get("syntax-theme",   d.syntax_theme),
            syntax_scheme=_get("syntax-scheme", d.syntax_scheme),
            # SC-1 dim variants
            error_dim=_get("error-dim",         d.error_dim),
            success_dim=_get("success-dim",     d.success_dim),
            warning_dim=_get("warning-dim",     d.warning_dim),
            # SC-3 double-dim muted
            text_muted_dim=_get("text-muted-dim", d.text_muted_dim),
            # SC-4 gutter
            tool_header_gutter=_get("tool-header-gutter-color", _gutter_fb),
            # SC-2 tier accents — TIER_KEYS (file/exec/query/agent)
            tier_accents=MappingProxyType({
                k: _get(f"tool-tier-{k}-accent", accent)
                for k in TIER_KEYS
            }),
        )

    def resolve_syntax_palette(
        self, overrides: "dict[str, str] | None" = None
    ) -> "dict[str, str]":
        """Return SYNTAX_SCHEMES[self.syntax_scheme] merged with optional overrides.

        Unknown scheme → empty dict (caller falls back). Returned dict is a
        fresh copy; mutating it does not affect SYNTAX_SCHEMES.
        """
        from hermes_cli.skin_engine import SYNTAX_SCHEMES
        base = dict(SYNTAX_SCHEMES.get(self.syntax_scheme, {}))
        if overrides:
            base.update({k: v for k, v in overrides.items() if isinstance(v, str)})
        return base


# ---------------------------------------------------------------------------
# Header / gutter / rule builders
# ---------------------------------------------------------------------------

def build_path_header(
    path: str,
    *,
    right_meta: "str | Text" = "",
    colors: "SkinColors | None" = None,
) -> "object":
    """Render '▸ path/to/file.py  · N' with accent ▸, bold path, dim meta."""
    d = SkinColors._fallback()
    accent = colors.accent if colors else d.accent
    muted  = colors.muted  if colors else d.muted

    t = Text()
    t.append(glyph("▸") + " ", style=Style(color=accent))
    t.append(path, style=Style(bold=True))
    if right_meta:
        t.append(f"  {glyph('·')} ", style=Style(color=muted))
        if isinstance(right_meta, str):
            t.append(right_meta, style=Style(color=muted))
        else:
            t.append_text(right_meta)
    return t


def build_gutter_line_num(line_num: int, *, colors: "SkinColors | None" = None) -> "object":
    """Render `    42 │ ` right-padded to 6 chars + gutter glyph."""
    muted = colors.muted if colors else SkinColors._fallback().muted

    t = Text()
    t.append(f"{line_num:>{GUTTER_LINE_NUM_WIDTH}}", style=Style(color=muted))
    t.append(f" {glyph('│')} ", style=Style(color=muted))
    return t


def build_rule(label: str = "", *, colors: "SkinColors | None" = None) -> "object":
    """Render '── label ──' as a dim horizontal rule; empty label → just '──'."""
    muted = colors.muted if colors else SkinColors._fallback().muted

    t = Text(style=Style(color=muted))
    t.append(glyph("──"))
    if label:
        t.append(f" {label} ")
        t.append(glyph("──"))
    return t


def truncation_footer(
    *,
    hidden_n: int,
    unit: str = "lines",
    action: str | None = "expand",
    colors: "SkinColors | None" = None,
) -> "object":
    """'── 47 lines hidden · expand ──' — single wording, dim muted."""
    if action:
        label = f"{hidden_n} {unit} hidden {glyph('·')} {action}"
    else:
        label = f"{hidden_n} {unit} hidden"
    return build_rule(label, colors=colors)


def diff_gutter(sign: str, *, colors: SkinColors) -> Text:
    """Return a fixed-width non-copyable diff gutter."""
    if sign not in ("+", "-", " "):
        raise ValueError(f"diff_gutter: sign must be '+', '-', or ' ', got {sign!r}")
    color = {"+": colors.success, "-": colors.error, " ": colors.muted}[sign]
    t = Text()
    t.append(sign + " ", style=Style(color=color, meta={"copyable": False}))
    return t


from textual.widgets import Static

# ---------------------------------------------------------------------------
# build_parse_failure — body for parse-error states
# ---------------------------------------------------------------------------

def build_parse_failure(
    text: str,
    err: Exception,
    *,
    colors: "SkinColors | None" = None,
) -> "object":
    """Return a Rich Text renderable for a parse-failure body."""
    error_color = (colors.error if colors else None) or _ERROR_FG_FALLBACK
    t = Text()
    for line in text.splitlines():
        t.append(line, style=Style(dim=True))
        t.append("\n")
    t.append(f"Parse error: {err}", style=Style(color=error_color))
    return t


def user_forced_caption(kind: "object") -> Text:
    """'  rendering as JSON (manual override — press t to cycle)' dim italic."""
    from hermes_cli.tui.tool_payload import ResultKind
    kind_val = kind.value if isinstance(kind, ResultKind) else str(kind)
    return Text(
        f"  rendering as {kind_val} (manual override — press t to cycle)",
        style=f"dim italic {SkinColors._fallback().muted}",
    )
