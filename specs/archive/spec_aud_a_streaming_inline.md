# Streaming — Inline Path Correctness Spec

**Status:** IMPLEMENTED  
**Date:** 2026-05-18  
**Branch base:** `feat/textual-migration`  
**Addresses:** H-SR-1, H-SR-2, H-SR-3, H-SR-4, M-SR-1, M-SR-2, M-SR-6  
**Test file:** `tests/tui/test_aud_a_streaming_inline.py`  
**Estimated tests:** 29  

---

## Summary

The streaming pipeline's inline-kind path has three correctness holes relative to the prose path: (1) the EOPD-3 ratchet drops ImageSpans when a new inline line is a prefix extension of the previous line; (2) `_apply_write_to_log`'s tail-window replay destroys all prior inline ImageSpans, not just the rewrite target; (3) inline emissions bypass `_dup_body_ring` entirely, violating streaming-concept I-2. A fourth independent issue is that the main response prose log never calls `set_streaming(True/False)`, so mid-stream resize triggers reflow that races the chokepoint (FM-5). Two medium issues round out the spec: scrolled-up rewrite bypasses the I-1 chokepoint, and `_inline_emit_seen` survives across turn boundaries.

---

## H-SR-1 — EOPD-3 ratchet drops ImageSpans on inline prefix-extension

### Problem

`commit_paragraph` (`response_flow.py:1007-1027`) runs EOPD-3 for `kind in ("prose", "inline")`. When an inline emission is a prefix-extension of the previous prose line, the branch calls:

```python
self._apply_write_to_log(idx, rich_text)  # line 1021
return True
```

`rich_text` here is the plain `Text` passed by `_commit_to_log_inline`. The `prev_has_image` guard at line 1021 only protects the previous entry from being rewritten; it does NOT prevent the ratchet from dropping the incoming `write_fn` data when the current emit carries an inline image. The caller has no retry path; spans vanish.

### Fix

Skip the EOPD-3 ratchet branch when `kind == "inline"` AND `write_fn is not None`:

```python
# response_flow.py, inside commit_paragraph, around line 1007
if kind == "prose" or (kind == "inline" and write_fn is None):
    if self._eopd3_ratchet_check(idx, rich_text):
        ...
        return True
# If kind=="inline" and write_fn is set, fall through to normal write_fn dispatch
```

Inline prefix-extension dedup belongs in `write_inline` (Sub-fix C), which handles it correctly without losing spans.

### Tests (5)

- `test_eopd3_skipped_for_inline_with_write_fn` — verify `write_fn` is called (not dropped) when inline line is prefix of previous prose line
- `test_eopd3_still_fires_for_inline_without_write_fn` — verify ratchet fires normally when `write_fn=None`
- `test_eopd3_fires_for_prose_always` — smoke check prose path unchanged
- `test_imagespans_survive_prefix_extension` — mount ImageSpan-producing `write_fn`, assert spans present in rendered output after prefix-extension scenario
- `test_commit_paragraph_returns_true_on_ratchet_inline_only_when_plain` — return value contract unchanged for `write_fn=None` inline

---

## H-SR-2 — `_apply_write_to_log` tail-replay destroys inline ImageSpans

### Problem

The tail-window rewrite (`response_flow.py:1262-1274`) calls:

```python
self._prose_log.clear()  # wipes InlineProseLog._inline_lines
for i, text in enumerate(self._log_texts[tail_start:], tail_start):
    self._prose_log.write_with_source(text, self._log_plains[i])
```

`clear()` wipes the widget's `_inline_lines` dict. Every inline-image line in the last 32 entries becomes plain text. The constraint at line 1226 only protects the *target* index; replay still walks past prior inline indices.

### Fix

Gate the tail-window replay on "no inline lines present in `tail_start..end`":

```python
# response_flow.py, _apply_write_to_log
has_inline_in_tail = any(
    i in self._prose_log._inline_lines
    for i in range(tail_start, self._logical_index)
)
if has_inline_in_tail:
    # single-entry in-place patch: only rewrite the target line
    self._prose_log._rewrite_text_at(logical_index, new_text, new_plain)
    return
# else: proceed with full tail-window clear+replay
```

Expose `_rewrite_text_at(idx, text, plain)` on `InlineProseLog` that replaces `_source_ops[idx]` and calls `write_with_source` at the right offset without clearing.

### Tests (6)

- `test_tail_replay_preserves_prior_inline_spans` — write 5 lines (mix prose+inline-image), trigger ISPD-1 rewrite on prose line 6, assert inline spans at lines 2 and 4 still present
- `test_tail_replay_no_inline_still_clears` — all-prose tail: verify clear+replay still fires (no regression)
- `test_rewrite_text_at_updates_correct_index` — unit test `_rewrite_text_at` updates `_source_ops[idx]` without touching others
- `test_apply_write_detects_inline_in_tail` — `has_inline_in_tail` logic with inline at various positions in the window
- `test_apply_write_skips_tail_replay_in_mixed_window` — end-to-end: emit inline-image at position 28, rewrite prose at 31, verify no span loss
- `test_apply_write_uses_full_replay_when_no_inline` — pure prose window: full clear+replay path taken

---

## H-SR-3 — Inline emissions bypass `_dup_body_ring` — violates concept I-2

### Problem

Both ring lookup (line 999) and ring-add (line 1041) are gated:
```python
if kind == "prose" and ...:
```

Inline emissions never participate in the engine ring. Concept I-2: "If `_ring_norm(A) == _ring_norm(B)` and both `A, B` are `KIND ∈ {PROSE, INLINE}`, the second emit is rejected." Duplicate inline lines ≥2 paragraphs apart with different trailing glyphs slip through Sub-fix B (plain equality, no `_ring_norm`) and Sub-fix C (immediate prefix only).

### Fix

Drop the `kind == "prose"` gate on both ring lookup and ring-add:

```python
# Ring lookup (~line 999):
_ring_key = _ring_norm(plain)
if _ring_key in self._dup_body_ring:
    ...
    return True

# Ring add (~line 1041):
self._dup_body_ring.add(_ring_key)
```

Add a STR2-2 carve-out only for the in-place rewrite path (the `_apply_write_to_log` call) where re-emitting the same normalized text is intentional. The carve-out is a `skip_ring=True` kwarg to `commit_paragraph`, defaulting False.

### Behavior table

| Scenario | Before fix | After fix |
|----------|-----------|-----------|
| Inline `:tada:` ≥2 para ago, same norm | Emits (duplicate) | Rejected by ring |
| Inline `:tada: 🎉` after `:tada:` (different trailing) | Emits (duplicate — M-SR-6) | Rejected by ring (same `_ring_norm`) |
| Prose line same as prior inline | Already rejected (prose ring) | Still rejected |
| In-place rewrite (ISPD-1) | Bypasses ring via direct call | Bypasses ring via `skip_ring=True` |

### Tests (5)

- `test_inline_kind_participates_in_dup_ring_lookup` — emit inline line, advance 5 prose lines, re-emit same inline → rejected
- `test_inline_ring_uses_ring_norm_not_plain` — `:tada:` then `:tada: 🎉` (different plain, same `_ring_norm`) → second rejected
- `test_ring_add_fires_for_inline` — assert ring size increases after inline emit
- `test_rewrite_skip_ring_bypasses` — `commit_paragraph(..., skip_ring=True)` does not check or update ring
- `test_prose_ring_unchanged` — prose path still participates in ring (no regression)

---

## H-SR-4 — Response prose log never calls `set_streaming(True)` — reflow races mid-stream

### Problem

`CopyableRichLog._streaming_active` defers `_do_reflow` while content is arriving (`hermes_cli/tui/widgets/renderers.py:401`). The reasoning log and code blocks call `set_streaming(True/False)`. The main response prose log (used by `ResponseFlowEngine._prose_log`) **never** has `set_streaming(True)` called. On resize mid-turn, `on_resize` schedules `_do_reflow`, the guard sees `False`, and reflow races `_apply_write_to_log` — FM-5 "reflow ghost replay."

### Fix

In `MessagePanel` (or wherever the response prose log is mounted):

```python
# MessagePanel.new_response_section (or equivalent)
self._prose_log.set_streaming(True)

# MessagePanel.finalize_response / engine flush()
self._prose_log.set_streaming(False)
```

Also ensure `ResponseFlowEngine.flush()` calls `set_streaming(False)` on the prose log on turn end, even if `finalize_response` was not called (abort path).

### Tests (4)

- `test_prose_log_streaming_set_on_new_response` — assert `_streaming_active=True` after `new_response_section()`
- `test_prose_log_streaming_cleared_on_flush` — assert `_streaming_active=False` after `engine.flush()`
- `test_reflow_deferred_during_streaming` — simulate resize: `_do_reflow` NOT called while `_streaming_active=True`
- `test_reflow_fires_after_flush` — simulate resize then flush: `_do_reflow` fires after `set_streaming(False)`

---

## M-SR-1 — Scrolled-up rewrite path bypasses I-1 chokepoint

### Problem

`response_flow.py:1258-1260` calls `write_with_source` directly when scrolled-up, bypassing `commit_paragraph`. `_logical_index` and `_log_texts` diverge from widget state.

### Fix

Route the scrolled-up branch through a new `kind="rewrite_append"` variant of `commit_paragraph`:

```python
# Inside _apply_write_to_log, scrolled-up branch:
self.commit_paragraph(new_text, new_plain, kind="rewrite_append", skip_ring=True)
```

`kind="rewrite_append"` does NOT advance `_logical_index` — the original `commit_paragraph` that created the line already advanced it, and a second increment would double-count and corrupt the index. It also does not append to `_log_texts`/`_log_plains` — the caller at lines 1247-1248 has already mutated those arrays in-place. Its sole purpose is to route the visual write through the single I-1 `write_fn` site. Ring and ratchet checks are also skipped (`skip_ring=True`).

### Tests (3)

- `test_scrolled_up_rewrite_does_not_advance_logical_index` — `_logical_index` is UNCHANGED after scrolled-up rewrite
- `test_scrolled_up_rewrite_no_double_append` — `len(_log_texts)` is unchanged (no second append) after scrolled-up rewrite
- `test_scrolled_up_rewrite_does_not_double_emit` — `skip_ring=True` prevents ring participation

---

## M-SR-2 — `_inline_emit_seen` survives across turn boundaries

### Problem

`engine.flush()` clears `_dup_body_ring` but not `InlineProseLog._inline_emit_seen`. A legitimate re-emission of identical plain text in a later turn is silently dropped with `_log.warning`.

### Fix

```python
# response_flow.py, engine.flush() after _dup_body_ring.clear():
if hasattr(self._prose_log, "_inline_emit_seen"):
    self._prose_log._inline_emit_seen.clear()
```

Or expose `InlineProseLog.reset_dedup()` and call it from `flush()`.

### Tests (2)

- `test_inline_emit_seen_cleared_on_flush` — emit inline line, flush, re-emit same line → accepted (not warned/dropped)
- `test_inline_emit_seen_dedup_still_works_within_turn` — emit, re-emit within same turn → still dropped

---

## M-SR-6 — `_inline_emit_seen` uses raw `plain` key, not `_ring_norm`

### Problem

Sub-fix B keys on `plain`, not `_ring_norm(plain)`. `:tada:` and `:tada: 🎉` hash differently — duplicate inline line on screen. This is fixed at the engine level by H-SR-3 (inline participates in ring with `_ring_norm`). Once H-SR-3 lands, Sub-fix B is redundant for cross-paragraph dedup.

### Fix

After H-SR-3 is implemented: keep Sub-fix B as a within-paragraph guard (it catches immediate duplicates cheaper than ring lookup), but update the key to `_ring_norm(plain)`. To avoid prose→response_flow coupling, move `_ring_norm` to a new shared module `hermes_cli/tui/_dedup_utils.py` and import from there in both files:

1. **Create** `hermes_cli/tui/_dedup_utils.py` — move `_ring_norm` here (not copy; delete from `response_flow.py`).
2. **Update** `response_flow.py` — replace the definition with `from hermes_cli.tui._dedup_utils import _ring_norm`.
3. **Update** `prose.py` — import from `_dedup_utils`, not `response_flow`:

```python
# prose.py, around line 116:
from hermes_cli.tui._dedup_utils import _ring_norm
_key = _ring_norm(plain)
if _key in self._inline_emit_seen:
    ...
```

### Tests (4)

- `test_sub_fix_b_uses_ring_norm` — `:tada:` then `:tada: 🎉` within same paragraph: second dropped (same `_ring_norm`)
- `test_sub_fix_b_distinct_norms_both_emit` — `:tada:` then `:party:` both allowed (different `_ring_norm`)
- `test_sub_fix_b_still_catches_exact_duplicates` — identical plain text within paragraph still dropped
- `test_dedup_utils_single_source_of_truth` — assert `_ring_norm` is not defined in `response_flow.py` or `prose.py` (i.e. the name does not appear in `inspect.getsource()` for either module as a `def _ring_norm`); assert it is importable from `_dedup_utils`

---

## Implementation order

1. **H-SR-4** first — zero risk; adds set/clear calls around turn lifecycle. Unblocks reflow test isolation.
2. **H-SR-3** — ring participation for inline. Required before M-SR-6 fix makes sense.
3. **M-SR-6** — update Sub-fix B key after ring is wired.
4. **H-SR-1** — EOPD-3 carve-out for inline-with-write_fn. Depends on understanding `write_fn` call sites.
5. **H-SR-2** — tail-replay protection. Requires `_rewrite_text_at` helper on `InlineProseLog`.
6. **M-SR-1** — chokepoint routing for scrolled-up. Low risk but needs `kind="rewrite_append"` added.
7. **M-SR-2** — flush dedup. Trivial, last.

---

## Test file layout

```python
# tests/tui/test_aud_a_streaming_inline.py

class TestEOPD3InlineCarveout:     # 5 tests  (H-SR-1)
class TestTailReplayInlineGuard:   # 6 tests  (H-SR-2)
class TestInlineRingParticipation: # 5 tests  (H-SR-3)
class TestStreamingActiveGate:     # 4 tests  (H-SR-4)
class TestScrolledUpChokepoint:    # 3 tests  (M-SR-1)
class TestInlineEmitSeenReset:     # 2 tests  (M-SR-2)
class TestSubFixBRingNorm:         # 4 tests  (M-SR-6)
# Total: 29 tests
```

Tests use `types.SimpleNamespace` stubs for the prose log and engine; no full DOM mount unless widget mounting is required to exercise reactive paths.
