# spec: /home/xush/.hermes/spec_msg_dedup_prefix.md
"""Grapheme cluster utilities for MSG-DEDUP Sub-fix C.

Pure functions — no widget or Textual dependencies.
"""
from __future__ import annotations
import unicodedata


def suffix_grapheme_count(s: str) -> int:
    """Count grapheme clusters in *s* using a ZWJ-aware codepoint scanner.  # il-glyph-exempt: pre-DSR literal

    Rules applied in order for each codepoint:
    - ZWJ (U+200D): skip; the following codepoint belongs to the current cluster.
    - Variation selectors U+FE00–U+FE0F: skip (part of preceding cluster).
    - Emoji skin-tone modifiers U+1F3FB–U+1F3FF: skip (part of preceding cluster).
    - Anything else (including Mn): start a new cluster, count += 1; then consume
      any trailing modifiers (Mn, VS, skin-tone, or a valid ZWJ sequence) belonging
      to this cluster.

    Note: Mn only skips in the inner (trailing-modifier) loop. In the outer loop Mn
    counts as its own cluster base — this handles lone combining marks and Mn chars
    that appear after a rejected ZWJ (UTS#51 / HYG4-10).

    Example results: '👨‍👩‍👧' → 1, '👋🏽' → 1, '🛳️' → 1, ' 🛳️' → 2, 'foo' → 3.
    """
    count = 0
    i = 0
    cps = list(s)
    n = len(cps)
    while i < n:
        c = cps[i]
        cp = ord(c)
        # Skip in outer loop: ZWJ, VS, skin-tone only (not Mn — see docstring)
        if (
            cp == 0x200D
            or 0xFE00 <= cp <= 0xFE0F
            or 0x1F3FB <= cp <= 0x1F3FF
        ):
            i += 1
            continue
        # New cluster base
        count += 1
        i += 1
        # Consume trailing modifiers belonging to this cluster
        while i < n:
            nc = cps[i]
            ncp = ord(nc)
            ncat = unicodedata.category(nc)
            if (
                ncp == 0x200D
                or 0xFE00 <= ncp <= 0xFE0F
                or 0x1F3FB <= ncp <= 0x1F3FF
                or ncat == "Mn"
            ):
                i += 1
                if ncp == 0x200D and i < n:
                    # HYG3-17: ZWJ only joins if the next cp is a grapheme base
                    # category; prevents over-consuming ASCII or punctuation.
                    nxt = cps[i]
                    if unicodedata.category(nxt) in {  # HYG5-15: full Unicode 15.1 ZWJ successor set per UTS#51 §2.4.2
                        "Lo", "So", "Sm", "Mn", "Me", "Nd", "No", "Sk", "Sc",
                        "Ps", "Pe", "Pi", "Pf", "Po",
                    }:
                        i += 1
                    else:
                        break
            else:
                break
    return count
