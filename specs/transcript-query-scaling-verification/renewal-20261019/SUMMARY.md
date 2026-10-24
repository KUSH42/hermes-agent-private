# THQ-D2 renewal — 2026-10-19

THQ acceptance remains partial. THQ-AC3 fails: two cold 160×48 resource
cases exceed the policy cold target and the 300-second test alarm. SQL work,
query plans, preparation lock samples, the query-scaling file, and all four
parent PTY settings pass on the committed tree. TVR-AC3 remains unverified
under the recorded exception. THS remains unstarted. No fourth combined
selection, runtime change, limit change, deployment, or push occurs.

All runs use revision `7424c9087257707669f392186f8257d0373cd58f`
(`revision.txt`). The runtime tree under `hermes_cli/`, `tests/`, and
`scripts/` is clean; the working tree contains only unrelated SVG and
evidence changes. Python is 3.11.13, Textual is 8.2.8, and Linux is
6.8.0-147-generic on an Intel i7-14700K with 28 logical CPUs.
Home paths in retained files are replaced with `~`.

## SQL and preparation (THQ-AC2, THQ-AC5)

These runs precede the benchmark matrix, with no concurrent benchmark work.
`HERMES_THQ_EVIDENCE` points to this directory:

```
scripts/run_tests.sh -n 0 --tb=short -q -p no:randomly \
  tests/tui/test_transcript_query_scaling.py::test_indexed_lookup_and_extent_work_stays_bounded_as_history_grows \
  tests/tui/test_transcript_query_scaling.py::test_preparation_work_stays_bounded_across_large_derived_inputs \
  tests/tui/test_transcript_query_scaling.py::test_preparation_batches_bound_work_for_deep_lineage_and_large_revisions
```

The result is 5 passed in 12.80 seconds (`sql-preparation.log`).
Median virtual-machine steps at 100/1,000/10,000 entries:

| Operation | 100 | 1,000 | 10,000 | Max lock-held seconds (10,000) |
| --- | --- | --- | --- | --- |
| Page | 543 | 543 | 543 | — |
| Lookup | 89 | 89 | 89 | — |
| Extent | 45 | 45 | 45 | — |
| Preparation, ancestry batch | 394 | 400 | 400 | 0.00133 |
| Preparation, segments batch | 362 | 362 | 362 | 0.00118 |
| Preparation, activation | 976 | 976 | 976 | 0.00043 |

Every preparation batch holds at most 8 records. Raw samples, timings, lock
durations, and record counts live in `navigation.json` and
`preparation-*.json`. Lock durations are measurements, not a time guarantee.

`thq_sql_plans.py` traces the SQL that `TranscriptStore` executes for forward
and backward pages, lookup, extent, and one preparation batch, and runs
`EXPLAIN QUERY PLAN` on each traced `SELECT`. The run uses
`PYTHONPATH=<repo> venv/bin/python`. At all three sizes, every statement
uses an index `SEARCH`; no plan has a table scan or a temporary B-tree
(`sql-plans.json`, `sql-plans.log`). This closes the earlier gap: the test's
plan check covers one hand-written query, while this trace covers the
joined page and lookup statements.

## Functional file (THQ-AC1, THQ-AC4)

`scripts/run_tests.sh -n 0 --tb=short -q -rs tests/tui/test_transcript_query_scaling.py`
reports 31 passed in 57.95 seconds with zero skips (`query-scaling.log`,
`query-scaling.xml`). This run is one owner file, not the 18-file combined
selection. The other five owner files have no renewal on this tree beyond
the earlier window and frame runs.

## Resource matrix (THQ-AC3)

```
HERMES_HISTORY_BENCHMARK=1 HERMES_TEST_TIMEOUT_SECONDS=300 \
HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/resources \
scripts/run_tests.sh -n 0 --tb=short -q -rA --timeout=300 \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets"
```

The result is 14 passed and 2 failed in 1,625.18 seconds (`resources.log`,
`resources.xml.gz`, `resources/*.json.gz`). Targets come from
`hermes_cli/tui/transcript/policy.py`: warm 350 ms, cold 1,300 ms.

| Workload | 80×24 warm | 160×48 warm | 80×24 cold | 160×48 cold |
| --- | --- | --- | --- | --- |
| mixed-session | 120.0/109.3 | 150.9/151.9 | 592.8/591.5 | **fail** 1,459.5/1,448.0, 100+90 movements |
| large-tool | 37.0/45.5 | 98.7/97.5 | 196.0/196.3 | 246.9/245.9 |
| large-assistant | 35.2/63.4 | 95.7/100.8 | 397.0/395.6 | 694.7/696.0 |
| active-bash | 122.9/122.9 | 285.3/258.9 | 591.7/607.7 | **fail** 1,455.9/1,460.6, 100+39 movements |

Values are p95 milliseconds for cycle 1/cycle 2. Both failures reach the
300-second alarm during the second cycle. Their completed samples already
exceed the 1,300 ms cold target, so a longer alarm cannot pass them. The
alarm interrupts a Textual compositor refresh; the cancellation then logs
`History window reconciliation failed` with `RuntimeError: NoScreen` during
teardown. That log follows the alarm and is not the cause.

Facts: the two failing fixtures share the turn-based targets `turn-100-user`
and `turn-9900-user`. Large-entry fixtures pass cold at 160×48. Cold 80×24
p95 for the same two workloads is about 0.4 times the 160×48 value.
Unknown: whether cold 160×48 passed before `65ba1e23ba0`; no earlier retained
run covers it. No diagnosis or fix runs in this renewal.

## Parent terminal procedure (TVV-3-AC2 on this tree)

`PYTHONPATH=<repo> venv/bin/python specs/tvv-verification/terminal_probe.py
--output terminal/<setting> --cols C --rows R [--effects]` runs the probe for
80×24 and 160×48, with effects off and on. All four exit 0 and report
`exact_source`, `anchored_frames_passed`, `anchored_resize_passed`, and
`pinned_resize_passed` as true. Each ends PINNED at its maximum (151 at
80×24, 74 at 160×48), and each tmux session is removed. `TERM` is
`xterm-256color`. Terminal bytes and event traces are compressed under
`terminal/`.

The 80×24 effects-off child logs one `Canceled history read failed` at ERROR
with `StaleArchiveRead: Archive generation changed` after a cancellation.
The probe still passes. Inference: a stale token after cancellation is an
expected discard path, so ERROR severity may be too high. This is a
candidate finding, not a verified defect.

## Remaining for THQ acceptance

1. Diagnose cold 160×48 latency for the turn-based fixtures (THQ-AC3).
2. Renew the combined functional selection on the final tree; this requires
   new user approval because no fourth combined run is authorized.
3. Keep TVR-AC3 unverified under the recorded exception.
