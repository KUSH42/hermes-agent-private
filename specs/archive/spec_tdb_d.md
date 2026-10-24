# Spec TDB-D: Streaming Pipeline Invariant Violations
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-ST-1..H-ST-7; streaming-concept.md invariants I-1, I-2, I-3, I-4

---

## Problem

Seven defects in `response_flow.py` / `inline_prose.py` that violate the streaming pipeline's formal invariants:

| ID | Invariant | Defect |
|---|---|---|
| H-ST-1 | I-2 (exactly-once) | Ring check runs after EOPD-3 ratchet; prefix-extended paragraph in ring bypasses dedup |
| H-ST-2 | I-1 (single chokepoint) | ISPD-2 exact-equal check duplicated in wrappers (`_commit_to_log`, `_commit_to_log_inline`) but missing in `_do_commit` |
| H-ST-3 | I-2 (exactly-once) | `_commit_to_log_inline` does not apply EOPD-3 ratchet; image-bearing prefix-extensions create new entries on every chunk |
| H-ST-4 | I-2 (FIFO eviction) | `deque.remove()` on hot path is O(n) and breaks FIFO eviction order claimed in concept doc |
| H-ST-5 | I-3 (overflow assertion) | `assert` stripped by `python -O`; ring overflow invariant has no runtime enforcement in production |
| H-ST-6 | I-1 (single chokepoint) | `_write_prose_inline_emojis` calls `_apply_write_to_log` directly without consulting ring; FM-3 emoji cross-gap dups not caught |
| H-ST-7 | I-4 (flush reset) | `flush()` does not reset `_last_prose_idx = None`; cross-turn EOPD-3 can rewrite a stale index from prior turn |

---

## Success Criteria

- Ring membership check in `commit_paragraph` executes before the EOPD-3 ratchet; a paragraph in the ring is always rejected regardless of ratchet.
- All deduplication checks (ISPD-1, ISPD-2, ring) are consolidated at the chokepoint: ISPD-2 and ISPD-1 in `_do_commit`; ring check in `commit_paragraph`. Duplicate ISPD-2 guards in `_commit_to_log` and `_commit_to_log_inline` are removed.
- EOPD-3 prefix-extension ratchet applies to both prose and inline paragraphs (same ring, same chokepoint).
- `deque.remove()` eliminated from the hot path; FIFO eviction order preserved.
- Ring overflow is enforced via a runtime `if` check, not `assert`.
- `_write_prose_inline_emojis` does not bypass the ring; it routes through or queries `commit_paragraph`.
- `flush()` resets `_last_prose_idx = None` and `_injecting_section_blank = False`.
- Targeted tests green; streaming regression suite (`test_renderer_registry_streaming.py`, `test_tool_body_renderer_regression.py`) green.

---

## Issues Catalogue

### D-1 (HIGH) — Ring check after ratchet (I-2 violation)
**File:** `hermes_cli/tui/response_flow.py:966-1000`  
**Problem:** Current order in `commit_paragraph`:
```
1. EOPD-3 ratchet (lines 966-988) — rewrites prev, returns True
2. Ring check (lines 996-1000) — too late; ratchet already returned True
```
A paragraph that is both a prefix-extension of prev AND present in the ring is emitted (ratchet wins, ring never checked).  
**Fix:** Reorder — ring check first, ratchet second:
```python
def commit_paragraph(self, plain, rich_text=None, *, kind="prose", ...):
    ...
    _norm = _ring_norm(plain)
    # I-2: ring check FIRST — must precede ratchet
    if kind == "prose" and _is_dedup_candidate(plain) and _norm in self._dup_body_ring:
        if self._dup_trace:
            ...
        return False
    # EOPD-3: prefix-extension ratchet — only runs if not in ring
    if kind in ("prose", "inline") and self._last_prose_idx is not None:
        ...ratchet logic...
```
**Test:** `test_ring_check_before_ratchet` — emit paragraph A, emit prefix-extension A' (would trigger ratchet), then re-emit A' from a gap that puts A' in ring; assert second A' is rejected (not re-emitted via ratchet).

### D-2 (HIGH) — ISPD-2 not at chokepoint (I-1 violation)
**File:** `hermes_cli/tui/response_flow.py:1033-1065, 1089-1096, 1133-1136`  
**Problem:** ISPD-2 (exact-equal adjacent) is checked in `_commit_to_log` (line 1094) and `_commit_to_log_inline` (line 1134) but NOT in `_do_commit` (which starts at line 1033). Paths through `_do_commit` directly (blank injection at line 1081, emoji-path call at line 2016) can emit duplicates.  
**Fix:**
1. Add ISPD-2 check at the top of `_do_commit` (before its ISPD-1 check at lines 1045-1058), matching the guard already in `_commit_to_log`.
2. Remove ISPD-2 from `_commit_to_log` (lines 1089-1096) and `_commit_to_log_inline` (lines 1133-1136) — it is now at the chokepoint.
3. ISPD-1 (norm-equal adjacent) also belongs at the chokepoint — audit and consolidate.  
**Test:** `test_ispd2_at_chokepoint` — assert that sending the same paragraph twice via `_do_commit` path produces only one entry in the log.

### D-3 (HIGH) — EOPD-3 not applied to inline (I-2 violation)
**File:** `hermes_cli/tui/response_flow.py:968`  
**Problem:** In `commit_paragraph`, the ratchet condition at line 968 is `if kind == "prose"`. Image-bearing inline paragraphs (committed via `_commit_to_log_inline` with `kind="inline"`) that arrive as prefix extensions of the previous line are not ratcheted — they emit a fresh log entry on every chunk instead of rewriting the prior entry.  
**Fix:** Change the ratchet condition at line 968 from `if kind == "prose"` to `if kind in ("prose", "inline")`, with the existing `if not prev_has_image` guard (already present at line 972-977) ensuring ImageSpan entries are never rewritten via `_apply_write_to_log`.  
**Test:** `test_eopd3_applies_to_inline` — emit inline paragraph with emoji, emit prefix-extension; assert only one entry in log (ratchet applied).

### D-4 (HIGH) — deque.remove() O(n) and breaks FIFO (I-2 FIFO)
**File:** `hermes_cli/tui/response_flow.py:876, 1196-1204`  
**Problem:** `_dup_body_ring` is initialised as `deque(maxlen=64)` at line 876. On rewrite in `_apply_write_to_log` (lines 1196/1204), the old entry is removed via `deque.remove()` (O(n)) and a new entry appended at the tail. This breaks FIFO because the removed entry's slot is filled by shifting all subsequent entries left, displacing the eviction order.  
**Fix:** Switch to a `dict`-backed ordered set (Python 3.7+ `dict` preserves insertion order). Add two methods to `ResponseFlowEngine`:
```python
# __init__: replace deque initialisation
self._dup_body_ring: dict[str, None] = {}
self._dup_body_ring_maxlen: int = _COMMIT_RING_SIZE  # replaces deque(maxlen=_COMMIT_RING_SIZE)

def _ring_add(self, norm: str) -> None:
    """Add norm to ring, evicting oldest entry if at capacity (FIFO)."""
    if norm in self._dup_body_ring:
        del self._dup_body_ring[norm]  # re-insert at end (LRU-style update)
    elif len(self._dup_body_ring) >= self._dup_body_ring_maxlen:
        # FIFO eviction: remove oldest (first key)
        del self._dup_body_ring[next(iter(self._dup_body_ring))]
    self._dup_body_ring[norm] = None

def _ring_rewrite(self, old_norm: str, new_norm: str) -> None:
    """Replace old_norm in ring with new_norm, preserving FIFO position."""
    if old_norm in self._dup_body_ring:
        # Preserve insertion-order position by rebuilding with key substitution.
        self._dup_body_ring = {
            new_norm if k == old_norm else k: None
            for k in self._dup_body_ring
        }
    else:
        self._ring_add(new_norm)
```

**Call site migration table** — every `_dup_body_ring.append/remove` must be updated:

| Line | Current call | Replacement | Notes |
|---|---|---|---|
| 876 | `deque(maxlen=_COMMIT_RING_SIZE)` | `{}` (dict) + `_dup_body_ring_maxlen = _COMMIT_RING_SIZE` | `__init__` |
| 1014 | `.append(_norm)` | `self._ring_add(_norm)` | `commit_paragraph` normal commit |
| 1196 | `.remove(old_norm)` | replaced by `_ring_rewrite` (see 1204 below) | `_apply_write_to_log` STR4-3 |
| 1204 | `.append(_ring_norm(new_plain))` | `self._ring_rewrite(old_norm, _ring_norm(new_plain))` | replaces both lines 1196+1204 |
| 1263 | `.append(_scp2_norm)` | `self._ring_add(_scp2_norm)` | SCP-2 first-commit bypass |
| 1291 | `.append(_norm)` | `self._ring_add(_norm)` | SCP-2 repeat-commit bypass |
| 1319 | `.append(_norm)` | `self._ring_add(_norm)` | SCP-2 non-prefix bypass |
| 2520 | `.append(heading_key)` | `self._ring_add(heading_key)` | CSDP-2.A heading dedup |
| 2523 | `.append(combined_key)` | `self._ring_add(combined_key)` | CSDP-2.A heading+rule composite |

`flush()` already calls `.clear()` (line 2201) and `_reset_log_state` calls `.clear()` (line 1029) — both are valid on dict and need no change.  
Membership test `if _norm in self._dup_body_ring` (e.g. line 998) is already correct for dict (checks keys).  
Remove the `try/except ValueError` block at lines 1195-1199 — `_ring_rewrite` handles absent entries without raising.  
The `il-ex-1-exempt` comment on line 1199 becomes dead code and must be deleted with that block.  

**Test:** `test_ring_fifo_eviction` — fill ring to maxlen, emit one more; assert first entry evicted (FIFO). Emit rewrite; assert position preserved.

### D-5 (HIGH) — assert stripped by python -O
**File:** `hermes_cli/tui/response_flow.py:1232`  
**Problem:** Line 1232: `assert len(self._dup_body_ring) <= self._dup_body_ring.maxlen` — this `assert` is stripped when Python is run with `-O`, leaving the overflow invariant unenforceable in production. With the dict-ring refactor from D-4, `_dup_body_ring.maxlen` no longer exists on a `dict`, so the assert would also raise `AttributeError` if D-4 is not applied first.  
**Fix (with D-4 applied):** Remove line 1232 entirely. The dict-ring never overflows; `_ring_add` enforces the maxlen bound explicitly before every insert.  
**Fix (if deque retained):** Replace `assert` with:
```python
if len(self._dup_body_ring) > self._dup_body_ring.maxlen:
    _log.error("dup_body_ring overflow (maxlen=%d, actual=%d)", self._dup_body_ring.maxlen, len(self._dup_body_ring))
```
**Test:** Covered by D-4 ring tests (ring never exceeds maxlen after dict refactor).

### D-6 (HIGH) — _write_prose_inline_emojis bypasses ring (I-1 violation)
**File:** `hermes_cli/tui/response_flow.py:2022-2047`  
**Problem:** In `_write_prose_inline_emojis`, when a prefix-extension of the previous prose line is detected (line 2024: `if prev_idx is not None and prev_plain and plain.startswith(prev_plain)`), the function calls `self._apply_write_to_log(prev_idx, rich_text)` directly at line 2041. This bypasses the ring entirely. If the same emoji-decorated line arrives twice across a gap (a second turn begins with the same emoji-suffix plain), the second call rewrites the log entry without the ring having blocked it.  
**Fix:** Before calling `_apply_write_to_log` at line 2041, check the ring for the incoming normalised plain:
```python
_new_norm = _ring_norm(plain)
if _new_norm in self._dup_body_ring:
    return True  # already emitted this turn; skip rewrite
self._apply_write_to_log(prev_idx, rich_text)
```
The `return True` (not `return False`) is required here because this code path already validated that the content is a legitimate prefix-extension of the current turn's last prose line — only cross-turn ring membership should block it.  
**Test:** `test_emoji_rewrite_ring_check` — emit emoji paragraph (enters ring via `_commit_to_log_inline`), then emit a different prose paragraph so the emoji entry is no longer at `_last_prose_idx`, then re-send the original emoji paragraph; assert `_apply_write_to_log` is not called for the re-send (ring membership blocks it). Do NOT call `flush()` between emits — `flush()` clears the ring, making the check vacuous.

### D-7 (HIGH) — flush() missing _last_prose_idx and _injecting_section_blank resets
**File:** `hermes_cli/tui/response_flow.py:2122-2214`  
**Problem:** `flush()` (line 2122) resets most streaming state — `_dup_body_ring.clear()` (line 2201), `_section_rule_pending_blank = False` (line 2203), `_guard_last_plain`, `_guard_tracking`, etc. — but omits:
- `self._last_prose_idx` — not reset in `flush()`; cross-turn EOPD-3 ratchet at line 980 compares `self._last_prose_idx == len(self._log_plains) - 1`, which can match a stale index from the prior turn when the new turn happens to write the same number of lines.
- `self._injecting_section_blank` — declared at line 879; not reset in `flush()`; only reset by `_reset_log_state` (line 1031, called on log replacement), so a mid-flight blank injection state can persist into the next turn.

**Fix:** Add two lines to `flush()` alongside the existing `_guard_last_plain`/`_dup_body_ring` resets (around line 2199):
```python
self._last_prose_idx = None
self._injecting_section_blank = False
```
**Test:** `test_flush_resets_last_prose_idx` — run one turn that sets `_last_prose_idx` and `_injecting_section_blank`; call `flush()`; assert both `_last_prose_idx is None` and `_injecting_section_blank is False` immediately after flush.

---

## Implementation Order

Dependencies:
- D-4 (dict-ring) must precede D-5 (removes assert) and D-1 (ring check reorder can reference `_ring_add`)
- D-2 (chokepoint) is independent
- D-7 (flush) is independent — simplest, do first

1. D-7 (two-line fix in flush)
2. D-4 (dict-ring refactor — enables D-5)
3. D-5 (remove assert — depends on D-4)
4. D-1 (ring check reorder — depends on D-4 for new `_ring_add` call)
5. D-2 (ISPD-2 at chokepoint)
6. D-3 (EOPD-3 inline extension)
7. D-6 (emoji rewrite ring check)

---

## Tests Required

| Test | File | Key assertion |
|---|---|---|
| `test_flush_resets_last_prose_idx` | `tests/tui/test_renderer_registry_streaming.py` | `_last_prose_idx is None` and `_injecting_section_blank is False` after flush |
| `test_ring_fifo_eviction` | `tests/tui/test_renderer_registry_streaming.py` | FIFO eviction order; maxlen enforced |
| `test_ring_check_before_ratchet` | `tests/tui/test_renderer_registry_streaming.py` | ring-present paragraph rejected even with prefix-extension |
| `test_ispd2_at_chokepoint` | `tests/tui/test_renderer_registry_streaming.py` | `_do_commit` path deduped |
| `test_eopd3_applies_to_inline` | `tests/tui/test_renderer_registry_streaming.py` | inline prefix-extension ratcheted |
| `test_emoji_rewrite_ring_check` | `tests/tui/test_renderer_registry_streaming.py` | emoji rewrite skipped when in ring |

**Invariant gate:** None new required. Existing `test_invariants.py` streaming gates should pass after these fixes.

**Concept doc update:** Update `docs/streaming-concept.md` §I-2 to document that the ring uses a dict-ordered-set (not deque) and that FIFO is preserved by position-preserving rewrite semantics. This is an implementation note, not a contract change.
