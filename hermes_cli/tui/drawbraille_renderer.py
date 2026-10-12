"""DrawbrailleRenderer — frame string → Rich Text with color, gradient, fade.  # il-glyph-exempt: pre-DSR literal

No Textual dependency. Owned by DrawbrailleOverlay at self._renderer.
Stateless w.r.t. heat/carousel — receives resolved colors + fade params.
"""
from __future__ import annotations

import math
import logging
from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text

from hermes_cli.tui.color_utils import _resolve_color, _hex_to_rgb, _hue_rotate
from hermes_cli.tui.animation import lerp_color, lerp_color_rgb, _parse_rgb, _rgb_cached

if TYPE_CHECKING:
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlayCfg

_LOG = logging.getLogger(__name__)


class DrawbrailleRenderer:
    """Braille frame → Rich Text with color, gradient, fade.  # il-glyph-exempt: pre-DSR literal

    Owned by DrawbrailleOverlay at self._renderer.
    Stateless w.r.t. heat/carousel — receives resolved colors + fade params.
    """

    def __init__(self) -> None:
        self._resolved_color: str = "#00d7ff"  # il-hex-1-exempt: CSS var fallback default
        self._resolved_color_b: str = "#8800ff"  # il-hex-1-exempt: CSS var fallback default
        self._resolved_multi_colors: list[str] = []
        self._resolved_multi_color_rgbs: list | None = None
        self._multi_color_row_buf: list[str] = []
        self._fade_step: int = 0
        self._fade_state: str = "stable"   # "in" | "out" | "stable"
        self._fade_alpha: float = 1.0

    # ── color resolution ───────────────────────────────────────────────────

    def resolve_colors(
        self,
        color: str,
        color_b: str,
        multi_color: list[str],
        app: object,
    ) -> None:
        """Refresh _resolved_color* from reactive values + CSS vars.

        Called from DrawbrailleOverlay.on_mount() and all watch_color*() watchers.
        """
        try:
            self._resolved_color = _resolve_color(color, app)
            self._resolved_color_b = _resolve_color(color_b, app)
            self._resolved_multi_colors = [
                _resolve_color(c, app) for c in multi_color
            ]
            self._resolved_multi_color_rgbs = [
                _rgb_cached(c) for c in self._resolved_multi_colors
            ]
            # SKN3-8: when multi_color shrinks to empty, drop the row-scratch
            # buffer to keep state consistent with the resolved-colours lists.
            if not self._resolved_multi_colors:
                self._multi_color_row_buf = []
        except Exception:  # il-ex-1-exempt: _LOG.debug with exc_info=True logged above
            _LOG.debug("DrawbrailleRenderer.resolve_colors failed", exc_info=True)

    # ── fade control ───────────────────────────────────────────────────────

    def start_fade_out(self, cfg: "DrawbrailleOverlayCfg") -> None:
        """Begin fade-out. Sets _fade_state='out', _fade_step=cfg.fade_out_frames."""
        self._fade_state = "out"
        self._fade_step = cfg.fade_out_frames

    def start_fade_in(self, cfg: "DrawbrailleOverlayCfg") -> None:
        """Begin fade-in. Always resets _fade_alpha=1.0 to avoid flicker."""
        self._fade_state = "in"
        self._fade_step = cfg.fade_in_frames
        self._fade_alpha = 1.0

    def cancel_fade_out(self) -> None:
        """Abort fade-out and reset to stable. Sets _fade_state='stable' and _fade_alpha=1.0."""
        self._fade_state = "stable"
        self._fade_alpha = 1.0

    def _apply_alpha(self, hex_color: str, alpha: float, fade_in: bool) -> str:
        """Dim hex_color by alpha scalar; lerp from black when fade_in=True."""
        return _apply_frame_alpha(hex_color, alpha, fade_in)

    # ── frame rendering ────────────────────────────────────────────────────

    def render_frame(
        self,
        frame_str: str,
        t: float,
        cfg: "DrawbrailleOverlayCfg | None",
        visibility_state: str,
        gradient: bool,
        hue_shift_speed: float,
    ) -> "Text | None":
        """Convert frame_str to Rich Text, applying fade and gradient.

        Returns None when fade-out reaches zero (signal to caller to call _do_hide).
        The caller must call cancel_fade_out() before this method if _waiting=True
        to prevent the None-return hide signal.
        """
        alpha, fade_in_active, hide = self.evaluate_fade(cfg, visibility_state)
        if hide:
            return None
        return self.render_resolved(frame_str, t, gradient, hue_shift_speed, alpha, fade_in_active)

    def evaluate_fade(self, cfg, visibility_state):
        """Step UI fade once and return alpha, fade-in, and hide values."""
        # Extract alpha scalar and fade_in flag; applied uniformly to all color branches.
        alpha = 1.0
        fade_in_active = False

        if self._fade_state == "out" and cfg is not None:
            self._fade_step -= 1
            if self._fade_step <= 0:
                # Signal to caller: time to _do_hide()
                return alpha, fade_in_active, True
            alpha = self._fade_step / max(cfg.fade_out_frames, 1)
            self._fade_alpha = alpha
        elif self._fade_state == "in" and self._fade_step > 0:
            fade_in_frames = cfg.fade_in_frames if cfg is not None else 3
            alpha = 1.0 - self._fade_step / max(fade_in_frames, 1)
            fade_in_active = True
            self._fade_step -= 1
            if self._fade_step <= 0:
                self._fade_state = "stable"
        elif visibility_state == "ambient" and cfg is not None:
            alpha = cfg.ambient_alpha
            self._fade_state = "stable"
        else:
            self._fade_state = "stable"

        return alpha, fade_in_active, False

    def render_resolved(self, frame_str, t, gradient, hue_shift_speed, alpha, fade_in_active):
        """Use the same row calculation as the process worker."""
        rows = resolve_frame_rows(
            frame_str, t, gradient, hue_shift_speed, alpha, fade_in_active,
            self._resolved_color, self._resolved_color_b,
            tuple(self._resolved_multi_colors),
        )
        if self._resolved_multi_colors:
            nonempty = [row for row in frame_str.split("\n") if row]
            if nonempty:
                self._multi_color_row_buf = [""] * len(nonempty[-1])
        text = rows_to_text(rows)
        if not gradient and not self._resolved_multi_colors and rows and rows[0]:
            text.style = Style(color=rows[0][0][1])
        return text

    def _render_multi_color(self, frame_str, t, hue_shift_speed, alpha=1.0, fade_in=False):
        """Preserve the synchronous renderer entry point."""
        return self.render_resolved(frame_str, t, False, hue_shift_speed, alpha, fade_in)


def resolve_frame_rows(frame_str, t, gradient, hue_shift_speed, alpha,
                       fade_in_active, color, color_b, multi_colors):
    """Resolve immutable row runs without widget state or Rich allocation."""
    rows = frame_str.split("\n")
    if multi_colors:
        stops = tuple(_rgb_cached(value) for value in multi_colors)
        if fade_in_active or alpha < 1.0:
            stops = tuple(tuple(round(ch * alpha) for ch in rgb) for rgb in stops)
        drift = math.sin(t * hue_shift_speed) * 0.25
        resolved = []
        for row in rows:
            runs = []
            inverse = 1.0 / max(len(row) - 1, 1)
            for index, char in enumerate(row):
                pos = abs((index * inverse + drift) % 2.0)
                if pos > 1.0:
                    pos = 2.0 - pos
                if len(stops) == 1:
                    foreground = "#{:02x}{:02x}{:02x}".format(*stops[0])
                else:
                    segment = pos * (len(stops) - 1)
                    offset = min(int(segment), len(stops) - 2)
                    foreground = lerp_color_rgb(stops[offset], stops[offset + 1], segment - offset)
                if runs and runs[-1][1] == foreground:
                    runs[-1] = (runs[-1][0] + char, foreground)
                else:
                    runs.append((char, foreground))
            resolved.append(tuple(runs))
        return tuple(resolved)
    delta = (t * hue_shift_speed * 0.05) % 1.0 if hue_shift_speed > 0 else 0.0
    first, last = (_apply_frame_alpha(color, alpha, fade_in_active),
                   _apply_frame_alpha(color_b, alpha, fade_in_active))
    if delta:
        first, last = _hue_rotate(first, delta), _hue_rotate(last, delta)
    rgb_a, rgb_b = _rgb_cached(first), _rgb_cached(last)
    return tuple(((row, lerp_color_rgb(rgb_a, rgb_b, index / max(len(rows), 1))
                   if gradient else first),) if row else ()
                 for index, row in enumerate(rows))


def rows_to_text(rows):
    """Build one UI-owned Text from validated rows; no frame calculations."""
    from rich.text import Span
    pieces = []
    spans = []
    styles = {}
    offset = 0
    for index, row in enumerate(rows):
        if index:
            pieces.append("\n")
            offset += 1
        for text, foreground in row:
            pieces.append(text)
            end = offset + len(text)
            style = styles.get(foreground)
            if style is None:
                style = styles[foreground] = Style(color=foreground)
            spans.append(Span(offset, end, style))
            offset = end
    return Text("".join(pieces), spans=spans)


def compact_palette_rows(rows):
    """Change run rows to palette rows; structure only, no color calculation."""
    shared = {}
    result = []
    for row in rows:
        if not row:
            result.append(())
            continue
        if len(row) == 1:
            foregrounds = (row[0][1],)
        else:
            foregrounds = tuple(foreground for text, foreground in row for _ in text)
        # Equal color sequences share one object; pickle keeps that sharing.
        foregrounds = shared.setdefault(foregrounds, foregrounds)
        result.append(("".join(text for text, _ in row), foregrounds))
    return tuple(result)


def _palette_runs(foregrounds, length):
    """Return (start, end, foreground) for each maximal run of equal foregrounds."""
    if len(foregrounds) == 1:
        return ((0, length, foregrounds[0]),)
    runs = []
    start = 0
    for index in range(1, length):
        if foregrounds[index] != foregrounds[start]:
            runs.append((start, index, foregrounds[start]))
            start = index
    runs.append((start, length, foregrounds[start]))
    return tuple(runs)


def expand_palette_rows(palette_rows):
    """Change palette rows to run rows; structure only, no color calculation."""
    return tuple(
        tuple((row[0][start:end], foreground)
              for start, end, foreground in _palette_runs(row[1], len(row[0]))) if row else ()
        for row in palette_rows)


def build_palette_strips(palette_rows, base_style=None):
    """Build one Strip per validated palette row; reads no widget or skin state."""
    # The worker process imports this module and does not need Textual.
    from rich.segment import Segment
    from textual.strip import Strip
    styles = {}
    bounds = {}
    strips = []
    for row in palette_rows:
        if not row:
            strips.append(Strip([], 0))
            continue
        text, foregrounds = row
        # Rows of equal length that share one foregrounds object share its runs.
        key = (id(foregrounds), len(text))
        runs = bounds.get(key)
        if runs is None:
            runs = []
            for start, end, foreground in _palette_runs(foregrounds, len(text)):
                style = styles.get(foreground)
                if style is None:
                    style = Style(color=foreground)
                    if base_style is not None:
                        style = base_style + style
                    styles[foreground] = style
                runs.append((start, end, style))
            bounds[key] = runs
        strips.append(Strip([Segment(text[start:end], style) for start, end, style in runs], len(text)))
    return tuple(strips)


def _apply_frame_alpha(color, alpha, fade_in):
    """Own the shared fade color calculation for synchronous and worker paths."""
    if alpha >= 1.0:
        return color
    if fade_in:
        return lerp_color("#000000", color, alpha)  # il-hex-1-exempt: fade starts at black
    return "#{:02x}{:02x}{:02x}".format(*(round(ch * alpha) for ch in _hex_to_rgb(color)))
