# THQ-D14 pass-end layout — handover, 2026-10-20

State: the two-part plan is recorded in the THQ-D14 row
(`specs/2026-10-18-transcript-query-scaling-spec.md`, commit `1a97972b76b`).
No code change is applied. No measurement ran. The user asks for a review
loop of the THQ-D14 row before implementation; pass 1 was started and
stopped before it returned findings, so the loop has used 0 passes.

## Next actions, in order

1. Run the review loop on the THQ-D14 row (fresh `spec-reviewer` per pass).
   Check against `docs/motion-concept.md` M-9 and D-11 and the pass end in
   `hermes_cli/tui/transcript/window.py` (about lines 1430–1500).
2. Summarize and commit THQ-D13 first. Its runs finished (`run1..3`: 16
   passed each; `memory`: 2 passed), but the summary and the code commit
   are missing. Do not edit `window.py` or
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
