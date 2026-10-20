# THQ-D14 pass-end layout — handover, 2026-10-20

State: the THQ-D14 row (`specs/2026-10-18-transcript-query-scaling-spec.md`)
has the fixes of review passes 1 to 10. The row owns the plan, the
verification, and the reasons; this file does not repeat them. No code
change is applied. No measurement ran. Review loop: 10 passes done of 10. The user asked for pass 11 as a full, unscoped pass over the whole spec.

| Pass | HIGH | MEDIUM | LOW | Fixed | Rejected |
| --- | --- | --- | --- | --- | --- |
| 1 | 3 | 6 | 1 | 10 | 0 |
| 2 | 3 | 7 | 3 | 13 | 0 |
| 3 | 2 | 7 | 3 | 12 | 0 |
| 4 | 0 | 4 | 4 | 8 | 0 |
| 5 | 0 | 3 | 4 | 7 | 0 |
| 6 | 0 | 3 | 2 | 5 | 0 |
| 7 | 0 | 2 | 2 | 4 | 0 |
| 8 | 0 | 2 | 1 | 3 | 0 |
| 9 | 0 | 1 | 1 | 2 | 0 |
| 10 | 0 | 0 | 2 | 2 | 0 |

Loop rules in force:

- Passes 3 and later run at high effort (`spec-reviewer-opus-high`, user
  request), one fresh reviewer per pass.
- Pass 3 found 12 issues, at least as many as pass 1 (10). So each later
  pass reviews only the spec diff of the last fix commit plus the shared
  contracts: `docs/motion-concept.md` M-9 rule 4 and D-11, the THQ-D6,
  THQ-D11, and THQ-D12 rows, THQ-AC3, and `AGENTS.md` "Specs".
- The loop stops when a pass finds no HIGH or MEDIUM issue; LOW issues are
  then fixed without another pass. The scoped loop ended at pass 10 (no HIGH or MEDIUM). The user's
  request to continue allows at most 5 more passes (11 to 15).

## Next actions, in order

1. Run pass 11: a fresh, full pass over the whole THQ spec (user request
   2026-10-20), not a diff. Fact checked in pass 9: Python 3.11.13 reports
   the `with` line for the implicit `__exit__` call, so the probe keys the
   two `_geometry_update` layouts with `reconcile:1443` and
   `reconcile:1476`.
2. Ask the user to confirm or reject the assumption in the row: the open
   THQ-D12 gap decision does not block THQ-D14.
3. Change `probes/layout_units.py` to record pass-end sums as the row
   states, then run the probe step of the row on the unchanged code and
   report the timings to the user. If the largest sum exceeds the accepted
   frame gap, stop and report.
4. Update the drafts to the row (see below), apply the change, add the
   regression tests, run the row's test command, then the three focused
   `timing` runs.
5. Do not edit `window.py` or `tests/tui/test_transcript_window.py` while a
   benchmark runs: each run is a fresh process that imports both files.

## Drafts in this directory (not reviewed, not run)

The drafts predate passes 3 to 7 and differ from the row. Update them to
the row before use.

- `pass-end-draft.patch` applies to `22c37d8f74d` `window.py`
  (`git apply --check` passes on 2026-10-20). Known differences from the
  row:
  - It stores the follow generation in the local `generation`, which
    `valid` reads. The row requires a new local `follow_generation`.
  - It reads the generation after the tail-release loop and `paged`. The
    row reads it first.
  - It sets `_ranged` after the `set_header` yields. The row sets it
    before them.
  - It has no explicit `_clean_cold_turns()` call in part (1).
- `test-draft.py` holds one test,
  `test_regression_thq_d14_pass_end_lays_out_once_and_keeps_reader_row`.
  The row requires two fixtures (captured reading anchor, pinned live
  edge), the reflow count for each, and two guards. Unverified: whether the
  fixture grows the top spacer.
- `probes/layout_units.py` keeps aggregates per call site only. It has no
  pass-end sums yet.
