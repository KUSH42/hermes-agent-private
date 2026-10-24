# Transcript — Paint checkpoints

**Status:** APPROVED
**Implementation:** partial
**Acceptance:** failed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `ae92138d90e8b33952372d2d7d7ac557172a48db`
**Concept owners:** `docs/motion-concept.md`, M-3 and M-9;
`docs/output-history-b.md`, Owners and behavior;
`docs/output-history-c.md`, Contract owners.
**Addresses:** THQ-D16 follow-up; THQ-D14 gap gate; motion drift D-11.
**Test files:** `tests/tui/test_transcript_window.py`,
`tests/tui/test_transcript_frame_continuity.py`, and the existing history
benchmark in `tests/tui/test_transcript_resources.py`.
**Estimated tests:** Eleven proposed tests, 35 parameter cases.

## Summary

Give animations a paint between bounded transcript work units. Preserve the
reader's position and the pinned live edge at every new paint boundary.
The accepted frame-gap limit stays unchanged. The candidate fails its final
gap gate; the continuation record owns that evidence and the remaining checks.

## Scope and owners

The user authorizes a bounded timer-to-paint follow-up on 2026-10-20.
Its [execution plan](2026-10-20-transcript-timer-paint-plan.md) owns the new
diagnosis, repair, and conditional evidence renewal. The stopped candidate's
failed gate remains historical evidence. TPC-F1 stays open independently.

This spec owns the proposed checkpoint change. The
[THQ spec](2026-10-18-transcript-query-scaling-spec.md) retains query-scaling
requirements, its five acceptance criteria, and historical evidence. Its
THQ-D6 row owns the accepted exact frame-gap limit. Its THQ-D12 latency
proposal remains undecided; current policy targets apply.

`TranscriptWindowController` owns reconcile slices, hidden groups, geometry
compensation, and anchor restoration. `OutputPanel._follow_pinned` owns
follow validation. This proposal reuses those owners. It adds no animation
timer, frame clock, capacity increase, collection policy, or database change.

The governing contracts are:

- [Motion M-3 and M-9](../docs/motion-concept.md#invariants): one frame
  owner, geometry-driven layout, paint without layout, and bounded blocking.
- [Output history B, Owners and behavior](../docs/output-history-b.md#owners-and-behavior):
  bounded resident resources and source-based anchors.
- [Output history C, Contract owners](../docs/output-history-c.md#contract-owners):
  latest navigation request wins; failed reads preserve viewport and focus.
- [TVF-AC2 and TVF-AC3](2026-10-18-tvv-pinned-follow-spec.md#acceptance-criteria):
  first completed pinned geometry paints at the measured live edge;
  invalid follow intent cannot scroll a destination.

No new shared vocabulary or concept amendment is required. This spec does
not close D-11 or edit a concept. It stays one document because scheduling
and compensation share one controller and one publication boundary.
The review approves this design. The user separately authorizes implementation
on 2026-10-20. No concept change is included.

## TPC-1 — Paint between accumulated short work units

### Problem

The [THQ-D16 diagnosis](transcript-query-scaling-verification/thq-d16-20261020/SUMMARY.md#batch-and-layout-attribution)
shows short batches accumulating before the final reveal and anchor layouts.
Every recorded batch stays below the accepted gap, but compositor gaps fail.

At the source revision above, `transcript/window.py:808–849` checks the
forced paint only after slice work and only with `group=True`.
`reconcile`, lines 1432–1436, ends the last slice with `group=False`.
The final reveal and the pass-end restore at lines 1453–1505 can then run
without a paint between them. `_frame_painted` records a timer-update
attempt, not a compositor receipt.

Textual 8.2.8 `Screen._on_timer_update` can run a pending layout before
painting. A call can also do no paint when the screen is clean, inactive,
or inside another batch. Therefore a timer-update call alone proves neither
paint-only work nor a completed paint.

### Fix

Use conservative checkpoints first. Do not predict an unseen layout's cost
from the previous layout or wait for a whole frame period after work ends.
Apply the following order:

1. End each hidden-only slice without revealing its group. Preserve the
   accumulated group and its original reveal deadline. Drop only layout
   requests that `_drop_hidden_layout_requests` proves belong to hidden
   views. Release only the batch opened by that slice.
2. At that safe boundary, service pending paint work before starting another
   slice. Keep the existing frame policy and animation clock. Yield once
   with `asyncio.sleep(0)` at the compensated boundary so queued updates
   can run; revalidate TPC-2 before continuing. Add no timed frame wait.
3. Before revealing a pending group, separate hidden preparation from its
   reveal. Finish the safe checkpoint before opening the reveal batch.
   A visible slice change still requires immediate group reveal and
   compensation; it cannot use the hidden-only path.
4. After reveal layout and compensation, release the reveal batch and
   service its paint before starting pass-end work. Apply this boundary to
   the final group too; `group=False` must not bypass the safety decision.
5. Preserve THQ-D14's final range/order/focus/restore block as one geometry
   transaction. Add no yield inside that block. Preserve its one full and
   one visible reflow, and its existing final paint wait.

Extend `_end_paint_slice` and its existing `_on_timer_update` call site.
Remove `_frame_painted` as a scheduling input; it records attempts, not
paints. Service pending work at every boundary above, including the final
`group=False` path. Do not request a dirty region, read geometry to create
one, add a compositor wrapper, or add another screen-update call site.

The paint-only branch is synchronous and has these ordered checks:

1. Validate TPC-2's request and attachment guards. Require the current
   screen and `app._batch_count == 0`. Otherwise return without service.
2. If `_layout_required`, `_layout_widgets`, `_scroll_required`, or
   `_recompose_required` is nonempty, preserve those flags and requests.
   Do not call the timer from this branch. Take the geometry path below.
3. If neither `_dirty_widgets` nor `_repaint_required` is set, return
   without service. Otherwise call the existing `screen._on_timer_update()`.
   Under these checks, Textual 8.2.8 updates dirty widgets and calls
   `_compositor_refresh` synchronously, without layout or scroll reflow.

Neither method returns a paint receipt. The controller needs no receipt
counter or paint timestamp: its scheduling rule is unconditional service
of pending work at safe boundaries. Tests observe actual compositor calls;
latency evidence continues to use the existing compositor recorder.

For pending layout or scroll work, open one owned batch and use the
existing geometry path: serve pending descendant layouts and the panel's
request, measure full geometry, restore TPC-2's current publication anchor
or valid pinned follow, then perform the scroll reflow. Settle only served
requests through the existing settle path. Release the batch, then retry
paint-only service once. Deferred recomposition keeps its existing Textual
owner; yield at the safe boundary and recheck before the next work unit.
An outer batch, inactive screen, or new geometry request causes no forced
paint. Never clear an unserved request to enter the paint-only branch.

Run the same checkpoint immediately before reveal and before the final
transaction. A serviced dirty frame separates those work units. A clean
screen, suppressed paint, or deferred geometry gives no new paint headroom;
continue without resetting elapsed-gap evidence. This design uses no
predicted layout cost and claims no guaranteed gap from batch duration.
TPC-AC5 must measure the complete path, including no-op checkpoints and
the following reveal/final transaction. If that gate fails, stop this
candidate; splitting a single over-budget transaction needs a revised spec.

### Behavior table

The state of visible geometry determines whether the controller can paint.

| Boundary | Proposed behavior |
| --- | --- |
| Hidden-only slice; visible geometry unchanged | Release the slice batch; service pending paint; keep group hidden |
| Group reveal due, including the final reveal | Checkpoint before reveal; compensate reveal; checkpoint afterward |
| Slice changes a visible widget | Complete reveal and compensation before any new paint |
| No pending paint | Continue without claiming a receipt or resetting a paint-gap measurement |
| An outer caller still owns a batch | Keep its batch; report no checkpoint receipt; never decrement its count |
| Screen inactive or controller detached | Perform no forced publication; preserve owner cleanup |
| Layout or scroll request pending | Preserve it; use compensated geometry service before painting |
| Recomposition pending | Keep Textual's owner; yield safely and recheck before the next unit |

### Acceptance criteria

**TPC-AC1 — Short slices cannot starve pending paint.** Start a mounted
window with a hidden group and several short slices. Drive `reconcile`
with controlled work costs and pending animation dirties. Observe a real
compositor call between successive safe work units, before reveal, and
after compensated reveal. A series of timer calls without compositor calls
fails. Hidden-only checkpoints add no full reflow. Verify in mounted tests;
retain an ordered work/layout/paint trace in the implementation evidence.

**TPC-AC2 — Checkpoints respect screen and batch ownership.** Drive
`reconcile` with a clean screen, an outer batch, and an inactive screen.
Observe no fabricated paint receipt and no release of the outer batch.
Cancel the pass during hidden preparation and after reveal; the controller
releases its own batch and reservations. Verify in mounted tests, including
the final cleanup path. A leaked batch, stale publication, or lost charge
fails. For layout, scroll, and recomposition requests, assert that the
paint-only branch preserves the request and performs no reflow. For layout
and scroll, assert compensation precedes the geometry path's first paint.

### Tests

These tests use the mounted controller entry point and observe actual paint.
Replace only the controller module's clock, never the global clock.

- `test_tpc_hidden_slices_cannot_starve_pending_paint` — one case; several
  short units produce intermediate paints without revealing the group.
- `test_tpc_final_reveal_paints_before_pass_end_work` — one case; observe
  the final `group=False` path and paint on both sides of its reveal.
- `test_tpc_noop_checkpoint_cannot_claim_a_paint` — three cases: clean
  screen, outer batch, and inactive screen.
- `test_tpc_cancelled_checkpoint_releases_only_owned_resources` — two
  cases: hidden preparation and compensated reveal.
- `test_tpc_pending_geometry_cannot_bypass_compensation` — three cases:
  pending layout, scroll, and recomposition. Observe request ownership,
  the branch taken, and the first subsequent paint.

The existing THQ-D7 periodic-attempt test does not prove these criteria.
Update its expectations only where the reviewed checkpoint contract changes
them. Preserve its protection against a batch held across slices.

## TPC-2 — Guard every new publication boundary

### Problem

`_geometry_update`, `window.py:730–762`, excludes requested targets from
ordinary reading-anchor compensation. `hold`, lines 1137–1151, does the
same. A new paint after group reveal can therefore expose a requested
target before `restore_anchor` positions it.

For pinned panes, `_restore_anchor_position`, lines 865–868, schedules
deferred follow. That callback does not protect the first paint after
geometry grows. `restore_anchor(follow=...)`, lines 910–930, provides the
immediate follow used by THQ-D14. `OutputPanel._follow_pinned`,
`widgets/output_panel.py:450–460`, owns its validity checks.

### Fix

For ordinary reading, retain the captured source anchor and admitted user
scroll delta. Complete layout and source-row restoration before a checkpoint
publishes changed geometry. Do not capture a displaced row as the new anchor.

For pinned live-edge geometry, capture the current follow generation before
the transaction. After full layout, serve descendant layout requests and
the panel's own request. Call `_follow_pinned` with that generation before
scroll layout and publication. Reuse `restore_anchor(follow=...)` where its
transaction fits; keep the follow checks in their existing single owner.
Do not replace immediate follow with its deferred callback.

Before and after every new yield, validate the controller, service
generation, session, request, and navigation guard before compensation or
publication. Also validate panel attachment, controller identity, and
screen identity. A follow-generation change alone disables automatic
follow; it does not invalidate an otherwise current reading request.
Keep service generation separate from follow generation. On invalidation,
stop work for the old request, release only owned resources, and leave the
new request's viewport and follow state to its owner.

**Requested-target publication uses two separate anchors.** The controller
owns both within the existing request lifetime. The requested destination
remains `self.anchor`. Extend `capture_anchor` with a non-storing option;
existing callers keep its current storing behavior. In the cold
`TranscriptService.reveal` → `TranscriptWindowController.seek` path,
before preparation or navigation-field changes, capture the displayed source row,
the user-scroll baseline, focus, and the views that intersect the viewport.
Retain those views, their ancestor hosts, and their existing reservations
until target publication or request termination. Record this state before
any target preparation can yield. Cached reveal remains unchanged unless
the implementation routes it through a new checkpoint.

Use these exact transitions; neither anchor replaces the other:

| Request stage | Publication anchor and retained resources | Transition |
| --- | --- | --- |
| Preparing target | Temporary displayed source anchor, adjusted by admitted user movement; old visible views and hosts stay charged and displayed | Mount target candidates hidden under existing admission reservations |
| Target ready | Destination anchor; target candidate and every required parent pass existing revision, source-range, presentation, and request checks | Reveal and restore the target in one owned batch with no yield |
| Target published | Destination anchor; target owns the active view mapping | Retire old views through existing shielded cleanup, compensating destination geometry before each paint |
| Read, admission, or source-resolution failure before publication | Temporary displayed source anchor and original focus | Discard only staged candidates, retain the old viewport, return unsuccessful reveal; use the existing failure/capacity indication |
| Cancellation before publication | Retained viewport stays owned by the current window | Retire only staged candidates and release this request's temporary retention |
| Superseded request, session, or controller | Successor owns viewport and follow state | Release temporary retention without restoring old geometry or focus |

Before target publication, exclude retained visible views and hosts from
`_release_optional`, `prune_offscreen`, pass-end drops, and cold-header
updates. Offscreen eviction still uses the existing compensated path with
the temporary anchor. Never reclaim a retained host through an offscreen
ancestor. Staged target reservations count together with all old charges;
if both cannot fit after optional eviction, refuse the seek. Add no capacity
increase, uncharged snapshot, or early release of old reservations.

For same-entry replacements, keep old and staged mappings separate through
the existing `_replace_region` preparation. Validate the target before its
ownership commit. New entries and cached candidates admitted by `reconcile`
use the same publication guard. No hidden group can reveal a requested
candidate merely because its group deadline expires.

When the target is ready, switch the compensation record from the temporary
anchor to the destination. Commit ownership, reveal, measure, and restore
the target source row before releasing the batch. This reveal transaction
uses the existing full-layout/scroll-reflow pair; do not yield inside it.
Then checkpoint before yielding cleanup. Preserve THQ-D14's later final
range/order/focus/restore transaction and its layout count. Its drops and
header updates now compensate the published destination; keep protected
old hosts intact until the target commit. A failed or stale target must
never fall through to a successful final restore or refill schedule.

After each cleanup yield, revalidate before further work. Cleanup can hide
or detach only candidates or saved retired identities owned by that pass;
it must not reveal pending groups from an invalid request in `finally`.
Reservations remain charged until actual detach, including cancellation.
Clear the temporary retention when ownership ends, without changing the
requested destination of a successor. Preserve existing focus-pin rules;
if a protected control prevents commit, refuse the seek and preserve focus.

**Terminate a failed or cancelled seek before releasing retention.** At
seek entry, after obtaining the navigation guard and before the first
preparation await, save the pre-seek `cursor`, `direction`,
`segment_target`, `selected_descriptor`, `_requested_anchor`,
`_live_request`, `at_live_edge`, and current scroll/follow intent. The
retained source anchor owns the restored reading position. Associate the
saved fields with the navigation identity, service generation, session,
and controller; do not use a later request's fields as a rollback source.

For failure or caller cancellation before publication, first invalidate
that seek's navigation guard. Caller cancellation alone is insufficient:
`_replace_request` shields the reconcile task. If the seek still owns that
task, cancel it and await its owned, shielded detach/worker cleanup. Prevent
its `finally` path from revealing candidates. Keep old views charged until
this cleanup finishes. Then, only if no successor or session/controller
change has taken ownership, restore the saved navigation fields and the
retained reading anchor, and clear this seek's pending/refill work. Restore
its prior scroll state only if user-scroll and follow intent have not
changed; preserve later user intent otherwise. Never decrement navigation,
request, service, or follow generations. Restore focus only when its
original control remains attached and no later action changed focus.
Return `False` for failure; re-raise caller cancellation after cleanup.

If a successor owns the controller, perform candidate-only cleanup without
restoring saved fields, focus, or scroll intent. Clear temporary retention
only after that request's cleanup acknowledgment. A later scheduled
reconcile must follow the retained viewport or successor, with no failed
target publication, destination scroll, or failed-target refill.

### Behavior table

Publication follows current reader intent, including during navigation races.

| Intent | Required first paint after changed geometry |
| --- | --- |
| Ordinary reading anchor | Same source row, adjusted only by admitted user movement |
| Current pinned live edge with valid follow checks | `scroll_y == max_scroll_y` for the measured geometry |
| Requested target preparing | Old source row and eligible visible rows stay in place; target stays hidden |
| Requested target ready | First target paint follows source-anchor restoration; later cleanup preserves that destination |
| New navigation or session supersedes the pass | Old pass performs no destination scroll or reveal |
| User unpins, changes follow generation, or owns a scroll token | No automatic rejoin from the checkpoint |
| Detached panel or replaced controller | No old-controller publication |

### Acceptance criteria

**TPC-AC3 — Reading and follow survive the first paint.** At 80×24 and
160×48, drive `reconcile` through hidden preparation, reveal, and pass end.
Make reveal change rows above an ordinary reader. In the pinned fixture,
make reveal increase `max_scroll_y`. Record every published frame, not only
the final callback. Assert the behavior table at each completed geometry
boundary and exact retained source bytes after settlement. Reuse the
existing frame recorder and production follow methods. A displaced reading
row, stale live maximum, duplicate row, or missing eligible row fails.

**TPC-AC4 — Requested and stale navigation retain authority.** Through
`reveal`, request an unloaded source offset at both terminal sizes. Hold
preparation and cleanup at explicit barriers. Assert the retention table
at every paint and the requested row at the first target paint. Supersede
navigation, switch session, change service generation with the same session
and request IDs, unpin/change follow generation, set a user-scroll token,
detach the panel, and replace the controller in separate validity cases.
Exercise each case before and after the new checkpoint yield. Invalid
follow intent prevents automatic rejoin; an invalid request prevents old
compensation, reveal, and destination scroll, including during cleanup.
Before publication, inject capacity refusal, a failed read, cancellation,
and an unavailable target source in separate cases. Assert old visible
source bytes, focus, and charges remain valid through candidate retirement.
After cleanup, schedule another reconcile and assert no failed-target
reveal, scroll, refill, or surviving request task. Assert saved state is
restored only for the still-owned failed request. No fabricated target,
missing retained row, or charge above policy passes.

### Tests

These tests extend the existing first-paint recording patterns.

- `test_tpc_checkpoint_keeps_reader_source_row_at_every_paint` — two sizes.
- `test_tpc_checkpoint_keeps_pinned_first_paint_at_live_edge` — two sizes;
  removing immediate follow must fail before deferred follow can repair it.
- `test_tpc_checkpoint_cannot_restore_invalid_reader_intent` — seven
  validity cases from TPC-AC4, each before and after a checkpoint yield;
  a stale automatic scroll or reveal must fail the test.
- `test_tpc_requested_target_cannot_paint_before_anchor_restore` — two
  sizes and two initial intents, reading and pinned; removing the target
  guard or old-viewport retention must fail.
- `test_tpc_failed_seek_retains_old_viewport_and_focus` — four cases:
  capacity refusal, read failure, cancellation, and unavailable source;
  run another reconcile after cleanup to expose stale target state.
- `test_tpc_same_entry_seek_commits_only_after_source_restore` — one
  case; hold replacement preparation and assert the old mapping survives
  until the compensated target commit.

## Runtime acceptance and evidence renewal

Functional safety and measured latency are separate gates. Neither proves
the other. A successful checkpoint attempt is not a passing frame-gap result.

**TPC-AC5 — Actual gaps meet the accepted limit.** Use the existing cold
160×48 active-bash `timing` case, without `tracemalloc` or detailed tracing.
Run three independent invocations on one final runtime revision. Each must
complete both 100-movement cycles, meet current policy p95, and report a
nonempty `frame_gap_max_ms` for both cycles. The maximum across all six
cycles must meet THQ-D6's exact accepted limit. Keep that owner unchanged;
do not substitute a rounded `FRAME_POLICY` period. Missing samples, a
resource-limit stop, or a failed gap are incomplete or failed evidence.

Retain a separate diagnostic trace to explain the checkpoint order. It does
not replace the uninstrumented gate. If a reveal or final transaction alone
exceeds the accepted gap, stop this candidate and report that work unit.
Do not hide the failure by adding paints to the recorder or relaxing limits.

**TPC-AC6 — Integration evidence covers the changed runtime.** Run the
scoped functional selection and the existing parent TVV terminal procedure
on the final tree. Preserve every source, anchor, resize, pinned-follow,
resource, and cleanup assertion. Retain exact commands, hashes, skips,
terminal sizes/type, OS, and unfiltered child-log evidence. Run the history
matrix as separate timing and memory measurements under THQ-D11's method.
Any affected THQ-AC1/AC3/AC4 evidence needs renewal before a completion claim;
query/preparation evidence stays valid only while those paths stay unchanged.

## Implementation order

This table is the sole execution list for this follow-up. The user authorizes
implementation on 2026-10-20; the progress records below retain its evidence.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| TPC-T1 | TPC-AC1–AC4 | None | Finalize publication and checkpoint rules through the requested review loop | complete | Review identifies one requested-target retention owner and a concrete paint-service contract | Pass 3 finds zero issues; see the review record. Runtime acceptance remains unverified. |
| TPC-T2 | TPC-AC1–AC6 | TPC-T1; implementation authorization | Record unchanged-runtime functional and focused timing baselines; add the scoped regressions | complete | Existing failures remain separate; new checkpoint assertions fail for their stated cause | Baseline: 366 passes and one Ruff skip; timing gaps 55.414/59.129 ms. Eleven added tests have 36 cases. See the implementation report. |
| TPC-T3 | TPC-AC1–AC4 | TPC-T2 | Add only reviewed controller checkpoints and publication guards | complete | Run each changed test alone; mutations remove a checkpoint, immediate follow, or target guard and fail the matching assertion | Pinned temporary capture and byte equality pass all eight focused cases. Three renewed mutations fail at their intended assertions; see continuation evidence. |
| TPC-T4 | TPC-AC1–AC6 | TPC-T3 | Run final functional selection, gap cases, matrix, and terminal checks | blocked | Every criterion has passing evidence or an explicit failed/unverified result | Final files: 404 passed, one unexplained failure, zero skips; isolated retries pass twice. All six untraced maximum gaps exceed THQ-D6. Candidate stops; matrix, terminal, and parent renewal remain unverified. |
| TPC-T5 | TPC-AC1–AC6 | TPC-T4 | Update affected evidence, canonical TUI skill, and tracking state | blocked | Source hashes match tested runtime; stale parent evidence is named; no task process remains | Maintenance records the failed gate and partial implementation. Acceptance closure waits for TPC-T4; no concept change or further candidate fix runs. |
| TPC-F1 | TPC-AC3 | User continuation request, 2026-10-20 | Diagnose the intermittent eligible-row failure; retain actionable failure details when its cause does not reproduce | blocked | Retain paint traces, reproduce the cause, and run focused checks after any repair | Unchanged node passes with 106 paints. Baseline and final each pass 405 cases, zero skips, 32 deselections. The richer assertion passes focused and synthetic failure-message checks. Runtime stays unchanged; the cause remains unknown. Next: obtain a reproducing frame before a runtime repair. See the report's failure investigation continuation. |

Use `scripts/run_tests.sh` for the targeted transcript files and
`tests/tui/test_invariants.py`, excluding opt-in history benchmarks from
functional runs. Record the exact file list before execution. Run this
selection once before runtime changes and once after; do not run the whole
TUI directory. Run new tests alone between those selections. New failures
follow the repository stop and rerun rules.

Before large runs, record available CPU, RAM, and swap. Use serial files,
one worker, low CPU/I/O priority, a two-CPU quota, a 6 GiB memory ceiling,
and zero swap. Verify effective limits before pytest starts, including the
terminal child where applicable. Reuse the THQ-D16 procedure; preserve
test timeouts. These limits do not prove desktop responsiveness.

## Verification evidence

Implementation now includes runtime changes and mounted tests. The table below
separates scoped evidence from unfinished acceptance. Historical THQ-D16 results
establish the problem, not acceptance of this candidate.

| Criterion | Result | Revision and environment | Procedure | Evidence and next action |
| --- | --- | --- | --- | --- |
| TPC-AC1 | passed in mounted scope | Final continuation tree; command hashes | Short-slice and final-reveal compositor checks | Window file: 65 passed; ordered work/layout/paint trace retained |
| TPC-AC2 | passed in mounted scope | Same final tree | Clean, outer-batch, inactive, detached, cancellation, and pending-geometry cases | Guards pass; final invariant file has 248 passes, including Ruff, zero skips |
| TPC-AC3 | partial | Same final tree | Named reading and pinned first-paint cases pass at both sizes, including exact source-byte equality | An existing effects-enabled delay test fails an eligible-row assertion once; two isolated retries pass, cause unresolved |
| TPC-AC4 | passed in mounted scope | Same final tree | Real-store stale, failure, same-entry, and unloaded-entry seeks; reading and pinned preparation/cleanup barriers | Pinned regression fails before the fix and passes after it at both sizes; renewed target mutation fails as intended |
| TPC-AC5 | failed | Three untraced invocations on the final tree | Six complete 100-movement cycles meet policy p95 | Maximum gaps: 33.908/34.480, 33.086/33.496, 34.421/34.418 ms; all exceed THQ-D6 |
| TPC-AC6 | failed/incomplete | Same final tree | Final files total 404 passed, one failed, zero skips, 32 deselections | Timeout controls and Ruff run; intermittent failure, matrix, terminal, and affected parent renewal remain open |

Full repository suites and real-provider behavior remain outside this scoped
acceptance. The continuation completes TPC-T3 and measures the candidate gap.
The failed gap stops this candidate; matrix and terminal renewal do not run. The
[implementation report](transcript-paint-checkpoints-verification/SUMMARY.md)
retains commands, failures, corrections, hashes, resource counters, and skips.

## Review record

The user requests this loop on 2026-10-20. Each pass uses a fresh reviewer
without prior conversation context. The initial limit is ten passes.
Runtime source, tests, concepts, and the accepted gap remain unchanged.

| Pass | HIGH / MEDIUM / LOW | Disposition | Lines after fixes |
| --- | --- | --- | --- |
| 1 | 2 / 2 / 0 | All fixed: requested-target retention and publication; paint-only service and no-op handling; independent service-generation guard; pending geometry tests. None rejected. | 460 |
| 2 | 1 / 0 / 0 | Fixed terminal seek state: invalidate and drain owned work before retention release; restore only still-owned navigation state; test another reconcile after failure. None rejected. | 495 |
| 3 | 0 / 0 / 0 | No findings. Review complete; spec approved. Implementation remains not started and all runtime criteria remain unverified. | 501 |

Final document checks pass on `dae653756ca` plus this spec-only diff in the
local `dev` checkout: six relative-link targets exist, six criterion rows
remain unverified, five task IDs exist, and eleven named tests total 35
planned cases. The Python structure check and `git diff --check` pass.
Runtime source and tests have no diff against that revision. The original
draft's structural checks are superseded; historical runtime evidence keeps
its recorded scope. Runtime baseline, final suite, and individual tests are
skipped because this task changes only the spec.

## Rollout and recovery

This proposal changes local scheduling and no durable data or schema. There
is no deployment in this checkpoint. After implementation, stop rollout
on a first-paint, source, follow, resource, or latency failure. Recover by
reverting only this candidate's runtime commit; preserve archive data and
earlier THQ fixes. Renew acceptance if a recovery changes the tested tree.

## Open decisions

None. TPC-1 selects unconditional pending-paint service at guarded
boundaries. TPC-2 selects temporary old-viewport retention followed by a
compensated target commit. Review approves both choices; their runtime
safety and timing remain unverified.

## Change control and drafting maintenance

The design remains APPROVED after pass 3. The user authorizes implementation
separately and then requests a handover. Implementation and acceptance stay
partial. No concept, dependency, frame-gap limit, or collection-policy change
occurs. The canonical TUI skill records reusable details and the remaining gap.
Memory additions are skipped because source, spec, evidence, and history own
the facts. Existing project indexes have no stale TPC state. No Markdown
formatter is defined; structure, links, and whitespace are checked directly.

## Implementation authorization and progress

The user authorizes implementation on 2026-10-20. TPC-T2 starts on the
unchanged runtime at `16a2591ba62`. The acceptance criteria and accepted
frame gap stay unchanged. The resource runner records effective boundaries
before each serial file process. Full repository tests are excluded by
the approved scoped procedure. No deployment or durable data change occurs.

TPC-T2 baseline completes on the unchanged runtime: 366 passed, one skipped
invariant (`ruff not installed`), and 32 benchmark cases deselected. The
focused timing baseline completes 200 movements: p95 175.513/172.983 ms,
maximum paint gaps 55.414/59.129 ms. Both gaps fail the accepted limit.
Raw commands, resource checks, XML, and benchmark JSON are under
`transcript-paint-checkpoints-verification/baseline/` and `timing-baseline/`.
Eleven new tests cover 35 parameter cases. TPC-T3 is in progress; focused
checks retain their failures and corrections. Final functional, mutation,
latency, matrix, and terminal evidence remain unverified.

TPC-T3 focused evidence detects all three removed mechanisms: suppressing
checkpoint service yields zero hidden-group paints; suppressing immediate
follow leaves scroll 263 below maximum 270; suppressing destination
compensation fails the first target-frame assertion. The mutation plugin
changes only the test process. Runtime and test files stay fixed during
the final four-file functional selection. The runner records source hashes
before and after that selection. Earlier focused failures and corrections
remain in their dated invocation directories; they do not pass acceptance.

The final selection stops after its first file: 63 passed, one new failure.
`test_paged_mode_cannot_accumulate_every_loaded_page` raises `KeyError: '20'`
after a collapsed target is refused by the new source-publication check.
The correction reuses `resolve_anchor`'s existing collapsed-header fallback;
it adds no body read. The unchanged failing test passes alone after that
correction (`collapsed-target.log`). The first final selection's source
hashes are stale for the corrected controller. Frame continuity, resources,
and invariants did not run in that selection. Under WR-009, a third scoped
selection awaits explicit authorization before any completion claim.

The user authorizes one corrected four-file selection and continuation of
the remaining acceptance checks on 2026-10-20. The corrected selection uses
`third-selection/` and the same limits and file order. The collapsed-header
correction is the only runtime change after the stopped final selection.

The third selection completes: 401 passed, one existing Ruff skip, 32 benchmark
deselections, zero failures. Before/after source hashes match. Source inspection
then identifies a detached-screen cleanup gap. A fourth no-op parameter case
reproduces `textual.dom.NoScreen` before the slice can release its owned batch.
An attachment guard fixes that case; it passes alone. This adds one case to
the eleven new tests, for 36 actual cases. `detached-before.log` and
`detached-after.log` retain the reproduction and correction. The controller
and window-test hashes from the third selection are now stale. A renewed
selection on the corrected final tree awaits authorization; no timing,
matrix, terminal, or completion claim uses those stale hashes.

The user authorizes one renewed selection for the detached-screen guard,
then requests a handover after that selection. `renewed-selection/` owns
this final functional invocation. Timing, matrix, and terminal renewal are
deferred to the next session under that instruction; their limits remain
unchanged. Runtime and test files stay fixed throughout this selection.

## Implementation gap at handover

`hermes_cli/tui/transcript/window.py:733` (`capture_anchor(store=False)`)
still takes the pinned early return and returns `self.anchor`. TPC-2 requires a temporary
anchor for the displayed source row before cold target preparation. Keep
TPC-T3 in progress. Change the non-storing path to capture the displayed
source while preserving existing storing callers. Extend `test_tpc_requested_target_cannot_paint_before_anchor_restore`
with initial PINNED intent and preparation/cleanup barriers. Force geometry
above the retained source while preparation is held. Assert its old screen
row at every pre-publication paint, and the destination at its first paint. Use the existing source-map and follow owners. The approved behavior
and accepted gap do not change. This is an implementation gap, not a new
product decision. No production runtime edit follows the user's handover instruction.

TPC-AC3 also still needs explicit retained-source byte equality after
settlement. Mounted reading and pinned paint cases pass their scoped checks;
that result does not prove the remaining byte assertion or terminal renewal.
Extend `test_tpc_checkpoint_keeps_reader_source_row_at_every_paint` and
`test_tpc_checkpoint_keeps_pinned_first_paint_at_live_edge` to read the
settled raw source through `TranscriptStore.read_source`. Assert exact UTF-8
byte equality with the producer input under TPC-AC3.
The final report must retain both limits on the safety evidence.

The renewed selection completes with 402 passed, one existing Ruff skip,
32 benchmark deselections, and zero failures or errors. Before/after source
hashes match. TPC-T3 remains in progress at the pinned temporary-anchor gap.
TPC-T4 keeps only the scoped functional evidence; its timing, matrix, terminal,
and parent renewal remain pending. The user requests a handover before those
checks. TPC-T5 has partial skill/tracking work and does not claim completion.
See `transcript-paint-checkpoints-verification/SUMMARY.md` for the evidence.

The handover audit finds a verification-control error: `run.py` sets
`HERMES_TEST_TIMEOUT_SECONDS=600` for functional runs too. The global
SIGALRM fixture in `tests/conftest.py` reads that value, so `--timeout=30`
alone does not establish the required bound. All renewed cases finish in
at most 9.457 s, but unchanged-timeout evidence remains unverified. The
runner now removes the override for functional tests and sets it only for
benchmarks. Static checks pass; no corrected invocation runs after the
handover request. TPC-T4 must renew this control evidence before acceptance.


## Continuation — 2026-10-20

The user authorizes continuation from the handover. TPC-T3 resumes with
pinned non-storing capture and retained-source byte checks. TPC-T4 uses the
corrected runner for one unchanged-runtime baseline and one final four-file
selection. Both preserve the 30-second functional timeout. Targeted tests
run between these selections. The existing execution table owns task order.

The baseline starts on `693bd7a2b40` under the specified resource limits.
Its evidence directory is `transcript-paint-checkpoints-verification/continuation-baseline/`.
Runtime changes make earlier candidate hashes and mutation evidence stale.
Three untraced candidate cases retain the accepted gap. If that gate fails,
the candidate stops under TPC-AC5; the report names outstanding integration
checks and the failed work boundary. No review loop or concept edit runs.

Continuation evidence confirms the unchanged-runtime baseline: 402 passed,
one Ruff skip, and 32 benchmark deselections. The corrected runner clears
the functional SIGALRM override. The pinned regression fails with a missing
temporary source anchor before the fix and passes after the fix. The
`continuation-focused/` invocation passes all eight cases: reading and pinned
byte equality at both sizes, and cold seeks from both intents at both sizes.
Preparation retains the old marker and charges; cleanup retains the restored
destination. Source hashes remain unchanged during that invocation.

The focused Ruff invariant passes in `continuation-ruff/`. The command passes
the host PATH explicitly into the systemd service. The existing executable
is Ruff 0.15.4; no package is installed or dependency changed.

All three renewed mutations fail at their intended assertions on the final
runtime: no checkpoint produces zero hidden-group paints; no immediate follow
leaves scroll 263 below maximum 270; no target compensation fails the target
frame assertion. The `continuation-mutation-*` directories retain these
expected failures. TPC-T3 is complete. The final selection runs the four
files named in the execution procedure, serially, with the host PATH and
the corrected timeout environment. Runtime and tests remain fixed.

The final selection stops after the second file: 123 passed and one failed,
with zero skips. The effects-enabled 80×24 `delays` case reports
`Eligible source rows must survive every paint`. That case passes the
corrected baseline. Its first unchanged isolated retry passes in 3.79 s;
the second isolated retry enables `TVV_TRACE_DIR`. The first selection
retains only its controller work trace, not the failing frame dump. No
third broad selection runs. Resource and invariant files have not run in
this selection; their continuation must remain separate from the failure.

The second unchanged isolated retry passes in 3.88 s and retains its frame
dump. The intermittent failure remains unexplained; neither retry replaces
the failed selection. The two unexecuted files run once in
`continuation-final-remaining/`. No runtime or test change follows the failure.

The remaining files pass: resources 33 passed with 32 benchmark deselections;
invariants 248 passed, including Ruff, with zero skips. The aggregate final
file results are 404 passed, one unexplained intermittent failure, zero skips,
and 32 deselections. Both isolated retries pass. This is not a clean final
selection. Three independent untraced timing invocations now use the same
runtime hashes and the authorized 600-second benchmark timeout.

All three timing invocations finish both 100-movement cycles and meet policy
p95. Their six maximum gaps all fail THQ-D6: 33.908/34.480,
33.086/33.496, and 34.421/34.418 ms. TPC-AC5 stops the candidate.
TPC-T4 and acceptance closure remain blocked. Matrix, terminal, and affected
parent evidence stay unverified; full repository suites and real-provider
checks stay outside this scoped procedure.

The separate diagnostic records 2,740 batches, maximum 20.769 ms, with none
above the accepted gap. Its largest 34.414 ms gap contains no controller
layout and holds no batch. A no-op timer update precedes the next timer paint.
The trace points to the post-work timer-paint handoff; it does not identify
an over-budget reveal or final transaction in that gap. No further runtime
change runs. The implementation report retains the trace, exact unrounded
gate results, command record, stable source hashes, and unresolved frame test.
The spec stays APPROVED with partial implementation and failed acceptance.
