"""Color resolution utilities for the drawbraille animation overlay.

No Textual dependency — only stdlib + optional rich.color.Color.
"""
from __future__ import annotations

import functools
import logging

from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS, _default_of as _default_of_var

_log = logging.getLogger(__name__)
# SKN2-5: route through _default_of so VarSpec-wrapped values unwrap correctly.
_DRAWBRAILLE_FALLBACK: str = _default_of_var(_CVARS["drawbraille-canvas-color"])


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    """'#rrggbb' → (r, g, b) integers."""  # il-glyph-exempt: pre-DSR literal
    h = h.lstrip("#")
    if len(h) == 3:
        h = h[0] * 2 + h[1] * 2 + h[2] * 2
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return r, g, b


def contrast_ratio(fg: str, bg: str) -> float:
    """WCAG relative luminance contrast ratio for two #rrggbb hex strings.

    Args:
        fg: Foreground color as '#rrggbb'.
        bg: Background color as '#rrggbb'.

    Returns:
        Contrast ratio in the range [1, 21].

    Raises:
        ValueError: If either hex string cannot be parsed by _hex_to_rgb
            (e.g. wrong length or non-hex characters).
    """
    def _lum(hex_color: str) -> float:
        r, g, b = _hex_to_rgb(hex_color)
        def _linearize(c: float) -> float:
            c /= 255.0
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)
    l1, l2 = _lum(fg), _lum(bg)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _hue_rotate(hex_color: str, delta: float) -> str:
    """Rotate the hue of '#rrggbb' by delta turns (0..1). Preserves lightness/saturation."""
    import colorsys
    try:
        r, g, b = _hex_to_rgb(hex_color)
    except Exception:  # il-ex-1-exempt: invalid hex input — return original string as-is
        return hex_color
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    h = (h + delta) % 1.0
    nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
    return "#{:02x}{:02x}{:02x}".format(
        int(nr * 255), int(ng * 255), int(nb * 255)
    )


def _lerp_hex(a: str, b: str, t: float) -> str:
    """Linear interpolate two '#rrggbb' colors. t=0→a, t=1→b. t clamped to [0,1]."""  # il-glyph-exempt: pre-DSR literal
    t = max(0.0, min(1.0, t))
    ar, ag, ab = _hex_to_rgb(a)
    br, bg, bb = _hex_to_rgb(b)
    r = round(ar + (br - ar) * t)
    g = round(ag + (bg - ag) * t)
    b_ = round(ab + (bb - ab) * t)
    return f"#{r:02x}{g:02x}{b_:02x}"


def _expand_short_hex(h: str) -> str:
    """#abc → #aabbcc."""  # il-glyph-exempt: pre-DSR literal
    h = h.lstrip("#")
    return f"#{h[0]*2}{h[1]*2}{h[2]*2}"


@functools.lru_cache(maxsize=64)
def _rich_to_hex(value: str) -> str:
    # SKN4-14: cached to avoid ~30 parses/sec at 15fps for pathological skins.
    # Cache is invalidated on skin swap via _clear_rich_to_hex_cached (SKN2-9).
    try:
        from rich.color import Color as RichColor
        triplet = RichColor.parse(value).get_truecolor()
        return f"#{triplet.red:02x}{triplet.green:02x}{triplet.blue:02x}"
    except Exception:  # il-ex-1-exempt: rich colour parse failed — fall back to default cyan
        return _DRAWBRAILLE_FALLBACK


def _clear_rich_to_hex_cached() -> None:
    """SKN2-9: invalidation hook for _rich_to_hex lru_cache on skin reload.

    Named wrapper (not a lambda) so the identity is stable for the skin consumer
    registry dedup guard. Registered via register_skin_consumer in animation.py.
    """
    _rich_to_hex.cache_clear()


def _resolve_color(value: str, app: object, dim: float = 1.0) -> str:
    """Resolve TCSS var ref, named color, or hex → '#rrggbb' string.  # il-glyph-exempt: pre-DSR literal

    'auto' maps to '$accent' (resolved via CSS vars).
    dim ∈ [0,1] multiplies each RGB channel — used for fade-out.
    """
    if value == "auto":
        value = "$accent"
    if value.startswith("$"):
        var_name = value[1:]
        try:
            css_vars: dict[str, str] = app.get_css_variables()  # type: ignore[attr-defined]
            raw = css_vars.get(var_name, "")
            # SKN3-5: accept only validated lengths (7/9).  Shorthand #RGB is
            # rejected by validation before reaching here; admitting it via a
            # dead branch masks the real failure mode.
            if raw and raw.startswith("#") and len(raw) in (7, 9):
                # SKN2-3: strip alpha channel from #RRGGBBAA — the drawbraille pipeline
                # only handles 6-digit hex; alpha is silently dropped.
                if len(raw) == 9:
                    resolved_hex = raw[:7]
                else:
                    resolved_hex = raw
            elif raw:
                if len(raw) == 4 and raw.startswith("#"):
                    _log.warning(
                        "_resolve_color: var %r returned 3-digit shorthand %r — rejected by "
                        "SKN3-5 validation; expand to 6-digit at the DESIGN.md source",
                        var_name, raw,
                    )
                    resolved_hex = _DRAWBRAILLE_FALLBACK
                    resolved_hex = _DRAWBRAILLE_FALLBACK
                else:
                    _log.debug(
                        "_resolve_color: raw value %r does not match strict hex; falling back",
                        raw,
                    )
                    resolved_hex = _rich_to_hex(raw)
            else:
                resolved_hex = _DRAWBRAILLE_FALLBACK
        except (AttributeError, KeyError):  # il-ex-1-exempt: get_css_variables() unavailable (test env / startup) — use default
            resolved_hex = _DRAWBRAILLE_FALLBACK
        except Exception:
            _log.debug("_resolve_color: unexpected error in css vars lookup", exc_info=True)
            raise
    else:
        resolved_hex = _rich_to_hex(value)

    if dim < 1.0:
        r, g, b = _hex_to_rgb(resolved_hex)
        r, g, b = int(r * dim), int(g * dim), int(b * dim)
        return f"#{r:02x}{g:02x}{b:02x}"
    return resolved_hex
