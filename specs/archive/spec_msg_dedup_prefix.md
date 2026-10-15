# widgets/prose — MSG-DEDUP Prefix-Extension Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** AUD-NEWS-H1 (audit_2026-05-09_browser_news_session.md)
**Test file:** `tests/tui/test_msg_dedup_prefix.py`
**Estimated tests:** 12

---

## Summary

The MSG-DEDUP fix in commit `5a279fdd4` catches two re-emit cases — index collision during reflow race (Sub-fix A) and exact-plain re-emission (Sub-fix B). It does **not** catch the third, very common case observed in screenshot 2026-05-09 18-15-47.png: the model streams a line, then immediately re-emits the same line with a trailing emoji glyph (or other small suffix) appended. The two emissions hash to different `plain` keys, so dedup misses and both rows render. This spec adds a Sub-fix C: **prefix-extension dedup**. When the new line is a strict prefix-extension of the immediately preceding inline line and the suffix delta is small (≤6 graphemes), treat the new line as a rewrite of the prior line in place.

---

## MSG-DEDUP-PFX-H1 — Detect prefix-extension in write_inline

### Problem

`hermes_cli/tui/widgets/prose.py:106-113` Sub-fix B only fires when `plain` is **identical** to a previously seen plain. The model commonly streams:

1. `1. Hantavirus on a Cruise Ship` (logical line N)
2. `1. Hantavirus on a Cruise Ship 🛳️` (logical line N+1, intended as a *replacement* of N, not a continuation)

Both are appended as distinct rows. Visible duplication for every line that picks up a trailing emoji glyph late in the streaming pipeline (see audit screenshot 2 — items 1, 2, 3, 4, 5, 7, intro line, conclusion line).

### Fix

**Part 1 — `hermes_cli/tui/widgets/_grapheme.py` (new file)**

Add a new module `_grapheme.py` with a single public function. The `regex` library is not available in this project (confirmed absent at review time), so use `unicodedata` with a ZWJ-aware scanner. Do not use `re.compile(r"\X")` — Python's standard `re` does not support `\X`.

```python
"""Grapheme cluster utilities for MSG-DEDUP Sub-fix C.

Pure functions — no widget or Textual dependencies.
"""
from __future__ import annotations
import unicodedata


def suffix_grapheme_count(s: str) -> int:
    """Count grapheme clusters in *s* using a ZWJ-aware codepoint scanner.

    Rules applied in order for each codepoint:
    - ZWJ (U+200D): skip; the following codepoint belongs to the current cluster.
    - Variation selectors U+FE00–U+FE0F: skip (part of preceding cluster).
    - Emoji skin-tone modifiers U+1F3FB–U+1F3FF: skip (part of preceding cluster).
    - Unicode general category Mn (non-spacing combining marks): skip.
    - Anything else: start a new cluster, count += 1; then consume any trailing
      modifiers listed above.

    Example results: '👨‍👩‍👧' → 1, '👋🏽' → 1, '🛳️' → 1, ' 🛳️' → 2, 'foo' → 3.
    """
    count = 0
    i = 0
    cps = list(s)
    n = len(cps)
    while i < n:
        c = cps[i]
        cp = ord(c)
        cat = unicodedata.category(c)
        # Skip: ZWJ, VS, skin-tone, non-spacing combining
        if (
            cp == 0x200D
            or 0xFE00 <= cp <= 0xFE0F
            or 0x1F3FB <= cp <= 0x1F3FF
            or cat == "Mn"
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
                    # ZWJ: the immediately following grapheme base also joins
                    i += 1
            else:
                break
    return count
```

**Part 2 — `hermes_cli/tui/widgets/prose.py` additions**

Add at module level (after existing `_log` declaration, before class definitions):

```python
from hermes_cli.tui.widgets._grapheme import suffix_grapheme_count as _suffix_grapheme_count

# MSG-DEDUP Sub-fix C: max graphemes in the suffix delta for a prefix-extension rewrite.
# Rationale: real-world trailing additions are 1–3 graphemes (space + emoji + optional
# modifier). 6 allows space + ZWJ family (3 graphemes) + VS-16 + skin-tone with headroom,
# while excluding genuine continuation text (>6 graphemes of regular prose).
_PREFIX_EXTEND_MAX_GRAPHEMES: int = 6
```

**Part 3 — Sub-fix C branch in `write_inline`**

Insert the following block in `InlineProseLog.write_inline` after the Sub-fix B `return` statement (i.e., after line 113 in the current source, before `self._inline_lines[line_index] = line`). The location comment in code is `# MSG-DEDUP-H1 Sub-fix B` → insert immediately after its closing `return`.

```python
# MSG-DEDUP-H1 Sub-fix C: prefix-extension dedup (producer trailing-glyph re-emit).
# If the immediately preceding *inline* line is a strict prefix of the new plain
# and the suffix delta is small (≤ _PREFIX_EXTEND_MAX_GRAPHEMES graphemes), treat
# the new emission as a rewrite of that prior row, not a new row.
# Guard: skip for any line containing an ImageSpan on either side — image identity
# (span_index, image key) must be preserved and cannot be inferred from plain text alone.
# Note: `ImageSpan` is already imported at the top of write_inline (line 94); no
# re-import is needed here.
if (
    plain
    and not self._replaying
    and line_index > 0
    and (line_index - 1) in self._inline_lines
    and not any(isinstance(s, ImageSpan) for s in line)
    and not any(isinstance(s, ImageSpan) for s in self._inline_lines[line_index - 1])
):
    prev_plain = self._line_to_plain(self._inline_lines[line_index - 1])
    if (
        prev_plain
        and plain.startswith(prev_plain)
        and plain != prev_plain
        and _suffix_grapheme_count(plain[len(prev_plain):]) <= _PREFIX_EXTEND_MAX_GRAPHEMES
    ):
        # Rewrite the previous slot in place; _logical_count is not incremented.
        self._rewrite_inline(line_index - 1, line, text, plain)
        return
```

> **Note on `_source_ops` alignment:** `_rewrite_inline` patches `_source_ops` by scanning for the `line_index`-th inline-kind op. If `_source_ops` has been capped (oldest ops dropped), this counter may be misaligned and the patch may silently miss; the fallback is a visual refresh with no source-op corruption. This is a pre-existing limitation of `_rewrite_inline`, not introduced by Sub-fix C.

### Behavior table

| Prev plain | New plain | Suffix graphemes | ImageSpan in either line | Action |
|---|---|---|---|---|
| `1. Hantavirus on a Cruise Ship` | `1. Hantavirus on a Cruise Ship 🛳️` | 2 | no | rewrite N-1 |
| `bruh ok…out there` | `bruh ok…out there 🤿` | 2 | no | rewrite N-1 |
| `…stories` | `…stories 🚒 everything else…` | >6 | no | append (no rewrite) |
| `THE NEWS…` | `📺 THE NEWS…` | n/a (not a prefix) | no | append (no rewrite) |
| `foo` | `foobar baz qux quux corge` | >6 | no | append |
| anything | `prev_plain` exact | 0 | no | handled by Sub-fix B before Sub-fix C runs |
| `caption text` | `caption text 🛳️` | 2 | yes (ImageSpan in prev or new) | append (image guard) |
| `(plain write at N-1)` | `(inline at N, prefix match)` | ≤6 | no | append; N-1 not in `_inline_lines` so guard fails cleanly |

### Tests (12)

**TestSubfixCBasic (4 tests)**

- `test_trailing_emoji_dedup_collapses_pair` — emit `"1. Hantavirus on a Cruise Ship"` then `"1. Hantavirus on a Cruise Ship 🛳️"`; assert `len(_inline_lines) == 1` and `_line_to_plain(_inline_lines[0])` ends with `"🛳️"`.
- `test_trailing_emoji_dedup_paint_plan_replaced` — same pair; assert `_inline_paint[0]` is a newly built plan for the second line (verify by checking the built plan against `_build_paint_plan` called on the second line, or simply that it differs from the first-line plan).
- `test_trailing_emoji_dedup_logical_count_unchanged` — same pair; assert `_logical_count == 1` after both emits (Sub-fix C fires on the second emit and returns without calling `super().write_with_source()`, so the counter stays at 1 after the first emit).
- `test_emit_seen_old_plain_evicted` — same pair; assert the first plain (`"1. Hantavirus on a Cruise Ship"`) is absent from `_inline_emit_seen` and the second plain (`"... 🛳️"`) is present at index 0.

**TestSubfixCBoundaries (4 tests)**

- `test_continuation_paragraph_not_collapsed` — emit `"foo"` then `"foo bar baz qux quux corge grault"` (suffix `" bar baz qux quux corge grault"` > 6 graphemes); assert `len(_inline_lines) == 2`.
- `test_leading_emoji_change_not_collapsed` — emit `"THE NEWS…"` then `"📺 THE NEWS…"`; assert `len(_inline_lines) == 2` (new plain does not start with `prev_plain`).
- `test_exact_repeat_still_handled_by_subfix_b` — emit the same plain twice; assert Sub-fix B fires (check `caplog` for the warning at `"write_inline: duplicate plain text emit"`), NOT Sub-fix C.
- `test_replay_skips_subfix_c` — set `widget._replaying = True` before the second emit; assert both emits store separate entries (Sub-fix C checks `not self._replaying`).

**TestSubfixCGraphemes (2 tests)**

- `test_zwj_emoji_sequence_counts_as_one_grapheme` — `suffix_grapheme_count("👨‍👩‍👧") == 1`; assert a suffix of `" 👨‍👩‍👧"` (2 graphemes: space + family) triggers a rewrite.
- `test_skin_tone_modifier_counts_as_one` — `suffix_grapheme_count("👋🏽") == 1`; assert a suffix of `" 👋🏽"` triggers a rewrite.

**TestSubfixCEdges (2 tests)**

- `test_index_zero_no_predecessor` — emit a single line; `line_index == 0`, so `line_index > 0` is False and Sub-fix C is a no-op; assert `len(_inline_lines) == 1`.
- `test_subfix_c_does_not_fire_during_streaming_image_span` — construct a prev line containing an `ImageSpan`; emit a new inline line whose plain is a prefix-extension of the prev plain; assert `len(_inline_lines) == 2` (ImageSpan guard blocks the rewrite).

---

## Implementation order

Dependencies exist between parts — follow this order strictly:

1. **Create `hermes_cli/tui/widgets/_grapheme.py`** with `suffix_grapheme_count`. No other changes yet.
2. **Add the module-level import and `_PREFIX_EXTEND_MAX_GRAPHEMES` constant** in `prose.py`.
3. **Insert the Sub-fix C block** in `write_inline` after the Sub-fix B `return` and before `self._inline_lines[line_index] = line`.
4. **Land tests** in `tests/tui/test_msg_dedup_prefix.py`. Unit-test `suffix_grapheme_count` directly (do not depend on a mounted widget for the grapheme tests).
5. **Manually replay the news session** and confirm dedup fires on the duplicate list items.

---

## Test file layout

```python
# tests/tui/test_msg_dedup_prefix.py

class TestSubfixCBasic:        # 4 tests — trailing emoji collapse + state
class TestSubfixCBoundaries:   # 4 tests — leading emoji, long delta, exact repeat, replay
class TestSubfixCGraphemes:    # 2 tests — ZWJ + skin tone counted as 1
class TestSubfixCEdges:        # 2 tests — index 0, image span
# Total: 12 tests
```

Tests for `suffix_grapheme_count` do not require a Textual app; call the function directly from `_grapheme.py`. Tests for `write_inline` integration should use the `_make_inline_log` / `_make_line` helpers established in `test_msg_dedup.py` (copy the pattern; do not import from that file to avoid cross-test coupling).
