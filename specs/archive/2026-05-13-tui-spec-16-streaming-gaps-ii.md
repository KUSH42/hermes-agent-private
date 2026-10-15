# TUI Spec 16 — Streaming gaps II

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md` (STR2-1..25)
**Severity:** HIGH (STR2-1..5); MED (STR2-6..17); LOW (STR2-18..25)
**Test file:** `tests/tui/test_streaming_gaps_ii.py`
**Estimated tests:** ~35

---

## Summary

Survivor streaming-pipeline issues after specs 07/08/09 + ISPD-1, CSDP-1/2, ESF, SCLB, MCL-1. Most consequential: (1) `flush()` IN_MATH branch forgets to close an orphaned `_active_block` left by `_handle_unknown_state` recovery; (2) `_commit_to_log_inline`'s ISPD-1 rewrite path routes through `_apply_write_to_log`, which destroys the previous line's ImageSpans (the contract `_apply_write_to_log` is documented to forbid); (3) the trailing-emoji regex is over-greedy — `☀-➿` covers arrows `← → ↑ ↓` and check-marks `✓ ✗`; lines ending in arrows dedup against unmarked siblings; (4) `PartialJSONCodeExtractor.feed` is quadratic on `code` field via per-char `self._buf[1:]` slicing; (5) UTF-16 surrogate pairs (`😀`) emit two lone surrogates, breaking downstream `encode('utf-8')`.

Adds an `ILRING-1` invariant gate: every commit chokepoint that emits user-visible body must update `_dup_body_ring` at the same point — the asymmetry between `_commit_to_log` and `_commit_to_log_inline` is exactly the kind of regression the dual-chokepoint pattern was meant to prevent.

---

## STR2-1 [HIGH] `flush()` IN_MATH orphan `_active_block`

### Problem
`response_flow.py:1828-1849`. `flush()`'s state branches are if/elif. The IN_MATH branch (1828) closes math state but never `_active_block.flush()`. The IN_CODE / IN_INDENTED_CODE branches (1835, 1846) close their active blocks. If `_handle_unknown_state` recovery left `_active_block` non-None while state retargeted to IN_MATH, the block leaks past turn end (visible as a stranded streaming widget).

### Fix
After the IN_MATH branch closes math, defensively flush any active block:
```python
if self._state == "IN_MATH":
    ...existing math close...
    if self._active_block is not None:
        try:
            self._active_block.flush()
        except Exception:
            _log.exception("flush(): IN_MATH active_block.flush raised")
        self._active_block = None
```

### Tests (1)
- `test_flush_in_math_with_orphan_active_block` — set `_state="IN_MATH"`, `_active_block=MagicMock(spec=["flush"])`, call `flush()`, assert `_active_block.flush()` called once, `_active_block is None`.

---

## STR2-2 [HIGH] `_commit_to_log_inline` ISPD-1 destroys prev-line ImageSpans

### Problem
`response_flow.py:990-993` (rewrite path) vs `1730-1745` (image probe). When `_commit_to_log_inline` detects a trailing-emoji dup against `_log_plains[-1]` and the incoming is longer, it calls `_apply_write_to_log(idx, rich_text)`. `_apply_write_to_log` clears+rewrites everything via `write_with_source`. If the previous entry was itself an inline-image line (`_log_texts[-1]` carries ImageSpans), those spans are destroyed — the image renders as plain Unicode shortcode.

### Fix
Before calling `_apply_write_to_log` in `_commit_to_log_inline`, probe `_log_texts[-1]` for any ImageSpan (reuse the existing probe at 1733). If found, **skip the rewrite** and drop the incoming line (the existing image-bearing entry stays as-is). Add a debug log.

```python
def _commit_to_log_inline(self, spans, rich_text, plain):
    if self._log_plains:
        last = self._log_plains[-1]
        norm_last = _normalise_trailing_emoji(last)
        norm_incoming = _normalise_trailing_emoji(plain)
        if (norm_last != last or norm_incoming != plain) and norm_last == norm_incoming:
            if len(plain) > len(last):
                # STR2-2: never rewrite a prev line that carries ImageSpans.
                prev_has_image = any(
                    isinstance(s, ImageSpan) for s in getattr(self._log_texts[-1], "spans", [])
                )
                if not prev_has_image:
                    self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
                else:
                    _log.debug("STR2-2: ISPD-1 rewrite skipped (prev has ImageSpan)")
            return
    ...rest unchanged...
```

### Tests (2)
- `test_commit_inline_skips_rewrite_when_prev_has_image_span` — seed `_log_texts[-1]` with ImageSpan; call `_commit_to_log_inline` with trailing-emoji-dup; assert `_apply_write_to_log` NOT called.
- `test_commit_inline_rewrites_when_prev_plain` — seed `_log_texts[-1]` with no ImageSpan; same input; assert `_apply_write_to_log` called once.

---

## STR2-3 [HIGH] `_TRAILING_EMOJI_RE` over-greedy

### Problem
`response_flow.py:242-244`:
```python
_TRAILING_EMOJI_RE = re.compile(
    r"(?:\s*[\U0001F300-\U0001FAFF☀-➿‍️])+\s*$"
)
```
The class:
- `☀-➿` = U+2600..U+27BF — includes `✓ ✗ ✘ ← → ↑ ↓ ↔ ☆ ★ ☑ ☢ ☮ ✂ ✈ ✉ ✏ ✓ ✗`, etc.
- Bare `‍` (U+200D ZWJ) is treated as a grapheme.
- Bare `️` (U+FE0F variation selector) likewise.

A line ending in `→` or `✓` is treated as "trailing emoji" and dedup'd against the unmarked sibling. Bare ZWJ at end of line consumed as a "grapheme" — corrupts comparisons.

### Fix
Narrow the class:
1. Drop the `☀-➿` blanket range from both regexes that use it: `_TRAILING_EMOJI_RE` (line 242) **and** `_STRAY_ROLE_GLYPH_RE` (line 254). Replace with an explicit allowlist of emoji-like codepoints actually used as decorative emoji (`✅✨⚠❌❎❓❔❕❗➕➖➗`); deliberately omit arrows and check-marks (which carry meaning).
2. Restrict ZWJ/FE0F to "must follow a base emoji" — use a non-capturing group anchored to the preceding range, not as standalone graphemes in the class.

Proposed:
```python
_BASE = r"[\U0001F300-\U0001FAFF✨✅⚠❌❎❓-❗➕-➗]"
_MOD = r"[‍️]"
_TRAILING_EMOJI_RE = re.compile(rf"(?:\s*{_BASE}{_MOD}*)+\s*$")
_STRAY_ROLE_GLYPH_RE = re.compile(rf"^({_BASE})\s(?=[A-Z0-9])")
```

Both regexes must be updated atomically — a mismatch leaves the dedup logic inconsistent.

### Tests (3)
- `test_arrow_line_not_dedup` — two lines `"Run me →"` and `"Run me"`; `_normalise_trailing_emoji` returns them as distinct.
- `test_check_mark_line_not_dedup` — `"Done ✓"` vs `"Done"`; distinct.
- `test_real_emoji_still_dedup` — `"hi 👋"` vs `"hi 👋✨"`; same normalised form.

---

## STR2-4 [HIGH] `PartialJSONCodeExtractor.feed` O(n²)

### Problem
`partial_json.py:71-152`. Both `in_string` and `unicode_escape` arms execute `ch = self._buf[0]; self._buf = self._buf[1:]` per character. For a 2 MB `code` field, worst-case ~10^12 ops.

### Fix
Track `self._pos: int = 0` into `self._buf`; only slice when bailing at a break boundary or end of feed. Module-internal change; public interface unchanged.

Skeleton:
```python
def feed(self, chunk: str) -> str:
    self._buf += chunk
    out: list[str] = []
    while self._pos < len(self._buf):
        ch = self._buf[self._pos]
        if self._state == "in_string":
            ...append to out; self._pos += 1...
        elif self._state == "unicode_escape":
            ...
        else:
            break
    self._buf = self._buf[self._pos:]
    self._pos = 0
    return "".join(out)
```

### Tests (2)
- `test_partial_json_large_code_perf` — feed a 2 MB string; assert completes in <500ms.
- `test_partial_json_streaming_chunked` — feed 1-char at a time; assert same output as single-chunk feed.

---

## STR2-5 [HIGH] `PartialJSONCodeExtractor` lone surrogates

### Problem
`partial_json.py:143-156`. Decodes `\uD83D` as `chr(0xD83D)` (a lone surrogate), then `\uDE00` as `chr(0xDE00)` — emits two lone surrogates instead of one combined codepoint `😀`. Downstream `.encode('utf-8')` raises `UnicodeEncodeError`.

### Fix
After decoding a `\u` escape:
1. If 0xD800 ≤ cp ≤ 0xDBFF (high surrogate): hold it in `self._pending_high`; do NOT emit.
2. On next escape:
   - If 0xDC00 ≤ cp ≤ 0xDFFF (low): emit `chr(((hi - 0xD800) << 10) | (lo - 0xDC00) + 0x10000)`.
   - Otherwise: emit `�` for the held high, then process the new escape normally.
3. On end of escape arm with held high and incoming non-`\u` byte: emit `�`, drop pending.

### Tests (3)
- `test_surrogate_pair_combines` — `'\\uD83D\\uDE00'` → `'😀'`.
- `test_lone_high_surrogate_replaced` — `'\\uD83D"'` → `'�"'`.
- `test_lone_low_surrogate_replaced` — `'\\uDE00'` → `'�'`.

---

## STR2-6 — STR2-17 [MED]

Bundled fixes:
- **STR2-6:** Update the misleading comment at `response_flow.py:1444` to document what `_prev_raw` actually tracks. (Comment-only change; no logic change. The `_skip_next_prev_raw_update` flag approach is not used here — the existing `try/finally` in `process_line` handles the ordering correctly.)
- **STR2-7:** Tag `_get_prose_width`'s bare except with `il-ex-1-exempt` AND delegate to `_resolve_log_width()` for correct cascade.
- **STR2-8:** Reorder `_emit_rule`: call `_sync_prose_log()` first, then ring check.
- **STR2-9:** Document/`assert state == NORMAL` in `_dispatch_prose` inline-math substitution.
- **STR2-10:** Math worker's `_render_worker` must `os.unlink(path)` when `_mount_math_image` fails on detached panel.
- **STR2-11:** Either return placeholder `"…"` from `microcopy_line`'s unhandled-category branch, OR log at warning so dev sees it.
- **STR2-12:** Add `if self._abandoned: return` alongside the `_completed` check in `_update_microcopy`.
- **STR2-13:** **Move `_dup_body_ring` append into `_commit_to_log`** (mirror `_commit_to_log_inline`'s line 970). Currently only inline-image and `_guard_cumulative_prefix` paths update the ring; primary commits don't. Add ILRING-1 invariant gate.
- **STR2-14:** Either lock prose_log identity for the duration of `_render_footnote_section`, OR call `_sync_prose_log()` inside the loop.
- **STR2-15:** Initialise `self._last_prose_plain: str | None = None` in `_init_fields` (line 747 of `response_flow.py`). Note: the existing read site uses `getattr(self, "_last_prose_plain", None)` defensively (line 1093), so this is a hygiene fix not a correctness emergency — but `_init_fields` is the canonical location for all per-turn fields and the `getattr` guard masks the absence.
- **STR2-16:** Add `self._partial = ""` after `self._state = "NORMAL"` in `_route_partial`'s exception handler.
- **STR2-17:** Do NOT remove the `combined_key` ring append in `_emit_rule` (lines 2189-2190). Code review shows it is live and intentional — the comment at lines 2185-2186 ("the composite is independently ring-tracked") explains the purpose: a standalone heading with the same text must still be allowed to emit after the combined heading+rule, which requires the composite `plain + "\n---"` key to be ring-tracked separately from `plain` alone. STR2-17 finding is **retracted**.

### Invariant gate: ILRING-1
AST-scan: every commit chokepoint method that calls `self._log_plains.append(...)` must also call `self._dup_body_ring.append(_normalise_trailing_emoji(plain))` within 5 statements of that append, OR carry a `# il-ring-exempt: <reason>` comment. Covers `_commit_to_log` and `_commit_to_log_inline`.

### Tests (~15)
One per item plus the ILRING-1 invariant.

---

## STR2-18 — STR2-25 [LOW]

Bundled hygiene:
- **STR2-18:** Extend `_LITERAL_ANSI_RE` alternation: `(\\x1b|\\033|\\u001b)\[…`.
- **STR2-19:** Document AGENT-skips-`_microcopy_text` invariant, OR have `_thinking_shimmer` not pre-pend the gutter.
- **STR2-20:** Drop the inner `text[:_CLASSIFY_MAX_BYTES]` slice in `_cached_classify` (callers already truncate).
- **STR2-21:** Call `self._block_buf.reset()` (add the method) at end of `flush()`.
- **STR2-22:** Move `InlineImageCache._render`'s TGP write off the render path; pre-render in a scheduled step.
- **STR2-23:** Override `_DimRichLogProxy.clear()` to also clear `_plain_list`.
- **STR2-24:** Add defensive `_flush_pending_heading()` at the top of `_mount_nonprose_block`.
- **STR2-25:** Add per-turn `_emoji_mount_count` to `_write_prose_inline_emojis` mirroring `_MAX_EMOJI_MOUNTS`.

### Tests (~8)
One per item, scoped tight.

---

## Implementation order

Phase 1 (HIGH correctness): STR2-1, STR2-2, STR2-3, STR2-4, STR2-5.
Phase 2 (MED dedup ring + state hygiene): STR2-13 (+ ILRING-1), STR2-8, STR2-15, STR2-16, STR2-17, STR2-12.
Phase 3 (MED rendering): STR2-6, STR2-7, STR2-9, STR2-10, STR2-11, STR2-14.
Phase 4 (LOW): STR2-18..25.
