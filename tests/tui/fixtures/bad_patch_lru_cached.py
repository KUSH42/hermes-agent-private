"""Fixture: forbidden patch pattern — patches _rgb_cached directly (SKN4-8 gate trigger)."""
# This file intentionally contains a forbidden pattern for the SKN4-8 AST gate test.
# It is NOT a real test file — the gate scanner should flag it.

from unittest.mock import patch


def test_bad_patch():
    with patch.object(None, "_rgb_cached"):
        pass
