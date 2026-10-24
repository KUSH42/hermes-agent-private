# THQ-D11 benchmark method — 2026-10-20

`test_history_workloads_meet_local_latency_targets` has a `measurement`
parameter. The `timing` case runs without `tracemalloc` and asserts p95. The
`memory` case runs with `tracemalloc` and asserts the retained-memory
plateau. Both cases record p95 and frame gaps; only the `timing` values are
the latency evidence. Policy targets are unchanged (cold 1,300 ms, warm
350 ms).

## Checks

| Check | Result |
| --- | --- |
| `test_transcript_resources.py` before (`baseline.txt`) | 33 passed, 16 skipped |
| `test_transcript_resources.py` after | 33 passed, 32 skipped (benchmark cases double) |
| `ruff check --select=F841,F821,F811` on the file | All checks passed |

## Focused cold 160×48 active-bash

Command as in the THQ-D6 summary, with the case ID
`[cold-terminal_size1-active-bash-<measurement>]`. Code: `d280a9110c0` plus
this change (working tree not clean: unrelated evidence files).

| Case | p95 ms | Largest gap ms | Dropped frames | Retained bytes | Result |
| --- | --- | --- | --- | --- | --- |
| `timing` | 141.8/158.9 | 77.7/94.5 | 37/34 | — | passed, 49.6 s |
| `memory` | 700.8/718.1 | 185.7/188.4 | 262/276 | 13,680,981/14,000,860 | passed, 218.8 s |

Fact: the `timing` p95 matches the THQ-D8 probe run (143.1/143.7 ms); the
cycle-2 value is 15 ms higher. One run each; the spread is measured in
THQ-D12.
