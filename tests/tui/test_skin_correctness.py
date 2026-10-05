"""Tests for TUI Spec 12 — Skin correctness + drift gate expansion.

SKN-1..17 tests as specified.
"""
from __future__ import annotations

import re
import warnings
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_PROJECT = Path(__file__).resolve().parents[2]
_TCSS_PATH = _PROJECT / "hermes_cli" / "tui" / "hermes.tcss"
_SKINS_DIR = _PROJECT / "hermes_cli" / "skins"
_TUI_DIR = _PROJECT / "hermes_cli" / "tui"

_SKIN_NAMES = [
    "ares", "catppuccin", "charizard", "hermes", "matrix", "mono",
    "poseidon", "sisyphus", "slate", "solarized-dark", "tokyo-night",
]


def _get_tcss() -> str:
    return _TCSS_PATH.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# TestSKN1GlyphValidation
# ---------------------------------------------------------------------------

class TestSKN1GlyphValidation:

    def test_skn1_glyph_hex_rejected(self):
        """validate_skin_payload must raise SkinValidationError when a glyph key gets a hex color."""
        from hermes_cli.tui.theme_manager import validate_skin_payload, SkinValidationError
        with pytest.raises(SkinValidationError, match="glyph key"):
            validate_skin_payload({"component_vars": {"syntax-scheme": "#9b59b6"}})

    def test_skn1_glyph_unicode_accepted(self):
        """validate_skin_payload must accept a non-hex string value for a non-hex-type key."""
        from hermes_cli.tui.theme_manager import validate_skin_payload
        # syntax-scheme is a str non-hex key; a scheme name like "hermes" must be accepted
        validate_skin_payload({"component_vars": {"syntax-scheme": "hermes"}})


# ---------------------------------------------------------------------------
# TestSKN2DeadFields
# ---------------------------------------------------------------------------

class TestSKN2DeadFields:

    def test_skn2_no_accent_var_field(self):
        """CategoryDefaults must not have accent_var, glyph_var, or result_parser fields."""
        from hermes_cli.tui.tool_category import CategoryDefaults
        instance = CategoryDefaults("F", 10)
        assert not hasattr(instance, "accent_var"), "accent_var field must be deleted"
        assert not hasattr(instance, "glyph_var"), "glyph_var field must be deleted"
        assert not hasattr(instance, "result_parser"), "result_parser field must be deleted"


# ---------------------------------------------------------------------------
# TestSKN3HardcodedHex
# ---------------------------------------------------------------------------

class TestSKN3HardcodedHex:

    def test_skn3_pane_container_no_hex(self):
        """PaneContainer.DEFAULT_CSS must not contain bare hex literals."""
        from hermes_cli.tui.widgets.pane_container import PaneContainer
        assert not re.search(r"#[0-9a-fA-F]{6}", PaneContainer.DEFAULT_CSS), (
            "PaneContainer.DEFAULT_CSS must not contain hardcoded hex colors"
        )

    def test_skn3_drift_gate_walks_py(self):
        """_scan_default_css_hex on the project tree must return no drifts after fix."""
        from hermes_cli.tui.build_skin_vars import _scan_default_css_hex
        drifts = _scan_default_css_hex(_TUI_DIR)
        assert drifts == [], f"Unexpected DEFAULT_CSS hex drifts: {drifts}"


# ---------------------------------------------------------------------------
# TestSKN4MissingKeys
# ---------------------------------------------------------------------------

class TestSKN4MissingKeys:

    _REQUIRED_KEYS = {
        "drawbraille-fg", "rule-settled-color", "rule-streaming-color",
        "sub-agent-border", "user-accent",
    }

    def _parse_component_vars(self, design_md: Path) -> set[str]:
        """Extract keys from x-hermes.component-vars in a DESIGN.md file."""
        import yaml
        text = design_md.read_text(encoding="utf-8")
        # Extract YAML front matter between --- delimiters
        parts = text.split("---", 2)
        if len(parts) < 2:
            return set()
        fm = yaml.safe_load(parts[1]) or {}
        x_hermes = fm.get("x-hermes", {}) or {}
        cv = x_hermes.get("component-vars", {}) or {}
        return set(cv.keys())

    def test_skn4_bundled_skins_no_missing_keys(self):
        """All bundled skins must define the 5 required component_vars keys."""
        missing_report = []
        for skin_name in _SKIN_NAMES:
            design = _SKINS_DIR / skin_name / "DESIGN.md"
            keys = self._parse_component_vars(design)
            missing = self._REQUIRED_KEYS - keys
            if missing:
                missing_report.append(f"{skin_name}: missing {sorted(missing)}")
        assert not missing_report, "\n".join(missing_report)

    def test_skn4_validate_no_warnings(self):
        """validate_skin_payload on fully-populated payload must emit no UserWarning."""
        from hermes_cli.tui.theme_manager import (
            validate_skin_payload, COMPONENT_VAR_DEFAULTS, _defaults_as_strs,
        )
        # Build a payload with all required keys present
        all_defaults = _defaults_as_strs()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            validate_skin_payload(
                {"component_vars": all_defaults},
                source="test",
                warn_missing=True,
            )
        user_warnings = [w for w in caught if issubclass(w.category, UserWarning)]
        assert not user_warnings, f"Unexpected warnings: {[str(w.message) for w in user_warnings]}"


# ---------------------------------------------------------------------------
# TestSKN5NameplateHintRow
# ---------------------------------------------------------------------------

class TestSKN5NameplateHintRow:

    def test_skn5_no_nameplate_hint_row_in_tcss(self):
        """#nameplate-hint-row must not appear in hermes.tcss after deletion."""
        tcss = _get_tcss()
        assert "#nameplate-hint-row" not in tcss, (
            "#nameplate-hint-row was deleted (SKN-5) but still appears in hermes.tcss"
        )


# ---------------------------------------------------------------------------
# TestSKN6CompletionFallback
# ---------------------------------------------------------------------------

class TestSKN6CompletionFallback:

    def test_skn6_empty_bg_default_matches_cvars(self):
        """The completion-empty-bg fallback must equal COMPONENT_VAR_DEFAULTS value."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS
        expected = COMPONENT_VAR_DEFAULTS["completion-empty-bg"]
        # Verify completion_list.py uses the same value by importing the constant
        from hermes_cli.tui.completion_list import _CVARS
        actual = _CVARS["completion-empty-bg"]
        assert actual == expected


# ---------------------------------------------------------------------------
# TestSKN7PythonOnlyVars
# ---------------------------------------------------------------------------

class TestSKN7PythonOnlyVars:

    def test_skn7_python_only_vars_not_in_tcss(self):
        """$completion-empty-bg and $user-echo-bullet-color must not appear in hermes.tcss."""
        tcss = _get_tcss()
        assert "$completion-empty-bg" not in tcss, (
            "$completion-empty-bg orphan TCSS declaration must be removed (SKN-7)"
        )
        assert "$user-echo-bullet-color" not in tcss, (
            "$user-echo-bullet-color orphan TCSS declaration must be removed (SKN-7)"
        )


# ---------------------------------------------------------------------------
# TestSKN8DeadSelectors
# ---------------------------------------------------------------------------

class TestSKN8DeadSelectors:

    def test_skn8_dead_selectors_removed(self):
        """The 4 confirmed dead selectors must not appear in hermes.tcss."""
        tcss = _get_tcss()
        assert ".completion--row-selected" not in tcss, (
            "Dead selector .completion--row-selected must be removed"
        )
        assert ".error-banner" not in tcss, (
            "Dead selector .error-banner must be removed"
        )
        assert ".group-hidden" not in tcss, (
            "Dead selector .group-hidden (ToolPanel.group-hidden) must be removed"
        )
        # #input-content removal: the InputSection > #input-content rule is gone
        # (InputSection itself may still have rules, just not #input-content)
        assert "InputSection > #input-content" not in tcss, (
            "Dead rule InputSection > #input-content must be removed"
        )


# ---------------------------------------------------------------------------
# TestSKN9GlyphMcpRemoved
# ---------------------------------------------------------------------------

class TestSKN9GlyphMcpRemoved:

    def test_skn9_tool_glyph_mcp_not_in_defaults(self):
        """tool-glyph-mcp must not appear in COMPONENT_VAR_DEFAULTS after SKN-9."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS
        assert "tool-glyph-mcp" not in COMPONENT_VAR_DEFAULTS, (
            "tool-glyph-mcp was removed from COMPONENT_VAR_DEFAULTS (SKN-9) but still present"
        )


# ---------------------------------------------------------------------------
# TestSKN10CategoryUnknown
# ---------------------------------------------------------------------------

class TestSKN10CategoryUnknown:

    def test_skn10_category_unknown_selector_exists(self):
        """hermes.tcss must contain a .category-unknown selector for unknown tools."""
        tcss = _get_tcss()
        assert ".category-unknown" in tcss, (
            ".category-unknown selector missing from hermes.tcss (SKN-10)"
        )


# ---------------------------------------------------------------------------
# TestSKN11ExemptionLists
# ---------------------------------------------------------------------------

class TestSKN11ExemptionLists:

    def test_skn11_exemption_lists_disjoint(self):
        """_PYTHON_ONLY_COMPONENT_VARS, _INVERSE_ALLOWLIST, _NON_HEX_COMPONENT_VARS must be pairwise disjoint."""
        from hermes_cli.tui.build_skin_vars import _PYTHON_ONLY_COMPONENT_VARS, _INVERSE_ALLOWLIST
        from hermes_cli.tui.theme_manager import _NON_HEX_COMPONENT_VARS

        overlap_py_inv = _PYTHON_ONLY_COMPONENT_VARS & _INVERSE_ALLOWLIST
        overlap_py_nonhex = _PYTHON_ONLY_COMPONENT_VARS & _NON_HEX_COMPONENT_VARS
        overlap_inv_nonhex = _INVERSE_ALLOWLIST & _NON_HEX_COMPONENT_VARS

        assert not overlap_py_inv, f"_PYTHON_ONLY ∩ _INVERSE_ALLOWLIST: {overlap_py_inv}"
        assert not overlap_py_nonhex, f"_PYTHON_ONLY ∩ _NON_HEX: {overlap_py_nonhex}"
        assert not overlap_inv_nonhex, f"_INVERSE_ALLOWLIST ∩ _NON_HEX: {overlap_inv_nonhex}"


# ---------------------------------------------------------------------------
# TestSKN12HardcodedCyan
# ---------------------------------------------------------------------------

class TestSKN12HardcodedCyan:

    def test_skn12_no_hardcoded_cyan(self):
        """_color_utils.py must not contain #00d7ff as a string literal."""
        source = (_TUI_DIR / "_color_utils.py").read_text(encoding="utf-8")
        assert "#00d7ff" not in source, (
            "_color_utils.py still contains hardcoded #00d7ff literal (SKN-12)"
        )


# ---------------------------------------------------------------------------
# TestSKN13AccentDimFanout
# ---------------------------------------------------------------------------

class TestSKN13AccentDimFanout:

    def test_skn13_accent_dim_fanout(self):
        """skin_loader._SEMANTIC_MAP['accent-dim'] must be ('primary-darken-3',) only."""
        from hermes_cli.tui.skin_loader import _SEMANTIC_MAP
        assert _SEMANTIC_MAP["accent-dim"] == ("primary-darken-3",), (
            f"accent-dim fan-out must be ('primary-darken-3',), got {_SEMANTIC_MAP['accent-dim']!r}"
        )


# ---------------------------------------------------------------------------
# TestSKN14PythonOnlyComment
# ---------------------------------------------------------------------------

class TestSKN14PythonOnlyComment:

    def test_skn14_python_only_comment_present(self):
        """hermes.tcss must contain the Python-only component vars comment block."""
        tcss = _get_tcss()
        assert "Python-only component vars" in tcss, (
            "Python-only component vars comment block missing from hermes.tcss (SKN-14)"
        )
        assert "nameplate-idle-color" in tcss, (
            "nameplate-idle-color not mentioned in hermes.tcss comment block"
        )


# ---------------------------------------------------------------------------
# TestSKN15SkillPickerBorder
# ---------------------------------------------------------------------------

class TestSKN15SkillPickerBorder:

    def test_skn15_skill_picker_no_local_pane_border(self):
        """SkillPickerOverlay.DEFAULT_CSS must not redeclare $pane-border locally."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        css = SkillPickerOverlay.DEFAULT_CSS
        assert "$pane-border: #" not in css, (
            "SkillPickerOverlay.DEFAULT_CSS must not locally pin $pane-border (SKN-15)"
        )


# ---------------------------------------------------------------------------
# TestSKN16DesignMdValidation
# ---------------------------------------------------------------------------

class TestSKN16DesignMdValidation:

    def test_skn16_design_md_load_validated(self):
        """validate_skin_payload raises SkinValidationError for a bad hex in component_vars."""
        from hermes_cli.tui.theme_manager import validate_skin_payload, SkinValidationError
        with pytest.raises(SkinValidationError):
            validate_skin_payload(
                {"component_vars": {"cursor-color": "not-a-color"}},
                source="test-design-md",
            )


# ---------------------------------------------------------------------------
# TestSKN17UnknownAccent
# ---------------------------------------------------------------------------

class TestSKN17UnknownAccent:

    def test_skn17_tool_unknown_accent_in_defaults(self):
        """COMPONENT_VAR_DEFAULTS must contain tool-unknown-accent."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS
        assert "tool-unknown-accent" in COMPONENT_VAR_DEFAULTS, (
            "tool-unknown-accent missing from COMPONENT_VAR_DEFAULTS (SKN-17)"
        )


# ---------------------------------------------------------------------------
# Invariant gates (ILSKIN-1, ILSKIN-2, ILSKIN-3)
# ---------------------------------------------------------------------------

class TestILSKIN1:
    """ILSKIN-1: No hardcoded hex in DEFAULT_CSS border lines in .py files."""

    def test_ilskin1_no_default_css_border_hex(self):
        from hermes_cli.tui.build_skin_vars import _scan_default_css_hex
        drifts = _scan_default_css_hex(_TUI_DIR)
        assert drifts == [], f"ILSKIN-1 violated: {drifts}"


class TestILSKIN3:
    """ILSKIN-3: Every COMPONENT_VAR_DEFAULTS value matches its declared type."""

    def test_ilskin3_defaults_type_valid(self):
        from hermes_cli.tui.theme_manager import (
            COMPONENT_VAR_DEFAULTS, _NON_HEX_COMPONENT_VARS, _default_of,
        )
        _HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
        violations = []
        for key, raw in COMPONENT_VAR_DEFAULTS.items():
            val = _default_of(raw)
            if key in _NON_HEX_COMPONENT_VARS:
                # Non-hex keys: value must be a non-empty string
                if not isinstance(val, str) or not val:
                    violations.append(f"{key!r}: non-hex key has empty/non-str default {val!r}")
            else:
                # Hex keys: value must match hex pattern (or be an integer string for int vars)
                if not _HEX_RE.match(val) and not re.match(r"^\d+(\.\d+)?$", val):
                    violations.append(f"{key!r}: expected hex or numeric default, got {val!r}")
        assert not violations, f"ILSKIN-3 violations:\n" + "\n".join(violations)
