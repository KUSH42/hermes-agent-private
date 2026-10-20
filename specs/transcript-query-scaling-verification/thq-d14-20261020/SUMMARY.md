# THQ-D14 pass-end layout — handover, 2026-10-20

State: the THQ-D14 row (`specs/2026-10-18-transcript-query-scaling-spec.md`)
has the fixes of review passes 1 to 6. No code change is applied. No
measurement ran. Review loop: 6 passes done of 10.

| Pass | HIGH | MEDIUM | LOW | Fixed | Rejected |
| --- | --- | --- | --- | --- | --- |
| 1 | 3 | 6 | 1 | 10 | 0 |
| 2 | 3 | 7 | 3 | 13 | 0 |
| 3 | 2 | 7 | 3 | 12 | 0 |
| 4 | 0 | 4 | 4 | 8 | 0 |
| 5 | 0 | 3 | 4 | 7 | 0 |
| 6 | 0 | 3 | 2 | 5 | 0 |

Passes 3 and later run at high effort (`spec-reviewer-opus-high`, user
request). Pass 3 found 12 issues, at least as many as pass 1 (10). So later
passes review only the last fix diff plus shared contracts. The loop stops
when a pass finds no HIGH or MEDIUM issue; LOW issues are then fixed
without another pass.

Decisions in passes 1 to 6:

- Gap criterion: the accepted value (33 ms, M-9 rule 4, owner THQ-D6)
  until the user decides the THQ-D12 proposal of 50 ms. The THQ-D12 row
  states that the floor reason does not hold after THQ-D13 (inference).
  Assumption, not confirmed by the user: that open decision does not block
  THQ-D14.
- `segment_target = None` and `_ranged` stay before the `set_header`
  yields (part (1)), because other tasks read them during those yields.
  Part (2) reads the follow generation first, then computes `paged`,
  because a capacity release can drop a view during the part (1) yields.
- A gap failure after the tests pass: keep the code, set the row to
  `blocked`, report to the user, keep D-11 open.
- `restore_anchor(..., follow=None)`: the pass end passes the new local
  `follow_generation` only when `valid()` returns true. The local
  `generation` keeps the service generation that `valid` reads.
- Probe gate: the sum of all full and scroll layouts of one pass end
  estimates the merged layout (inference). The probe does not record
  one sum per `reconcile` call yet; the row requires that change first.
- Test: the reflow count fails on the old code; the reader-row and pinned
  scroll checks are guards that pass on both revisions.
- Test window: from the first `top.set_range` call of the pass end to the
  `restore_anchor` paint callback, on both revisions.
- Pinned follow: only the pass-end `restore_anchor` call gets the follow
  generation and calls `_follow_pinned` after the full layout and before
  `_restore_anchor_position` (`authored_scroll` blocks the follow inside it).
- `_clean_cold_turns`: one explicit call in part (1); the `finally` call
  stays and runs on success too.

## Next actions, in order

1. Continue the review loop on the THQ-D14 row from pass 7, with a fresh
   `spec-reviewer-opus-high` per pass, scoped as above.
   Check against `docs/motion-concept.md` M-9 and D-11 and the pass end in
   `hermes_cli/tui/transcript/window.py` (about lines 1430–1500).
2. THQ-D13 is committed (`939b4b0b026`). Do not edit `window.py` or
   `tests/tui/test_transcript_window.py` while any benchmark runs: each run
   is a fresh process that imports both files.
3. Time each pass-end layout on the unchanged code with
   `probes/layout_units.py` (pytest plugin; `LAYOUT_UNITS_OUT=<file>`,
   `PYTHONPATH=probes`, `-p layout_units`, focused case
   `[cold-terminal_size1-active-bash-timing]`; command in
   `../thq-d4-20261019/SUMMARY.md` "Command", with that case suffix on
   the test ID).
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
