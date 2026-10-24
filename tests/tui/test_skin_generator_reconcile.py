"""Tests for SKIN-H1/H2/M3/M4/M5 skin-generator-reconcile spec."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch, PropertyMock
import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_theme_manager() -> Any:
    from hermes_cli.tui.theme_manager import ThemeManager
    app = MagicMock()
    return ThemeManager(app)


# ---------------------------------------------------------------------------
# SKIN-H1: RX3 generator retired
# ---------------------------------------------------------------------------

class TestRX3GeneratorRetired:
    def test_cli_check_command_removed(self):
        """--check arg no longer registered; argparse rejects it with SystemExit."""
        from hermes_cli.tui.build_skin_vars import main
        with pytest.raises(SystemExit) as exc_info:
            main(["--check"])
        assert exc_info.value.code != 0

    def test_no_generator_sentinel_in_hermes_tcss(self):
        """hermes.tcss must NOT contain the GENERATED block marker."""
        from hermes_cli.tui.build_skin_vars import TCSS_PATH
        text = TCSS_PATH.read_text(encoding="utf-8")
        assert "GENERATED: component-vars BEGIN" not in text

    def test_check_drift_is_canonical_gate(self):
        """_check_drift() returns [] on master (no drift)."""
        from hermes_cli.tui.build_skin_vars import _check_drift
        drifts = _check_drift()
        assert drifts == [], f"Unexpected drift:\n" + "\n".join(drifts)


# ---------------------------------------------------------------------------
# SKIN-H2: SubAgentBody border tokenised + border hex scanner
# ---------------------------------------------------------------------------

class TestSubAgentBodyTokenised:
    def test_sub_agent_body_border_uses_token(self):
        """SubAgentBody border-left must NOT contain a hardcoded hex literal."""
        from hermes_cli.tui.build_skin_vars import TCSS_PATH
        text = TCSS_PATH.read_text(encoding="utf-8")
        in_block = False
        for line in text.splitlines():
            if "SubAgentBody" in line and "{" in line:
                in_block = True
            if in_block and "border-left" in line:
                import re
                assert not re.search(r"#[0-9a-fA-F]{3,6}", line), (
                    f"Hardcoded hex in SubAgentBody border-left: {line.strip()!r}"
                )
                break
            if in_block and "}" in line:
                break

    def test_check_drift_flags_hex_in_border_declarations(self, tmp_path):
        """_scan_hardcoded_border_hex() flags raw hex in border lines."""
        from hermes_cli.tui.build_skin_vars import _scan_hardcoded_border_hex
        fixture = tmp_path / "test.tcss"
        fixture.write_text("Widget {\n    border: solid #abcdef;\n}\n")
        drifts = _scan_hardcoded_border_hex(fixture)
        assert len(drifts) == 1
        assert "#abcdef" in drifts[0]


# ---------------------------------------------------------------------------
# SKIN-M3: #1E1E1E case consistency
# ---------------------------------------------------------------------------

class TestAppBgCaseConsistency:
    def test_app_bg_defaults_are_lowercase(self):
        """COMPONENT_VAR_DEFAULTS app-bg and rule-bg-color must be lowercase."""
        from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS
        assert COMPONENT_VAR_DEFAULTS["app-bg"] == "#1e1e1e"
        assert COMPONENT_VAR_DEFAULTS["rule-bg-color"] == "#1e1e1e"

    def test_no_uppercase_1e1e1e_literals(self):
        """Zero uppercase #1E1E1E literals in the tui directory."""
        import subprocess
        from hermes_cli.tui.build_skin_vars import TUI_DIR
        result = subprocess.run(
            ["grep", "-rn", "#1E1E1E", str(TUI_DIR)],
            capture_output=True, text=True
        )
        matches = [l for l in result.stdout.splitlines() if ".pyc" not in l]
        assert matches == [], "Uppercase #1E1E1E found:\n" + "\n".join(matches)


# ---------------------------------------------------------------------------
# SKIN-M4: Inverse drift gate
# ---------------------------------------------------------------------------

class TestInverseDriftGate:
    def test_inverse_drift_check_passes_on_master(self):
        """_check_drift() returns [] — no orphan TCSS decls on master."""
        from hermes_cli.tui.build_skin_vars import _check_drift
        drifts = _check_drift()
        inverse_drifts = [d for d in drifts if "declared in hermes.tcss" in d]
        assert inverse_drifts == [], "Orphan TCSS vars:\n" + "\n".join(inverse_drifts)

    def test_inverse_drift_flags_orphan_decl(self):
        """Orphan $var in TCSS with no Python default is flagged."""
        from hermes_cli.tui.build_skin_vars import _check_drift
        fake_decls = {"nonexistent-var": "#000000"}
        with patch("hermes_cli.tui.build_skin_vars.scan_tcss_declarations", return_value=fake_decls), \
             patch("hermes_cli.tui.theme_manager.COMPONENT_VAR_DEFAULTS", {}), \
             patch("hermes_cli.tui.build_skin_vars.TEXTUAL_BUILTIN_VARS", frozenset()):
            drifts = _check_drift()
        orphan_drifts = [d for d in drifts if "nonexistent-var" in d]
        assert orphan_drifts, "Expected orphan drift not reported"

    def test_body_indent_in_allowlist(self):
        """body-indent TCSS decl is in allowlist and not flagged as orphan."""
        from hermes_cli.tui.build_skin_vars import _check_drift
        fake_decls = {"body-indent": "2"}
        with patch("hermes_cli.tui.build_skin_vars.scan_tcss_declarations", return_value=fake_decls), \
             patch("hermes_cli.tui.theme_manager.COMPONENT_VAR_DEFAULTS", {}), \
             patch("hermes_cli.tui.build_skin_vars.TEXTUAL_BUILTIN_VARS", frozenset()):
            drifts = _check_drift()
        orphan_drifts = [d for d in drifts if "body-indent" in d and "declared in hermes.tcss" in d]
        assert orphan_drifts == [], "body-indent should be in allowlist"


# ---------------------------------------------------------------------------
# SKIN-M5: mtime+hash hot-reload collision fix
# ---------------------------------------------------------------------------

class TestHotReloadMtimeCollision:
    def _make_mock_path(self, mtime_ns: int, content: bytes) -> MagicMock:
        mock_path = MagicMock(spec=Path)
        stat_result = MagicMock()
        stat_result.st_mtime_ns = mtime_ns
        mock_path.stat.return_value = stat_result
        mock_path.read_bytes.return_value = content
        return mock_path

    def test_mtime_collision_detected_via_hash(self):
        """Same mtime_ns but different content → second _is_changed() returns True."""
        tm = _make_theme_manager()
        content_a = b"skin: v1"
        content_b = b"skin: v2"
        path = self._make_mock_path(mtime_ns=1000, content=content_a)

        # Prime: first call detects change (mtime_ns 0 → 1000)
        assert tm._is_changed(path) is True

        # Same mtime_ns, different content → hash mismatch → True
        path.read_bytes.return_value = content_b
        assert tm._is_changed(path) is True

    def test_normal_mtime_advance_short_circuits_hash_check(self):
        """When mtime_ns advances, returns True (no equality-branch hash comparison)."""
        tm = _make_theme_manager()
        path_v1 = self._make_mock_path(mtime_ns=1000, content=b"v1")
        path_v2 = self._make_mock_path(mtime_ns=2000, content=b"v2")

        assert tm._is_changed(path_v1) is True  # prime state

        # mtime_ns advances: True via mtime path (reads bytes to seed digest,
        # but does NOT enter the equality-branch hash comparison)
        assert tm._is_changed(path_v2) is True
        # The key invariant: mtime advance is detected without needing a prior
        # digest for comparison — the digest is seeded as a side-effect, not
        # as the detection mechanism.
        assert tm._source_mtime_ns == 2000

    def test_no_change_no_reload(self):
        """Same mtime_ns and same content → _is_changed() returns False."""
        tm = _make_theme_manager()
        content = b"unchanged"
        path = self._make_mock_path(mtime_ns=1000, content=content)

        assert tm._is_changed(path) is True   # prime

        # Same mtime_ns, same content → False
        assert tm._is_changed(path) is False
