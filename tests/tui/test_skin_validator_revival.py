"""Tests for SKV-1..SKV-4 validate_skin_payload dead-gate revival + missing keys.

Spec: /home/xush/.hermes/2026-05-16-skin-validator-revival-spec.md
"""
from __future__ import annotations

import pathlib
import warnings

import pytest

from hermes_cli.tui.theme_manager import (
    COMPONENT_VAR_DEFAULTS,
    VarSpec,
    _default_of,
    validate_skin_payload,
)

TUI_ROOT = pathlib.Path(__file__).resolve().parents[2] / "hermes_cli" / "tui"


# ---------------------------------------------------------------------------
# SKV-1 — VarSpec promotion: optional keys suppress warnings, required emit
# ---------------------------------------------------------------------------


class TestSKV1VarSpec:
    def test_optional_keys_suppress_warnings(self) -> None:
        """tooltip-bg is optional_in_skin=True — omitting it must not emit a warning."""
        # Verify the key is actually marked optional (gate catches regressions)
        spec = COMPONENT_VAR_DEFAULTS.get("tooltip-bg")
        assert isinstance(spec, VarSpec), "tooltip-bg must be a VarSpec"
        assert spec.optional_in_skin, "tooltip-bg must have optional_in_skin=True"

        # Build a minimal skin payload that omits tooltip-bg
        # (include all non-optional keys to isolate the assertion)
        required_keys = {
            k: _default_of(v)
            for k, v in COMPONENT_VAR_DEFAULTS.items()
            if not (isinstance(v, VarSpec) and v.optional_in_skin)
        }
        payload = {"component_vars": required_keys}

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            validate_skin_payload(payload, source="test", warn_missing=True)

        messages = [str(w.message) for w in caught if issubclass(w.category, UserWarning)]
        flagged = [m for m in messages if "tooltip-bg" in m]
        assert flagged == [], (
            f"tooltip-bg (optional_in_skin=True) must NOT trigger a warning; got: {flagged}"
        )

    def test_required_keys_emit_warnings(self) -> None:
        """accent-interactive is required — omitting it must emit exactly one UserWarning."""
        # Sanity: confirm accent-interactive is NOT optional
        spec = COMPONENT_VAR_DEFAULTS.get("accent-interactive")
        if isinstance(spec, VarSpec):
            assert not spec.optional_in_skin, (
                "accent-interactive should not be optional_in_skin"
            )

        # Payload with ALL keys present except accent-interactive
        all_keys = {
            k: _default_of(v)
            for k, v in COMPONENT_VAR_DEFAULTS.items()
            if k != "accent-interactive"
        }
        payload = {"component_vars": all_keys}

        with pytest.warns(UserWarning, match="accent-interactive"):
            validate_skin_payload(payload, source="test", warn_missing=True)


# ---------------------------------------------------------------------------
# SKV-2 — slash-cmd-color in COMPONENT_VAR_DEFAULTS
# ---------------------------------------------------------------------------


class TestSKV2SlashCmd:
    def test_slash_cmd_color_resolves_from_cvars(self) -> None:
        """slash-cmd-color must be in CVARS and default to #5f87d7."""
        assert "slash-cmd-color" in COMPONENT_VAR_DEFAULTS, (
            "slash-cmd-color must be registered in COMPONENT_VAR_DEFAULTS"
        )
        default = _default_of(COMPONENT_VAR_DEFAULTS["slash-cmd-color"])
        assert default == "#5f87d7", (
            f"slash-cmd-color default must be '#5f87d7', got {default!r}"
        )


# ---------------------------------------------------------------------------
# SKV-4 — Python skin-var lookup gate
# ---------------------------------------------------------------------------


class TestSKV4GateExtension:
    def test_python_skin_var_lookups_in_cvars(self) -> None:
        """Live gate: no Python skin-var lookup in hermes_cli/tui/ uses an unknown key."""
        from hermes_cli.tui.build_skin_vars import _scan_python_skin_var_lookups

        errors = _scan_python_skin_var_lookups(TUI_ROOT)
        assert errors == [], (
            "Python skin-var lookup gate found unknown keys:\n"
            + "\n".join(f"  {e}" for e in errors)
        )

    def test_typo_lookup_caught(self, tmp_path: pathlib.Path) -> None:
        """Typo key in a .get() call must be flagged by the gate."""
        from hermes_cli.tui.build_skin_vars import _scan_python_skin_var_lookups

        bad_file = tmp_path / "fake_widget.py"
        bad_file.write_text(
            'app.get_css_variables().get("nonexistent-zzz-key", "#000")\n',
            encoding="utf-8",
        )

        errors = _scan_python_skin_var_lookups(tmp_path)
        assert any("nonexistent-zzz-key" in e for e in errors), (
            f"Gate did not flag 'nonexistent-zzz-key'; errors={errors}"
        )
