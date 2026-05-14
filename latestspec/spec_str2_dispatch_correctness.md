# Streaming Dispatch Correctness (SPEC-STR2)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** STR-H1, STR-H2, STR-H3, STR-H4 (HIGH), STR-M1, STR-M2, STR-M3, STR-M6, STR-M9, STR-M10 (MED)
**Test file:** `tests/tui/test_streaming_dispatch_correctness.py`
**Estimated tests:** ~19
**Audit:** `/home/xush/.hermes/tui_deep_audit_2026-05-14.md`

---

## STR2-1 — Fix `microcopy_line` FILE branch `UnboundLocalError`

### Problem

`hermes_cli/tui/streaming_microcopy.py:220-232`. Inside the `if cat == ToolCategory.FILE:` block, the `return _microcopy_text(segs_w, elap_w, stall_w)` at L229 is dedented OUTSIDE the inner `if spec.primary_result in ("lines","bytes"):` block but still inside the outer FILE branch. When `primary_result` is anything else (e.g. `"written"`, `"path"`, `"ok"`, `"diff"`), `segs_w`/`elap_w`/`stall_w` are unbound → `UnboundLocalError` on every microcopy tick (every 50 ms). Lines 230-232 (the intended `"N lines written"` else branch) are unreachable dead code.

**Confirmed by two independent audit agents (streaming + animation).**

### Fix

Move the L229 return inside the inner `if`. Re-attach the `"lines written"` else branch:

```python
if cat == ToolCategory.FILE:
    if spec.primary_result in ("lines", "bytes"):
        segments = [...]
        if state.rate_bps ...:
            segments.append(...)
        segs_w, elap_w, stall_w = _trim_segments_for_width(...)
        return _microcopy_text(segs_w, elap_w, stall_w)
    else:
        segments = [(f"{state.lines_received} lines written", _PRIMARY_STYLE)]
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, ..., width=width)
        return _microcopy_text(segs_w, elap_w, stall_w)
```

### Tests

- `test_microcopy_file_branch_nonstandard_primary_result_does_not_raise` — call `microcopy_line(spec_with_primary_result="written", ...)` and assert no exception.
- `test_microcopy_file_branch_lines_written_else_branch_returns_expected_text` — assert "N lines written" appears in the output for `primary_result="written"`.
- `test_microcopy_file_branch_lines_primary_result_unchanged` — regression on the lines/bytes path.

---

## STR2-2 — `pick_renderer` Rule 3 must `replace` before stamping disclosure flag

### Problem

`hermes_cli/tui/body_renderers/__init__.py:294-297`. The override branch at L249 carefully calls `cls_result = dataclasses.replace(cls_result)` before `object.__setattr__(cls_result, "_user_forced", True)` to avoid mutating a shared singleton. Rule 3 (Phase-C non-override) skips that copy and stamps `_low_confidence_disclosed = True` directly on the passed-in dataclass. In practice the argument is `view.kind` (a service-owned `ClassificationResult`) — the flag persists across density cycles, re-resolves, and subsequent tool calls if the same instance is reused.

### Fix

Mirror the override branch — replace before stamp:

```python
# Rule 3 (Phase C non-override): disclosure stamp
cls_result = dataclasses.replace(cls_result)
object.__setattr__(cls_result, "_low_confidence_disclosed", True)
```

### Tests

- `test_pick_renderer_rule3_disclosure_does_not_mutate_caller_cls_result`
- `test_pick_renderer_rule3_disclosure_flag_set_on_returned_value`

---

## STR2-3 — Clear `_partial` on `_detached` early-return

### Problem

`hermes_cli/tui/response_flow.py:1219-1230, 1631`. `feed()` calls `_reset_fence_state()` on `_detached` then returns — but does NOT clear `self._partial`. STR2-16 cleared the partial on the `_route_partial` exception path; the detach path was missed. Symmetrical leak on the `process_line` early-return at L1631.

### Fix

In `feed()`, on the `_detached` branch:

```python
if self._detached:
    self._reset_fence_state()
    self._partial = ""  # STR2-3: clear on detach as on exception
    return
```

Mirror in `process_line` early-return.

### Tests

- `test_feed_clears_partial_on_detach`
- `test_process_line_clears_partial_on_detach`

---

## STR2-4 — `_pending_code_intro` armed BEFORE early-return paths, must move after

### Problem

`hermes_cli/tui/response_flow.py:1390-1391`. `_pending_code_intro = True` is set at L1390-1391 (inside the `if intro_candidate:` check), which fires BEFORE the fence/math/indented-code branches at L1375-1389 that may consume the same line and `return`. If any of those early-return branches execute, `_pending_code_intro` is left True for the next line — falsely promoting that following line into a synthesised single-line code block via `_emit_complete_code_block`.

Repro: `"output:\n\`\`\`\nhello\n\`\`\`"` — the fence open consumes line 2 (L1375-L1389), but `_pending_code_intro` was already set at L1390; line 3 ("hello") is misrouted as if it's post-intro.

Note: in the actual source, `if intro_candidate: self._pending_code_intro = True` at L1390-1391 precedes the early-return dispatch block, so the assignment happens BEFORE the early-returns can abort the dispatch — this is the bug.

### Fix

Move `self._pending_code_intro = intro_candidate` to AFTER all early-return paths in `_dispatch_normal_state` (after fence/math/indented-code branches at L1375-1389), so the flag is only set when the line exits via the normal-prose path. Recommend the `try/finally` pattern from the `_prev_raw` fix (TAUD-4): default `_pending_code_intro = False` at entry, assign True only in the finally-or-after block.

### Tests

- `test_intro_label_followed_by_fence_does_not_arm_pending_intro`
- `test_intro_label_followed_by_math_does_not_arm_pending_intro`
- `test_intro_label_followed_by_indented_code_does_not_arm_pending_intro`
- `test_intro_label_followed_by_normal_prose_arms_pending_intro` (regression)

---

## STR2-5 (MED) — Walk up to `ToolPanel` in first-in-turn handler

`hermes_cli/tui/tool_blocks/_streaming.py:298-304`. The `_is_first_in_turn` branch at L298-304 uses `self.parent.parent` (L300) to reach the panel — fixed-depth traversal that silently accesses the wrong node if a wrapper widget is inserted between the streaming block and `ToolPanel`. Replace with a walk-up loop:

```python
panel = self.parent
while panel is not None and not isinstance(panel, ToolPanel):
    panel = panel.parent
if panel is not None:
    panel.add_class("first-in-turn")
```

Note: `_do_cycle_kind` (L1057) and `_do_kind_revert` (L1195) already use `getattr`-based safe patterns — no change needed there.

Tests: `test_cycle_kind_walks_up_through_bodypane_wrapper`.

---

## STR2-6 (MED) — Route `_commit_to_log_inline` through `_guard_cumulative_prefix`

`hermes_cli/tui/response_flow.py:1010-1011` vs `:963-964`. Inline-commit path bypasses the ring-update chokepoint, leaving the cross-section dedup ring lopsided (image-bearing lines see ring updates; plain prose does not). **Fix:** route inline commits through `_guard_cumulative_prefix` at the same call site as the regular commit path (line ~1119).

Tests: `test_dup_body_ring_updated_on_inline_commit`, `test_cross_section_dedup_after_image_span_turn`.

---

## STR2-7 (MED) — Cap `_apply_write_to_log` rewrites to tail-window

`hermes_cli/tui/response_flow.py:1027-1033`. Today every late-arriving callback clears the full RichLog and rewalks `_log_texts` (O(N·K) worst case). Since NEP-3 / ISPD-1 / emoji-suffix only ever touch `_last_prose_idx` (the tail), cap the rewrite to the last 32 entries when `logical_index >= len(_log_texts) - 32`. Full-rewrite remains for the rare deep-rewrite case (none today).

Tests: `test_emoji_suffix_late_update_does_not_clear_log`, `test_late_update_within_tail_window_is_o1`.

---

## STR2-8 (MED) — `try/finally` around `_handle_unknown_state` flush

`hermes_cli/tui/response_flow.py:1477-1500`. Wrap the orphaned-block flush block in `try/finally`, ensuring `_active_block = None` runs even when `flush()` raises. Today an exception there leaves `_state=NORMAL` with `_active_block` set → `flush()` orphan check at L1933 fails the cleanup test and the orphan is never reclaimed.

Tests: `test_unknown_state_recovery_clears_active_block_on_flush_exception`.

---

## STR2-9 (MED) — Defensive assertion in `_strip_stray_role_glyph_prefix`

`hermes_cli/tui/response_flow.py:263-281`. Add `if len(rich_text.plain) != len(plain): _log.debug("...", exc_info=False); return rich_text, plain` at the entry of the function. Today the docstring claims codepoint co-indexing but doesn't enforce it; ANSI-stripped paths can diverge.

Tests: `test_strip_stray_role_glyph_bails_on_codepoint_mismatch`.

---

## STR2-10 (MED) — `OutputPanel._increment_anchored_pending_count` race

`hermes_cli/tui/widgets/output_panel.py:312-314`. Read `scroll_state` once into a local, increment+badge-update under that snapshot. Eliminates the race window where a PINNED state set between read and update zeroes the count.

Tests: `test_anchored_pending_count_not_zeroed_during_pin_race`.

---

## Files Changed

| File | Fixes |
|---|---|
| `hermes_cli/tui/streaming_microcopy.py` | STR2-1 |
| `hermes_cli/tui/body_renderers/__init__.py` | STR2-2 |
| `hermes_cli/tui/response_flow.py` | STR2-3, STR2-4, STR2-6, STR2-7, STR2-8, STR2-9 |
| `hermes_cli/tui/tool_blocks/_streaming.py` | STR2-5 |
| `hermes_cli/tui/widgets/output_panel.py` | STR2-10 |
| `tests/tui/test_streaming_dispatch_correctness.py` | new test file |

---

## Implementation Plan

1. **STR2-1** — Fix indent in `streaming_microcopy.py` FILE branch; attach else clause.
2. **STR2-2** — Add `dataclasses.replace()` copy before `_low_confidence_disclosed` stamp in `pick_renderer` Rule 3.
3. **STR2-3** — Add `self._partial = ""` in `feed()` and `process_line()` `_detached` early-return.
4. **STR2-4** — Move `self._pending_code_intro = True` assignment to after early-return dispatch in `_dispatch_normal_state`.
5. **STR2-5** — In `_is_first_in_turn` block (L298-304), replace `self.parent.parent` with walk-up loop to `ToolPanel`. No change needed to `_do_cycle_kind` or `_do_kind_revert` (already safe).
6. **STR2-6** — Route `_commit_to_log_inline` through `_guard_cumulative_prefix` at the inline-commit call site (~L1010-1011).
7. **STR2-7** — Add tail-window cap in `_apply_write_to_log`; skip full-rewrite for `logical_index >= len(_log_texts) - 32`.
8. **STR2-8** — Wrap orphan-flush block in `try/finally` ensuring `_active_block = None` runs on exception.
9. **STR2-9** — Add entry-guard in `_strip_stray_role_glyph_prefix` for codepoint-length mismatch.
10. **STR2-10** — Read `scroll_state` once into local in `_increment_anchored_pending_count`.
11. Write all 19 tests in `tests/tui/test_streaming_dispatch_correctness.py`.

---

## Notes

- All HIGH fixes are reversible and isolated. STR2-1 is the only one with an active user-visible crash.
- Cross-cutting smell #3 ("side-effects in dispatch arms before early-return") is closed by STR2-3 + STR2-4.
- Cross-cutting smell #2 ("frozen dataclass mutation as side-channel") is partially closed by STR2-2; full fix requires a separate `RendererHint` dataclass refactor — out of scope here.
