"""Fixture: allowed patch pattern — patches _clear_rgb_cached wrapper (SKN4-8 gate pass)."""
# This file uses the correct pattern per SKN4-8: patching the wrapper function,
# not the underlying lru_cached function. The AST gate should NOT flag this.

from unittest.mock import patch
import hermes_cli.tui.animation as animation


def test_good_patch():
    with patch.object(animation, "_clear_rgb_cached"):
        pass
