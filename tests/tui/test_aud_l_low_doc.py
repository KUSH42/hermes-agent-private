"""Tests for AUD-L low-priority doc/comment fixes (spec_aud_l_low_doc.md).

Covers:
- L-STA-1: dead `rule-accent-dim-color` token fully removed
- L-STA-7: `_apply_hot_reload_payload` logs debug on source mismatch
- L-HY-4: `il-glyph-exempt` reasons in turn_warning_banner use vocab tokens
- L-HY-6: `filterwarnings` configured in pyproject.toml
- L-HY-7: `_is_exempted` 3-char reason boundary

All tests use direct file reads / direct callable inspection.
No full app mount.
"""
from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


_REPO_ROOT = Path(__file__).resolve().parents[2]


# -----------------------------------------------------------------------------
# L-STA-1 — rule-accent-dim-color fully removed
# -----------------------------------------------------------------------------


class TestDeadTokenRemoved:
    def test_rule_accent_dim_color_fully_removed(self) -> None:
        """Walk every site listed in spec steps 1-4 and confirm the literal
        `rule-accent-dim-color` does NOT appear in any of them."""
        targets: list[Path] = [
            _REPO_ROOT / "hermes_cli/tui/theme_manager.py",
            _REPO_ROOT / "hermes_cli/tui/hermes.tcss",
            _REPO_ROOT / "hermes_cli/skin_engine.py",
        ]
        # All skin DESIGN.md files
        targets.extend((_REPO_ROOT / "hermes_cli/skins").glob("*/DESIGN.md"))

        offenders = []
        for path in targets:
            assert path.exists(), f"expected target file missing: {path}"
            text = path.read_text(encoding="utf-8")
            if "rule-accent-dim-color" in text:
                offenders.append(str(path.relative_to(_REPO_ROOT)))

        assert not offenders, (
            f"`rule-accent-dim-color` should be fully removed; "
            f"still present in: {offenders}"
        )


# -----------------------------------------------------------------------------
# L-STA-7 — hot reload mismatch logs debug
# -----------------------------------------------------------------------------


class TestHotReloadSkipLog:
    def test_hot_reload_skips_logs_when_source_mismatch(self) -> None:
        """When `_apply_hot_reload_payload` is called with a `path` that does not
        match `_source_path`, the method must call `_log.debug` before returning."""
        from hermes_cli.tui import theme_manager as tm

        # Build a minimal stand-in for ThemeManager — bypass __init__
        mgr = tm.ThemeManager.__new__(tm.ThemeManager)
        import threading

        mgr._source_lock = threading.RLock()
        mgr._component_vars_lock = threading.RLock()
        # Set _source_path to a different path than what we'll pass in
        mgr._source_path = Path("/some/other/path.yaml")

        with patch.object(tm, "_log") as mock_log:
            mgr._apply_hot_reload_payload(
                Path("/different/path.yaml"),
                css_vars={},
                component_vars={},
            )

        assert mock_log.debug.called, (
            "_log.debug must be called when source mismatch causes early return"
        )
        # Confirm the message mentions the mismatch
        call_args = mock_log.debug.call_args
        fmt = call_args.args[0] if call_args.args else ""
        assert "skipping" in fmt or "current_source" in fmt, (
            f"debug message should describe the skip; got: {fmt!r}"
        )


# -----------------------------------------------------------------------------
# L-HY-4 — il-glyph-exempt vocab token check
# -----------------------------------------------------------------------------


class TestIlGlyphVocabToken:
    def test_turn_warning_banner_il_glyph_tokens_in_vocab(self) -> None:
        """Every `# il-glyph-exempt:` reason in turn_warning_banner.py must
        contain a vocab token from `_IL8_JUSTIFICATION_RE`."""
        from tests.tui.test_invariants import _IL8_JUSTIFICATION_RE

        banner = _REPO_ROOT / "hermes_cli/tui/widgets/turn_warning_banner.py"
        text = banner.read_text(encoding="utf-8")

        marker = "# il-glyph-exempt:"
        hits = 0
        for line in text.splitlines():
            idx = line.find(marker)
            if idx == -1:
                continue
            hits += 1
            reason = line[idx + len(marker):].strip()
            # _IL8_JUSTIFICATION_RE expects "# ..." prefix per spec
            assert _IL8_JUSTIFICATION_RE.search("# " + reason) is not None, (
                f"il-glyph-exempt reason {reason!r} contains no vocab token; "
                f"line: {line!r}"
            )
        assert hits >= 2, (
            f"expected ≥2 il-glyph-exempt lines in turn_warning_banner; got {hits}"
        )


# -----------------------------------------------------------------------------
# L-HY-6 — filterwarnings configured in pyproject.toml
# -----------------------------------------------------------------------------


class TestFilterWarningsConfigured:
    def test_filterwarnings_configured(self) -> None:
        """`pyproject.toml` must contain `error::DeprecationWarning:hermes_cli.*`
        inside `[tool.pytest.ini_options].filterwarnings`."""
        pyproject = _REPO_ROOT / "pyproject.toml"
        text = pyproject.read_text(encoding="utf-8")
        assert "[tool.pytest.ini_options]" in text
        assert "filterwarnings" in text
        assert "error::DeprecationWarning:hermes_cli.*" in text, (
            "expected `error::DeprecationWarning:hermes_cli.*` in filterwarnings"
        )


# -----------------------------------------------------------------------------
# L-HY-7 — _is_exempted boundary tests
# -----------------------------------------------------------------------------


def _scan_with_marker(reason: str) -> bool:
    """Helper: write a tmp .py file with one blocked sync-io call exempted by
    `# allow-sync-io: <reason>` on the preceding line, and call `scan_sync_io`.
    Returns True if the call was exempted (no violation found)."""
    from hermes_cli.tui import io_boundary

    src = (
        "import subprocess\n"
        f"# allow-sync-io: {reason}\n"
        "subprocess.run(['ls'])\n"
    )
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as f:
        f.write(src)
        tmp_path = Path(f.name)
    try:
        violations = io_boundary.scan_sync_io([tmp_path])
    finally:
        tmp_path.unlink()
    # Exempted iff no violations reported for our subprocess.run call
    return not any("subprocess" in v[2] or "run" in v[2] for v in violations)


class TestIsExemptedBoundary:
    def test_is_exempted_empty_reason_rejected(self) -> None:
        """Reason of length 0 is below the `>= 3` threshold; not exempted."""
        assert _scan_with_marker("") is False

    def test_is_exempted_one_char_reason_rejected(self) -> None:
        """Reason of length 1 is below threshold."""
        assert _scan_with_marker("x") is False

    def test_is_exempted_two_char_reason_rejected(self) -> None:
        """Reason of length 2 is below threshold (boundary - 1)."""
        assert _scan_with_marker("ok") is False

    def test_is_exempted_three_char_reason_accepted(self) -> None:
        """Reason of length 3 hits the boundary exactly; accepted."""
        assert _scan_with_marker("abc") is True

    def test_is_exempted_long_reason_accepted(self) -> None:
        """Reason well above threshold is accepted."""
        assert _scan_with_marker("detailed explanation") is True

    def test_is_exempted_whitespace_only_rejected(self) -> None:
        """Whitespace-only reason `  ` has length 2 after .strip(); not exempted."""
        assert _scan_with_marker("  ") is False
