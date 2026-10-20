# THQ-D14 pass-end layout — handover, 2026-10-20

State: the [Review loop](../../2026-10-18-transcript-query-scaling-spec.md#review-loop)
section of the spec owns pass counts. Passes 1 to 10 reviewed the THQ-D14
row; pass 11 reviewed the whole spec. All findings are fixed. The THQ-D14
row owns the plan, the verification, and the reasons; this file does not
repeat them. No code change is applied. No measurement ran.

Loop rules in force:

- Passes run at high effort (`spec-reviewer-opus-high`, user request), one
  fresh reviewer per pass.
- Pass 11 found 17 issues, at least as many as pass 9 (2). So pass 12
  reviews only the spec diff of the pass 11 fix commit plus the shared
  contracts: `docs/motion-concept.md` M-9 rule 4 and D-11, the THQ-D6,
  THQ-D11, and THQ-D12 rows, THQ-AC3, and `AGENTS.md` "Specs".
- The loop stops when a pass finds no HIGH or MEDIUM issue; LOW issues are
  then fixed without another pass. At most passes 12 to 15 remain.

## Next actions, in order

1. Run pass 12 on the spec diff of commit "docs(specs): apply THQ review
   pass 11" (`git log --oneline -1 --grep "review pass 11"`). Fact checked
   in pass 9: Python 3.11.13 reports the `with` line for the implicit
   `__exit__` call, so the probe keys the two `_geometry_update` layouts
   with `reconcile:1443` and `reconcile:1476`.
2. Change `probes/layout_units.py` to record pass-end sums as the row
   states, then run the probe step of the row on the unchanged code and
   report the timings to the user. If the largest sum exceeds the accepted
   frame gap, stop and report.
3. Update the drafts to the row (see below), apply the change, add the
   regression tests, run the row's test command, then the three focused
   `timing` runs.
4. Do not edit `window.py` or `tests/tui/test_transcript_window.py` while a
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
