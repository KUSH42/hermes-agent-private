"""DrawbrailleRenderer fade/gradient/multi-color alpha tests (2026-05-16 spec).

Verifies H-1: gradient + multi-color paths respect alpha during fade-out,
fade-in, and ambient states. Also verifies L-2: hue_delta scope.

All tests construct DrawbrailleRenderer directly. No mounted DOM.
"""
from __future__ import annotations

import math
import types
from rich.text import Text
from rich.style import Style
from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cfg(fade_out: int = 3, fade_in: int = 3, ambient_alpha: float = 0.4) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        fade_out_frames=fade_out,
        fade_in_frames=fade_in,
        ambient_alpha=ambient_alpha,
    )


def _rgb_from_text(text: Text) -> tuple[int, int, int]:
    """Channel-wise max R, G, B across all styles in text (spans + base style)."""
    max_r = max_g = max_b = 0

    def _consume(style) -> None:
        nonlocal max_r, max_g, max_b
        if style is None:
            return
        if isinstance(style, str):
            try:
                style = Style.parse(style)
            except Exception:
                return
        if hasattr(style, "color") and style.color is not None:
            triplet = style.color.triplet
            if triplet is not None:
                max_r = max(max_r, triplet.red)
                max_g = max(max_g, triplet.green)
                max_b = max(max_b, triplet.blue)

    # Base style (used by single-color Text("...", style=Style(...)))
    _consume(text.style)

    # Spans (used by Text.assemble / Text.append in gradient + multi-color)
    for span in text._spans:
        _consume(span.style)

    return (max_r, max_g, max_b)


def _make_renderer(
    color: str = "#ff0000",
    color_b: str = "#0000ff",
    multi_colors: list | None = None,
) -> DrawbrailleRenderer:
    r = DrawbrailleRenderer()
    r._resolved_color = color
    r._resolved_color_b = color_b
    if multi_colors is not None:
        r._resolved_multi_colors = multi_colors
        from hermes_cli.tui.animation import _rgb_cached
        r._resolved_multi_color_rgbs = [_rgb_cached(c) for c in multi_colors]
    else:
        r._resolved_multi_colors = []
        r._resolved_multi_color_rgbs = None
    return r


# ---------------------------------------------------------------------------
# Fade-out tests
# ---------------------------------------------------------------------------

class TestFadeOutSingleColor:

    def test_fade_out_single_color_dims_each_step(self):
        """Single-color fade-out: R channel strictly decreases each step; final returns None."""
        r = _make_renderer(color="#ff0000")
        r._fade_state = "out"
        r._fade_step = 3
        cfg = _cfg(fade_out=3)
        frame = "X" * 5

        t1 = r.render_frame(frame, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        assert t1 is not None
        r1, _, _ = _rgb_from_text(t1)

        t2 = r.render_frame(frame, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        assert t2 is not None
        r2, _, _ = _rgb_from_text(t2)

        t3 = r.render_frame(frame, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        assert t3 is None, "final fade step must return None"

        assert r1 > r2 > 0, f"R channel must strictly decrease: {r1} > {r2} > 0"


class TestFadeOutGradient:

    def test_fade_out_gradient_dims_both_endpoints(self):
        """Gradient fade-out: both color endpoints dimmed at mid-fade."""
        r = _make_renderer(color="#ff0000", color_b="#0000ff")
        r._fade_state = "out"
        r._fade_step = 2  # alpha = 2/3 < 1.0
        cfg = _cfg(fade_out=3)
        # 10-row frame so lerp reaches close to blue endpoint
        frame = "\n".join(["XX"] * 10)

        text = r.render_frame(frame, 0.0, cfg, "visible", gradient=True, hue_shift_speed=0.0)
        assert text is not None

        max_r, _, max_b = _rgb_from_text(text)
        assert max_r < 255, f"red endpoint must be dimmed at mid-fade, got {max_r}"
        assert max_b < 255, f"blue endpoint must be dimmed at mid-fade, got {max_b}"
        assert max_r > 0, "red must be non-zero at alpha=2/3"
        assert max_b > 0, "blue must be non-zero at alpha=2/3"


class TestFadeOutMultiColor:

    def test_fade_out_multi_color_dims_every_stop(self):
        """Multi-color fade-out: no stop at full chroma at mid-fade."""
        r = _make_renderer(multi_colors=["#ff0000", "#00ff00", "#0000ff"])
        r._fade_state = "out"
        r._fade_step = 2  # alpha = 2/3 ≈ 0.67
        cfg = _cfg(fade_out=3)
        frame = "A" * 12

        text = r.render_frame(frame, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        assert text is not None

        max_r, max_g, max_b = _rgb_from_text(text)
        assert max_r < 255, f"red stop must be dimmed, got {max_r}"
        assert max_g < 255, f"green stop must be dimmed, got {max_g}"
        assert max_b < 255, f"blue stop must be dimmed, got {max_b}"


# ---------------------------------------------------------------------------
# Fade-in tests
# ---------------------------------------------------------------------------

class TestFadeInSingleColor:

    def test_fade_in_single_color_ramps_from_black(self):
        """Single-color fade-in: early frame dark, later frame brighter."""
        r = _make_renderer(color="#ff0000")
        r._fade_state = "in"
        cfg = _cfg(fade_in=4)
        frame = "X" * 5

        # fade_step=4: alpha = 1 - 4/4 = 0 → black
        r._fade_step = 4
        t1 = r.render_frame(frame, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        r1, _, _ = _rgb_from_text(t1)

        # fade_step=2: alpha = 1 - 2/4 = 0.5 → dim red
        r._fade_state = "in"
        r._fade_step = 2
        t2 = r.render_frame(frame, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        r2, _, _ = _rgb_from_text(t2)

        assert r2 > r1, f"R channel must increase during fade-in: {r2} > {r1}"


class TestFadeInGradient:

    def test_fade_in_gradient_ramps_both_endpoints(self):
        """Gradient fade-in: at start both endpoints near black."""
        r = _make_renderer(color="#ff0000", color_b="#0000ff")
        r._fade_state = "in"
        r._fade_step = 4  # alpha = 1 - 4/4 = 0 → black
        cfg = _cfg(fade_in=4)
        frame = "\n".join(["XX"] * 10)

        text = r.render_frame(frame, 0.0, cfg, "visible", gradient=True, hue_shift_speed=0.0)
        assert text is not None

        max_r, _, max_b = _rgb_from_text(text)
        assert max_r < 128, f"red endpoint must be near black at fade-in start, got {max_r}"
        assert max_b < 128, f"blue endpoint must be near black at fade-in start, got {max_b}"


class TestFadeInMultiColor:

    def test_fade_in_multi_color_ramps_every_stop(self):
        """Multi-color fade-in: all stops near black at fade-in start."""
        r = _make_renderer(multi_colors=["#ff0000", "#00ff00", "#0000ff"])
        r._fade_state = "in"
        r._fade_step = 4  # alpha = 0
        cfg = _cfg(fade_in=4)
        frame = "A" * 12

        text = r.render_frame(frame, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        assert text is not None

        max_r, max_g, max_b = _rgb_from_text(text)
        assert max_r < 128, f"red stop must be near black, got {max_r}"
        assert max_g < 128, f"green stop must be near black, got {max_g}"
        assert max_b < 128, f"blue stop must be near black, got {max_b}"


# ---------------------------------------------------------------------------
# Ambient tests
# ---------------------------------------------------------------------------

class TestAmbientSingleColor:

    def test_ambient_single_color_uses_ambient_alpha(self):
        """Single-color ambient: R ≈ round(255 * 0.4) = 102."""
        r = _make_renderer(color="#ff0000")
        r._fade_state = "stable"
        cfg = _cfg(ambient_alpha=0.4)
        frame = "X" * 5

        text = r.render_frame(frame, 0.0, cfg, "ambient", gradient=False, hue_shift_speed=0.0)
        assert text is not None
        max_r, _, _ = _rgb_from_text(text)
        assert abs(max_r - round(255 * 0.4)) <= 1, f"expected ~102, got {max_r}"


class TestAmbientGradient:

    def test_ambient_gradient_uses_ambient_alpha(self):
        """Gradient ambient: colors are dimmed (below 255); blue endpoint non-zero."""
        r = _make_renderer(color="#ff0000", color_b="#0000ff")
        r._fade_state = "stable"
        cfg = _cfg(ambient_alpha=0.4)
        # 10-row frame to get lerp closer to the blue endpoint
        frame = "\n".join(["XX"] * 10)

        text = r.render_frame(frame, 0.0, cfg, "ambient", gradient=True, hue_shift_speed=0.0)
        assert text is not None

        max_r, _, max_b = _rgb_from_text(text)
        # Red start (i=0, t=0.0) → full red dimmed: ~round(255 * 0.4) = 102
        assert abs(max_r - round(255 * 0.4)) <= 1, f"red endpoint ~102, got {max_r}"
        # Blue is dimmed (never 255); must be > 0 to confirm gradient reaches it
        assert max_b < 255, f"blue endpoint must be dimmed, got {max_b}"
        assert max_b > 0, "blue endpoint must be non-zero (gradient reaches it)"


class TestAmbientMultiColor:

    def test_ambient_multi_color_uses_ambient_alpha(self):
        """Multi-color ambient: each stop dimmed to ~ambient_alpha * 255."""
        r = _make_renderer(multi_colors=["#ff0000", "#00ff00", "#0000ff"])
        r._fade_state = "stable"
        cfg = _cfg(ambient_alpha=0.4)
        frame = "A" * 12

        text = r.render_frame(frame, 0.0, cfg, "ambient", gradient=False, hue_shift_speed=0.0)
        assert text is not None

        max_r, max_g, max_b = _rgb_from_text(text)
        expected = round(255 * 0.4)
        # Each stop reduced; allow ±10 for lerp blending between stops
        assert max_r < 255, f"red stop must be dimmed, got {max_r}"
        assert max_g < 255, f"green stop must be dimmed, got {max_g}"
        assert max_b < 255, f"blue stop must be dimmed, got {max_b}"
        assert max_r <= expected + 5, f"red stop should be ~{expected}, got {max_r}"
        assert max_g <= expected + 5, f"green stop should be ~{expected}, got {max_g}"
        assert max_b <= expected + 5, f"blue stop should be ~{expected}, got {max_b}"


# ---------------------------------------------------------------------------
# Stable / full-chroma guard
# ---------------------------------------------------------------------------

class TestStableFullChroma:

    def test_stable_state_full_chroma_all_modes(self):
        """Stable/visible: single, gradient, and multi-color all at full chroma."""
        cfg = _cfg()

        # Single
        r_single = _make_renderer(color="#ff0000")
        r_single._fade_state = "stable"
        t = r_single.render_frame("X" * 5, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        assert t is not None
        max_r, _, _ = _rgb_from_text(t)
        assert max_r == 255, f"single stable: expected 255, got {max_r}"

        # Gradient (10-row frame to reach blue endpoint)
        r_grad = _make_renderer(color="#ff0000", color_b="#0000ff")
        r_grad._fade_state = "stable"
        frame10 = "\n".join(["XX"] * 10)
        t = r_grad.render_frame(frame10, 0.0, cfg, "visible", gradient=True, hue_shift_speed=0.0)
        assert t is not None
        max_r2, _, _ = _rgb_from_text(t)
        assert max_r2 == 255, f"gradient stable red: expected 255, got {max_r2}"

        # Multi-color
        r_multi = _make_renderer(multi_colors=["#ff0000", "#0000ff"])
        r_multi._fade_state = "stable"
        t = r_multi.render_frame("A" * 10, 0.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        assert t is not None
        max_r3, _, max_b3 = _rgb_from_text(t)
        assert max_r3 == 255 or max_b3 == 255, \
            f"multi stable: at least one stop at full chroma, got r={max_r3} b={max_b3}"


# ---------------------------------------------------------------------------
# L-2: hue_delta scope — multi-color does NOT consume hue_delta
# ---------------------------------------------------------------------------

class TestHueDeltaScope:

    def test_hue_delta_scoped_to_single_and_gradient(self):
        """Multi-color output is identical when hue_delta differs but drift is same.

        With t=1.0 and hue_shift_speed=20π, drift=sin(20π)=0.
        With t=1.0 and hue_shift_speed=0, drift=sin(0)=0.
        Both have drift=0, so multi-color renders identically.
        But hue_delta differs: (1*20π*0.05)%1 ≈ 0.14 vs 0.
        If multi-color consumed hue_delta, outputs would differ.
        """
        r1 = _make_renderer(multi_colors=["#ff0000", "#0000ff"])
        r2 = _make_renderer(multi_colors=["#ff0000", "#0000ff"])
        r1._fade_state = r2._fade_state = "stable"

        cfg = _cfg()
        frame = "ABCDEF"

        # hue_shift_speed=0 → drift=0, hue_delta=0
        t1 = r1.render_frame(frame, 1.0, cfg, "visible", gradient=False, hue_shift_speed=0.0)
        # hue_shift_speed=20π → drift=sin(20π)=0, hue_delta=(20π*0.05)%1≈0.14
        t2 = r2.render_frame(frame, 1.0, cfg, "visible", gradient=False, hue_shift_speed=20 * math.pi)

        assert t1 is not None and t2 is not None

        # Both renders have drift=0; multi-color output must be identical
        def _spans_colors(text: Text) -> list:
            colors = []
            for span in text._spans:
                style = span.style
                if isinstance(style, str):
                    style = Style.parse(style)
                if style and style.color and style.color.triplet:
                    colors.append(style.color.triplet)
            return colors

        c1 = _spans_colors(t1)
        c2 = _spans_colors(t2)
        assert c1 == c2, \
            f"multi-color must be invariant to hue_delta (only drift matters): {c1[:3]} vs {c2[:3]}"
