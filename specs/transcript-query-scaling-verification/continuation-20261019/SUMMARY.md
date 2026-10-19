# THQ diagnostic continuation

THQ acceptance remains partial. The bounded cache fix below passes focused
latency and window/frame tests. The full resource matrix, parent terminal
acceptance, and TVR-AC3 remain unverified. THS remains unstarted.
Earlier sections record the diagnostics before the cache fix.
The approved third combined selection passes 723 tests in 844.87 seconds,
with zero failures or skips. `combined-command.json` records its 18 files.
`combined-third.log` and `combined-third.xml.gz` retain the result. The cache
fix makes that result stale as final-tree acceptance; no fourth combined
selection runs.

## Focused latency results

Each run completes 200 warm active-bash movements at 80×24. Resource assertions
and retained-allocation growth assertions pass. The latency assertion fails.
These runs use the existing policy limit without changes.

| Run | First-cycle p95 (ms) | Second-cycle p95 (ms) | Interpretation |
| --- | --- | --- | --- |
| Stack-sampled baseline | 1050.74 | 1067.32 | Sampling adds overhead; diagnostic only |
| Spatial bucket probe | 765.33 | 767.41 | Global test-process patch; diagnostic only |
| Bucket and spacer-cache probe | 683.22 | 683.01 | Global test-process patch; diagnostic only |

The sampled main-thread costs include Textual spatial-map insertion and
style-cache dirty-row expansion. The second probe bypasses dirty-row tracking
only for `RangeSpacer`, whose `render_line` supplies rows directly. Neither
probe proves an acceptable production fix. The installed Textual package and
tracked production code remain unchanged.

The largest delays recur at movements 18, 34, 50, and later intervals of 16.
The recurrence survives both patches. The next diagnostic measures controller
method durations to separate view reconstruction from layout and database work.

The compressed JSON files retain every movement, allocation growth, and accounting sample.
`source-manifest.json` identifies the dirty source tree. Logs and scripts retain
failed experiments. Stack paths use checkout-relative names; home paths are
replaced with `~`. No live database or deployment changes occur.

## Verification limits

The user approves one third combined selection. No fourth run is authorized.
The full repository suite is excluded by the project's targeted TUI policy.
The complete resource matrix, complete query-plan review, parent frame checks,
and terminal checks remain open. `sql-navigation.json.gz` renews 100 samples per
operation and size. Median virtual-machine steps remain 543 for a page, 89
for a lookup, and 45 for extents at all three sizes. Page plans use the index.
Three preparation JSON files renew the bounded-input measurements. TVR-AC3 remains unverified under the user's
recorded exception. No benchmark limit, concept, or dependency changes occur.

## Controller timing probe

The first controller timing probe completes all 200 movements and fails the
same latency assertion: p95 is 1100.02 ms and 1116.47 ms. The longest seeks
spend most of their time in `reconcile`. Individual measured view-admission,
read, and geometry calls do not explain the complete delay. Inclusive method
times overlap and must not be added. The detailed follow-up measures pruning,
disposal, spacer updates, and child ordering. It completes 200 movements and
fails latency at p95 1097.03 ms and 1099.82 ms. No individual pruning,
spacer-update, or child-ordering call crosses the 50 ms recording threshold.
These inclusive times do not identify the complete cause. The CPU profile below supplies the next diagnostic result; these timings
alone do not justify a production fix.

Skill hygiene records the failed approaches in the canonical TUI skill.
`agents-links check` passes. New project, feedback, user, and reference memories
are skipped because the tracked owner and evidence contain the findings.
No test changes occur, so an added-test-only run is inapplicable.

## CPU profile and next action

The profiled run fails latency in 152.39 seconds. Profiling changes timing, so
this run is diagnostic only. The profiled test call lasts 151.80 seconds.
Textual receives 8,629 `_refresh_layout` calls with 61.37 cumulative seconds.
The compositor's `add_widget` records 602,267 calls and 68.98 cumulative seconds;
spatial-map insertion records 18,774 calls and 24.24 cumulative seconds.
Controller `_geometry_update` records 42.90 cumulative seconds. These costs
overlap and must not be added. Coroutine call counts include resumptions.

Repeated layout work is a measured contributor. The first two layout probes
reduce latency but still fail. The exact safe reduction in geometry work
remains unresolved. The next change must preserve the measured geometry and
source-anchor compensation contract in `window.py::_geometry_update`; removing
refreshes without frame evidence is not an established fix. No production
optimization is committed. THQ-D1 and THQ-D2 remain in progress. THQ-AC3 remains
failed; the complete resource matrix and parent frame/terminal checks remain
unverified. THS remains unstarted.

Final static checks verify runtime source hashes and whitespace. New memory
writes remain skipped: source, skill, owner plan, and this evidence own the
facts. No live migration, dependency update, deployment, or fourth combined
selection occurs.

## Layout callers and cache eviction

Continuation on `1dd09341fbe665a946272d95e7ed677a6b9d9823` preserves the
unrelated working-tree changes. The caller probe completes 200 movements and
fails warm latency at p95 1,061.86/1,063.29 ms in 127.44 seconds. Resource and
retained-allocation assertions pass. `layout-callers.json.gz` records per-seek
layout callers and cache counts; `layout-resources.json.gz` retains every
movement and accounting sample. `layout-callers.log` retains the failure.

Slow seeks start with 32 cached views and finish with 34 mounted views.
Seek 180 lasts 1,072.21 ms and includes 35 geometry measurements. The full run
records 3,285 geometry measurements, 453 mounted anchor-restoration measurements,
and 1,149 timer-driven full layouts. Inclusive durations overlap.
`_replace_request` waits for `_run`, which can also process the requested
anchor's scheduled refill. Cache eviction removes warmed target bodies as
unrequested overscan enters the cache.

The test-process priority probe protects the two synthetic requested targets.
It passes the same 200-movement case at p95 132.50/134.85 ms in 107.46 seconds,
including resource and retained-allocation assertions. Geometry behavior stays
unchanged. `priority-layout-callers.json.gz`, `priority-resources.json.gz`, and
`priority-cache.log` retain the result. `thq_layout_callers.py` supplies the
measurement wrapper; `thq_cache_priority_probe.py` supplies the diagnostic
eviction rule. Its requested-target set is diagnostic only and supplies no
production ownership or capacity contract. `layout-source-manifest.json`
records the measured runtime owners and its coverage limits.

The window baseline passes 26 tests in 24.01 seconds with zero skips.
The new `test_overscan_eviction_preserves_warmed_navigation_targets` fails
before the production change in 3.60 seconds at
`assert warmed in window.cached_views.values()`. Four backward page loads
evict the warmed target. The test also requires a cache hit without a body
reread and retains the existing cache-capacity assertion.

Commands use `scripts/run_tests.sh` with `-n 0 --tb=short -q`. The diagnostic
node is `tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[warm-terminal_size0-active-bash]`.
Both probes set `HERMES_HISTORY_BENCHMARK=1`,
`HERMES_TEST_TIMEOUT_SECONDS=300`, and `--timeout=300`. They load
`thq_layout_callers` through `-p`; the priority run also loads
`thq_cache_priority_probe`. `PYTHONPATH` points to this evidence directory.
The runner uses the repository virtual environment. The retained resource
records supply exact Python, Textual, machine, and revision values.

## Bounded cache fix and verification

The frame baseline passes 50 tests in 171.53 seconds without skips.
`TranscriptWindowController._pop_cached_view` now selects unrequested overscan
before the least recently requested body. Successful seeks mark the body with
the existing navigation ID. Both capacity-eviction sites use that owner.
The change adds no target registry and preserves capacity, reservations,
revision validation, layout measurement, and source-anchor compensation.
The new regression passes individually in 3.36 seconds after the change.
The final window file passes 27 tests in 26.88 seconds. The final frame file
passes 50 tests in 169.69 seconds. Both report zero skips. Retained logs are
`window-final.log` and `frames-final.log`.

The final production benchmark loads no diagnostic plugin. It passes in
106.63 seconds at p95 131.96/133.53 ms against the unchanged 350 ms warm target.
Both cycles complete 100 movements. Resource assertions and retained growth
pass: retained bytes increase from 11,251,385 to 11,638,899. Peak process RSS
is 165,425,152 bytes; RSS remains diagnostic. Python is 3.11.13 and Textual is
8.2.8. `cache-fix-resources.json.gz` retains all movement, accounting, and
allocation samples. `cache-fix-benchmark.log` retains the passing result.
`cache-fix-manifest.json` records exact commands, environment, revision,
changed paths, owner hashes, and coverage limits.

THQ-D1 is complete. THQ-D2 remains in progress. The complete resource matrix,
parent terminal acceptance, and TVR-AC3 remain unverified. The 50 passing frame
tests do not replace terminal acceptance. THS remains unstarted. Next, renew
the complete resource matrix and parent terminal evidence on the committed
runtime tree. The fourth combined functional selection remains excluded.
The full repository suite is excluded by the targeted TUI policy. The earlier
SQL samples remain measurements of their recorded owners; this continuation
does not renew every THQ criterion.

Skill hygiene updates the canonical skill and its output-history reference;
`agents-links check` passes. Project, feedback, user, and reference memory
writes are skipped because the code, plan, and evidence retain these facts.
No new exception handler, unexplained silent catch, dependency change, live
database migration, deployment, or concept edit belongs to this fix.
