"""Canonical ANSI escape-sequence utilities for the Hermes TUI.

All ANSI-stripping regex definitions live here to prevent divergence across
modules.  Consumers must import from this module rather than defining their own.

Gate: ILANSI-1 in tests/tui/test_invariants.py enforces no re.compile() calls
whose first argument starts with ESC+'[' outside this file, and no function
named _strip_ansi or strip_ansi outside this file.
"""

from __future__ import annotations

import re

# Canonical CSI/OSC/Fe escape pattern.  Unified from response_flow._ANSI_STRIP_RE
# and widgets/utils._ANSI_RE (patterns were identical).
_ANSI_RE = re.compile(
    r"\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]"
)
# Note: does not strip tmux DCS passthrough (\x1bP...\x1b\\); callers must unwrap before stripping.

# Orphaned `;NNm` / `[NNm` fragments left after a stripper removes the ESC byte.
# Looser lookbehind than _NORM_ORPHAN_RE — intentional (see §7 of spec).
_STRIP_ORPHAN_RE = re.compile(r"(?<!\x1b)(?:;[0-9;]+[A-Za-z]|\[[0-9;]*m)")

# Stricter orphan normaliser for Rich rendering: the lookbehind `(?<![\x1b0-9;])`
# prevents matching `;37m` inside `\x1b[1;37m` where `;` is preceded by a digit.
_NORM_ORPHAN_RE = re.compile(r"(?<![\x1b0-9;])(?:;[0-9;]+[A-Za-z]|\[[0-9;]*m)")

# Bare `[digits…]` sequences not preceded by ESC — produced by partial-buffer
# interception.  Used for in-flight buffer cleanup, not for final stripping.
_ORPHANED_CSI_RE = re.compile(r"(?<!\x1b)\[[0-9;]+[A-Za-z]")


def strip_ansi(text: str) -> str:
    """Strip ANSI escape sequences, including orphaned CSI residuals.

    Also strips bare `;digits...m` or `[digits...m` fragments that result from
    interceptors stripping the ESC byte but leaving the rest of the sequence.
    """
    text = _ANSI_RE.sub("", text)
    return _STRIP_ORPHAN_RE.sub("", text)


def normalize_ansi_for_render(text: str) -> str:
    """Normalise ANSI-like text before passing it to Rich.

    Converts C1 CSI shorthand (\\x9b) and strips orphaned CSI fragments that
    would confuse Rich's ANSI parser.  The stricter _NORM_ORPHAN_RE lookbehind
    prevents stripping `;37m` inside a valid `\\x1b[1;37m` sequence.
    """
    if not text:
        return ""
    if "\x9b" in text:
        text = text.replace("\x9b", "\x1b[")
    return _NORM_ORPHAN_RE.sub("", text)
