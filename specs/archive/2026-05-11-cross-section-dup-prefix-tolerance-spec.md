# Stream — Cross-Section Dup Prefix Tolerance Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** Screenshot audit 2026-05-11 issues A1 + A2
**Test file:** `tests/tui/test_stream_cumulative_dedup.py` (extend) and `tests/tui/test_cross_section_dup_prefix.py` (new)
**Estimated tests:** 10

---

## Summary

The cumulative-prefix collapser (`_guard_cumulative_prefix`, SCP project) compares incoming prose against `_guard_last_plain` using exact `str.startswith` / equality. When the model re-emits a previously committed section with a single extra leading glyph (e.g. an author-avatar emoji `🐸` / `🎨` prepended to the duplicate copy of a section title), the equality check fails and the duplicate gets through. The leading glyph itself comes from a role-icon escape that should never be rendered into the prose stream — its presence is what defeats dedup, and it is also a visible artifact in its own right.

This spec adds (1) a sanitizer that strips a single leading isolated-emoji-codepoint from prose lines that start with a section-title pattern (`UPPER ... — ...` or `UPPER` ≥ 4 chars), so the artifact never reaches the log; and (2) a small bounded ring of recently committed section bodies in the cumulative collapser to reject exact-match re-commits even when tracking is False (i.e., after an intervening non-prefix line reset the state machine).

The two fixes are coupled for the glyph-prefixed case: fixing only (2) still lets the artifact render if the glyph-prefixed duplicate is the *first* emission in a tracking-False state. Fixing only (1) still allows clean duplicates to slip through when tracking has been reset. For clean (non-glyph-prefixed) duplicates, (2) alone is sufficient.

---

## CSDP-1 — Strip leading isolated-emoji-codepoint from section-title prose

### Problem

In the audited capture, the second copy of section titles render as:

```
🐸 HANTASUS ON A CRUISE SHIP (WTF)
🎨 GEN Z VS BOOMERS — JOB MARKET EDITION
```

The emoji is not part of the upstream model content for these titles; it is a *role-avatar glyph* leaking from a chat-role nameplate path (likely a nameplate escape state machine that misclassified the re-emission as a new role boundary). The first emission of each title was clean (`HANTASUS ON A CRUISE SHIP (WTF)`). So the second prefix `🐸 ` / `🎨 ` is a re-emission artifact, not a model output.

Owner path: `hermes_cli/tui/response_flow.py`. The prose entry points that need guarding:

- `_write_prose` (`response_flow.py:977`) — main prose entry (False-return path from emoji method)
- `_write_prose_inline_emojis` (`response_flow.py:1538`) — True-return path for lines with inline shortcodes

### Fix

Add a module-level pre-filter `_strip_stray_role_glyph_prefix(plain, rich_text)` invoked at the **top** of both `_write_prose` and `_write_prose_inline_emojis`, *before* any other processing including the NEP-3 block and `_guard_cumulative_prefix`.

```python
_SECTION_TITLE_RE = re.compile(r"^[A-Z0-9][A-Z0-9 \-—:'\"().]{3,}$")
# Matches exactly one BMP/SMP emoji codepoint (not a full grapheme cluster)
# followed by a single space, lookahead on uppercase.
# Two ranges covered:
#   \U0001F300-\U0001FAFF — SMP emoji (🐸 U+1F438, 🎨 U+1F3A8, most role avatars)
#   ☀-➿ (U+2600-U+27BF) — BMP Misc Symbols + Dingbats (⭐, ☀, ♟ etc.)
# Both are included defensively; audited cases are SMP only.
_STRAY_ROLE_GLYPH_RE = re.compile(
    r"^([\U0001F300-\U0001FAFF☀-➿])\s(?=[A-Z0-9])"
)

def _strip_stray_role_glyph_prefix(plain: str, rich_text: "Text") -> tuple[str, "Text"]:
    m = _STRAY_ROLE_GLYPH_RE.match(plain)
    if not m:
        return plain, rich_text
    tail = plain[m.end():]
    if not _SECTION_TITLE_RE.match(tail):
        return plain, rich_text  # not a section-title shape; leave alone
    offset = m.end()
    return tail, rich_text[offset:]  # Text[n:] slices by character index, matching plain
```

Wire at top of both writers:

```python
def _write_prose(self, rich_text, plain):
    plain, rich_text = _strip_stray_role_glyph_prefix(plain, rich_text)
    guarded = self._guard_cumulative_prefix(plain)
    # ...

def _write_prose_inline_emojis(self, rich_text, plain):
    plain, rich_text = _strip_stray_role_glyph_prefix(plain, rich_text)
    # NEP-3 block follows immediately. Because the strip runs first, NEP-3
    # receives the already-stripped `plain`. The _log_plains entries that NEP-3
    # reads were committed stripped as well (CSDP-1 ran at their commit time),
    # so both sides of the `plain.rstrip() == _nep3_stripped` comparison are
    # consistent — no special handling required in the NEP-3 block itself.
    # ...
```

**Path asymmetry**: `_write_prose_inline_emojis` returns `bool`. When it returns `False`, the caller applies `_substitute_unicode_shortcodes` and then calls `_write_prose`. Shortcode substitution converts `:name:` tokens to emoji codepoints but does not touch the stray role-avatar glyph prefix, so the stray glyph is still present when `_write_prose` receives the text. The strip inside `_write_prose_inline_emojis` had no effect on the False-return path; `_write_prose` must strip independently. Each entry point's strip is effective only for the path it actually commits; neither is redundant.

### Behavior table

| Input prose | Action |
|---|---|
| `🐸 HANTASUS ON A CRUISE SHIP (WTF)` | strip → `HANTASUS ON A CRUISE SHIP (WTF)` |
| `🎨 GEN Z VS BOOMERS — JOB MARKET EDITION` | strip → `GEN Z VS BOOMERS — JOB MARKET EDITION` |
| `🐸 hello world` (lowercase) | pass through |
| `🐸 ABC` (3 chars, below threshold) | pass through |
| `HANTASUS ON A CRUISE SHIP` (no leading glyph) | pass through |
| `🐸🎨 HANTASUS` (two codepoints before space) | pass through — regex matches exactly one codepoint |
| First emit `🐸 HANTASUS …` | strip → `HANTASUS …`; committed + recorded in ring |
| Re-emit `🐸 HANTASUS …` (same section) | strip → `HANTASUS …`; matches ring entry → dropped (CSDP-2) |

### Tests (5)

- `test_strip_stray_role_glyph_section_title` — `🐸 HANTASUS …` → `HANTASUS …`
- `test_strip_preserves_normal_lowercase` — `🐸 hello world` unchanged
- `test_strip_preserves_short_uppercase` — `🐸 ABC` unchanged (< 4 char threshold)
- `test_strip_preserves_no_glyph` — `HANTASUS …` unchanged (no-op fast path)
- `test_strip_rich_text_offset_preserved` — build a Rich `Text("🐸 HANTASUS …")` with a bold span covering the `HANTASUS` substring; after stripping, assert the returned `rich_text` starts at char 0 with that bold span still present at the correct relative offset (i.e., `rich_text._spans[0].start == 0` and the span style is bold)

---

## CSDP-2 — Ring-based cross-section dedup for tracking-False re-emissions

### Problem

`_guard_cumulative_prefix` (`response_flow.py:926`) treats `_guard_last_plain == plain` as the exact-repeat signal. When CSDP-1 strips the leading glyph from a duplicate emission, the *sanitized* `plain` now exactly matches `_guard_last_plain`, and the existing equality branch already returns `None` while `_guard_tracking is True`. **No collapser code change is needed for the tracking-True case.**

But: the audit also shows two clean section bodies re-emitted later in the stream without the collapser catching them. That suggests `_guard_tracking` was reset (`tracking=False`) between the first emission and the duplicate by an intervening non-prefix line (e.g. the TitledRule). When tracking is False, the equality branch (line 951) **does not drop**; it passes through as "intentional repeated rule".

### Fix

Add a bounded ring (`collections.deque`) of recently committed section bodies. Reject exact-match re-commits even when tracking is False, gated on minimum length to avoid suppressing short separators (e.g. `---`) that legitimately recur.

```python
from collections import deque

_DUP_BODY_RING_SIZE = 8
_DUP_BODY_MIN_LEN = 40  # chars; below this, treat as separator-class

def _guard_cumulative_prefix(self, plain: str) -> Optional[str]:
    # ... existing logic ...
    if plain == last:
        if self._guard_tracking:
            return None  # existing
        # NEW: also drop if we've recently committed this exact body
        if len(plain) >= _DUP_BODY_MIN_LEN and plain in self._dup_body_ring:
            _log.debug("CSDP-2: cross-section dup drop; len=%d", len(plain))
            return None
        self._guard_last_plain = plain
        # record into ring (deque enforces bound automatically)
        if len(plain) >= _DUP_BODY_MIN_LEN:
            self._dup_body_ring.append(plain)
        return plain
```

Initialise `self._dup_body_ring: deque[str] = deque(maxlen=_DUP_BODY_RING_SIZE)` in the same `__init__` block that sets `_guard_last_plain`.

**Reset semantics** — `_dup_body_ring` must be reset (`.clear()`) at the same two sites that reset `_guard_last_plain`:

1. `_reset_log_state()` (currently line 860) — called on log replacement; stale ring entries from the old log must not persist.
2. The per-turn reset block (currently line 1766) — ring must not accumulate across turns; cross-turn suppression would be a false positive.

Both sites should mirror:
```python
self._guard_last_plain = None      # existing
self._guard_tracking = False       # existing
self._dup_body_ring.clear()        # NEW: reset with the other two
```

**Prose-path ring coverage** — Bodies committed via `_write_prose` pass through `_guard_cumulative_prefix`, which handles ring append directly in the CSDP-2 pseudocode above. No additional wiring needed in `_write_prose` itself.

**Emoji-path coverage** — `_write_prose_inline_emojis` never calls `_guard_cumulative_prefix`; it manually updates `_guard_last_plain` at line 1627. To ensure bodies committed via the emoji path are also tracked in the ring (enabling CSDP-2 to suppress their duplicates), add the following immediately after the existing `self._guard_last_plain = plain` in `_write_prose_inline_emojis`:

```python
self._guard_last_plain = plain  # existing (line 1627)
if len(plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(plain)
```

Note: `self._guard_last_plain = plain` (and therefore the ring append) lives inside the `write_inline` branch (`else` arm of the `prev_idx is not None and prev_plain and plain.startswith(prev_plain)` check). The other arm calls `_apply_write_to_log` for emoji-suffix rewrite of the previous line — that path does not update `_guard_last_plain` or the ring, which is correct: a rewrite is not a new body commit, so no new ring entry is warranted.

**Coupling note** — CSDP-2 is not universally dependent on CSDP-1. CSDP-2 catches any exact-match cross-section re-emission for bodies ≥ 40 chars. CSDP-1 is a prerequisite specifically for the *glyph-prefixed duplicate* case: without the strip, the glyph-prefixed `plain` doesn't match the clean ring entry, so CSDP-2 misses it.

### Behavior table

| Scenario | Tracking | Body in ring | Length | Result |
|---|---|---|---|---|
| First emission of long section body | False | no | ≥ 40 | commit + record in ring |
| Re-emission of same body later | False | yes | ≥ 40 | drop |
| Repeated `---` rule line | False | yes | < 40 | commit (not dup-class, ring not updated) |
| Forward extension of tracked prefix | True | n/a | n/a | commit tail (unchanged) |
| Backward slide while tracking | True | n/a | n/a | drop (unchanged) |
| First emit via emoji path (long body) | n/a | no | ≥ 40 | commit + record in ring via manual path |
| Re-emit of emoji-path body | False | yes | ≥ 40 | drop |

### Tests (5)

- `test_dup_body_ring_drops_re_emission` — emit body A (≥40 chars), emit B, emit A again → second A dropped
- `test_dup_body_ring_preserves_rules` — emit `---` 5× → all pass (under min len, ring not updated)
- `test_dup_body_ring_bounded` — emit 10 distinct long bodies, first one re-emitted → passes (evicted from ring)
- `test_dup_body_ring_interacts_with_tracking` — forward extension then exact repeat → drops via existing tracking branch (CSDP-2 path not engaged)
- `test_cross_section_audit_regression` — instantiate a real `ResponseFlow` object; replay HANTASUS/GEN Z dup pattern from audit (first clean emit, TitledRule interleave, second glyph-prefixed re-emit); assert both duplicates are dropped and `_prose_log` entries contain only one copy of each title

---

## Implementation order

1. CSDP-1 first — sanitizer is idempotent (fast-path on absent glyph). Lands the visible-artifact fix immediately and normalises inputs for CSDP-2's ring match in the glyph-prefixed case.
2. CSDP-2 second — add ring init/reset/update, collapser branch, emoji-path update.

---

## Test file layout

```python
# tests/tui/test_cross_section_dup_prefix.py

class TestCSDP1StripStrayRoleGlyph: ...     # 5 tests
class TestCSDP2DupBodyRing: ...              # 5 tests
# Total: 10 tests
```
