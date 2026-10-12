"""Tests for Spec F: skin + theme cleanup (SKN-1, 2, 3, 7, 8 + dead TCSS)."""
from __future__ import annotations

import re
import warnings
from pathlib import Path

_TCSS_PATH = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"
_EXAMPLE_SKIN_PATH = Path(__file__).parent.parent.parent / "docs" / "skins" / "example-skin" / "DESIGN.md"


def _tcss_content() -> str:
    return _TCSS_PATH.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# TestTCSSVarDeclaration (SKN-1)
# ---------------------------------------------------------------------------

class TestTCSSVarDeclaration:
    def test_sub_agent_reasoning_text_color_declared(self):
        """SKN-1: $sub-agent-reasoning-text-color must be declared in hermes.tcss."""
        tcss = _tcss_content()
        assert re.search(r'^\s*\$sub-agent-reasoning-text-color\s*:', tcss, re.MULTILINE), (
            "SKN-1: $sub-agent-reasoning-text-color must be declared in hermes.tcss"
        )

    def test_sub_agent_response_text_color_declared(self):
        """SKN-1: $sub-agent-response-text-color must be declared in hermes.tcss."""
        tcss = _tcss_content()
        assert re.search(r'^\s*\$sub-agent-response-text-color\s*:', tcss, re.MULTILINE), (
            "SKN-1: $sub-agent-response-text-color must be declared in hermes.tcss"
        )


# ---------------------------------------------------------------------------
# TestSkinOptionalMatch (SKN-2)
# ---------------------------------------------------------------------------

class TestSkinOptionalMatch:
    def _get_skin_optional_vars(self) -> set[str]:
        """Extract all @skin-optional var names from hermes.tcss."""
        tcss = _tcss_content()
        skin_optional = set()
        lines = tcss.splitlines()
        for i, line in enumerate(lines):
            if "@skin-optional" in line:
                for j in range(i + 1, min(i + 3, len(lines))):
                    m = re.match(r'\s*\$([a-z0-9-]+)\s*:', lines[j])
                    if m:
                        skin_optional.add(m.group(1))
                        break
        return skin_optional

    def test_skin_optional_vars_use_varspec_in_defaults(self):
        """SKN-2: @skin-optional TCSS vars must use VarSpec(optional_in_skin=True) in COMPONENT_VAR_DEFAULTS."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS, VarSpec

        skin_optional = self._get_skin_optional_vars()
        mismatches = []
        for name in skin_optional:
            entry = COMPONENT_VAR_DEFAULTS.get(name)
            if entry is None:
                continue  # not in defaults at all (some vars are TCSS-only)
            if isinstance(entry, str):
                mismatches.append(name)

        assert not mismatches, (
            f"SKN-2: these @skin-optional vars use bare str in COMPONENT_VAR_DEFAULTS "
            f"(should be VarSpec(optional_in_skin=True)): {mismatches}"
        )

    def test_running_indicator_hi_uses_varspec(self):
        """SKN-8/SKN-2: running-indicator-hi-color must use VarSpec in COMPONENT_VAR_DEFAULTS."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS, VarSpec

        entry = COMPONENT_VAR_DEFAULTS.get("running-indicator-hi-color")
        assert entry is not None, "SKN-8: running-indicator-hi-color must be in COMPONENT_VAR_DEFAULTS"
        assert isinstance(entry, VarSpec), (
            "SKN-8: running-indicator-hi-color must be VarSpec(optional_in_skin=True)"
        )
        assert getattr(entry, "optional_in_skin", False), (
            "SKN-8: running-indicator-hi-color VarSpec must have optional_in_skin=True"
        )


# ---------------------------------------------------------------------------
# TestPrimaryDarkenShadow (SKN-3)
# ---------------------------------------------------------------------------

class TestPrimaryDarkenShadow:
    def test_primary_darken_3_not_declared(self):
        """SKN-3: $primary-darken-3 must not be explicitly declared in hermes.tcss."""
        tcss = _tcss_content()
        assert not re.search(r'^\s*\$primary-darken-3\s*:', tcss, re.MULTILINE), (
            "SKN-3: $primary-darken-3 must not be explicitly declared in hermes.tcss "
            "(shadows Textual auto-derived variant)"
        )


# ---------------------------------------------------------------------------
# TestExampleSkinTokens (SKN-7)
# ---------------------------------------------------------------------------

class TestExampleSkinTokens:
    def test_example_skin_uses_canonical_token(self):
        """SKN-7: example-skin/DESIGN.md must use drawbraille-canvas-color, not drawille-canvas-color."""
        if not _EXAMPLE_SKIN_PATH.exists():
            return  # docs optional
        content = _EXAMPLE_SKIN_PATH.read_text(encoding="utf-8")
        assert "drawille-canvas-color" not in content or "drawbraille" in content, (
            "SKN-7: example-skin/DESIGN.md must not use deprecated 'drawille-canvas-color' "
            "(typo); use 'drawbraille-canvas-color'"
        )
        # More precise: the typo must not appear as a key
        import re as re2
        lines = [l for l in content.splitlines() if re2.match(r'\s*drawille-canvas-color\s*:', l)]
        assert not lines, (
            "SKN-7: example-skin/DESIGN.md must not have drawille-canvas-color key"
        )

    def test_drawille_alias_remaps_with_deprecation_warning(self, tmp_path):
        """SKN-7: skin_loader must remap drawille-canvas-color → drawbraille-canvas-color with warning."""
        import json
        from hermes_cli.tui.skin_loader import load_skin_full

        skin_data = {"vars": {"drawille-canvas-color": "#ff0000"}}
        skin_file = tmp_path / "test.json"
        skin_file.write_text(json.dumps(skin_data), encoding="utf-8")

        import logging
        with _CapLog("hermes_cli.tui.skin_loader", logging.WARNING) as cap:
            css_vars, _ = load_skin_full(skin_file)

        assert "drawbraille-canvas-color" in css_vars, (
            "SKN-7: skin_loader must remap drawille-canvas-color to drawbraille-canvas-color"
        )
        assert "drawille-canvas-color" not in css_vars, (
            "SKN-7: drawille-canvas-color must be removed after remapping"
        )
        assert any("deprecated" in r.message.lower() or "drawille" in r.message for r in cap.records), (
            "SKN-7: skin_loader must log a deprecation warning for drawille-canvas-color"
        )


class _CapLog:
    """Minimal log capture context manager."""
    def __init__(self, logger_name: str, level: int):
        import logging
        self._logger = logging.getLogger(logger_name)
        self._level = level
        self._handler = None
        self.records: list = []

    def __enter__(self):
        import logging
        class _H(logging.Handler):
            def __init__(self_, records):
                super().__init__()
                self_._records = records
            def emit(self_, record):
                self_._records.append(record)
        self._handler = _H(self.records)
        self._handler.setLevel(self._level)
        self._logger.addHandler(self._handler)
        self._logger.setLevel(self._level)
        return self

    def __exit__(self, *_):
        if self._handler:
            self._logger.removeHandler(self._handler)


# ---------------------------------------------------------------------------
# TestRunningIndicatorHi (SKN-8)
# ---------------------------------------------------------------------------

class TestRunningIndicatorHi:
    def test_running_indicator_hi_color_registered(self):
        """SKN-8: running-indicator-hi-color must be in COMPONENT_VAR_DEFAULTS."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS

        assert "running-indicator-hi-color" in COMPONENT_VAR_DEFAULTS, (
            "SKN-8: running-indicator-hi-color must be registered in COMPONENT_VAR_DEFAULTS"
        )

    def test_running_indicator_hi_color_declared_in_tcss(self):
        """SKN-8: $running-indicator-hi-color must be declared in hermes.tcss."""
        tcss = _tcss_content()
        assert re.search(r'^\s*\$running-indicator-hi-color\s*:', tcss, re.MULTILINE), (
            "SKN-8: $running-indicator-hi-color must be declared in hermes.tcss"
        )


# ---------------------------------------------------------------------------
# TestNoDeadTCSSVars (dead TCSS sweep)
# ---------------------------------------------------------------------------

class TestNoDeadTCSSVars:
    def test_no_truly_dead_tcss_variables(self):
        """Dead TCSS: every declared $var must be referenced in TCSS or Python code."""
        import os

        tcss = _tcss_content()
        declared = set(re.findall(r'^\s*\$([a-z0-9-]+)\s*:', tcss, re.MULTILINE))

        # Find vars that appear only as declaration (count = 1) in TCSS
        tcss_dead = {v for v in declared if tcss.count("$" + v) <= 1}

        if not tcss_dead:
            return  # nothing dead

        # Check Python files for usage
        wt = Path(__file__).parent.parent.parent
        py_used: set[str] = set()
        for root, dirs, files in os.walk(wt / "hermes_cli"):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
            for f in files:
                if f.endswith(".py"):
                    try:
                        content = (Path(root) / f).read_text(encoding="utf-8", errors="ignore")
                        for v in tcss_dead:
                            if v in content:
                                py_used.add(v)
                    except OSError:
                        pass

        truly_dead = tcss_dead - py_used
        assert not truly_dead, (
            f"Dead TCSS: these vars are declared in hermes.tcss but have no TCSS or Python "
            f"consumer: {sorted(truly_dead)}"
        )
