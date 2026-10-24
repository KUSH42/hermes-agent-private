# THQ-D4 isolated active-bash run — 2026-10-19

Cold 160×48 active-bash passes when it runs alone in a fresh process: p95 is
1,257.4/1,282.1 ms against the 1,300 ms target. Cycle 1 matches the focused
run and is 52.5 ms faster than the matrix. Cycle 2 is 14.5 ms faster than the
matrix but 20.9 ms slower than the focused run. The user selected this
measurement (option 1) to separate process state from machine state.

## Command

Revision `a155907323f` (runtime code same as the matrix revision
`7030f9c3014`; the later commit changes only documents), Python 3.11.13,
Textual 8.2.8, i7-14700K, CPU governor `powersave`. Unrelated untracked
evidence files are in the working tree. No other test run ran at the same
time. Load average before the run: 0.68.

```
HERMES_HISTORY_BENCHMARK=1 HERMES_TEST_TIMEOUT_SECONDS=600 \
HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/alone \
scripts/run_tests.sh -n 0 --tb=short -q -rA --timeout=600 -p no:cacheprovider \
  --junitxml=<this directory>/alone.xml \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash]"
```

`alone.log` reports `1 passed in 375.53s (0:06:15)`. `machine-before.txt`
and `machine-after.txt` record time, load, and CPU temperature (package
48 °C before, 57 °C after).

## Comparison (p95 ms, cycle 1/cycle 2)

| Run | Process state | Result |
| --- | --- | --- |
| [Focused](../budget-600-20261019/SUMMARY.md), after mixed-session | 1 earlier case | 1,254.0/1,261.2 |
| [Matrix](../thq-d4-20261019/SUMMARY.md), last case | 15 earlier cases | 1,309.9/1,296.6 |
| This run, alone | fresh | 1,257.4/1,282.1 |

## Findings

- Fact: on an idle machine, a fresh process reproduces the focused cycle-1
  value within 3.4 ms. The matrix cycle 1 is 52.5 ms slower.
- Inference: process state left by the earlier matrix cases causes most of
  the cycle-1 slowdown. A machine-state cause would need the matrix machine
  to be slower than now; the matrix run left no load or temperature record.
- Fact: cycle 2 of this run rises by 24.7 ms over its cycle 1, while the CPU
  warms by 9 °C. Run-to-run variance at this size is at least 20 ms, so
  the margin to the target is 18 ms in the best isolated case (1.4%).
- Unknown: which retained state (heap size, caches, garbage-collector
  generations) slows the later cases. No probe measures this.

## Not verified

- The combined 18-file functional selection did not run.
- A repeated matrix with machine-state recording did not run.
