# THQ-D3 slice-bounded paint batch — 2026-10-19

THQ-D3 stays blocked. Cold 160×48 mixed-session now passes THQ-AC3.
Cold 160×48 active-bash meets the 1,300 ms target in every completed sample,
but the case hits the 300-second test alarm in cycle 2 and fails. The user
approved both changes recommended in the
[diagnosis](../cold-diagnosis-20261019/SUMMARY.md).

## Changes

- `hermes_cli/tui/transcript/window.py`: `reconcile` holds one Textual batch
  for each `reconcile_slice_ms` slice of the descriptor loop.
  `_geometry_update` and the per-view `hold` record their work during the
  slice. `_end_paint_slice` compensates once for every recorded widget, then
  ends the batch. The batch ends before the final `restore_anchor`. The
  `reconcile` `finally` block also ends an open slice. Policy limits do not
  change.
- `tests/tui/test_transcript_resources.py`: the benchmark app memoizes CSS
  variables per theme, the same way `HermesApp.get_css_variables` does. This
  memo is a copy for the test harness. `hermes_cli/tui/app.py` owns the memo.
- `tests/tui/test_transcript_window.py`: new test
  `test_regression_thq_d3_cold_pass_layouts_do_not_scale_with_mounted_views`.
  It reconciles a cold 160×48 pass in a single slice and counts full layouts.
  Without the fix, the test fails with 14 layouts (observed output:
  `where 14 = len([1, 5, 19, 29, 39, 49, ...])`). With the fix, it passes
  with at most 4 layouts.

## Verification

All runs use base revision `63f486f677a` plus the uncommitted change, with
Python 3.11.13 and Textual 8.2.8. No other test runs ran at the same time.

| Check | Result | Log |
| --- | --- | --- |
| Owner baseline: window, replay, frame continuity | 85 passed | `baseline-owner.log` |
| Owner files after the change | 86 passed, no skips | `after-owner.log` |
| `tests/tui/test_invariants.py` | 248 passed | `after-invariants.log` |
| Cold 160×48 mixed-session, no probe | p95 1,244.4/1,244.1 ms, pass | `focused.log`, `focused/mixed-session-160x48-cold.json` |
| Cold 160×48 active-bash, no probe | p95 1,257.2/1,267.5 ms; alarm at sample 57 of cycle 2, fail | `focused.log`, `focused/active-bash-160x48-cold.json` |

The resource command:

```
HERMES_HISTORY_BENCHMARK=1 HERMES_TEST_TIMEOUT_SECONDS=300 \
HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/focused \
scripts/run_tests.sh -n 0 --tb=short -q -rA --timeout=300 -p no:cacheprovider \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-mixed-session]" \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash]"
```

The renewal baseline had mixed-session p95 1,459.5/1,448.0 ms. The median cold
seek is now about 1,180 ms for mixed-session and 1,196–1,226 ms for
active-bash. The previous median was 1,353 ms.

Inference: active-bash runs 200 seeks at about 1.2 seconds each, plus its
producer work, so the case needs more than 300 seconds. The latency target
passes, but the case budget fails. The `NoMatches` traceback at the end of
the log is teardown after the alarm, not the cause.

## Not verified

- The parent TVV frame procedure and the full 16-case matrix (THQ-D4).
- Real terminal behaviour of the slice batch. Only automated frame tests ran.

## Decision needed

The active-bash case fails because of its total run time, not because of
the target. Options:

1. Approve a higher case budget for active-bash cold 160×48 (the
   `@pytest.mark.timeout(300)` marker and `HERMES_TEST_TIMEOUT_SECONDS`).
2. Approve a lower sample count for each cycle.
3. Reduce the cost of each seek further, for example by rendering fewer
   views per seek. This changes the frame and needs separate approval.
