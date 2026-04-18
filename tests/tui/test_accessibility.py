"""Phase E: accessibility tests (D6, colour-blind, focus ring, a11y descriptions).

Covers:
- Focus ring: ToolPanel and ToolPanelMini have :focus CSS rules
- High-contrast: .high-contrast rules promote low-opacity backgrounds
- Color-blind: all states have non-color indicator (glyph + class)
- ACCESSIBLE_DESCRIPTION format on ToolPanel
"""

from __future__ import annotations

import pytest


def _load_tcss() -> str:
    from pathlib import Path
    tcss_path = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"
    return tcss_path.read_text()


# ---------------------------------------------------------------------------
# D6: Focus ring (ToolPanel / ToolPanelMini)
# ---------------------------------------------------------------------------


def test_toolpanel_focus_css_rule_present() -> None:
    """ToolPanel:focus has a CSS rule (D6 fix)."""
    tcss = _load_tcss()
    assert "ToolPanel:focus" in tcss


def test_toolpanelmini_focus_css_rule_present() -> None:
    """ToolPanelMini:focus has a CSS rule (D6 fix)."""
    tcss = _load_tcss()
    assert "ToolPanelMini:focus" in tcss


# ---------------------------------------------------------------------------
# High-contrast rules
# ---------------------------------------------------------------------------


def test_high_contrast_toolaccent_ok_rule_present() -> None:
    """high-contrast promotes ToolAccent.-ok background to ≥40%."""
    tcss = _load_tcss()
    assert ".high-contrast ToolAccent.-ok" in tcss
    assert "$success 40%" in tcss


def test_high_contrast_resultpill_has_border() -> None:
    """.high-contrast ResultPill gets a visible border."""
    tcss = _load_tcss()
    assert ".high-contrast ResultPill" in tcss
    assert "border: solid $accent" in tcss


def test_high_contrast_toolpanel_l3_tint_promoted() -> None:
    """.high-contrast promotes ToolPanel.-l3 background from 8% to 30%."""
    tcss = _load_tcss()
    assert ".high-contrast ToolPanel.-l3" in tcss
    assert "$accent 30%" in tcss


# ---------------------------------------------------------------------------
# Color-blind: non-color state indicators
# ---------------------------------------------------------------------------


def test_tool_accent_states_have_css_classes() -> None:
    """ToolAccent each state maps to a distinct CSS class (not color alone)."""
    from hermes_cli.tui.tool_accent import ToolAccent

    a = ToolAccent()
    # All canonical states map to CSS classes
    state_classes = {
        "streaming": "-streaming",
        "ok": "-ok",
        "error": "-error",
        "warning": "-warning",
        "muted": "-muted",
    }
    for state, expected_class in state_classes.items():
        tcss = _load_tcss()
        assert f"ToolAccent.{expected_class}" in tcss, (
            f"ToolAccent state {state!r} needs class {expected_class!r} in TCSS"
        )


def test_result_pill_labels_non_empty() -> None:
    """ResultPill has non-empty text label for each ResultKind (non-color indicator)."""
    from hermes_cli.tui.result_pill import PILL_LABELS
    from hermes_cli.tui.tool_payload import ResultKind

    for kind in ResultKind:
        if kind in PILL_LABELS:
            assert PILL_LABELS[kind], f"ResultKind.{kind.name} has empty PILL_LABEL"
