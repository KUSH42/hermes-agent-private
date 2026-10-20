# THQ-D14 pass-end layout — handover, 2026-10-20

State: the THQ-D14 row (`specs/2026-10-18-transcript-query-scaling-spec.md`)
has the fixes of review passes 1 and 2. No code change is applied. No
measurement ran. Review loop: 2 passes done of 10.

| Pass | HIGH | MEDIUM | LOW | Fixed | Rejected |
| --- | --- | --- | --- | --- | --- |
| 1 | 3 | 6 | 1 | 10 | 0 |
| 2 | 3 | 7 | 3 | 13 | 0 |

Pass 3 (medium effort) started on 2026-10-20. The session stopped it
without a user request before it returned; it has no findings, and it does
not count as a pass. The user asks for the next passes at
high effort (`spec-reviewer-opus-high`). Pass 2 found more issues than
pass 1; if pass 3 finds at least 10, scope later passes to the last fix
diff plus shared contracts (review-loop rule).

Decisions in passes 1 and 2:

- Gap criterion: M-9 rule 4 (33 ms, owner THQ-D6), not the THQ-D12
  proposal of 50 ms. Reason: THQ-D13 idle gaps are 13–22 ms, so the THQ-D12
  "33.3 ms floor" finding no longer holds. The THQ-D12 row still states the
  floor and waits for the user's decision on targets.
- Pinned follow: only the pass-end `restore_anchor` call gets the follow
  generation and calls `_follow_pinned` after the full layout and before
  `_restore_anchor_position` (`authored_scroll` blocks the follow inside it).
- `_clean_cold_turns`: one explicit call in part (1); the `finally` call
  stays and runs on success too.
- Test: counts from the first write of part (2), by `Compositor.reflow`.

## Next actions, in order

1. Continue the review loop on the THQ-D14 row from pass 3, with a fresh
   `spec-reviewer-opus-high` per pass.
   Check against `docs/motion-concept.md` M-9 and D-11 and the pass end in
   `hermes_cli/tui/transcript/window.py` (about lines 1430–1500).
2. THQ-D13 is committed (`939b4b0b026`). Do not edit `window.py` or
   `tests/tui/test_transcript_window.py` while any benchmark runs: each run
   is a fresh process that imports both files.
3. Time each pass-end layout on the unchanged code with
   `probes/layout_units.py` (pytest plugin; `LAYOUT_UNITS_OUT=<file>`,
   `PYTHONPATH=probes`, `-p layout_units`, focused case
   `[cold-terminal_size1-active-bash-timing]`, command as in
   `../thq-d12-20261020/SUMMARY.md`).
4. Apply the reviewed change, add the regression test, run the targeted
   tests and invariants, then the focused benchmark.

## Drafts in this directory (not reviewed, not run)

- `pass-end-draft.patch`: applies to `22c37d8f74d` `window.py`
  (`git apply --check` passes). It moves the cold-turn header loop before
  the first geometry write, removes `await hold()` after the drops and both
  pass-end `_geometry_update` blocks, refreshes and checks the five changed
  widgets, and calls `restore_anchor(..., follow=generation)`.
- `follow` exists because `_geometry_update` follows a pinned panel at once
  (`_follow_pinned`), but `restore_anchor` follows only after two refreshes
  (`scroll_end_if_pinned`). Without it, a pinned panel could paint once off
  the live edge. The row does not state this yet; the review must decide.
- `test-draft.py`: `test_regression_thq_d14_pass_end_lays_out_once_and_keeps_reader_row`
  for `tests/tui/test_transcript_window.py`. It counts full layouts after
  the last slice end (expects 1) and checks that the reader's row is
  unchanged after the top spacer grows. Unverified: whether the extent
  patch grows the top spacer, and the layout count on the old code.

## Open points for the review

- `hold()` after the drops: each `_drop` and `_clean_cold_turns` already
  compensates in its own `_geometry_update`; the draft removes `hold()` on
  that reason (inference, not tested).
- A header `mount()` can paint during its own yield before the block
  compensates it. This gap exists in the current code too.
