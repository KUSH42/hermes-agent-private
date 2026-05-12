"""Tests for microcopy skin-palette compliance (TB-M3 / SKIN-M1).

Test layout:
    TestStreamingMicrocopyPalette  — 5 tests: _thinking_shimmer and microcopy_line
                                     honour SkinColors.accent / SkinColors.muted
    TestDriftGate                  — 3 tests: no unexempted hex literals at style
                                     call sites; il-tok-1-exempt tags are non-empty;
                                     module-level ACCENT/DIM constants removed
"""
from __future__ import annotations

import re
import types
from pathlib import Path

import pytest

from hermes_cli.tui.streaming_microcopy import (
    _thinking_shimmer,
    microcopy_line,
    StreamingState,
)
from hermes_cli.tui.tool_category import ToolCategory, ToolSpec

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_REPO = Path(__file__).parent.parent.parent  # hermes-agent root


def _stub_colors(accent: str = "#00ff99", muted: str = "#446644") -> object:
    """Return a minimal SkinColors-shaped namespace."""
    return types.SimpleNamespace(
        accent=accent,
        muted=muted,
        success="#00ff00",
        error="#E06C75",
        warning="#ffbf00",
        info="#00d7ff",
        icon_dim="#444444",
        separator_dim="#333333",
        diff_add_bg="#003300",
        diff_del_bg="#330000",
        syntax_theme="monokai",
        syntax_scheme="default",
    )


def _agent_spec() -> ToolSpec:
    return ToolSpec(
        name="think",
        category=ToolCategory.AGENT,
        primary_arg="thought",
        primary_result="done",
        streaming=False,
    )


def _state(**kwargs) -> StreamingState:
    defaults = dict(lines_received=0, bytes_received=0, elapsed_s=0.0)
    defaults.update(kwargs)
    return StreamingState(**defaults)


def _all_spans_text(rich_text) -> str:
    """Collect all style strings from a Rich Text object."""
    return " ".join(str(s._style) if hasattr(s, "_style") else str(s) for s in rich_text._spans)


def _span_styles(rich_text) -> list[str]:
    """Return list of style strings from all spans."""
    return [str(span.style) for span in rich_text._spans]


# ---------------------------------------------------------------------------
# TestStreamingMicrocopyPalette
# ---------------------------------------------------------------------------

class TestStreamingMicrocopyPalette:
    def test_thinking_shimmer_uses_skin_accent(self):
        """_thinking_shimmer output must change when colors.accent changes.

        lerp_color(dim, accent, t) produces interpolated hex values — the exact
        accent only appears at char_t=1.0, which is excluded by modulo arithmetic.
        The correct assertion is that output differs between two distinct accents.
        """
        result_a = _thinking_shimmer(0.0, 0.0, colors=_stub_colors(accent="#aabbcc"))
        result_b = _thinking_shimmer(0.0, 0.0, colors=_stub_colors(accent="#ff0000"))

        styles_a = " ".join(_span_styles(result_a))
        styles_b = " ".join(_span_styles(result_b))

        assert styles_a != styles_b, (
            "Changing colors.accent had no effect on _thinking_shimmer output "
            "(hardcoded accent still in use)"
        )

    def test_thinking_shimmer_uses_skin_muted(self):
        """_thinking_shimmer must use colors.muted as the dim endpoint.

        At shimmer_phase=1.0, t=1.0 (clamped), so char_t for i=0 is
        (1.0 + 0) % 1.0 = 0.0 → lerp(muted, accent, 0.0) = muted exactly.
        """
        muted = "#112233"
        # At t=1.0, char_t=0.0 for first character → lerp returns pure muted
        result = _thinking_shimmer(1.0, 0.0, colors=_stub_colors(muted=muted, accent="#ffffff"))
        styles_text = " ".join(_span_styles(result))
        assert muted in styles_text, (
            f"Expected muted '{muted}' in span styles; got: {styles_text}"
        )

    def test_thinking_shimmer_fallback_when_no_colors(self):
        """_thinking_shimmer must not crash and must return non-empty Text when colors=None."""
        result = _thinking_shimmer(0.5, 0.0, colors=None)
        assert result is not None
        assert len(result.plain) > 0

    def test_microcopy_line_threads_colors_to_shimmer(self):
        """microcopy_line must pass colors through to _thinking_shimmer for AGENT category.

        Verified by showing that two calls with different accents produce different output.
        """
        spec = _agent_spec()
        state = _state(elapsed_s=0.0)

        result_a = microcopy_line(
            spec=spec,
            state=state,
            reduced_motion=False,
            shimmer_phase=0.0,
            colors=_stub_colors(accent="#deadbe"),
        )
        result_b = microcopy_line(
            spec=spec,
            state=state,
            reduced_motion=False,
            shimmer_phase=0.0,
            colors=_stub_colors(accent="#001122"),
        )

        styles_a = " ".join(_span_styles(result_a))
        styles_b = " ".join(_span_styles(result_b))

        assert styles_a != styles_b, (
            "Changing colors.accent had no effect on microcopy_line output "
            "(colors not being threaded to _thinking_shimmer)"
        )

    def test_skin_reload_causes_next_tick_to_use_new_color(self):
        """Each microcopy_line call uses the colors passed at call time (per-tick resolution).

        Verified by showing that two consecutive calls with different accents
        produce different, non-overlapping outputs.
        """
        spec = _agent_spec()
        state = _state(elapsed_s=0.0)

        # Use maximally distinct accents so interpolated values don't overlap
        first_result = microcopy_line(
            spec=spec,
            state=state,
            reduced_motion=False,
            shimmer_phase=0.0,
            colors=_stub_colors(accent="#ff0000", muted="#440000"),
        )
        second_result = microcopy_line(
            spec=spec,
            state=state,
            reduced_motion=False,
            shimmer_phase=0.0,
            colors=_stub_colors(accent="#0000ff", muted="#000044"),
        )

        first_styles = " ".join(_span_styles(first_result))
        second_styles = " ".join(_span_styles(second_result))

        assert first_styles != second_styles, (
            "Consecutive microcopy_line calls with different colors produced "
            "identical output — per-call color resolution is broken"
        )


# ---------------------------------------------------------------------------
# TestDriftGate
# ---------------------------------------------------------------------------

# Regex for a bare 6-digit hex literal (with word boundaries so partial matches
# inside longer strings don't trigger false positives).
_BARE_HEX_RE = re.compile(r'"#[0-9a-fA-F]{6}"')

# Regex for style / color call contexts that should resolve via SkinColors
_STYLE_CALL_RE = re.compile(
    r'lerp_color\(|Style\(|style=|color=|fg=|bg='
)

_SWEEP_FILES = [
    _REPO / "hermes_cli" / "tui" / "streaming_microcopy.py",
    _REPO / "hermes_cli" / "tui" / "animation.py",
]


class TestDriftGate:
    def test_no_unexempted_semantic_hex_in_microcopy(self):
        """No line in the sweep files may use a bare hex literal at a style call site
        without an il-tok-1-exempt tag."""
        violations: list[str] = []
        for path in _SWEEP_FILES:
            for lineno, line in enumerate(path.read_text().splitlines(), 1):
                if _STYLE_CALL_RE.search(line) and _BARE_HEX_RE.search(line):
                    if "il-tok-1-exempt" not in line:
                        violations.append(f"{path.name}:{lineno}: {line.strip()}")
        assert not violations, (
            "Unexempted bare hex literal at style call site:\n" + "\n".join(violations)
        )

    def test_il_tok_1_exempt_tag_format_enforced(self):
        """Every il-tok-1-exempt: tag must have non-empty text after the colon."""
        violations: list[str] = []
        for path in _SWEEP_FILES:
            for lineno, line in enumerate(path.read_text().splitlines(), 1):
                if "il-tok-1-exempt" in line:
                    # Must match "il-tok-1-exempt: <non-empty reason>"
                    if not re.search(r"il-tok-1-exempt:\s*\S", line):
                        violations.append(f"{path.name}:{lineno}: {line.strip()}")
        assert not violations, (
            "Bare il-tok-1-exempt tag (no reason after colon):\n" + "\n".join(violations)
        )

    def test_streaming_microcopy_module_level_hex_removed(self):
        """Module-level ACCENT and DIM constants must be deleted from streaming_microcopy."""
        import hermes_cli.tui.streaming_microcopy as mod
        assert not hasattr(mod, "ACCENT"), (
            "streaming_microcopy.ACCENT still exists — delete the module-level constant"
        )
        assert not hasattr(mod, "DIM"), (
            "streaming_microcopy.DIM still exists — delete the module-level constant"
        )
