"""Test-only constants and helpers for streaming pipeline tests.

L-ST-1: _DUP_BODY_MIN_LEN moved here from response_flow.py (was retained only
for legacy test imports; no production callers remain).
"""
from __future__ import annotations

# Minimum plain-text length for cross-section dup-body ring membership.
# FM-2 closure: no production callsites remain; kept here for legacy test imports.
_DUP_BODY_MIN_LEN = 40
