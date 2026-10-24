# THQ-D6 group reveal, focused cold active-bash runs — 2026-10-19

Group reveal halves cold 160×48 active-bash latency: p95 is 666.1/645.1 ms
against the 1,300 ms target (THQ-D5 run: 1,237.7/1,257.2 ms). The largest
animation frame gap during a cold movement is 274.8/278.1 ms. It fails the
accepted 33 ms gap that the user set on 2026-10-19. A per-frame paint
prototype cuts the gap to 164.7/161.5 ms and costs about 100 ms p95; it is
not committed and waits for a user decision.

## Change (commit `2c51154c965`)

- `TranscriptPolicy.reveal_group_ms = 100` (user decision; first value).
- `_admit_view` keeps a new view hidden while a paint slice is open.
  `_end_paint_slice(hold, group=True)` reveals the group and runs one
  geometry pass only after `reveal_group_ms`. A slice that changes a visible
  widget reveals the group at once. Every slice still ends Textual's batch.
- Regression test
  `test_regression_thq_d6_slices_release_batch_and_reveal_views_in_groups`:
  the pre-change window code runs 102 layouts in the test pass; the new code
  runs 7. It fails on the pre-change code.

## Frame-gap metric

The benchmark refreshes `#live` at `FRAME_POLICY.hz` (30 Hz) as a small
animation and records the time between compositor paints during each timed
movement (`frame_gap_max_ms`, `frame_gap_p99_ms`, `dropped_frames` = gaps
above 1.5 frame periods). The first two runs below used an earlier metric
that sampled whether the batch was free at each tick; those values are not
comparable with the paint metric.

## Runs (p95 ms and frame-gap ms, cycle 1/cycle 2)

| Run | Code | Metric | p95 | Largest gap | p99 gap |
| --- | --- | --- | --- | --- | --- |
| `before-d6` | THQ-D5 window code | sampled | 1,245.0/1,270.2 | 993.0/1,010.5 | 986.2/986.2 |
| `alone` | `2c51154c965` | sampled | 606.0/627.4 | 436.8/426.3 | 369.3/378.9 |
| `group-paints` | `2c51154c965` | paints | 666.1/645.1 | 274.8/278.1 | 243.1/241.7 |
| `frame-paint` | `2c51154c965` + `frame-paint-window.patch` | paints | 738.5/801.8 | 164.7/161.5 | 126.4/130.0 |

All runs pass. Command, run alone in a fresh process (Python 3.11.13,
Textual 8.2.8, i7-14700K, governor `powersave`; machine files record load
and temperature):

```
HERMES_HISTORY_BENCHMARK=1 HERMES_TEST_TIMEOUT_SECONDS=600 \
HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/<run> \
scripts/run_tests.sh -n 0 --tb=short -q -rA --timeout=600 -p no:cacheprovider \
  "tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash]"
```

## Findings

- Fact: the batch is free for one event-loop pass between slices. Textual
  paints only from its screen update timer (`MAX_FPS` 60) and only when no
  batch is open, so the timer rarely paints during a reconcile pass.
- Fact: `frame-paint-window.patch` calls `screen._on_timer_update()` at a
  grouped slice end when one `FRAME_POLICY` period has passed. Gaps fall by
  about 110 ms; p95 rises by about 70–155 ms.
- Inference: the remaining gaps come from work units longer than one frame:
  one view takes about 34 ms (THQ-D4 profile estimate), and the pass end runs
  7 layouts in one run without a yield. Meeting 33 ms needs these units split.

## Not verified

- The 16-case matrix (THQ-D4 renewal) and the combined selection did not run.
- One run per row; run-to-run variance is at least 20 ms p95.
- The paint metric runs in a headless app; real terminal output cost is not
  included.
