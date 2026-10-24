"""Shared regex constants for body renderers.

L-TB-10: moved from tool_blocks/_shared.py to break the body_renderers → tool_blocks
coupling (concept §"Coupling table").
"""
from __future__ import annotations

import re

DIFF_HEADER_RE = re.compile(r"^((?:---|\+\+\+)\s+)(?:[ab]/)?(.+)$")
DIFF_ARROW_RE = re.compile(r"^(.+?)\s+→\s+(.+)$")  # il-glyph-exempt: pre-DSR literal
