# THQ diagnostic continuation

THQ acceptance remains failed. THS remains unstarted. No production change
belongs to this continuation. The approved third combined selection passes 723 tests in 844.87 seconds,
with zero failures or skips. `combined-command.json` records its 18 files.
`combined-third.log` and `combined-third.xml.gz` retain the result.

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
