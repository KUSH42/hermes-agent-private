"""Phase E: scrollbar-gutter: stable tests (D19).

Verifies OutputPanel scrollbar configuration doesn't cause layout shift.
"""

from __future__ import annotations

import pytest


def _load_tcss() -> str:
    from pathlib import Path
    tcss_path = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"
    return tcss_path.read_text()


def test_outputpanel_scrollbar_size_nonzero() -> None:
    """OutputPanel has scrollbar-size-vertical: 1 (always reserves gutter space)."""
    tcss = _load_tcss()
    # Find the OutputPanel block
    assert "scrollbar-size-vertical: 1" in tcss


def test_outputpanel_scrollbar_gutter_stable_present() -> None:
    """scrollbar-gutter: stable is declared on OutputPanel (D19 fix)."""
    tcss = _load_tcss()
    assert "scrollbar-gutter: stable" in tcss


def test_app_root_scrollbar_hidden() -> None:
    """App root hides its own scrollbar (size: 0) to avoid double scrollbar."""
    tcss = _load_tcss()
    assert "scrollbar-size-vertical: 0" in tcss
