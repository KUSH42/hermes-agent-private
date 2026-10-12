"""Shared constants and text utilities for the input subsystem."""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

# L-CMP-26: expand ~ in HERMES_HOME before creating Path
_HERMES_HOME_RAW = os.environ.get("HERMES_HOME")
if _HERMES_HOME_RAW:
    _HERMES_HOME = Path(os.path.expanduser(_HERMES_HOME_RAW))
else:
    _HERMES_HOME = Path.home() / ".hermes"
_HISTORY_FILE = _HERMES_HOME / "history"
_MAX_HISTORY = 5000

# Slash-command value regex — matches entire input "/cmd" with word+hyphen chars.
_SLASH_FULL_RE = re.compile(r"^/([\w-]*)$")

# Bash-mode prefix regex — matches "!<word-char>" at start (avoids "!important" false positive).
_BASH_PREFIX_RE = re.compile(r"!\w")


# COMP-AUDIT-L1: ZWJ (U+200D) and ZWNJ (U+200C) are Cf (format) characters that
# compose multi-codepoint emoji sequences (e.g. 👨‍💻). Stripping them breaks pasted
# compound emoji. Whitelist both so they survive the Cf strip pass.
_CF_WHITELIST: frozenset[str] = frozenset("‌‍")  # ZWNJ, ZWJ


def _sanitize_input_text(text: str) -> str:
    """Normalize input text for the multiline prompt.

    Keeps newlines (multiline support), strips bare CR, converts tabs to space,
    and strips other Unicode control/format characters (except ZWJ/ZWNJ).
    """
    sanitized: list[str] = []
    for ch in text:
        if ch == "\r":
            continue
        if ch == "\t":
            sanitized.append(" ")
            continue
        # Category "C" includes Cf (format chars: LRM U+200E, RLM U+200F, ZWJ U+200D, etc.).
        # These are stripped intentionally — they are invisible and can cause confusion in the TUI.
        # If bidi support is needed, revisit this filter.
        if unicodedata.category(ch).startswith("C") and ch != "\n" and ch not in _CF_WHITELIST:
            continue
        sanitized.append(ch)
    return "".join(sanitized)
