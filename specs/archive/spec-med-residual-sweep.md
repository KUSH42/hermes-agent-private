# Residual MED Sweep — OSC52 + Fuzzy + External Trail

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** M5 (OSC52 UTF-8 split), M10 (fuzzy empty-query allocation), ANIM-EXTERNAL-TRAIL-SCALES
**Test file:** `tests/tui/test_med_residual_sweep.py`
**Estimated tests:** 14

---

## Summary

Three residual MEDs from the May-2 deep audit that were not closed by prior implementation
sessions. M5 is a data-integrity bug: byte-slicing a UTF-8 string at an arbitrary cap can
produce an invalid sequence that confuses the terminal or base64 encoder. M10 is a memory
pressure issue: fuzzy_rank materialises the entire candidate list on every empty-query key
event, which can cause GC pressure on large workspaces. ANIM-EXTERNAL-TRAIL-SCALES is a
per-frame CPU cost that grows as O(rows × cols × 8) set() calls, causing measure() budget
warnings at 80×24 in practice.

All three are self-contained single-file fixes with no cross-surface dependencies.

---

## M5 — OSC52 _MAX_RAW_BYTES truncation splits UTF-8 mid-codepoint

### Problem

`osc52.py:39` byte-slices the UTF-8 encoded payload at a hard byte cap:

```python
raw = text.encode("utf-8", errors="replace")
if len(raw) > _MAX_RAW_BYTES:
    raw = raw[:_MAX_RAW_BYTES]   # can split a 2–4 byte codepoint
```

A multi-byte codepoint (e.g. an emoji) that straddles the boundary is silently truncated to
partial bytes. The base64 encoder accepts them, but the terminal's clipboard buffer receives
corrupted UTF-8, which typically surfaces as a replacement character (U+FFFD) or empty paste.

### Fix

After slicing, decode with `errors="ignore"` to drop the incomplete tail codepoint, then
re-encode to get valid UTF-8:

```python
raw = text.encode("utf-8", errors="replace")
if len(raw) > _MAX_RAW_BYTES:
    _log.warning(
        "OSC 52 payload truncated: %d bytes → %d (terminal base64 cap)",
        len(raw),
        _MAX_RAW_BYTES,
    )
    raw = raw[:_MAX_RAW_BYTES].decode("utf-8", errors="ignore").encode("utf-8")
```

The double encode-decode is at most 4 bytes shorter than `_MAX_RAW_BYTES` and runs only when
the cap is hit (large copies). No change to normal path.

### Behavior table

| Payload | Condition | Result |
|---------|-----------|--------|
| ASCII-only, ≤ cap | normal | unchanged |
| Multi-byte emoji, fits | normal | unchanged |
| Multi-byte emoji, straddles cap | truncation path | emoji dropped (not corrupted) |
| 3-byte CJK character, straddles cap | truncation path | character dropped (not corrupted) |

### Tests (4)

- `test_ascii_no_truncation` — ASCII payload ≤ cap passes through unmodified
- `test_multibyte_fits` — payload with emoji that fits cap passes through unmodified
- `test_truncation_produces_valid_utf8` — emoji that straddles cap is dropped, result decodes cleanly
- `test_truncation_log_emitted` — WARNING logged when cap is hit

---

## M10 — fuzzy_rank empty-query materialises full candidate list

### Problem

`fuzzy.py:42-44`: when `query` is empty, a list comprehension builds a new list from **all**
items before slicing to `limit`:

```python
if not query:
    clean = [replace(c, score=0, match_spans=()) for c in items]  # materialises all N items
    clean.sort(key=lambda c: c.display)
    return clean[:limit]
```

For a workspace with 2000+ candidates this allocates ~2000 new `Candidate` objects on every
keystroke that clears the query box, triggering GC pressure in the middle of the render loop.
The sort is also O(n log n) for all n when only `limit` items are needed.

### Fix

Use `heapq.nsmallest` with `itertools.islice` to avoid full materialisation. When `items` is a
sequence (already sorted by walk order), `islice` + a sort on `limit` items is O(n + limit·log
limit):

```python
import heapq
import itertools

if not query:
    # Avoid materialising all N items: take first `limit` alphabetically.
    # heapq.nsmallest is O(n log limit) and avoids a full sort.
    limited = heapq.nsmallest(
        limit, items, key=lambda c: c.display
    )
    return [replace(c, score=0, match_spans=()) for c in limited]
```

`heapq.nsmallest` uses a heap of size `limit`, so memory allocation is bounded by `limit` (200
by default) regardless of input size. The result is alphabetically sorted by `display`, same
as before.

### Tests (4)

- `test_empty_query_returns_limit` — with 500 candidates and limit=10, returns exactly 10
- `test_empty_query_sorted` — result is sorted alphabetically by display
- `test_empty_query_score_zeroed` — all returned candidates have score=0 and empty match_spans
- `test_empty_query_does_not_consume_generator_fully` — pass a generator that tracks iteration count; verify ≤ limit × small_constant items consumed

---

## ANIM-EXTERNAL-TRAIL-SCALES — apply_external_trail O(rows×cols×8) per frame

### Problem

`anim_orchestrator.py:444-451`: every frame with trail decay enabled iterates all braille
characters and, for each set bit, calls `et.set()` once per bit position:

```python
for row_idx, row in enumerate(frame_str.split("\n")):
    for col_idx, ch in enumerate(row):
        if 0x2800 <= ord(ch) <= 0x28FF:
            bits = ord(ch) - 0x2800
            for bit_idx, dx, dy in _BRAILLE_BIT_POSITIONS:   # 8 iterations
                if bits & (1 << bit_idx):
                    et.set(col_idx * 2 + dx, row_idx * 4 + dy, 1.0)
```

At 80×24 terminal with a dense braille frame: 80 × 24 = 1920 characters × up to 8 set()
calls = up to 15 360 `et.set()` calls per frame at 15 Hz. `measure()` reports this path
regularly exceeds its 4 ms budget.

### Fix

Replace the inner 8-iteration loop with a precomputed lookup table (`_BRAILLE_BITS_TO_OFFSETS`)
that maps each 8-bit value (0–255) to a tuple of `(dx, dy)` offset pairs. This reduces the
inner loop from 8 conditional checks to a single tuple lookup with one `for` per set bit:

```python
# Module-level precomputed table: bits_value → tuple of (dot_dx, dot_dy)
_BRAILLE_BITS_TO_OFFSETS: tuple[tuple[tuple[int, int], ...], ...] = tuple(
    tuple(
        (dx, dy)
        for bit_idx, dx, dy in _BRAILLE_BIT_POSITIONS
        if bits & (1 << bit_idx)
    )
    for bits in range(256)
)
```

Then the inner loop becomes:

```python
with measure("apply_external_trail", budget_ms=4):
    base_x_scale = 2
    base_y_scale = 4
    for row_idx, row in enumerate(frame_str.split("\n")):
        row_base = row_idx * base_y_scale
        for col_idx, ch in enumerate(row):
            cp = ord(ch)
            if 0x2800 <= cp <= 0x28FF:
                col_base = col_idx * base_x_scale
                for dx, dy in _BRAILLE_BITS_TO_OFFSETS[cp - 0x2800]:
                    et.set(col_base + dx, row_base + dy, 1.0)
```

This removes the inner `if bits & (1 << bit_idx)` conditional from the hot path and avoids
re-computing `_BRAILLE_BIT_POSITIONS` iteration 15 360 times. The table is 256 entries × avg
4 tuples × 2 ints = negligible memory.

### Behavior table

| Frame content | Before | After |
|---------------|--------|-------|
| Dense braille (all bits set) | 15 360 set() calls | 15 360 set() calls (no change) |
| Sparse braille (~25% set) | ~3840 set() + 12 480 branch misses | ~3840 set() + 0 branch misses |
| Empty frame | 0 calls | 0 calls |

Functional output is identical — only the loop structure changes.

### Tests (6)

- `test_lookup_table_covers_all_256_values` — `_BRAILLE_BITS_TO_OFFSETS` has exactly 256 entries
- `test_lookup_table_zero_bits_empty` — bits=0x00 maps to empty tuple
- `test_lookup_table_all_bits_eight_offsets` — bits=0xFF maps to 8 offsets matching `_BRAILLE_BIT_POSITIONS`
- `test_apply_external_trail_sparse_frame` — sparse braille frame produces same et.set() calls as reference implementation
- `test_apply_external_trail_dense_frame` — dense braille frame produces same et.set() calls as reference implementation
- `test_apply_external_trail_no_trail_passthrough` — frame with no braille characters returns unchanged frame string

---

## Implementation order

1. **M5** first — data-integrity fix, touches only `osc52.py`, zero risk
2. **M10** second — memory fix, touches only `fuzzy.py`, zero risk
3. **ANIM-EXTERNAL-TRAIL-SCALES** last — requires adding module-level constant to `anim_orchestrator.py`; run `test_anim_overlay.py` to verify no regression

---

## Test file layout

```python
# tests/tui/test_med_residual_sweep.py

class TestOsc52Utf8:          # 4 tests
    ...

class TestFuzzyEmptyQuery:    # 4 tests
    ...

class TestExternalTrailLUT:   # 6 tests
    ...

# Total: 14 tests
```

All tests are pure-Python unit tests: no app instance, no Textual pilot. `TrailCanvas` is
imported directly. `fuzzy_rank` is called with plain `Candidate` stubs. `osc52.write_osc52`
is called with a mock file descriptor.
