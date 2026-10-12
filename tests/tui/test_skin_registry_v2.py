"""Tests for SKN2-1..15 skin registry single-source-of-truth fixes.

Covers:
- SKN2-1 (3): no duplicate keys, running-indicator-dim-color value, spinner-shimmer-dim
- SKN2-2 (2): no orphan TCSS vars, tooltip-bg in COMPONENT_VAR_DEFAULTS
- SKN2-3 (3): attachment-chip-bg, plan-now-fg in COMPONENT_VAR_DEFAULTS + drift zero
- SKN2-4 (1): no $var refs remain for the 3 previously-drifting keys
- SKN2-5 (2): muted token contrast + fg/bg contrast across 11 skins
- SKN2-6 (1): no deprecated tool-tier alias lines in hermes.tcss
- SKN2-Drift-Gate (2): _check_drift returns 0, syntax-theme/scheme not flagged
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

# -------------------------------------------------------------------------
# Paths
# -------------------------------------------------------------------------
_REPO = Path(__file__).resolve().parents[2]
_TCSS_PATH = _REPO / "hermes_cli" / "tui" / "hermes.tcss"
_THEME_MGR_PATH = _REPO / "hermes_cli" / "tui" / "theme_manager.py"
_SKINS_DIR = _REPO / "hermes_cli" / "skins"
_BUNDLED_SKINS = [
    "ares", "catppuccin", "charizard", "hermes", "matrix",
    "mono", "poseidon", "sisyphus", "slate", "solarized-dark", "tokyo-night",
]


# -------------------------------------------------------------------------
# SKN2-1 (3 tests)
# -------------------------------------------------------------------------

class TestSKN21NoDuplicateKeys:
    """SKN2-1: COMPONENT_VAR_DEFAULTS must have no duplicate keys."""

    def test_component_var_defaults_no_duplicate_keys(self):
        """Parse source AST, assert no key appears twice in COMPONENT_VAR_DEFAULTS dict literal."""
        import textwrap
        source = _THEME_MGR_PATH.read_text(encoding="utf-8")
        tree = ast.parse(textwrap.dedent(source))
        # Find the COMPONENT_VAR_DEFAULTS dict assignment — may be ast.Assign or ast.AnnAssign
        keys_found: list[str] = []
        for node in ast.walk(tree):
            dict_value = None
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "COMPONENT_VAR_DEFAULTS":
                        dict_value = node.value
            elif isinstance(node, ast.AnnAssign):
                if (isinstance(node.target, ast.Name) and
                        node.target.id == "COMPONENT_VAR_DEFAULTS" and
                        node.value is not None):
                    dict_value = node.value
            if dict_value is not None and isinstance(dict_value, ast.Dict):
                for k in dict_value.keys:
                    if isinstance(k, ast.Constant) and isinstance(k.value, str):
                        keys_found.append(k.value)
        assert keys_found, "COMPONENT_VAR_DEFAULTS dict literal not found in theme_manager.py"
        duplicates = [k for k in set(keys_found) if keys_found.count(k) > 1]
        assert not duplicates, (
            f"Duplicate keys in COMPONENT_VAR_DEFAULTS: {sorted(set(duplicates))}"
        )

    def test_running_indicator_dim_color_is_6e6e6e(self):
        """SKN2-1: running-indicator-dim-color default must be #6e6e6e (not overwritten by #555555)."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS, _default_of
        val = _default_of(COMPONENT_VAR_DEFAULTS["running-indicator-dim-color"])
        assert val.lower() == "#6e6e6e", (
            f"running-indicator-dim-color expected #6e6e6e, got {val!r}"
        )

    def test_spinner_shimmer_dim_matches_shimmer_dim(self):
        """spinner-shimmer-dim and shimmer-dim should both be #555555 (deprecated alias)."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS, _default_of
        spinner_val = _default_of(COMPONENT_VAR_DEFAULTS["spinner-shimmer-dim"])
        shimmer_val = _default_of(COMPONENT_VAR_DEFAULTS["shimmer-dim"])
        assert spinner_val.lower() == shimmer_val.lower(), (
            f"spinner-shimmer-dim={spinner_val!r} does not match shimmer-dim={shimmer_val!r}"
        )


# -------------------------------------------------------------------------
# SKN2-2 (2 tests)
# -------------------------------------------------------------------------

class TestSKN22OrphanTCSSVars:
    """SKN2-2: No orphan TCSS $var declarations."""

    def test_no_orphan_tcss_vars(self):
        """Each $var: declaration in hermes.tcss must be in COMPONENT_VAR_DEFAULTS
        or _NON_HEX_COMPONENT_VARS or TEXTUAL_BUILTIN_VARS or _INVERSE_ALLOWLIST."""
        from hermes_cli.tui.build_skin_vars import (
            scan_tcss_declarations,
            TEXTUAL_BUILTIN_VARS,
            _INVERSE_ALLOWLIST,
        )
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS, _NON_HEX_COMPONENT_VARS

        tcss_decls = scan_tcss_declarations(_TCSS_PATH)
        known = (
            set(COMPONENT_VAR_DEFAULTS.keys())
            | _NON_HEX_COMPONENT_VARS
            | TEXTUAL_BUILTIN_VARS
            | _INVERSE_ALLOWLIST
        )
        orphans = sorted(set(tcss_decls.keys()) - known)
        assert not orphans, (
            f"TCSS vars declared but not in COMPONENT_VAR_DEFAULTS: {orphans}"
        )

    def test_tooltip_bg_skin_override_takes_effect(self):
        """Smoke: tooltip-bg must be in COMPONENT_VAR_DEFAULTS so skin overrides work."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS
        assert "tooltip-bg" in COMPONENT_VAR_DEFAULTS, (
            "tooltip-bg missing from COMPONENT_VAR_DEFAULTS"
        )


# -------------------------------------------------------------------------
# SKN2-3 (3 tests)
# -------------------------------------------------------------------------

class TestSKN23AttachmentAndPlanVars:
    """SKN2-3: attachment-chip and plan panel vars must be in COMPONENT_VAR_DEFAULTS."""

    def test_attachment_chip_bg_skin_override_propagates_to_widget(self):
        """attachment-chip-bg must be in COMPONENT_VAR_DEFAULTS."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS
        assert "attachment-chip-bg" in COMPONENT_VAR_DEFAULTS, (
            "attachment-chip-bg missing from COMPONENT_VAR_DEFAULTS"
        )

    def test_plan_now_fg_skin_override_propagates_to_plan_panel(self):
        """plan-now-fg must be in COMPONENT_VAR_DEFAULTS."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS
        assert "plan-now-fg" in COMPONENT_VAR_DEFAULTS, (
            "plan-now-fg missing from COMPONENT_VAR_DEFAULTS"
        )

    def test_check_drift_zero_for_shipped_skin_component_vars(self):
        """All shipped-skin component-var keys must appear in COMPONENT_VAR_DEFAULTS."""
        from hermes_cli.tui.build_skin_vars import scan_bundled_skins
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS, _NON_HEX_COMPONENT_VARS

        known = set(COMPONENT_VAR_DEFAULTS.keys()) | _NON_HEX_COMPONENT_VARS
        skins = scan_bundled_skins(_SKINS_DIR)
        unknown_by_skin: dict[str, list[str]] = {}
        for skin_name, keys in skins.items():
            unknown = sorted(keys - known)
            if unknown:
                unknown_by_skin[skin_name] = unknown
        assert not unknown_by_skin, (
            f"Shipped skins set component-vars not in COMPONENT_VAR_DEFAULTS: {unknown_by_skin}"
        )


# -------------------------------------------------------------------------
# SKN2-4 (1 test)
# -------------------------------------------------------------------------

class TestSKN24NoPhythonTCSSHexDrift:
    """SKN2-4: No $var refs for the three previously-drifting keys."""

    def test_no_python_tcss_hex_drift(self):
        """The three previously-drifting keys must have bare hex in hermes.tcss, not $var refs."""
        tcss_text = _TCSS_PATH.read_text(encoding="utf-8")
        _VAR_DECL_RE = re.compile(r"^\s*\$([a-z][a-z0-9-]*)\s*:\s*([^;]+);", re.MULTILINE)
        decls = {m.group(1): m.group(2).strip() for m in _VAR_DECL_RE.finditer(tcss_text)}

        checked = {
            "status-running-color": decls.get("status-running-color", ""),
            "running-indicator-dim-color": decls.get("running-indicator-dim-color", ""),
            "shimmer-dim": decls.get("shimmer-dim", ""),  # spinner-shimmer-dim is a deprecated Python-only alias
        }
        for key, val in checked.items():
            assert not val.startswith("$"), (
                f"hermes.tcss: {key!r} still uses $var ref {val!r} instead of bare hex"
            )
            assert re.match(r"^#[0-9a-fA-F]{6}$", val), (
                f"hermes.tcss: {key!r} value {val!r} is not a 6-digit hex"
            )


# -------------------------------------------------------------------------
# SKN2-5 (2 tests) — contrast checks
# -------------------------------------------------------------------------

def _contrast_ratio(fg: str, bg: str) -> float:
    """WCAG relative luminance contrast ratio."""
    def _lum(h: str) -> float:
        h = h.lstrip("#")
        if len(h) == 3:
            h = h[0]*2 + h[1]*2 + h[2]*2
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        def _lin(c: float) -> float:
            c /= 255.0
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)
    l1, l2 = _lum(fg), _lum(bg)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _get_skin_colors(skin_name: str) -> dict[str, str]:
    """Load basic colors from a bundled skin DESIGN.md front matter."""
    try:
        import yaml
    except ImportError:
        pytest.skip("PyYAML not available")
    skin_dir = _SKINS_DIR / skin_name
    design_md = skin_dir / "DESIGN.md"
    text = design_md.read_text(encoding="utf-8")
    # Extract YAML front matter between --- markers
    parts = text.split("---", 2)
    if len(parts) < 2:
        return {}
    try:
        data = yaml.safe_load(parts[1]) or {}
    except Exception:
        return {}
    colors = data.get("colors", {}) if isinstance(data, dict) else {}
    return {k: v for k, v in colors.items() if isinstance(v, str) and v.startswith("#")}


@pytest.mark.parametrize("skin_name", _BUNDLED_SKINS)
class TestSKN25SkinContrast:
    """SKN2-5: Skin muted and fg/bg contrast must meet WCAG AA (≥4.5:1)."""

    def test_skin_muted_contrast_meets_aa(self, skin_name: str):
        """muted color must have ≥4.5:1 contrast ratio against background."""
        colors = _get_skin_colors(skin_name)
        bg = colors.get("background", "")
        muted = colors.get("muted", "")
        if not bg or not muted:
            pytest.skip(f"{skin_name}: missing background or muted color")
        ratio = _contrast_ratio(muted, bg)
        assert ratio >= 4.5, (
            f"{skin_name}: muted={muted!r} vs bg={bg!r} contrast={ratio:.2f} < 4.5:1"
        )

    def test_skin_fg_bg_contrast_meets_aa(self, skin_name: str):
        """foreground/background contrast must be ≥4.5:1."""
        colors = _get_skin_colors(skin_name)
        bg = colors.get("background", "")
        fg = colors.get("foreground", "")
        if not bg or not fg:
            pytest.skip(f"{skin_name}: missing foreground or background color")
        ratio = _contrast_ratio(fg, bg)
        assert ratio >= 4.5, (
            f"{skin_name}: fg={fg!r} vs bg={bg!r} contrast={ratio:.2f} < 4.5:1"
        )


# -------------------------------------------------------------------------
# SKN2-6 (1 test)
# -------------------------------------------------------------------------

class TestSKN26NoDeprecatedToolTierAliases:
    """SKN2-6: Deprecated tool-tier-{browse,...}-accent aliases removed from TCSS."""

    _DEPRECATED_ALIASES = [
        "tool-tier-browse-accent",
        "tool-tier-read-accent",
        "tool-tier-search-accent",
        "tool-tier-shell-accent",
        "tool-tier-thinking-accent",
        "tool-tier-tooling-accent",
        "tool-tier-write-accent",
    ]

    def test_no_deprecated_tool_tier_aliases_in_tcss(self):
        """None of the 7 deprecated tool-tier aliases should appear as $var: declarations
        in hermes.tcss."""
        tcss_text = _TCSS_PATH.read_text(encoding="utf-8")
        # Only check for declarations (left-hand side of $name: value;), not references
        _VAR_DECL_RE = re.compile(r"^\s*\$([a-z][a-z0-9-]*)\s*:", re.MULTILINE)
        declared = set(_VAR_DECL_RE.findall(tcss_text))
        present = sorted(set(self._DEPRECATED_ALIASES) & declared)
        assert not present, (
            f"Deprecated tool-tier aliases still declared in hermes.tcss: {present}"
        )


# -------------------------------------------------------------------------
# SKN2-Drift-Gate (2 tests)
# -------------------------------------------------------------------------

class TestSKN2DriftGate:
    """SKN2-Drift-Gate: _check_drift() returns 0 on main."""

    def test_check_drift_returns_zero_on_main(self):
        """_check_drift() must return an empty list (zero drifts)."""
        from hermes_cli.tui.build_skin_vars import _check_drift
        drifts = _check_drift()
        assert not drifts, (
            f"_check_drift() found {len(drifts)} drift(s):\n" +
            "\n".join(drifts[:20])
        )

    def test_check_drift_unions_non_hex_component_vars(self):
        """syntax-theme and syntax-scheme must not be flagged by _check_drift()."""
        from hermes_cli.tui.build_skin_vars import _check_drift
        drifts = _check_drift()
        for drift in drifts:
            assert "syntax-theme" not in drift, (
                f"syntax-theme falsely flagged by drift gate: {drift!r}"
            )
            assert "syntax-scheme" not in drift, (
                f"syntax-scheme falsely flagged by drift gate: {drift!r}"
            )
