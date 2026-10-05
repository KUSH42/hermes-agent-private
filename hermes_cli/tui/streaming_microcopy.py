"""Streaming microcopy — per-category progress line for v4 §3."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

_log = logging.getLogger(__name__)

from rich.text import Text

# DA-D: body_renderers and tool_blocks imports are lazy (inside functions) to
# avoid circular imports — streaming_microcopy is imported early in the startup
# chain; top-level body_renderers/tool_blocks imports would cause circular deps.
from hermes_cli.tui.constants import GLYPH_CHEVRON
from hermes_cli.tui.stall_level import (  # re-export for callers
    StallLevel,
    STALL_SOFT_THRESHOLD_S,
    STALL_THRESHOLD_S,
    STALL_DEAD_THRESHOLD_S,
    _stall_level_for,
)

if TYPE_CHECKING:
    from hermes_cli.tui.tool_category import ToolSpec
    from hermes_cli.tui.body_renderers import SkinColors


@dataclass
class StreamingState:
    lines_received: int
    bytes_received: int
    elapsed_s: float
    last_status: str | None = None
    matches_so_far: int | None = None
    rate_bps: float | None = None  # B2: streaming rate in bytes/s


def _human_size(b: int) -> str:
    """D1: human-readable byte count with B/kB/MB suffixes."""
    if b < 1024:
        return f"{b}B"
    if b < 1_048_576:
        return f"{b / 1024:.1f}kB"
    return f"{b / 1_048_576:.1f}MB"


_kb = _human_size  # legacy alias


_thinking_shimmer_warned: bool = False

def _thinking_shimmer(
    shimmer_phase: float,
    elapsed_s: float = 0.0,
    *,
    colors: "SkinColors | None" = None,
) -> Text:
    """Animated shimmer for AGENT category microcopy."""
    from hermes_cli.tui.animation import lerp_color_rgb, _rgb_cached
    from hermes_cli.tui.body_renderers import SkinColors
    accent = colors.accent if colors is not None else SkinColors._fallback().accent
    dim    = colors.muted  if colors is not None else SkinColors._fallback().muted
    # PRF2-6: decode hex once before the loop; lerp_color_rgb avoids per-character parse
    try:
        rgb_dim = _rgb_cached(dim)
        rgb_accent = _rgb_cached(accent)
    except (ValueError, TypeError) as exc:
        global _thinking_shimmer_warned
        if not _thinking_shimmer_warned:
            _log.warning(
                "_thinking_shimmer: rgb parse failed for dim=%r accent=%r; using static fallback",
                dim, accent, exc_info=True,
            )
            _thinking_shimmer_warned = True
        result = Text(f"{GLYPH_CHEVRON} ", style="dim")
        result.append("Thinking…", style=f"bold {accent}")
        elapsed_str = f"  {int(elapsed_s)}s" if elapsed_s >= 1.0 else ""
        result.append(elapsed_str, style="dim")
        return result
    label = "Thinking…"
    phase = shimmer_phase % 2.0
    t = phase if phase <= 1.0 else 2.0 - phase
    result = Text(f"{GLYPH_CHEVRON} ", style="dim")
    for i, ch in enumerate(label):
        # STR-5: triangular wave so factor explicitly reaches 1.0 at peak
        raw = (t + i / max(len(label), 1)) * 2
        factor = raw % 2.0
        if factor > 1.0:
            factor = 2.0 - factor  # fold back → explicit 1.0 at peak
        color = lerp_color_rgb(rgb_dim, rgb_accent, factor)  # il-tok-1-exempt: resolved from SkinColors; fallbacks are documented no-app constants
        result.append(ch, style=f"bold {color}")
    elapsed_str = f"  {int(elapsed_s)}s" if elapsed_s >= 1.0 else ""
    result.append(elapsed_str, style="dim")
    return result


_GUTTER = f"{GLYPH_CHEVRON} "
_GUTTER_STYLE = "dim"  # il-tok-1-exempt: rich semantic style, not a colour token
_VALUE_STYLE = ""
_SEP_STYLE = "dim"  # il-tok-1-exempt: rich semantic style, not a colour token
_ELAPSED_STYLE = "dim"  # il-tok-1-exempt: rich semantic style, not a colour token
_ERROR_STYLE = "bold #E06C75"   # il-tok-1-exempt: DEAD-level fallback constant; matches _ERROR_FG_FALLBACK in _grammar.py
# DA-D: GLYPH_META_SEP (·) and GLYPH_WARNING/GLYPH_ERROR inlined to avoid body_renderers top-import.
# GLYPH_ERR/GLYPH_WARN imported from constants.py (already imported); GLYPH_META_SEP is "·".
from hermes_cli.tui.constants import GLYPH_ERR as _GLYPH_ERR, GLYPH_WARN as _GLYPH_WARN
_GLYPH_META_SEP = "·"
# STR5-12: cache separator glyph at module level.
# DA-D: use accessibility_mode() directly instead of body_renderers.glyph() to avoid circular.
def _glyph(g: str) -> str:
    """Accessibility-aware glyph fallback (mirrors _grammar.glyph for meta/stall glyphs)."""
    from hermes_cli.tui.constants import accessibility_mode
    _ASCII: dict[str, str] = {"·": "-", "⚠": "!", "✗": "x"}  # il-glyph-exempt: accessibility fallback table; literals are the keys being replaced
    return _ASCII.get(g, g) if accessibility_mode() and g in _ASCII else g


def _stall_style(colors=None) -> str:
    """Route STALL warning level through SkinColors.warning (L-ST4-3)."""
    from hermes_cli.tui.body_renderers import SkinColors
    warning = (colors or SkinColors._fallback()).warning
    return f"bold {warning}"

_SEP = _glyph(_GLYPH_META_SEP)


_STALL_SUFFIX: dict[StallLevel, tuple[str, str, str]] = {
    StallLevel.SOFT:   (_GLYPH_WARN, "stalled?",                     "warning"),
    StallLevel.LIKELY: (_GLYPH_WARN, "likely failed — ^C to cancel",  "warning"),
    StallLevel.DEAD:   (_GLYPH_ERR,  "no response (90s+)",            "error"),
}


def _stall_markup(stalled: bool) -> str:
    """Return Rich-markup stall suffix string (empty when not stalled).

    Keeps bool signature — thinking.py is the only caller.
    """
    if not stalled:
        return ""
    return " [bold yellow]◌[/bold yellow] [dim]stalled?[/dim]"  # il-glyph-exempt: pre-DSR literal


def _stall_text(stall_level: "StallLevel", colors: "SkinColors | None" = None) -> "Text | None":
    if stall_level == StallLevel.NONE:
        return None
    entry = _STALL_SUFFIX[stall_level]
    glyph_str = _glyph(entry[0])
    if colors is not None:
        style = f"bold {getattr(colors, entry[2])}"
    else:
        style = _ERROR_STYLE if stall_level == StallLevel.DEAD else _stall_style(colors)
    t = Text()
    t.append(f" {glyph_str} {entry[1]}", style=style)
    return t


def _trim_segments_for_width(
    segments: list[tuple[str, str]],
    elapsed_s: float,
    stall: "Text | None",
    width: int,
) -> "tuple[list[tuple[str,str]], float, Text | None]":
    """STR-7: drop low-priority segments until the microcopy fits within ``width``.

    Priority drop order: rate (last segment when 3 items) → bytes → elapsed.
    Returns (trimmed_segments, trimmed_elapsed_s, stall) tuple.
    """
    from rich.cells import cell_len

    def _measure(segs: list, elap: float, st: "Text | None") -> int:
        return cell_len(_microcopy_text(segs, elap, st).plain)

    if width <= 0 or _measure(segments, elapsed_s, stall) <= width - 2:
        return segments, elapsed_s, stall

    # Drop rate (3rd segment) first
    trimmed = list(segments)
    if len(trimmed) >= 3 and _measure(trimmed[:2], elapsed_s, stall) <= width - 2:
        return trimmed[:2], elapsed_s, stall
    trimmed = trimmed[:2]

    # Drop bytes (2nd segment)
    if len(trimmed) >= 2 and _measure(trimmed[:1], elapsed_s, stall) <= width - 2:
        return trimmed[:1], elapsed_s, stall
    trimmed = trimmed[:1]

    # Drop elapsed suffix
    if _measure(trimmed, 0.0, stall) <= width - 2:
        return trimmed, 0.0, stall

    return trimmed, 0.0, stall


def _microcopy_text(
    segments: list[tuple[str, str]],
    elapsed_s: float,
    stall: "Text | None",
) -> Text:
    t = Text()
    t.append(_GUTTER, style=_GUTTER_STYLE)
    for i, (frag, style) in enumerate(segments):
        if i > 0:
            t.append(f" {_SEP} ", style=_SEP_STYLE)
        t.append(frag, style=style)
    if stall is not None:
        t.append_text(stall)
    elif elapsed_s >= 1.0:
        # STR3-5: pin elapsed-suffix contract for non-AGENT categories.
        # STR4-14: italic-dim style subordinates elapsed visually from data
        # segments that use the same separator glyph.
        t.append(f" {_SEP} ", style=_SEP_STYLE)
        t.append(f"{int(elapsed_s)}s", style="dim italic")
    return t


def microcopy_line(
    spec: "ToolSpec",
    state: StreamingState,
    reduced_motion: bool = False,
    shimmer_phase: float = 0.0,
    stall_level: "StallLevel" = StallLevel.NONE,
    colors: "SkinColors | None" = None,
    width: int = 120,
) -> Text:
    """Return microcopy for current streaming state, or empty Text for no line.  # il-glyph-exempt: pre-DSR literal

    D2: reduced_motion=True → static text for AGENT category.
    STR-7: width parameter trims segments to fit narrow terminals.
    SCT-1: colors provides skin-aware warning style for stall indicator.
    MCC-1: all branches always return Text.
    """
    from hermes_cli.tui.tool_category import ToolCategory

    cat = spec.category
    elapsed_s = state.elapsed_s
    stall = _stall_text(stall_level, colors)

    if cat == ToolCategory.SHELL:
        segments = [
            (f"{state.lines_received} lines", _VALUE_STYLE),
            (_human_size(state.bytes_received), _VALUE_STYLE),
        ]
        if state.rate_bps is not None and state.rate_bps > 0:
            segments.append((f"{state.rate_bps / 1024:.0f} KiB/s", _VALUE_STYLE))
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)

    if cat == ToolCategory.FILE:
        if spec.primary_result in ("lines", "bytes"):
            segments = [
                (f"{state.lines_received} lines", _VALUE_STYLE),
                (_human_size(state.bytes_received), _VALUE_STYLE),
            ]
            if state.rate_bps is not None and state.rate_bps > 0:
                segments.append((f"{state.rate_bps / 1024:.0f} KiB/s", _VALUE_STYLE))
            segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
            return _microcopy_text(segs_w, elap_w, stall_w)
        else:
            segments = [(f"{state.lines_received} lines written", _VALUE_STYLE)]
            segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
            return _microcopy_text(segs_w, elap_w, stall_w)

    if cat == ToolCategory.SEARCH:
        count = (
            state.matches_so_far
            if state.matches_so_far is not None
            else state.lines_received
        )
        segments = [(f"{count} matches so far…", _VALUE_STYLE)]
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)

    if cat == ToolCategory.WEB:
        status = state.last_status or "connecting"
        segments = [
            (status, _VALUE_STYLE),
            (_human_size(state.bytes_received), _VALUE_STYLE),
        ]
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)

    if cat == ToolCategory.MCP:
        # TBV-12: omit "server" segment when parts < 3 to avoid mislabelling
        prov = spec.provenance or ""
        server = prov[4:] if prov.startswith("mcp:") else ""
        has_real_server = bool(server)
        if not server and "__" in spec.name:
            parts = spec.name.split("__")
            if len(parts) >= 3:
                server = parts[1]
                has_real_server = True
            # else: parts < 3 — no real server name available; omit server segment
        segments: list[tuple[str, object]] = [("mcp", _VALUE_STYLE)]
        if has_real_server and server:
            segments.append((f"{server} server", _VALUE_STYLE))
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)

    if cat == ToolCategory.CODE:
        # B1: match SHELL/FILE rate display for consistency
        segments = [
            (f"{state.lines_received} lines", _VALUE_STYLE),
            (_human_size(state.bytes_received), _VALUE_STYLE),
        ]
        if state.rate_bps is not None and state.rate_bps > 0:
            segments.append((f"{state.rate_bps / 1024:.0f} KiB/s", _VALUE_STYLE))
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)

    # STALL-ESC-3: skill branch MUST precede AGENT branch (skill maps to AGENT category)
    if spec.name == "skill":
        if state.bytes_received == 0:
            segments = [("loading", _VALUE_STYLE)]
        else:
            segments = [("loaded", _VALUE_STYLE)]
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)

    if cat == ToolCategory.AGENT:
        # D2: static text when reduced_motion
        if reduced_motion:
            # STR5-4: route through _trim_segments_for_width so narrow terminals don't overflow
            segments = [("thinking…", _VALUE_STYLE)]
            segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
            return _microcopy_text(segs_w, elap_w, stall_w)
        # L-ST4-8: probe shimmer width using cell_len math (not shimmer construction)
        # to avoid double construction in narrow case.
        if width is not None:
            from rich.cells import cell_len
            elapsed_chars = len(f"  {int(state.elapsed_s)}s") if state.elapsed_s >= 1.0 else 0
            shimmer_width = cell_len(f"{GLYPH_CHEVRON} Thinking…") + elapsed_chars
            if shimmer_width > width:
                segments = [("thinking…", _VALUE_STYLE)]
                segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
                return _microcopy_text(segs_w, elap_w, stall_w)
        result = _thinking_shimmer(shimmer_phase, state.elapsed_s, colors=colors)
        if stall is not None:
            result.append_text(stall)
        return result

    if cat == ToolCategory.VISION:
        segments = [("analysing image", _VALUE_STYLE)]
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)

    if cat == ToolCategory.UNKNOWN:
        segments = [(f"{state.lines_received} lines", _VALUE_STYLE)]
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)

    _log.warning(
        "microcopy_line: unhandled category %r for tool %r",
        cat,
        spec.name,
    )
    # M-ST-5: assert_exhaustive so future ToolCategory members fail loudly instead
    # of silently returning empty Text.
    from hermes_cli.tui.tool_blocks._exhaustive import assert_exhaustive  # noqa: PLC0415  # lazy: avoid circular via body_renderers chain
    assert_exhaustive(cat)  # type: ignore[arg-type]
