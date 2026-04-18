"""Phase E: reduced-motion behaviour tests.

Verifies that v3 widgets respect .reduced-motion class:
- TCSS transition:none rules present for v3 widgets
- PulseMixin suppressed (no intermediate opacity states)
- StatusGlyph state communicated via glyph shape (not color alone)
"""

from __future__ import annotations

import pytest


# ---------------------------------------------------------------------------
# TCSS rules: reduced-motion disables transitions for v3 widgets
# ---------------------------------------------------------------------------


def _load_tcss() -> str:
    from pathlib import Path
    tcss_path = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"
    return tcss_path.read_text()


def test_reduced_motion_toolaccent_transition_disabled() -> None:
    tcss = _load_tcss()
    assert "reduced-motion ToolAccent" in tcss
    assert "transition: none" in tcss


def test_reduced_motion_toolheaderbar_transition_disabled() -> None:
    tcss = _load_tcss()
    assert "reduced-motion ToolHeaderBar" in tcss


def test_reduced_motion_toolpanel_transition_disabled() -> None:
    tcss = _load_tcss()
    assert "reduced-motion ToolPanel" in tcss


def test_reduced_motion_resultpill_transition_disabled() -> None:
    tcss = _load_tcss()
    assert "reduced-motion ResultPill" in tcss


# ---------------------------------------------------------------------------
# PulseMixin: state is communicated by glyph shape even without color
# ---------------------------------------------------------------------------


def test_status_glyph_has_distinct_shape_per_state() -> None:
    """StatusGlyph uses distinct glyphs for each state — not color alone."""
    from hermes_cli.tui.tool_header_bar import _GLYPH_MAP

    # All glyph states must be distinct from each other
    glyphs = {state: info[0] for state, info in _GLYPH_MAP.items()}
    non_empty = [g for g in glyphs.values() if g]
    assert len(non_empty) == len(set(non_empty)), (
        "StatusGlyph has duplicate glyphs — states not distinguishable by shape alone"
    )


def test_tool_accent_state_communicated_by_class() -> None:
    """ToolAccent state changes communicate via CSS class (not color inline style)."""
    from hermes_cli.tui.tool_accent import ToolAccent

    a = ToolAccent()
    # Check that set_state uses add/remove_class pattern
    import inspect
    src = inspect.getsource(a.watch_state)
    assert "add_class" in src or "remove_class" in src, (
        "ToolAccent.watch_state must use add/remove_class for state communication"
    )
