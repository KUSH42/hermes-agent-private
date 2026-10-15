# Streaming — EOPD-3 Image-Tail Duplicate Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Deferred edge case from `spec_streaming_dup_wide_width.md` § Out-of-scope (EOPD-3 ratchet-skip with inline-image tail). Currently pinned by `test_extension_with_image_tail_falls_through_to_append` — this spec replaces the pinned fall-through with a defensive rewrite.
**Test file:** `tests/tui/test_eopd3_image_tail_dup.py`
**Estimated tests:** ~10

---

## Summary

When cumulative-snapshot streaming forward-extends a paragraph whose tail row in
`_inline_lines` is an `ImageSpan`, EOPD-3 (`response_flow.py:1077-1085`) skips
the in-place rewrite because the `prev_has_image == False` gate fails. The
extended `plain` then falls through to the append arm at lines 1095-1106 and
commits a full duplicate paragraph. Rare in practice (requires
cumulative-snapshot streaming + inline-image-bearing tail), but a real FM-7
sibling.

This spec adds a `kind="prose"`-only rewrite path that preserves the
trailing `ImageSpan` row(s) while replacing only the prose row preceding
them. STR2-2 is honoured (no image row demoted).

---

## EOPD3-IT-1 — Preserve image tail during prose rewrite

### Problem

`response_flow.py:1077-1085` gates the EOPD-3 ratchet on
`prev_has_image == False` AND `_last_prose_idx == len(_log_plains) - 1`.
When the producer extends a paragraph whose tail row is an image, both
gates fail and the append arm commits the full extended `plain` — a
duplicate paragraph visible above the image.

### Fix

Add Path B as a new `elif` branch in the EOPD-3 gate (after the
existing Path A `if` block, before the append fallback at lines
1095-1106):

```python
elif (
    _last_prose_idx is not None
    and _last_prose_idx < len(self._log_plains) - 1
    and all(
        bool(self._prose_log._inline_lines.get(r))  # has ImageSpan entry
        for r in range(_last_prose_idx + 1, len(self._log_plains))
    )
):
    # Path B: prose at _last_prose_idx, image tail after it.
    # Rewrite the prose row in-place; image entries in _inline_lines
    # are NOT affected by _ring_rewrite.
    self._rewrite_prose_at_index(_last_prose_idx, plain)
    return  # no append
```

**`_rewrite_prose_at_index(idx: int, new_plain: str)`** — new method
on `ResponseFlowEngine`:

```python
def _rewrite_prose_at_index(self, idx: int, new_plain: str) -> None:
    old_plain = self._log_plains[idx]
    old_norm = _ring_norm(old_plain)   # same helper EOPD-3 Path A uses
    new_norm = _ring_norm(new_plain)
    self._ring_rewrite(old_norm, new_norm)  # signature: (old_norm, new_norm)
    self._log_plains[idx] = new_plain   # keep _log_plains consistent
```

Note: `_ring_rewrite` takes **normalized strings** `(old_norm, new_norm)`,
NOT indices (verified at `response_flow.py:1123`). `_ring_norm` is
the existing normalizer used by the ring.

**Fall-through guard:** For each row `r` in `range(_last_prose_idx + 1,
len(self._log_plains))`, check `bool(self._prose_log._inline_lines.get(r))`.
Empty list or missing key = row is NOT an image row → fall back to
append. Log at DEBUG when this fallback fires.

### Tests (10)

- `test_extension_with_image_tail_rewrites_prose_in_place` — repro from
  the pinned test, asserts no duplicate paragraph.
- `test_extension_with_image_tail_preserves_image_span` — assert
  `ImageSpan` entry unchanged in `_inline_lines` after rewrite.
- `test_extension_with_multiple_image_tail_rows` — two ImageSpans at
  tail; both preserved.
- `test_extension_with_mixed_tail_falls_through_to_append` — non-image
  non-prose row between prose and image → append fallback.
- `test_rewrite_prose_at_index_calls_ring_rewrite` — assert
  `_ring_rewrite` is called at `_last_prose_idx`, NOT `_replay_log_no_inline`.
- `test_rewrite_prose_at_index_width_unchanged` — log width unchanged
  after rewrite (no resize side-effect).
- `test_rewrite_prose_at_index_empty_inline_lines` — if `_inline_lines`
  is empty but `_last_prose_idx < tail`, still falls through (image
  guard requires positive confirmation of ImageSpan).
- `test_rewrite_ring_rotation_not_triggered` — ring rotation only fires
  when ring wraps; rewrite at idx stays in-place.
- `test_rewrite_inherits_in_reasoning_flow` — `ReasoningFlowEngine`
  inherits the same path; no override needed.
- `test_assert_log_invariant_passes_post_rewrite` — `_assert_log_invariant`
  is clean after a Path B rewrite.

---

## Out of scope

- Non-prose rewrites (e.g. heading + image) — separate spec.
- FM-5 reactivation (full reflow on resize).
- Changes to STR2-2 contract or `ImageSpan` storage.

## Pinned test replacement

`test_extension_with_image_tail_falls_through_to_append` in
`tests/tui/test_streaming_dup_wide_width_repro.py` currently asserts
the **buggy** append-fallback behaviour. After Path B implementation
this test will FAIL (the bug is fixed). **Delete it** and replace with
`test_extension_with_image_tail_rewrites_prose_in_place` in the new
test file.
