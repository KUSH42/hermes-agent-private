"""TAUD-10 — TCSS Literal / Python Default Alignment tests.

No full app runs. Tests read hermes.tcss from disk and import theme_manager /
build_skin_vars directly.
"""
from __future__ import annotations

from pathlib import Path

import pytest

# Path to hermes.tcss — resolved relative to this test file's repo root.
_REPO = Path(__file__).resolve().parents[2]
_TCSS_PATH = _REPO / "hermes_cli" / "tui" / "hermes.tcss"


# ---------------------------------------------------------------------------
# SKIN-1 — tool-glyph-mcp glyph-vs-hex contradiction
# ---------------------------------------------------------------------------


class TestSkin1GlyphMcp:
    def test_tool_glyph_mcp_is_non_hex_var(self):
        """tool-glyph-mcp must be in _NON_HEX_COMPONENT_VARS and hold the Nerd Font
        glyph, not a hex color — prevents silent TCSS-beats-Python override where the
        skin author's color override has no visual effect."""
        from hermes_cli.tui.theme_manager import (
            COMPONENT_VAR_DEFAULTS,
            _NON_HEX_COMPONENT_VARS,
        )

        assert "tool-glyph-mcp" in _NON_HEX_COMPONENT_VARS, (
            "tool-glyph-mcp must be in _NON_HEX_COMPONENT_VARS so the hex validator skips it"
        )
        value = COMPONENT_VAR_DEFAULTS["tool-glyph-mcp"]
        assert not value.startswith("#"), (
            f"tool-glyph-mcp should be a glyph string, not a hex color; got {value!r}"
        )
        assert value == "󰡨", (
            f"Expected Nerd Font MCP glyph '󰡨', got {value!r}"
        )


# ---------------------------------------------------------------------------
# SKIN-2 — cursor-placeholder literal drift
# ---------------------------------------------------------------------------


class TestSkin2CursorPlaceholder:
    def test_cursor_placeholder_aligned(self):
        """COMPONENT_VAR_DEFAULTS['cursor-placeholder'] must equal the TCSS literal
        #8a8a8a — prevents first-render flash from Python injecting a different value."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS

        assert COMPONENT_VAR_DEFAULTS["cursor-placeholder"] == "#8a8a8a", (
            "cursor-placeholder Python default must match TCSS literal #8a8a8a; "
            "mismatch causes first-render flash"
        )


# ---------------------------------------------------------------------------
# SKIN-3 — nameplate decorative-only TCSS decls deleted
# ---------------------------------------------------------------------------


class TestSkin3NameplateDecorativeDecls:
    def test_nameplate_color_python_only(self):
        """hermes.tcss must NOT contain $nameplate-idle-color or
        $nameplate-active-color (decorative no-ops removed by SKIN-3), but
        COMPONENT_VAR_DEFAULTS must still have both (runtime skin override path).
        $nameplate-decrypt-color must still be declared in hermes.tcss (regression guard)."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS

        tcss_text = _TCSS_PATH.read_text(encoding="utf-8")

        assert "$nameplate-idle-color" not in tcss_text, (
            "$nameplate-idle-color TCSS declaration must be deleted (SKIN-3); "
            "it is a no-op that misleads skin authors"
        )
        assert "$nameplate-active-color" not in tcss_text, (
            "$nameplate-active-color TCSS declaration must be deleted (SKIN-3); "
            "it is a no-op that misleads skin authors"
        )

        assert "nameplate-idle-color" in COMPONENT_VAR_DEFAULTS, (
            "nameplate-idle-color must remain in COMPONENT_VAR_DEFAULTS for runtime skin overrides"
        )
        assert "nameplate-active-color" in COMPONENT_VAR_DEFAULTS, (
            "nameplate-active-color must remain in COMPONENT_VAR_DEFAULTS for runtime skin overrides"
        )

        assert "$nameplate-decrypt-color" in tcss_text, (
            "$nameplate-decrypt-color must still be declared in hermes.tcss; "
            "it was adjacent to the deleted decls and must not have been accidentally removed"
        )


# ---------------------------------------------------------------------------
# SKIN-5 — Missing TCSS literals for drawbraille-fg, rule-streaming-color, rule-settled-color
# ---------------------------------------------------------------------------


class TestSkin5MissingTcssLiterals:
    def test_tcss_parse_time_vars_declared(self):
        """Every key in COMPONENT_VAR_DEFAULTS must appear as '$<key>:' in hermes.tcss
        OR be in _NON_HEX_COMPONENT_VARS OR be in the _PYTHON_ONLY skip set.
        Missing TCSS declarations cause Textual parse-time crashes on skin load."""
        from hermes_cli.tui.theme_manager import (
            COMPONENT_VAR_DEFAULTS,
            _NON_HEX_COMPONENT_VARS,
        )

        # Keys that are legitimately Python-only (no TCSS literal by design).
        _PYTHON_ONLY = {"nameplate-idle-color", "nameplate-active-color"}

        tcss_text = _TCSS_PATH.read_text(encoding="utf-8")

        missing = []
        for key in COMPONENT_VAR_DEFAULTS:
            if key in _NON_HEX_COMPONENT_VARS:
                continue
            if key in _PYTHON_ONLY:
                continue
            if f"${key}:" not in tcss_text:
                missing.append(key)

        assert missing == [], (
            f"These COMPONENT_VAR_DEFAULTS keys have no $var: declaration in hermes.tcss "
            f"(causes parse-time crash): {missing}"
        )


# ---------------------------------------------------------------------------
# SKIN-6 — Type-check non-hex vars in validate_skin_payload
# ---------------------------------------------------------------------------


class TestSkin6NonHexTypeCheck:
    def _make_payload(self, **cv_overrides):
        """Build a minimal skin payload with the given component_vars."""
        return {"component_vars": cv_overrides}

    def test_validate_rejects_non_int_tool_header_max_gap(self):
        """'tool-header-max-gap': 'potato' must raise SkinValidationError — a
        non-coercible value would cause a silent runtime crash when used in layout math."""
        from hermes_cli.tui.theme_manager import SkinValidationError, validate_skin_payload

        with pytest.raises(SkinValidationError):
            validate_skin_payload(
                self._make_payload(**{"tool-header-max-gap": "potato"}),
                source="test",
                warn_missing=False,
            )

    def test_validate_accepts_int_tool_header_max_gap(self):
        """Both string-encoded '4' and native int 4 must pass for tool-header-max-gap —
        both are valid skin YAML representations."""
        from hermes_cli.tui.theme_manager import validate_skin_payload

        # String-encoded int
        validate_skin_payload(
            self._make_payload(**{"tool-header-max-gap": "4"}),
            source="test",
            warn_missing=False,
        )
        # Native int
        validate_skin_payload(
            self._make_payload(**{"tool-header-max-gap": 4}),
            source="test",
            warn_missing=False,
        )

    def test_validate_rejects_empty_syntax_theme(self):
        """'syntax-theme': '' must raise SkinValidationError — empty string is not
        a valid Pygments theme name and causes a downstream lookup failure."""
        from hermes_cli.tui.theme_manager import SkinValidationError, validate_skin_payload

        with pytest.raises(SkinValidationError):
            validate_skin_payload(
                self._make_payload(**{"syntax-theme": ""}),
                source="test",
                warn_missing=False,
            )


# ---------------------------------------------------------------------------
# Drift gate
# ---------------------------------------------------------------------------


class TestDriftGate:
    def test_no_tcss_python_drift(self):
        """Every hex $var in hermes.tcss must equal COMPONENT_VAR_DEFAULTS[name]."""
        from hermes_cli.tui.build_skin_vars import _check_drift

        drifts = _check_drift()
        assert drifts == [], "TCSS / Python drift:\n" + "\n".join(drifts)
