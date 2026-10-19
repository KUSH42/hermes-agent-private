# THQ-D4 resource matrix — 2026-10-19

THQ-D4 is blocked. The 16-case matrix passes 15 cases and fails one: cold
160×48 active-bash reaches a cycle-1 p95 of 1,309.9 ms against the 1,300 ms
policy target. The combined functional selection did not run, because a fix
would make its result stale before acceptance.

## Command

Revision `7030f9c3014`, Python 3.11.13, Textual 8.2.8, i7-14700K, with
unrelated untracked evidence files in the working tree. No other test run ran
at the same time.

```
HERMES_HISTORY_BENCHMARK=1 HERMES_TEST_TIMEOUT_SECONDS=600 \
HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/resources \
scripts/run_tests.sh -n 0 --tb=short -q -rA --timeout=600 -p no:cacheprovider \
  --junitxml=<this directory>/resources.xml \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets"
```

`resources.log`, `resources.xml.gz`, and `resources/*.json.gz` retain the run.
`resources.log` reports `1 failed, 15 passed in 1424.06s (0:23:44)`. No case
hits the 600-second alarm. Every case completes 100+100 movements.

## Results (p95 ms, cycle 1/cycle 2)

Targets come from `hermes_cli/tui/transcript/policy.py`: warm 350 ms,
cold 1,300 ms.

| Workload | 80×24 warm | 160×48 warm | 80×24 cold | 160×48 cold |
| --- | --- | --- | --- | --- |
| mixed-session | 114.8/113.6 | 149.9/151.1 | 525.9/541.2 | 1,293.2/1,293.7 |
| large-tool | 68.1/46.5 | 92.8/97.5 | 197.4/196.9 | 229.4/229.6 |
| large-assistant | 45.6/68.8 | 101.4/96.2 | 298.5/352.5 | 462.8/592.1 |
| active-bash | 134.2/132.0 | 267.2/249.9 | 528.2/527.7 | **fail** 1,309.9/1,296.6 |

## Comparison with the focused run

The [budget run](../budget-600-20261019/SUMMARY.md) runs only the two cold
160×48 cases on `9cb2849b4f2` plus the same marker change. Its p95 values are
1,240.5/1,228.7 ms (mixed-session) and 1,254.0/1,261.2 ms (active-bash). In
the matrix, both cases are 40–60 ms slower; mixed-session passes with 6–7 ms
of margin.

Inference, not measured: the slowdown comes from running after 14 earlier
cases in the same process (heap and cache state) or from machine load or
temperature. The runtime code is the same in both runs. No probe separates
these causes.

## Not verified

- The combined 18-file functional selection (the user-approved run after
  THQ-D3) did not run.
- The cause of the matrix-versus-focused difference.
