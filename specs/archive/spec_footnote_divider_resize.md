# Streaming — Footnote Divider Resize Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Deferred from `spec_committed_hr_resize.md` § Out-of-scope — footnote divider at `response_flow.py:2342-2345` commits `Text("─" * 40, style="dim")` and stays 40 chars wide on resize, same regression CHR-1 fixed for standalone HRs.
**Test file:** `tests/tui/test_footnote_divider_resize.py`
**Estimated tests:** ~10

---

## Summary

CHR-1 introduced `_hr_logical_indices: set[int]` and
`reflow_hrs_for_width` to re-derive standalone HRs on terminal resize.
The footnote-section divider (a 40-wide `─` line emitted before footnote
defs) was excluded because its `_log_plains` entry is `"─" * 40`, not
`"---"`. This spec extends the CHR-1 mechanism to footnote dividers
without disturbing the standalone HR set.

Mechanism: a separate `_footnote_divider_indices: set[int]` tracked at
the footnote-section emit site, walked by `reflow_hrs_for_width` after
the existing HR pass.

Width used for reflow: `new_width` as received from
`InlineProseLog.on_resize` — this is already
`scrollable_content_region.width`, the prose log's usable content
width. No additional `− 6` adjustment is applied (the footnote divider
is not inside a `CopyableBlock` indent). No `app.size.width − 6` cap
from `_make_rule` is applied either — footnote dividers span the full
prose area (contrast: committed HRs call `_make_rule` which does apply
the cap; this is an intentional design difference).

---

## FDR-1 — Track footnote divider indices

### Problem

`response_flow.py:2342-2345` (verify line at implementation; CHR-1
shifted lines) emits `Text("─" * 40, style="dim")` via the standard
write-with-source path but does not capture the logical index, so
resize cannot find the row.

### Fix

- Add `self._footnote_divider_indices: set[int] = set()` to
  `ResponseFlowEngine.__init__` and clear in the same teardown sites
  where `_hr_logical_indices` clears (lines 910, 1139 per memory).
- At the footnote-divider emit site, capture
  `len(self._log_plains) - 1` into the set immediately after the
  commit (mirroring CHR-1's else-arm capture in `_emit_rule`).
- Add AST gate `test_footnote_divider_capture_at_emit_site` similar to
  `test_emit_rule_capture_in_else_arm`.

### Tests (4)

- `test_footnote_divider_captured_on_emit`
- `test_footnote_divider_set_cleared_on_reset`
- `test_footnote_divider_set_cleared_on_response_end`
- `test_footnote_divider_capture_ast_gate` (invariant)

---

## FDR-2 — Reflow on resize

### Problem

`reflow_hrs_for_width` walks `_hr_logical_indices` only. Footnote
divider rows remain at write-time width.

### Fix

Extend `reflow_hrs_for_width(new_width)`:

```python
def reflow_hrs_for_width(self, new_width: int) -> None:
    # existing HR pass ...
    self._reflow_footnote_dividers_for_width(new_width)
```

`_reflow_footnote_dividers_for_width` uses the same no-inline
clear+replay primitive as CHR-1 (`_replay_log_no_inline`), but emits
`Text("─" * new_width, style="dim")` for each captured index. Use
`new_width` directly — no `− 6` adjustment (see Summary § Width note
above).

Live-index filter (mirroring CHR-1): drop indices that exceed current
`len(_log_plains)` to avoid stale entries surviving turn boundaries.

### Tests (5)

- `test_footnote_divider_widens_on_resize`
- `test_footnote_divider_narrows_on_resize`
- `test_footnote_divider_respects_app_cap`
- `test_footnote_divider_survives_combined_hr_and_divider_reflow`
- `test_stale_footnote_divider_indices_pruned`

---

## FDR-3 — InlineProseLog backref hook

### Problem

CHR-1 wired `_response_engine` backref on `InlineProseLog` so
`on_resize` can call back. Footnote dividers reuse the same hook (no
new wiring), but the call must dispatch both reflow passes.

### Fix

`InlineProseLog.on_resize` already calls `engine.reflow_hrs_for_width`
per CHR-1 — extending that method (FDR-2) automatically picks up
footnote dividers. No change to the hook itself; just verify it.

### Tests (1)

- `test_on_resize_dispatches_both_hr_and_footnote_reflow`

---

## Out of scope

- Reasoning-panel footnote dividers (no reasoning content uses
  footnote sections in practice). If surfaced, address via
  `spec_reasoning_hr_resize.md` extension.
- Generic "rule entry" tagging scheme (proposed in CHR-1 § Out-of-
  scope). Two sets is fine for now; promote to a tagged scheme if a
  third rule kind appears.
- Concept-doc edit. Streaming-concept already covers committed-HR
  resize implicitly via I-1 chokepoint discussion.
- **Initial-write width**: the current emit at `response_flow.py:2412`
  uses `Text("─" * 40, style="dim")`. This spec does NOT change the
  initial write — FDR-2 reflow corrects the width on first resize.
  Fixing the write-time width to match prose-log width is a
  separate concern; leave it at 40 for now.

---

## Implementation order

1. FDR-1 — capture (no behaviour change visible).
2. FDR-2 — reflow (behaviour change).
3. FDR-3 — verify (no code change expected).
