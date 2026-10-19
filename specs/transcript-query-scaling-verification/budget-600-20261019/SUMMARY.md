# THQ-D3 600-second case budget — 2026-10-19

THQ-D3 is complete. With the user-approved 600-second case budget, both cold
160×48 cases pass THQ-AC3 in one focused run. The 1,300 ms policy target in
`policy.py` does not change.

## Change

- `tests/tui/test_transcript_resources.py`: the
  `test_history_workloads_meet_local_latency_targets` marker changes from
  `@pytest.mark.timeout(300)` to `@pytest.mark.timeout(600)`.
- Benchmark commands set `HERMES_TEST_TIMEOUT_SECONDS=600`. The owner of the
  case timeout is the
  [OH-B spec](../../2026-10-09-output-history-B-window-resources-spec.md),
  which now states 600 seconds.

## Verification

Revision `9cb2849b4f2` plus the uncommitted budget change, Python 3.11.13,
Textual 8.2.8, i7-14700K. No other test run ran at the same time.

| Check | Result | Log |
| --- | --- | --- |
| Cold 160×48 mixed-session | 100+100 samples; p95 1,240.5/1,228.7 ms; max 1,258.9 ms; pass | `focused.log`, `focused/mixed-session-160x48-cold.json` |
| Cold 160×48 active-bash | 100+100 samples; p95 1,254.0/1,261.2 ms; max 1,292.9 ms; pass | `focused.log`, `focused/active-bash-160x48-cold.json` |
| `tests/tui/test_transcript_resources.py`, no opt-in flag | 33 passed, 16 skipped (the opt-in benchmark cases) | `resources-file.log` |

`focused.log` reports `2 passed in 641.12s (0:10:41)`. From the result file
times, mixed-session took about 267 s and active-bash about 374 s. Both are
under the 600-second alarm.

The resource command:

```
HERMES_HISTORY_BENCHMARK=1 HERMES_TEST_TIMEOUT_SECONDS=600 \
HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/focused \
scripts/run_tests.sh -n 0 --tb=short -q -rA --timeout=600 -p no:cacheprovider \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-mixed-session]" \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash]"
```

## Not verified

- The full 16-case matrix and the combined functional selection (THQ-D4).
- The window and frame owner files did not rerun. The change touches only a
  benchmark timeout marker; the [paint batch](../paint-batch-20261019/SUMMARY.md)
  owner runs remain the evidence for the runtime code.
