"""Shared dedup utilities for streaming pipeline (concept streaming-concept.md I-2).

M-SR-6: Single source of truth for _ring_norm so prose.py and response_flow.py
both normalise with the same function without coupling via circular imports.
H-ST-2: Single source of truth for emoji patterns and helpers — response_flow.py
imports from here instead of maintaining parallel copies.
"""
from __future__ import annotations

import re
from functools import lru_cache

# ---------------------------------------------------------------------------
# Emoji patterns — canonical definitions; response_flow.py imports these.
# ---------------------------------------------------------------------------
# Shortcode must contain at least one letter (lookahead) so pure-digit forms
# like ``:42:`` inside timestamps stay non-matches, while Discord-ID-style
# names with a leading digit (``:96300caught:``) are recognised. Without the
# letter requirement, ``12:34:56`` would have ``:34:`` matched as a shortcode.
_EMOJI_RE = re.compile(r":(?=[A-Za-z0-9_-]*[A-Za-z])([A-Za-z0-9_][A-Za-z0-9_-]*):")

# Inline-image markup (``![alt](path)``) must be stripped from the ring key
# because emoji shortcodes resolve to image markup with cache-keyed paths,
# so the post-resolution form differs between emissions of the same line.
_INLINE_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_INLINE_MD_STRIP_RE = re.compile(r"\*{1,3}|_{1,3}|`+|~~")
# Collapse runs of internal whitespace so mid-line :shortcode: removal (leaves 2 spaces)
# matches the indented-duplicate variant (4+ spaces where the shortcode was).
_WS_RUN_RE = re.compile(r"[ \t]+")

_EMOJI_BASE = r"[\U0001F300-\U0001FAFF✨✅⚠❌❎❓-❗➕-➗]"  # il-glyph-exempt: pre-DSR literal
_EMOJI_MOD = r"[‍️]"
_TRAILING_EMOJI_RE = re.compile(rf"(?:\s*{_EMOJI_BASE}{_EMOJI_MOD}*)+\s*$")
# Mid-line Unicode emoji glyph (no anchor) — used by _ring_norm so that a line
# with an emoji glyph in the middle (e.g. "foo 🗿 bar") collapses to the same
# ring key as its spaces-variant duplicate ("foo    bar"). Without this, the
# ring misses and the spaces variant commits as a visible duplicate.
_EMOJI_ANY_RE = re.compile(rf"{_EMOJI_BASE}{_EMOJI_MOD}*")


@lru_cache(maxsize=128)
def _normalise_trailing_emoji(s: str) -> str:
    return _TRAILING_EMOJI_RE.sub("", s).rstrip()


@lru_cache(maxsize=512)
def _strip_trailing_emoji_shortcodes(s: str) -> str:
    """Strip all :emoji_name: shortcodes and surrounding whitespace from s.

    Both leading and trailing whitespace are stripped so an indented duplicate
    of a line (e.g. `"   FOO"` re-emitted after `":jensen: FOO"`) normalises to
    the same ring key. Without leading-strip, the original line's leading
    shortcode leaves one space residue; the duplicate's indent is several
    spaces — ring miss → duplicate commits.
    """
    return _EMOJI_RE.sub("", s).strip()


def _ring_norm(plain: str) -> str:
    """Concept I-2: unified normalisation for every _dup_body_ring read/write.

    Combines trailing-emoji normalisation with shortcode stripping so
    ``foo`` / ``foo 🐸`` / ``foo :tada:`` collapse to the same key. Every ring
    lookup or append must use this; mismatched norms across sites would
    silently mis-hit the ring (concept FM-3 leak class).

    M-MD-1: inline-markdown markers are stripped first so bold/italic variants
    (``**SCOTUS** wins``) match their unstyled counterparts (``SCOTUS wins``)
    regardless of which code path emitted them.
    """
    # Strip inline-image markup (emoji-shortcode resolution produces
    # ``![](path)`` with cache-keyed paths that differ between emissions of
    # the same logical line — without this strip the ring misses and the
    # second emission is committed as a duplicate.
    plain = _INLINE_IMAGE_RE.sub("", plain)
    # Strip inline-markdown markers so bold/italic variants match their
    # unstyled counterparts in the dedup ring.
    plain = _INLINE_MD_STRIP_RE.sub("", plain)
    # Strip mid-line Unicode emoji glyphs so "foo 🗿 bar" and "foo    bar"
    # (spaces-variant after shortcode strip) collapse to the same ring key.
    plain = _EMOJI_ANY_RE.sub("", plain)
    result = _strip_trailing_emoji_shortcodes(_normalise_trailing_emoji(plain))
    # Collapse internal whitespace runs so mid-line shortcode-strip residue
    # (1–2 spaces) matches a duplicate variant where the shortcode was already
    # gone (3–4 spaces). Without this, the ring would miss and dup would emit.
    return _WS_RUN_RE.sub(" ", result)
