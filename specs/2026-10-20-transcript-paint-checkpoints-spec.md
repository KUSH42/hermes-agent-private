# Transcript — Paint checkpoints

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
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
**Estimated tests:** Eight proposed tests, 19 parameter cases.

## Summary

Give animations a paint between bounded transcript work units. Preserve the
reader's position and the pinned live edge at every new paint boundary.
The accepted frame-gap limit stays unchanged. Checkpoints remain a proposed
fix; requested-target publication and reveal headroom need review decisions.

## Scope and owners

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
The drafting request authorizes no production code, tests, or review loop.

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

### Proposed fix

Use conservative checkpoints first. Do not predict an unseen layout's cost
from the previous layout or wait for a whole frame period after work ends.
The following order is the proposed candidate, subject to decisions O-1
and O-2 below:

1. End each hidden-only slice without revealing its group. Preserve the
   accumulated group and its original reveal deadline. Drop only layout
   requests that `_drop_hidden_layout_requests` proves belong to hidden
   views. Release only the batch opened by that slice.
2. At that safe boundary, service pending paint work before starting another
   slice. Keep the existing frame policy and animation clock. Coalesce a
   repeated checkpoint when no work follows the previous receipt.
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

Extend the existing controller paint path rather than adding a second
screen-update mechanism. A paint-only checkpoint must not request layout
or read geometry to manufacture a dirty region. Service only already
pending paints when no geometry requires compensation. Leave unrelated
layout requests intact; an ordinary timer update with such requests is a
geometry boundary and requires TPC-2's guards.

Do not treat a clean-screen attempt as a paint receipt. The gap measurement
continues to observe actual `_compositor_refresh` calls. If implementation
needs a receipt, select an existing synchronous paint result or an observed
compositor boundary during review; do not infer it from a timestamp taken
before `_on_timer_update`. Add no application-wide compositor wrapper
without extending this spec's scope first.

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
| Unrelated geometry request pending | Preserve the request; apply TPC-2 before a geometry publication |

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
fails.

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

### Proposed fix and requested-target blocker

For ordinary reading, retain the captured source anchor and admitted user
scroll delta. Complete layout and source-row restoration before a checkpoint
publishes changed geometry. Do not capture a displaced row as the new anchor.

For pinned live-edge geometry, capture the current follow generation before
the transaction. After full layout, serve descendant layout requests and
the panel's own request. Call `_follow_pinned` with that generation before
scroll layout and publication. Reuse `restore_anchor(follow=...)` where its
transaction fits; keep the follow checks in their existing single owner.
Do not replace immediate follow with its deferred callback.

At every new yield, validate the controller, service generation, session,
request, and navigation guard again before compensation or publication.
Keep service generation separate from follow generation. On invalidation,
stop work for the old request, release only owned resources, and leave the
new request's viewport and follow state to its owner.

**Requested-target behavior is unresolved (O-1).** Do not apply an
unconditional post-reveal paint while `_requested_anchor` is true. The
recommended design keeps the target hidden through yielding preparation,
then combines target reveal and source-anchor restoration with the final
range/order/focus transaction. Its first target paint follows restoration.
However, the current pass also drops views and updates cold headers before
that transaction. The design must name how the previous visible region
stays valid during those yields without exceeding resident capacity.

The alternative captures a separate temporary reading anchor for intermediate
compensation while retaining the requested destination. `capture_anchor`
currently writes `self.anchor`; it cannot overwrite that destination.
Review must select the publication owner and retention rule before this
path has an implementable fix. Disabling checkpoints on requested seeks
alone cannot satisfy the latency gate if those seeks still reproduce it.

### Behavior table

Publication follows current reader intent, including during navigation races.

| Intent | Required first paint after changed geometry |
| --- | --- |
| Ordinary reading anchor | Same source row, adjusted only by admitted user movement |
| Current pinned live edge with valid follow checks | `scroll_y == max_scroll_y` for the measured geometry |
| Requested target | Target stays hidden until its source-anchor restore; old viewport retention awaits O-1 |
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
preparation and cleanup at explicit barriers. Assert the O-1 retention rule
at every paint and the requested row at the first target paint. Supersede
navigation, switch session, unpin/change follow generation, set a user-scroll
token, detach the panel, and replace the controller in separate validity
cases. No invalid request can reveal or scroll its old destination. This
criterion stays unverified until O-1 defines previous-viewport retention.

### Tests

These tests extend the existing first-paint recording patterns.

- `test_tpc_checkpoint_keeps_reader_source_row_at_every_paint` — two sizes.
- `test_tpc_checkpoint_keeps_pinned_first_paint_at_live_edge` — two sizes;
  removing immediate follow must fail before deferred follow can repair it.
- `test_tpc_checkpoint_cannot_restore_invalid_reader_intent` — the six
  validity cases in TPC-AC4; a stale automatic scroll must fail the test.
- `test_tpc_requested_target_cannot_paint_before_anchor_restore` — two
  sizes; removing the requested-target publication guard must fail.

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

This table is the sole execution list for this follow-up. Every runtime task
awaits spec review and separate implementation authorization.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| TPC-T1 | TPC-AC1–AC4 | None | Resolve O-1 and O-2; finalize publication and checkpoint rules | pending | Review identifies one requested-target retention owner and a concrete paint-service contract | Draft only; no review pass runs |
| TPC-T2 | TPC-AC1–AC6 | TPC-T1; implementation authorization | Record unchanged-runtime functional and focused timing baselines; add the scoped regressions | pending | Existing failures remain separate; new checkpoint assertions fail for their stated cause | Use resource procedure below |
| TPC-T3 | TPC-AC1–AC4 | TPC-T2 | Add only reviewed controller checkpoints and publication guards | pending | Run each changed test alone; mutations remove a checkpoint, immediate follow, or target guard and fail the matching assertion | No runtime edits yet |
| TPC-T4 | TPC-AC1–AC6 | TPC-T3 | Run final functional selection, gap cases, matrix, and terminal checks | pending | Every criterion has passing evidence or an explicit failed/unverified result | A gap failure keeps THQ-D14 and D-11 open |
| TPC-T5 | TPC-AC1–AC6 | TPC-T4 | Update affected evidence, canonical TUI skill, and tracking state | pending | Source hashes match tested runtime; stale parent evidence is named; no task process remains | No concept change without its approval |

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

Only source inspection and drafting occur in this task. Historical THQ-D16
results establish the problem, not acceptance of the proposed fix.

| Criterion | Result | Revision and environment | Procedure | Evidence and next action |
| --- | --- | --- | --- | --- |
| TPC-AC1 | unverified | No candidate runtime | Mounted work/paint trace | Add regressions after TPC-T1 and authorization |
| TPC-AC2 | unverified | No candidate runtime | Ownership and cancellation cases | Run clean/batched/inactive and cancellation cases |
| TPC-AC3 | unverified | No candidate runtime | Every-paint source/follow recording | Run both states at both sizes |
| TPC-AC4 | unverified | No candidate runtime | Requested seek and invalidation barriers | Resolve O-1, then run requested/stale cases |
| TPC-AC5 | unverified | No candidate runtime | Three uninstrumented timing invocations | Resolve O-2; keep THQ-D6's accepted gap |
| TPC-AC6 | unverified | No candidate runtime | Functional selection, matrix, terminal procedure | Renew affected parent evidence after code changes |

Full repository suites and real-provider behavior remain outside this scoped
acceptance. No runtime baseline or final suite runs for documentation-only
drafting. No tests are added, so an individual new-test run does not apply.

Draft validation on the source revision above plus these documentation changes
passes: header states, six unverified criterion rows, five task IDs, and 12
added relative-link targets. `git diff --check` passes for the tracked edits;
the staged check covers this new file before commit. Runtime source and tests
have no diff against that revision. These checks do not review the design.

## Rollout and recovery

This proposal changes local scheduling and no durable data or schema. There
is no deployment in the drafting task. After implementation, stop rollout
on a first-paint, source, follow, resource, or latency failure. Recover by
reverting only this candidate's runtime commit; preserve archive data and
earlier THQ fixes. Renew acceptance if a recovery changes the tested tree.

## Open decisions

Two concrete choices block an implementable checkpoint design.

- **O-1 — Requested-target publication.** Recommend keeping the target
  hidden until the final restore transaction. Select how the previous
  visible region survives yielding drops/header work within existing
  resident limits. Alternatively, specify a temporary reading-anchor owner
  that cannot overwrite the requested destination. Name exact controller
  transitions and first-paint assertions before approval.
- **O-2 — Paint service and reveal headroom.** Recommend conservative safe
  checkpoints instead of a predictive time reserve. Select how pending
  paints complete without adding a layout or accepting a no-op receipt.
  Account for the following reveal and final transaction; post-work
  deadline checks alone cannot bound them. If one transaction cannot fit,
  define its compensated split before claiming this candidate can meet
  the accepted gap. Timing proof remains TPC-AC5, not a design assumption.

## Change control and drafting maintenance

The spec remains DRAFT until its review completes. Approval alone does not
authorize implementation. Existing THQ acceptance remains historical evidence
for its recorded runtime; this draft invalidates none of it.

No concept, runtime, test, dependency, or exception-handler change occurs.
Skill knowledge, project memories, feedback, and user/reference memories need
no new entry: this draft records proposed behavior, and source/history own
the inspected facts. No formatting command is defined for these Markdown
files. Draft validation checks structure, whitespace, links, and runtime
diffs; it does not count as a spec review pass.
