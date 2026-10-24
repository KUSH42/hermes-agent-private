# Session rendering implementation handover

## Resume checkpoint: writer repair, 2026-10-24

Both reasoning failures are fixed in `47a92b6f33b`. The writer repair groups
small projection records within the existing operation byte limit. All four
native settings pass the unchanged five-second setup deadline. Historical
setup causation, rapid-resize stability, broader performance gates, and series
acceptance remain unverified. No provider or Runpod work repeats.

`TranscriptService.project` inspects two bounded results from the existing
slicer. A one-slice projection groups its stage, segment, and publication
records when the full envelope fits. Multi-slice projections and oversized
combined envelopes retain separate operations. The final receipt still owns
the published revision and source cursor. Producer queue bounds, Retry, Stop,
record types, schema, SQLite settings, and deadlines stay unchanged.

The first native pair falls from 4.890 s to 3.070 s (37.2% lower). Committed
operations fall from 2,059 to 1,033. The complete-source hash matches. The
renewed native matrix passes with 2.096 s, 2.580 s, 1.805 s, and 2.256 s setup
drains. Every parent and unforced child exits zero. These measurements do not
establish a latency distribution or explain earlier failed setup attempts.

Writer-owner renewal reports 138 passed, zero failures/errors, and 32 existing
opt-in benchmark skips. Rendering-owner renewal reports 123 passed, one known
effects-on rapid-resize failure, zero errors or skips. Both reasoning cases
pass. The grouped full-queue case and failed resize case pass alone. The
capture owner covers 24 cases before the queue case is added; that case
passes separately on the same runtime source. Keep the failed owner result.

[The I33 record](session-presentation-verification/integration/i33-projection-batches.json)
owns commands, source hashes, counts, failed controls, native results, limits,
recovery, and exclusions. Raw native records remain under
`/tmp/hermes-spr-i33-native-*` and `/tmp/hermes-spr-i33-matrix-*`. The canonical
TUI skill records the grouping and capacity checks. Separate memory updates
are skipped because source and tracked evidence own the facts. No dependency
file changes. Reverting the production change restores separate operations
without a data migration. The index keeps overall series acceptance partial.

The unresolved local failure is
`test_rapid_expand_resize_keeps_mapped_reader_visible[True]`. It fails in both
I32 and I33 owner renewal and passes each isolated rerun. Keep its retained
per-paint evidence in the next assessment. I32 and I33 add no resize repair.
No further resize repetition runs in this task.

### Next task: plan the TUI simplification assessment

On 2026-10-24, the user asks for a plan to check all TUI frontend classes for
low-risk optimizations and simplifications. Create the durable assessment
plan in `specs/`, then link it from the presentation index. The plan owns its
task list, dependencies, progress, and evidence. Follow
`docs/spec-workflow.md` and `docs/spec-template.md`. Keep planning separate
from implementation.

Use the supplied source-and-git critique as review input. Its counts, risk
claims, and rendering recommendation remain unverified. The reviewer states
that the output-history specs were not read. Verify each retained finding
against current source, callers, history, and its owning contract before
turning it into work. Do not treat commit volume alone as proof of a defect.

The assessment plan must cover these scopes and checks:

1. Inventory every class in the supported `hermes_cli/tui/` frontend and its
   frontend-facing launch, output, and streaming adapters. Group classes by
   owner and record a disposition for each: retain, simplify, measure, or
   defer. Include evidence for a class that needs no change. Exclude the
   unsupported Ink trees and gateway-only code under project scope rules.
2. Read each affected concept and output-history contract before assessing
   its classes. Cite exact clauses. Preserve byte and widget budgets,
   source-backed bodies, immutable revisions and cutoffs, logical source
   anchors, cancellation-held reservations, stale-result rejection, focus,
   accessible controls, and fixed live-tool parent/sibling order.
3. Start with `TranscriptWindowController`. Check page selection, placement,
   live tail, geometry estimates, seek publication/rollback, and paint
   compensation for clear ownership and bounded interfaces. Propose extractions
   only when the dependency and lifecycle evidence supports them. A mechanical
   file split is not automatically low risk. Keep independent state dimensions;
   use one state value only for states that are mutually exclusive.
4. Check the other frontend classes for repeated work, duplicate facts,
   unclear ownership, unnecessary state, and unused abstractions. Prefer
   measured reductions in parsing, layout, allocation, database work, or
   invalidation. For a proposed cache, name its bounded size, key, invalidation
   owner, and measured benefit. Keep the current memory contract until an
   explicitly authorized contract change replaces it.
5. Rank each candidate by expected benefit, behavior risk, dependencies, and
   verification cost. Separate small behavior-preserving changes from
   architectural experiments. Define stable task IDs, acceptance criteria,
   baseline commands, expected results, resource limits, and recovery for
   each implementation scope. Reuse existing tests; add tests for actual
   invariants or failure modes. Preserve failed and skipped evidence.
6. Put a `ScrollView.render_line` archive-prose experiment in a separate scope.
   Set a time budget and stop criteria before starting. Test copy, toggles,
   focus, selection, live tools, source anchors, paging, resize, and memory
   bounds without one widget subtree per entry. Compare measured paint work
   and complexity against the current model before recommending migration.

The first deliverable is the assessment plan and its inventory method. The
plan must distinguish verified findings, hypotheses, and open decisions.
Use the known resize failure as a concrete check of any proposed paint-layer
simplification. Preserve Textual as the supported frontend. This continuation
records the next planning task; it does not run that assessment.

## Earlier reasoning checkpoint, 2026-10-24

Both reasoning failures are fixed in the frame tests. Runtime code is
unchanged. Writer setup, rapid-resize stability, and series acceptance remain
unverified. The current continuation resumes I33 after the reasoning repair.
The index retains the goal-scoped local verification waiver and read waiver.
No provider or Runpod work is required.

The growth probe now observes `TranscriptStore.read_segments` across source
facades and resolves an implicit owned session through the viewing store.
The region replacement probe uses the controller-owned `ReasoningRegion`;
its root and child bodies are siblings. The shared region owns controls and
focus pinning. Preserve cursor, source-row, charge, control, and live-tool
placement assertions. No runtime change is required for either failure.

Baseline reports 181 passed, three failed, zero errors or skips. Renewal
reports 182 passed, two failed, zero errors or skips. Both reasoning cases
pass alone and in renewal. The remaining effects-on rapid-resize failure and
reader-position writer-drain failure both pass alone. Their original failures
remain evidence; isolated passes do not establish stability.
[The I32 record](session-presentation-verification/integration/i32-reasoning.json)
owns commands, counts, source hashes, verified limits, and failed attempts.
The initial `.venv` launch starts no tests; the fallback `venv` runs all checks.
Ruff, whitespace, and skill links pass. TUI skill notes retain both fixture
patterns. Separate memory updates are skipped because source and tracked
evidence own these facts.

I33 next measures native setup with boundary-only CPU observation, then tests
bounded grouping of projection stage, segment, and publish records. Keep
existing transaction ownership, source bytes, revisions, receipts, producer
capacity, Retry, Stop, and the five-second setup deadline. This is a candidate;
no writer improvement or native acceptance is established by I32.

## Earlier code-row checkpoint, 2026-10-24

The observer checkpoint is committed as `3f05da21d9c` on `dev`. The code-row
repair commit owns this updated checkpoint; use `git log -1` for its revision.
The last pushed revision remains `40021825488`, tracking `private/dev`.
No push is requested. The goal remains active. The index owns the
[goal-scoped verification waiver](2026-10-20-session-presentation-index.md#goal-verification-authorization);
fixed deadlines, resource limits, and the Runpod exclusion remain in force.
No task process remains active at this checkpoint.

I25 adds opt-in main-thread CPU profiling to the native harness. I26's two
comparison orders favor suppressing partial writer condition notifications.
Their sanitized records are `integration/writer-setup-profile.json` and
`integration/writer-notification-comparison.json` under the verification
directory. The experimental `writer_quiet.py` is diagnostic only; it does
not prove producer-capacity safety.

I27's production change in `services/transcript.py` adds `_submit_waiters`.
After a successful commit, the writer notifies waiters only when the queue
empties or submitters wait.
Retry, failure, stopping, deadlines, and receipts retain their existing
behavior. Two new capture regressions first produce one failure and one
pass, then both pass after repair. The owner baseline has 132 passed and
32 skipped; renewal has 134 passed and the same skips, with no failures or
errors. All skips are opt-in latency/allocation benchmarks. Evidence lives
in `integration/i27-baseline/`, `i27-focused/`, and `i27-final/`.

All four I27 native setup drains meet five seconds: 3.646 s, 3.501 s,
3.218 s, and 4.861 s. Three complete cases pass. The 160×48 effects-on case
fails a moving-drag row assertion: frame 55 expects `print(225)` at row 15
but records row 21. The next frame records row 15. An isolated old-source
case and a repaired-source retry both pass. This mismatch remains
unexplained; do not label the original matrix passed. Raw cases remain in
`/tmp/hermes-spr-i27-native-*`, `/tmp/hermes-spr-i27-old-native`, and
`/tmp/hermes-spr-i27-retry`.

I28 repairs an independent recorder defect: `FrameRecorder.display` records
calls that Textual ignores for a null payload or active batch. The recorder
now captures eligibility before delegating every call. Its new regression
fails before repair and passes after repair. Valid-update assertions remain
unchanged. Baseline: 55 passed, four failed; renewal: 58 passed, two failed,
no skips. Both remaining failures predate the repair. The reasoning-growth
case logs a missing live-anchor move target at `window.py:1680`; the
reasoning-region case finds no child IDs before its frame checks. Their full
causes remain unverified. Evidence: `integration/i28-baseline/`, `i28-red/`,
`i28-focused/`, and `i28-final/`.

The renewed native matrix passes three cases and fails the 80×24 effects-on
moving-drag assertion. All four setup drains meet five seconds: 3.607 s,
4.156 s, 3.464 s, and 4.274 s. All children exit zero without termination;
the failed parent retains status 1. The sanitized `integration/i28-native.json`
records this matrix and compares I27 frame 55 with I28 frame 41. Both pair
newer scroll state with preceding compositor geometry. Their next frames
show the expected row after geometry advances. This narrows the diagnosis;
runtime scheduling versus recorder timing remains unverified. The recorder
eligibility repair alone does not remove the mismatch. Raw renewal cases
remain under `/tmp/hermes-spr-i28-native-*`.

I29 proves that accepted Textual payloads can retain preceding geometry
while current scroll state has already advanced. Null and batched controls
write nothing; a completed scroll layout moves source rows by six. Two
observed 80×24 effects-on native cases pass with 57 and 41 matching watched
marker writes. An unobserved attempt fails a wheel assertion; another
attempt fails setup before observer installation. The payload observer
retains actual driver writes without rendering the payload again. Driver
acceptance does not prove physical terminal paint. The sanitized record is
`integration/i29-payload.json`.

I30 repairs a second recorder side effect. Reading off-screen debug-widget
regions can trigger lazy compositor arrangement. The mounted regression
observes one arrangement before repair and none after it. The recorder now
uses existing maps and records unavailable debug geometry as null. Existing
row assertions remain unchanged. Baseline: 57 passed, three failed. Renewal:
57 passed, four failed, zero skipped. All four failures predate this repair:
two reasoning gaps, the code-row case also failed in I28 baseline, and the
resize case failed in I30 baseline. A 160×48 effects-on attempt fails setup;
its retry passes with 84 matching payload/recorder checks and a 4.622 s
setup drain. Both children exit zero; the failed parent remains failed.
Evidence: `integration/i30-observer.json` and `i30-{baseline,red,focused,final}/`.
Writer setup and series acceptance remain unresolved.

I31 diagnoses the code-row failure. A hidden group reveals its code view
before its caller retires covered preview text. Replacement also exposes
its candidate before returning to the caller. The deterministic publication
regression fails for both `print(101)` and `print(102)`. The repair moves the
existing preview-release helper inside first, group, cached, and replacement
publication transactions. It adds no await, layout, or source-range copy.
The publication regression and the original failing code-row case pass.
Serial renewal reports 60 passed and two failed in the frame file, 65 window
cases passed, and 21 archive-effect cases passed: 146 passed, two failed,
zero errors or skips. All eight code-revision cases and both rapid-resize
cases pass. The two failures are the existing reasoning cases listed below.
The earlier rapid-resize failures remain recorded; their historical cause
is unverified. No native matrix or writer-setup acceptance renewal runs for
this code-row repair. `integration/i31-code-handoff.json` owns commands,
source hashes, limits, exclusions, and results. All task processes finish
before this handover.

The user asks to finish this code-row work and hand over. The next agent
must follow this order in the index:

1. Resume SPR-T6-I32-REASONING. Diagnose and repair
   `test_stream_growth_below_reader_keeps_source_row_each_paint[reasoning]`
   and `test_reasoning_region_commit_preserves_children_controls_and_live_tool`.
   The first finds no matching source reads; the second finds no child IDs.
   Both fail before their frame assertions. Preserve those assertions and
   find the missing transition before editing runtime code.
2. After both reasoning failures are resolved, resume SPR-T6-I33-WRITER.
   Keep the five-second setup deadline and producer-capacity guarantees.
   Earlier I27/I28 matrices pass eight setup drains, but I29 and I30 each
   retain a failed setup attempt. The latest I30 retry takes 4.622 s.
   Writer setup has improved but remains unresolved.

Raw code-row reproduction records remain in
`/tmp/hermes-spr-code-row-retry/`; the fixed focused trace remains in
`/tmp/hermes-spr-code-row-fixed/`. Commands and logs live in the
`integration/i31-*` evidence directories. No reasoning or new writer repair
runs during this handover closure.

The TUI skill and evidence report now record reusable details. I28 owns the
eight earlier forwarding controls. Current Ruff, whitespace, and skill-link
checks pass. Memory
updates are skipped: this checkpoint, source, and tracked evidence own the
new facts; no separate preference or correction needs storage.
Do not repeat provider or Runpod work to resume this checkpoint.

## Earlier implementation record

Rendering, complete reasoning copy, persisted geometry hints, and range
geometry are implemented and accepted. SPR-T4 completes on 2026-10-21:
a fresh 16-run sample passes the amended TG-AC4 rule, and the owner
selection and four-setting PTY matrix pass. Commit `2f2de081610` contains
the TG-2 runtime. Both startup children pass synthetic acceptance on
2026-10-22. The integration continuation repairs post-turn command admission,
passes clean-source owner checks, and exercises startup recovery. Series
integration stays partial: the writer-delay cause, historical resize event order,
broader provider coverage, the separate 33 ms paint gate, the
SPR-T3 spacer state, and historical fallback causes remain unverified.
Two baseline continuity failures and a setup drain delay keep unverified
causes. SPR-T2, SPR-T2-COPY, SPR-T3, and SPR-T4 are complete; the full
series remains partial. SPR-T6-I5 repairs the resize timer collision;
all four native 100×32 checks pass on 2026-10-22.
SPR-T6-I6-PREP verifies an opt-in writer observer with six controlled cases.
The approved observed repetition captures the writer inside SQLite commit
at the five-second deadline, with 300 queued operations. Its underlying
cost remains unverified; native acceptance fails before navigation.
SPR-T6-I7-PREP prepares cumulative writer-phase costs and passes 20 controls.
SPR-T6-I7-RUN1 performs the approved native case; all navigation and resize
checks pass. No failed-drain artifact is produced, so causal costs remain
unverified. The approved attempt is consumed; series acceptance stays partial.
SPR-T6-I8-PREP adds a separate summary for successful and failed drains.
All 29 controlled checks pass on 2026-10-23. SPR-T6-I8-RUN1 performs the
approved native observation: all four navigation phases and 50 eligible
paints pass, two successful drain samples are retained, and the child
exits 0 without forced termination. The first drain takes 4.885 s and
leaves 114.834 ms before its deadline. The historical writer-delay cause,
native overhead, performance gates, and series acceptance remain
unverified. The approved attempt is consumed; no second run occurs.
SPR-T6-I9 completes an isolated writer attribution on 2026-10-23.
All five replays preserve 2,059 receipts and complete source bytes.
Four unprofiled runs take 2.004–2.215 s; the separate profile places most
elapsed time in SQLite execution and commit. Historical native causation,
native observer overhead, and series acceptance remain unverified.

SPR-T6-I10-PREP completes on 2026-10-23. The boundary-only writer CPU
observer passes 21 new and 29 compatibility controls. Native delivery,
observer overhead, historical causation, and series acceptance remain
unverified. SPR-T6-I10-RUN1 performs the single authorized attempt and
fails at the five-second setup drain. The observer retains 1.790 s writer
CPU across 4.999927 s elapsed, with 244 operations pending. Cleanup drains
the queue; the summary arrives and the child exits 0 without forced
termination. Native navigation, resize, and complete-source checks do not
run. The approved attempt is consumed; no second run occurs.

SPR-T6-I11-PREFLIGHT and SPR-T6-I11-PREP complete on 2026-10-23.
The existing boundary observer now records per-task runtime and completed
runqueue wait. All 37 scheduler/CPU controls and 29 compatibility controls
pass. Controlled same-CPU workers verify runqueue accounting without a
kernel setting change. Native scheduler attribution, observer overhead,
historical causation, and series acceptance remain unverified.
SPR-T6-I11-RUN1 performs its single approved native attempt and fails at the
five-second drain. The writer records 1.713 s runtime and 5.664 ms completed
runqueue wait, with 212 operations pending. The summary arrives and the
child exits 0 without forced termination. The approved attempt is consumed;
no second run occurs. Storage, locks, interpreter waits, observer overhead,
historical causation, and series acceptance remain unverified.

SPR-T6-I12 completes isolated blocking attribution on 2026-10-23.
All five unchanged baseline replays and six comparison cases preserve
receipts and complete source bytes. The traced thread case misses its
five-second drain and passes cleanup. Writer-lifetime traces separate
file syscalls from synchronization without identifying a particular lock.
A separate C stack attempt fails its cleanup drain and supplies no child
result; its receipt, source, and writer-identity checks stay unverified.
No repetition or native case runs. Historical native causation, observer
overhead, performance gates, and series acceptance remain unverified.

SPR-T6-I13 repairs the isolated diagnostic's failure-result gap.
Seven controlled checks preserve writer identity, partial verification,
failed child status, and exception propagation. No native or stack attempt
repeats. The original writer-delay cause and series acceptance remain
unverified; I12 timing retains its historical diagnostic hash.

SPR-T6-I14 verifies capped writer stacks without repeating native acceptance.
The first bounded control exposes tracer detachment before child completion.
Using `strace -D` preserves actual child status. The corrected sixteen-operation
control and full 2,059-operation isolated pair preserve receipts, complete
source, and clean shutdown. The full pair drains in 3.077 s and 3.049 s;
59 writer call records resolve `take_gil`. These passing cases do not
reproduce or explain the historical native timeout. Series acceptance
remains partial.

SPR-T6-I16 passes independent configuration-neutral installation on Linux
with Python 3.11.13. All 116 installed distributions match the lock; isolated
imports and six archive-store tests pass. Installation with existing user
configuration fails under its cutoff and source-build prohibition. Both
snapshots preserve all 9,328 tracked source files. No dependency or user
configuration changes; pending writer approvals remain pending.

SPR-T6-I17 maps all twelve recorded child criteria to their six leaf owners
and evidence. Synthetic child acceptance remains passed; series acceptance
remains partial. Final targeted controls, an authorized native observation,
and real-provider lifecycle evidence remain integration gaps. Historical
diagnoses and external performance gates retain their separate owners.

SPR-T6-I18 finds the configured provider unavailable: both model-catalogue
checks return HTTP 404, and Runpod reports the matching pod stopped.
Starting it resumes compute billing at the reported $1.19/hour. A 60 GB
network volume is configured; model/cache paths and stored contents remain
unverified. No inference or infrastructure change runs. Further runtime
work needs the pending writer approval and an available provider or
authorization for Runpod startup work.

SPR-T6-I19 passes seven targeted writer controls and five forwarding checks
on 2026-10-24. Its single approved native case fails the original setup
drain with 77 operations pending; cleanup completes and the child exits
zero. One real localhost lifecycle passes: exact response saved and visible
after return to live, followed by working `/status` and `/quit`. The user
excludes Runpod; no Runpod action runs. Writer acceptance and historical
causation remain unresolved. The [latest report](session-presentation-verification/integration/SUMMARY.md#authorized-local-verification-2026-10-24)
supersedes the earlier approval and provider-availability boundaries.

SPR-T6-I20 passes explicit fallback observation on 2026-10-24. Four synthetic
cases at 80×24 and 160×48 verify live capture and resumed presentation.
Ordinary prose, Python, and reasoning produce zero fallback events, stored
fallback segments, or displayed notices. Oversized reasoning triggers the
existing bound and later prose recovers formatting. All 52 revealed body
visits preserve painted bold, syntax colors, source bytes, complete reasoning
copy, and immutable projections. The [fallback report](session-presentation-verification/integration/SUMMARY.md#explicit-fallback-observation-2026-10-24)
owns final evidence and four failed diagnostic preparations. This is reduced
motion mounted evidence; native effects, historical fallback causes, the
writer timeout, and series acceptance remain unverified. No provider or
Runpod action runs. Further native repetition needs WR-009 approval.

SPR-T6-I21 quantifies the retained I19 trace without a native repetition.
All 256 complete calls match the original counters and raw hash. The 218
calls with `take_gil` frames total 86.609 ms of recorded syscall duration.
The full trace totals 2,557.252 ms, including a leading 2,016.435 ms wait.
Constructor-time attachment, a lifetime cap, and absent per-call timestamps
prevent alignment with the failed drain. The [trace report](session-presentation-verification/integration/SUMMARY.md#retained-writer-trace-attribution-2026-10-24)
records this attribution limit. No production repair is justified by these
counts alone. The next observation needs drain-aligned timing and a separate
observer-cost check; WR-009 approval remains required for native repetition.

SPR-T6-I22 prepares timestamped writer observation. The unchanged baseline
passes twelve controls; final verification passes 29 controls, including
CPU-observer nesting and injected drain failure. Epoch timestamps map to
bracketed monotonic offsets; clock changes leave mapping unavailable.
The [timing report](session-presentation-verification/integration/SUMMARY.md#writer-timing-preparation-2026-10-24)
owns evidence, historical hash limits, and the two prepared native commands.
No native case repeats. Production code, deadline, syscall cap, and frame
cap remain unchanged. Native overhead, historical cause, and series
acceptance remain unverified. The user approves the comparison pair and
grants the index's [goal verification authorization](2026-10-20-session-presentation-index.md#goal-verification-authorization).
That authorization supersedes the earlier per-attempt approval boundaries
for this goal. The global rule remains unchanged.

SPR-T6-I22's native comparison passes both original cases. Its timed drain
takes 3.897 s and the child exits cleanly. Every captured stack call precedes
the setup drain, exposing a trace-coverage gap. SPR-T6-I23 fixes unconditional
child-exit recording. Its renewed unobserved case reproduces the five-second
setup failure, then exits cleanly; the parent preserves failed acceptance.
The delay therefore occurs without writer observers. The [native report](session-presentation-verification/integration/SUMMARY.md#native-comparison-and-unobserved-failure-2026-10-24)
owns all three outcomes and exclusions. Native memory-event counters were
not retained. SPR-T6-I24 next prepares first-drain attachment under the goal
waiver. The original deadline must include attachment time. Cause and
series acceptance remain unresolved.

SPR-T6-I24 passes 36 controls and one native first-drain observation.
Attachment consumes 32.205 ms inside the original deadline; the inner drain
takes 4.600 s and empties the queue. Navigation, resize, delayed reads,
source checks, and clean child exit pass. The capped trace covers about
641.124 ms inside the drain, closing I22's interval-selection gap. It does
not identify the historical cause. Source hashes match and memory events
remain zero. The [first-drain report](session-presentation-verification/integration/SUMMARY.md#first-drain-writer-observation-2026-10-24)
preserves two failed diagnostic preparations and their fixes. SPR-T6-I25
next profiles main-thread CPU during setup; notifications already coalesce.
No production repair or whole-drain attribution is established.

## Authorization and scope

The user authorizes rendering implementation and its continuation through
[the series index](2026-10-20-session-presentation-index.md). The earlier rendering continuation
includes its third owner selection and the later bounded caller fixes.
Those rendering checks are complete. The user approves the SPR-T4 third
selection on 2026-10-21 under WR-009; its renewal fails as recorded below.
No agent delegation
or branch switch occurs. Rendering work starts on `dev` at base `291248b023e`.
The inherited authorization permits reads beyond the 25-file limit for this
implementation.

The [rendering index](2026-10-20-session-rendering-spec.md),
[regions child](2026-10-20-session-rendering-regions-spec.md), and
[copy child](2026-10-20-session-reasoning-copy-spec.md) are IMPLEMENTED, with
complete implementation and passed synthetic acceptance. Geometry hints are
IMPLEMENTED under SPR-T3. The geometry index and range child remain APPROVED.
Startup index and both children are IMPLEMENTED after review pass 16 and
explicit implementation authorization. Their synthetic acceptance passes;
SPR-T6 retains series integration. The recovery section records geometry
continuation separately from the rendering commit.

## Implemented owners

The rendering code has these owners.

| Owner | Change |
| --- | --- |
| `transcript/regions.py` | Controller-owned passive runs, metadata-only roots, collapse, retained choices, staged publication, row budgets, source identity, retained body cursors, and charged retirement |
| `transcript/replay.py` and `hermes.tcss` | Shared action headers, reasoning regions, code-first controls, fallback notice scope, focus, and gutter styling |
| `transcript/window.py` and `anchor.py` | Region integration; `entry_key`; source-scoped inherited anchors, seeks, body paging, row accounting, and cleanup |
| `transcript/store.py` | Selected page tokens, source-qualified selected replacement, and reasoning-target adapter |
| `transcript/snapshot.py` and `copy.py` | Immutable complete-source snapshots, frozen export, bounded reads, and repeated-cancellation worker charges |
| `services/transcript.py` | Earlier-capture collapse admission, source-qualified lookup and rollback, and focused reveal |
| `hermes_state.py` | Selected revision source resolution and the sealed same-session reasoning collapse exception |

Paths above are under `hermes_cli/tui/`, except `hermes_state.py`.
No stored projection, source bytes, schema, dependency, or archive migration
changes. The parser remains unchanged. Root ownership comes from selected
revision references, not the moving recovery cursor.

## Verification and repaired checks

The [verified report](session-presentation-verification/rendering/SUMMARY.md)
and [sanitized JSON](session-presentation-verification/rendering/verified.json)
own exact results, source hashes, environment, limits, and exclusions.

The baseline passes 500 tests. The earlier final selection has five failures;
its six focused repair checks pass. The third selection passes 561 tests.
Its result becomes stale after focused-reveal and inherited body-page repairs.
The final selection passes **562 tests across 12 serial owner files**, with
zero failures, errors, or skips, unchanged source hashes, and zero memory
limit events. It preserves the default 30-second timeout.

All four renewed PTY cases pass: 80×24 and 160×48, with default and mono skins.
They check native Enter, collapse, complete source copy, code copy, paging,
cold root reveal, fixed live-tool order, inherited cutoffs, and resize.
All 4,756 recorded compositor frames have distinct entry identities.
No provider request runs. This is not a paint-latency check.

The two earlier open checks are closed. Equal root IDs in inherited and
owned sessions retain separate bodies, complete copy targets, overrides,
focused reveals, and source anchors across root reentry. Code-first roots
keep the original code-collapse eligibility and the region's root choice.
Inherited body spacers carry resident keys; storage reads keep raw entry IDs
and the selected source session. Unchanged reconciliation retains that range.

The paging diagnostic corrects one reversed test expectation: backward reads
return descending segment sequences. The report preserves this distinction
between a fixture error and the source-key repair.

## Workspace and commit boundary

The rendering commit includes runtime changes, rendering tests, the bounded
test and PTY harnesses, sanitized evidence, lifecycle updates, and skill notes.
Raw logs, XML, terminal bytes, SVG captures, and generated home trees stay local.

Preserve these earlier working changes outside the rendering commit:
both report SVGs under `docs/reports/2026-10-13-web-markdown/`,
`hermes_cli/tui/frame_screen.py`, `tests/tui/test_frame_scheduler.py`,
`skills/tui-development/references/frame-scheduling.md`, and
`specs/transcript-paint-checkpoints-verification/run.py`.
The timer entry in `skills/tui-development/SKILL.md` remains outside this
commit. In `tests/tui/test_transcript_window.py`, only the title assertion
belongs here; `WindowApp.get_default_screen` remains separate.
Other old untracked evidence and unrelated files also remain unchanged.

These timer and screen-host changes are present during verification.
Clean-checkout verification remains unrun. The source hashes and explicit
working-tree boundary identify the evidence without claiming a clean tree.
All test and PTY processes exit after verification. No push occurs.

## Recovery and next scope

Recover by reverting the rendering commit. Keep archive data and existing
metadata. No migration rollback, remote deployment, or service recovery runs.

The series index owns the next work. SPR-T3 is complete under the geometry
hints contract. Its [verification report](session-presentation-verification/geometry/SUMMARY.md)
records 22 passing geometry cases. The renewed owner selection has 288 passed,
two unchanged baseline failures, and zero skips. SPR-T4 is in progress under
the approved range contract. Its pre-code continuation uses the committed
SPR-T3 runtime at `a47f64b9baa`. The unchanged-page probe does not reproduce
the earlier scroll jump. The first gap case finds a pre-existing benchmark
fixture omission before measurement; the user authorizes a fixture-only
repair. All three repaired gap cases pass p95 with zero skips; the raw
comparison maximum is 43.09423398808576 ms. The separate 33 ms paint gate
stays open. Final verification passes 69 tests with zero failures, errors,
or skips; source hashes match and memory events remain zero. That pre-code
work is committed as `c79cc1a380b`.
The [range baseline report](session-presentation-verification/geometry/scroll-baseline/SUMMARY.md)
owns procedures, measurements, exclusions, and the next comparison limit.
The user requests TG-2 continuation. Slot estimates, descriptor-only
preparation, charged pass-end inputs, weighted mapping, and drag deferral
are present. The second nine-target owner selection ends with 341 passed,
three failed, and zero skips. Two failures match the continuity baseline.
The scroll integration failure also fails alone. Two added regressions
then fail: an unpublished entry constructs an invalid hint key, and a
pinned pass loses the reader after a mid-pass unpin and late estimates.

Both new regressions and the original integration node pass after repair.
The final unpublished case also proves later publication creates the valid
revision-1 slot. All four renewed native-terminal settings pass.
Three renewed timing cases pass p95; their maximum is 40.792421001242474 ms,
below the 43.09423398808576 ms baseline. Source hashes match the current
tree for the three focused nodes, PTY, and timing. The 33 ms gate stays open.
The geometry file has 47 cases; its earlier 45-case passing result and the
broader owner selection predate the final repairs.

The [range report](session-presentation-verification/geometry/range/SUMMARY.md)
owns hashes, compressed frames, diagnostics, limits, and the prepared
nine-target renewal command. SPR-T4 and TG-AC2 through TG-AC4 remain partial.
The user approves the third selection on 2026-10-21. It finishes with
343 passed, three failed, zero errors, and zero skips. All 47 geometry cases,
the repaired integration node, and all 31 query-scaling cases pass. Two
failures match baseline. The new
`test_investigation_flows_retain_painted_frame_traces[True-size0-delays]`
fails on absent eligible `print(106)` code. It passed both earlier owner
selections. Its cause stays unverified. Source hashes match; memory events
stay zero. Stop further runs under WR-009 and investigate before renewal.
Runtime changes stay uncommitted. No push or task process remains. The 100×32 native output-pane resize gap belongs to SPR-T6;
the required range matrix passes at 80×24 ↔ 160×48.
Startup needs review before SPR-T5. SPR-T6 cannot close until geometry and
startup pass their criteria. Existing timer and paint gates retain their
owners and thresholds.

The geometry continuation starts at `7f5064a7277`, after the rendering, timer,
and report commits. Earlier raw evidence remains local. No branch switch,
push, provider request, or concept change occurs.

Ruff, whitespace, relative links, and shared skill links pass. The canonical
TUI skill and output-history reference record the reusable APIs and gotchas.
Memory writes are skipped because source, specs, evidence, and skill history
own all new facts. Existing silent rollback and unrelated cancellation catches
remain outside scope. No concept document changes.

## Independent source-row continuation

SPR-T4-CAP2 prepares a source-row check and analyzes the retained diagnostic.
The [range report](session-presentation-verification/geometry/range/SUMMARY.md#independent-source-row-check)
owns its procedure, result, source hashes, and prepared mounted command.
The check derives rows from retained source order, the actual pre-removal
paint, and scroll displacement. It does not use post-removal body geometry
to choose expected rows. Frame 128 omits `print(106)` through `print(108)`
and places 14 later markers three rows too high. Frames 129 and 130 place
all 17 expected source markers correctly. This result exposes the passing
diagnostic's coverage gap; the historical failed assertion remains unexplained.

The user approves `capacity_probe.py --source-rows` on 2026-10-21. The
single mounted diagnostic fails as expected: frame 104 omits three markers
and places 14 markers three rows too high. Frames 105 and 106 pass all 17
expected rows. The original scenario and complete source-byte assertion
pass. The [mounted result](session-presentation-verification/geometry/range/SUMMARY.md#approved-mounted-source-row-result-2026-10-21)
owns the evidence. All 19 source hashes match; memory events stay zero.
Timeouts and verified resource limits stay unchanged.

SPR-T4-CAP2 completes as a diagnostic; the historical assertion's different
eligible set remains unexplained. The continuation changes no runtime owner;
the earlier runtime changes remain uncommitted. All prior acceptance gates
retain their state, and WR-009 stops further runs. The proposed repair
reuses the controller's geometry transaction for notice removal; it remains
unapplied and needs separate authorization. Startup and owner renewal do
not run. Skill notes record separate original and independent check results;
memory writes are skipped because tracked evidence owns the facts.

## Capacity-removal repair continuation

The user requests continuation from this handover and the series index on
2026-10-21. SPR-T4-CAP3 in the index owns the bounded notice-removal repair
and targeted checks. The fresh independent baseline reproduces three absent
markers and 14 displaced markers in the first paint. The three-file owner
baseline records 169 passed, two unchanged failures, and zero skips.

The controller now clears the notice inside its existing `_geometry_update`
transaction. The isolated independent regression passes all 17 expected
source rows in the first paint and the next two paints. Exact source bytes
also pass. The final three-file selection records 169 passed, the same two
baseline failures, zero errors, and zero skips. All 65 window and 47 geometry
cases pass. Source and raw-input hashes match; memory events stay zero. The
[range report](session-presentation-verification/geometry/range/SUMMARY.md#capacity-removal-repair-continuation-2026-10-21)
owns the procedure, limits, source hashes, and evidence directories.

Earlier range PTY and timing evidence is stale for this controller change.
The broader owner renewal, startup, recovery, and series integration remain
unverified. The two baseline continuity failures and the historical failed
assertion's different eligible set remain unresolved. Earlier inherited
geometry changes stay outside this repair's commit boundary.

SPR-T4-CAP3 is complete as a bounded repair. Its commit contains the notice
transaction, observer output option, sanitized evidence, tracking updates,
and new skill notes. The inherited runtime and test changes remain
uncommitted. No task process remains, and no push occurs. Memory writes are
skipped because tracked evidence and skill history own the new facts.

## Range renewal after capacity repair

The current continuation renews the nine-target owner selection. It records
344 passed, the same two baseline failures, zero errors, and zero skips.
The earlier delayed-paint failure passes. Source hashes match the candidate
before and after; memory events stay zero. The series index owns
SPR-T4-RENEW1 through SPR-T4-RENEW3 and the separate baseline task.

TG-AC3 requires repeating both pre-code checks after the committed notice
repair. A separate source snapshot retains that repair and excludes TG-2.
The corrected four-case scroll probe preserves all twelve source anchors;
ten unchanged-page passes keep offset and height. The first launcher omits
`SPR_SCROLL_OUT` and fails all four cases; the corrected launcher passes.
One passing baseline case logs a `WidgetError`; its cause stays unverified.
All three fresh baseline gap cases and all three candidate cases pass p95
checks. TG-AC4's aggregate gap comparison fails: the candidate maximum is
39.8439799901098 ms against 39.62841199245304 ms, an excess of
0.2155679976567626 ms. Source hashes match; memory events stay zero.
The cause remains unverified. WR-009 stops further runtime checks.
The [range report](session-presentation-verification/geometry/range/SUMMARY.md#range-renewal-after-capacity-repair-2026-10-21)
owns commands, hashes, failures, observations, and exclusions.

PTY renewal does not run after the failed gap check. Startup, series
integration, recovery, and the range commit remain pending. Range acceptance
fails; implementation stays partial. The inherited range runtime stays
uncommitted. This continuation commits evidence and tracking only. No runtime
edit, test change, branch switch, or provider request occurs in this renewal.

## Gap attribution continuation

SPR-T4-GAP1 completes one instrumented candidate case and one baseline case.
Both pass all 200 movements, with zero failures, errors, or skips. The probe's
maximum gaps, p99 gaps, and dropped-frame counts match the benchmark exactly.
Source hashes match within each run; memory events and CPU throttling stay
zero. The [range report](session-presentation-verification/geometry/range/SUMMARY.md#gap-attribution-continuation-2026-10-21)
owns measurements, source hashes, limits, commands, and causal limits.

Generation-2 garbage collection overlaps 15 of each run's 20 largest gaps.
Candidate slot-input application stays below 0.200 ms. Neither result proves
the cause of the historical 0.2155679976567626 ms excess or excludes indirect
TG-2 costs. Instrumented maxima cannot renew TG-AC4. The next bounded check
records callback boundaries, frame deadlines, and batch depth under the
shared paint-pipeline owner before proposing a runtime change.

The failed acceptance result, blocked PTY renewal, DRAFT startup, and pending
integration retain their states. No production or test source changes,
runtime retry, or concept amendment follows these diagnostics. This
continuation commits diagnostic evidence and tracking only; inherited
runtime changes remain outside its boundary.

## Paint-pipeline continuation

SPR-T4-PIPE1 completes one candidate case and one baseline case with callback,
timer-deadline, and batch observation. Both pass all 400 movements, with zero
failures, errors, or skips. Every paint has a containing callback, and max,
p99, and dropped-frame aggregates equal the benchmark. Source hashes match;
memory events and CPU throttling stay zero. The
[pipeline report](session-presentation-verification/geometry/range/SUMMARY.md#paint-pipeline-continuation-2026-10-21)
owns commands, measurements, raw hashes, and the selected-window archive.

The observer retains 251,311 candidate and 245,060 baseline callback records.
Generation-2 collection overlaps all twenty largest gaps in each run. The
candidate's largest 344.215 ms gap contains 334.568 ms of collection; the
baseline's 328.835 ms gap contains 315.293 ms. These runs have substantially
larger gaps than the lighter probe. Observer retention is a likely cause,
but this pair does not isolate observer overhead from run variation.
It cannot explain the historical 0.2155679976567626 ms acceptance excess.

The next bounded diagnostic must use bounded scalar storage before another
mounted run. Preserve existing clock, timer, collection, and geometry owners.
No runtime repair follows these traces. Range acceptance remains failed;
PTY renewal, startup, integration, recovery, and earlier exclusions remain
unverified. This continuation commits diagnostic evidence and new skill
notes only. Inherited runtime changes remain uncommitted.

## Bounded observer continuation

SPR-T4-SCALAR1 and SPR-T4-SCALAR2 pass. Fixed scalar buffers replace the
observer's growing event graphs. Offline checks verify exact values,
bounded retention, and overflow rejection before mounting. One candidate
and one baseline case pass all 400 movements, with zero failures, errors,
or skips. No row or label overflows. Every paint has a containing callback;
benchmark max, p99, and dropped-frame aggregates match exactly. Source
hashes match; memory events and CPU throttling stay zero.

The [bounded observer report](session-presentation-verification/geometry/range/SUMMARY.md#bounded-observer-continuation-2026-10-21)
owns methods, commands, buffer limits, measurements, and exclusions.
The candidate's largest gap is 45.674768975004554 ms; the baseline's is
36.09256795607507 ms. Candidate movement 198 contains consecutive
reconciliation layouts without generation-2 collection. Its trace does not
establish why no timer update starts inside that interval. Timer labels
also lack individual identity. Instrumented timings cannot explain the
historical acceptance excess or renew TG-AC4.

The next bounded analysis must relate retained callback, batch, and deadline
boundaries to those layouts under THQ-D14/THQ-D16 before any runtime repair.
The work-span buffer approaches capacity; these results do not establish
capacity for larger workloads. No further mounted run follows this pair.
Range acceptance remains failed. PTY renewal, startup, integration, recovery,
and earlier exclusions stay unverified. SPR-T4-SCALAR3 completes evidence
and hygiene: 127 local links, Ruff, compilation, whitespace, privacy, and
skill links pass. Inherited runtime changes remain uncommitted.

## Retained-boundary analysis

SPR-T4-BOUND1 passes offline archive, raw-window, nesting, and interval
checks. Both candidate reconciliation layouts occupy one 30.626 ms callback.
It starts 14.177 ms after the preceding compositor entry and spans the
next nominal timer deadline. Its two outer batches last 30.171 and
27.413 ms; their 0.033 ms release does not yield the event loop. The next
paint occurs with batch depth one, without a timer update inside the gap.
The baseline's largest gap instead contains a timer-driven layout with
17.369 ms of generation-2 collection and no outer batch.

The [boundary report](session-presentation-verification/geometry/range/SUMMARY.md#retained-boundary-analysis-2026-10-21)
owns exact partitions, hashes, the analyzer, and exclusions. Timer identity,
actual readiness, layout call sites, and endpoint paint caller remain
unverified. Deadline arithmetic does not prove timer readiness. The trace
supports a bounded observer extension for those fields before another
mounted pair; it does not support a runtime repair. No mounted run occurs.

TG-AC4 remains failed. PTY renewal, startup, integration, recovery, and
earlier exclusions remain unverified. SPR-T4-BOUND2 records evidence and
hygiene; inherited runtime changes remain outside its commit.

## Timer-state continuation

SPR-T4-TIMER1 and SPR-T4-TIMER2 pass. The observer identifies the screen
update timer, its sleep future, layout callers, and compositor dispatch.
Offline guards pass sleeping, ready, paused, and completed states. The
first mounted pair passes 400 movements but identifies only a forwarding
layout caller. An added guard reproduces that defect and passes after
repair. The corrected pair passes another 400 movements with zero failures,
errors, or skips. Source hashes, benchmark aggregates, timer identity,
callback coverage, and archive checks pass; overflow, memory events, and
CPU throttling stay zero. Resource limits and timeouts stay unchanged.

The [timer report](session-presentation-verification/geometry/range/SUMMARY.md#timer-state-continuation-2026-10-21)
owns commands, hashes, both pairs, the observer repair, and causal limits.
The corrected candidate's largest gap is 38.385773019399494 ms; baseline
is 43.0003140354529 ms. Both contain `_geometry_update` full and scroll
layouts in one callback. The timer's sleep becomes due while its future
remains pending; full layout pauses that timer before callback delivery.
The endpoint paint uses queued `message_pump:on_callback` dispatch, with
batch depth one. Other retained intervals distinguish ready timer tasks
and direct update calls. This path exists in both runtime snapshots and
does not isolate a TG-2 regression.

Next: inspect those retained geometry and queued-publication boundaries
under THQ-D14/THQ-D16 and the paint-checkpoint owner before choosing a
repair. Preserve source compensation before paint; the trace does not
establish a safe yield inside the layout pair. Another mounted trace is
not required to identify this path. TG-AC4 remains failed. Runtime repair,
PTY renewal, startup, integration, recovery, clean-checkout runtime checks,
providers, and earlier exclusions remain unverified. Inherited edits stay
outside this continuation's commit; no runtime repair follows here.

SPR-T4-TIMER3 completes evidence and hygiene. The report, handover, and
index pass 142 local link checks; Ruff, compilation, privacy, whitespace,
archive and raw hashes, exact timer/caller claims, and skill links pass.
All four diagnostic services exit. New skill notes record reusable timer
and caller details. Memory writes are skipped because tracked owners
contain the facts. The commit excludes inherited runtime, test, runner,
and skill edits. No branch switch or push occurs.

## Geometry publication boundary assessment

SPR-T4-PUB1 completes the offline owner assessment. The retained candidate
and baseline each contain 400 queued compositor calls at batch depth one.
Their largest-gap callbacks finish reasoning geometry, then open the next
slice before yielding to a read. Current source has no checkpoint between
reasoning reconciliation and that slice. Textual dispatches queued compositor
callbacks without checking batch depth; each callback reads the current map.
Batch depth one alone does not prove unsafe source geometry.

The [publication report](session-presentation-verification/geometry/range/SUMMARY.md#geometry-publication-boundary-assessment-2026-10-21)
and [offline result](session-presentation-verification/geometry/range/publication.json)
own source hashes, retained evidence, controlled checks, and the bounded
recommendation. Reuse `_paint_checkpoint` before reasoning commit and after
reasoning reconciliation, before the next slice. Revalidate requests and
replacement pins after the new yield. Preserve target commit, compensation,
follow, retirement charges, and both indivisible layout pairs.

The installed Textual methods reproduce queued dispatch inside a later
batch. Controlled pre/post checkpoints paint retained and compensated maps
at depth zero. Provenance, source-boundary checks, seven scheduling guards,
and Ruff pass. Mounted source-row safety and latency remain unverified.
Next: reproduce the missing checkpoint in mounted regressions, then apply
the bounded repair and renew relevant evidence under WR-009. Another timing
observer is not required. TG-AC4 stays failed; PTY renewal, startup,
integration, recovery, and earlier exclusions retain their states.

SPR-T4-PUB2 completes evidence and hygiene: 153 local links, Ruff,
compilation, whitespace, and shared skill links pass. New canonical skill
notes record the queue behavior. Memory writes are skipped because tracked
owners contain the facts. No task service starts. The commit excludes all
inherited edits; no branch switch or push occurs.

## Mounted publication safety blocker, 2026-10-21

SPR-T4-PUBFIX1 records 455 passed, four failed, and one skipped across five
unchanged-runtime owner files. Two frame failures match the existing baseline.
Two invariants reject the inherited optional-preparation catch at
`window.py:1999`, which lacks their exemption tag. The service PATH lacks
Ruff; the standalone Ruff check passes. No baseline failure is repaired here.

Eleven explicit diagnostic cases separate paint ordering from reading-source
safety. The final inherited-runtime run fails all eleven. The source-only
cases fail independently of the absent checkpoints: intermediate publication
shrinks scroll bounds and moves the displayed source row. Final reconciliation
restores the row. A shared cause with the two existing frame failures remains
unverified.

The two-call checkpoint candidate passes pinned follow, requested targets,
request invalidation, late interaction pins, and cancellation. Its reading
source-row checks fail, so SPR-T4-PUBFIX2 is blocked. The candidate patch stays
as evidence; both runtime files are restored to their inherited bytes.
The [mounted report](session-presentation-verification/geometry/range/SUMMARY.md#mounted-publication-safety-blocker-2026-10-21)
and [diagnostic tests](session-presentation-verification/geometry/range/publication_regression.py)
own the results and exact reproduction. These probes require an explicit
pytest path and do not join default test discovery.

Next: explain the temporary scroll-extent reduction and source-row clamp
inside reasoning publication before changing scheduling. Preserve the
full-layout/compensation/scroll-layout transaction and THQ-D14's final
transaction. A repair that requires changing either contract needs the
owning spec updated first. Do not renew latency or PTY evidence while the
reading safety check fails. TG-AC4 stays failed; startup, integration,
recovery, providers, clean-checkout checks, and earlier exclusions stay open.

SPR-T4-PUBFIX3 records the stopped candidate and the verification limits.
The commit contains diagnostic evidence, tracking, and new skill notes only.
It excludes inherited runtime, tests, runner, and older skill edits. No
dependency, stored archive, concept, branch, or remote change occurs.

## Reading extent repair, 2026-10-21

SPR-T4-EXTENT1 identifies the intermediate extent loss. Both corrected
source-only probes retain 22 entries and 24 equal source segments, but the
replacement measures 26 rows instead of 45. Nineteen paragraph gaps appear
only when the final pass calls `_order_children`. The smaller first layout
clamps scroll and publishes displaced source before final restoration.
The first trace attempt fails on an incorrect anchor field and provides no
causal evidence. No source bytes or saved projections change.

The repair calls the existing `_order_children(region)` while the staged
region remains hidden. It then restores the two existing checkpoints before
commit and before the next slice. Both geometry transactions and THQ-D14's
final transaction retain their layout counts and contain no new yield.
Request and interaction-pin checks follow the precommit yield.

Both permanent regression cases fail before repair and pass after repair.
All eleven explicit publication cases pass, including reading source rows,
pinned follow, requested targets, invalidation, late pins, and cancellation.
The [extent report](session-presentation-verification/geometry/range/SUMMARY.md#reading-extent-repair-2026-10-21),
[sanitized record](session-presentation-verification/geometry/range/extent.json),
and [trace archive](session-presentation-verification/geometry/range/extent-traces.tar.gz)
own the procedure, source hashes, observations, and exclusions.

The owner baseline records 455 passed, five failed, and zero skips. Four
failures match the previous handover. The additional geometry-ledger release
failure passes one isolated unchanged-runtime rerun; its cause stays
unverified. Final owner verification records 458 passed, four unchanged
failures, zero errors, and zero skips. Source hashes match; memory events
remain zero. The four git-poll teardown errors also match the baseline.
Runtime changes make prior scheduling and timing evidence stale. TG-AC4
retains its failed result until separate renewal. Startup remains DRAFT;
integration and recovery remain open.

Next: refresh the pre-TG-2 comparison snapshot with the committed notice and
publication repairs, then renew the affected baseline and candidate checks.
Keep all thresholds and assertions unchanged. Renew PTY evidence only after
the preceding safety and timing gates pass. The series index owns that work.

## Renewal after publication repair, 2026-10-21

SPR-T4-POST1 refreshes the comparison snapshot from `11379ac4493`. Its three
runtime modules retain the committed notice and publication repairs and
exclude inherited TG-2. Fresh imports resolve to those snapshot modules;
shared tests and fixtures match the candidate. Snapshot preparation corrects
the absent untracked venv link and an incorrect diagnostic assertion before
pytest starts. Neither preparation error supplies runtime evidence.

The baseline scroll reproduction passes four cases with zero failures,
errors, or skips. All twelve passes retain their source anchors; ten
unchanged-page passes retain equal scroll offsets and heights. The earlier
jump does not reproduce. Three baseline and three candidate timing cases
pass p95, with zero failures, errors, or skips. Their maximum-gap comparison
fails TG-AC4. The [renewal report](session-presentation-verification/geometry/range/SUMMARY.md#renewal-after-publication-repair-2026-10-21)
and [sanitized record](session-presentation-verification/geometry/range/post-publication.json)
own exact metrics, commands, source hashes, limits, and exclusions.

Source and shared-fixture hashes match; memory-event counters remain zero.
The benchmark keeps its 600-second timeout and unchanged workload and
thresholds. All runs use two CPUs, 6 GiB RAM, zero swap, Nice=15, idle I/O,
and serial execution. No runtime or test source changes occur.

WR-009 stops checks after the failed six-case comparison. Owner and PTY
renewal do not run. TG-AC3's pre-code evidence renews, but its full source-row
and terminal evidence remain partial. TG-AC2 retains historical synthetic
evidence. The separate 33 ms gate, startup, integration, recovery, and all
earlier exclusions remain open. SPR-T4 stays in progress.

Next: attribute the excess on the repaired publication path before further
acceptance renewal. No cause follows from these uninstrumented timings.
The commit includes sanitized evidence and tracking only; inherited runtime,
tests, runner, and skill edits remain outside it. Skill and memory writes
are skipped because existing owners cover the procedure and new measurements.
No concept, dependency, data, branch, or remote change occurs.

## Interleaved gap diagnostic, 2026-10-21

SPR-T4-MIX1 runs eight baseline and eight candidate gap cases in `BCCB`
order. All sixteen pass p95 with zero failures, errors, or skips; hashes
match, and memory events and throttling stay zero. The candidate uses 10.9%
more CPU per run (p = 0.0002). Its run maxima are about 2 ms higher
(p = 0.052); p99 gaps do not change. The literal largest-value rule passes
this sample, so that rule cannot separate a real shift from noise. The
[interleaved report](session-presentation-verification/geometry/range/SUMMARY.md#interleaved-gap-diagnostic-2026-10-21)
and [sanitized record](session-presentation-verification/geometry/range/interleaved.json)
own exact values.

TG-AC4 stays failed; this diagnostic cannot renew it. Owner and PTY
renewal, startup, integration, and recovery keep their open states. The
commit includes evidence and tracking only; inherited runtime, tests,
runner, and skill edits remain outside it.

### Recommended next steps

TG-AC4's gap check measures `frame_gap_max_ms`, the longest pause between
two paints during 200 scroll movements. It is a stutter measure, not an
average frame interval; the p99 gap is unchanged. The ~2 ms shift on a
~33 ms worst pause is about 6% and not perceptible. The separate 33 ms paint
gate owns the absolute stutter limit. The +10.9% CPU is the larger real cost,
but it does not cause stutter. The index owns the task rows:

1. SPR-T4-MIX2: amend TG-AC4 to a no-meaningful-regression rule. The
   recommended rule uses eight baseline and eight candidate runs in `BCCB`
   order. The candidate median run maximum must be ≤ the baseline median
   + 3 ms, and every run must be ≤ 43.09423398808576 ms. The range spec is
   APPROVED. The user approves this amendment on 2026-10-21; TG-AC4 in
   the range spec now owns the rule. SPR-T4-MIX2 is complete.
2. SPR-T4-MIX3: complete; see the section below.
3. SPR-T4-MIX4: profile CPU in one run per phase to find the TG-2 path.
   This is an optimization and does not block acceptance; it needs WR-009
   approval.

Do not run more gap tracing. Six traced pairs did not converge, because the
effect is a small distribution shift, not one bad event. The runner is
`.handoff/spr-interleave-20261021/run_interleaved.py`; the analysis is
`analyze.py` in the same directory. Both stay local and untracked.

## TG-AC4 renewal, owner, and PTY checks, 2026-10-21

SPR-T4-MIX3 passes all three gates. The
[renewal report](session-presentation-verification/geometry/range/SUMMARY.md#tg-ac4-renewal-and-owner-and-pty-checks-2026-10-21)
and [record](session-presentation-verification/geometry/range/mix3.json)
own exact values, hashes, and commands.

- Gap sample: sixteen fresh-process runs in `BCCB` order pass p95. The
  candidate median run maximum is 33.617 ms against 32.898 ms (+0.719 ms;
  the limit is +3 ms). The largest run maximum is 38.850 ms, below
  43.09423398808576 ms. Candidate CPU is +9.6% per run.
- Owner selection: 342 passed, four failed, zero skips. Two failures match
  the baseline. Two fail in fixture setup when `writer.drain` misses its
  five-second deadline; each passes two isolated reruns.
- PTY matrix: three settings pass at once. The 160×48 effects-on case fails
  on the same setup drain and passes two isolated reruns. The first launch
  used the owner limits; the probe guard rejected it before any case ran.

After the checks, the flagged catch in `_prepare_slot_blocks` gains an
`il-ex-1-exempt` tag. `tests/tui/test_invariants.py` then passes 248 cases
with zero skips. The evidence used the untagged `window.py`; the committed
file differs only by that comment. Commit `2f2de081610` contains the TG-2
runtime, tests, runner change, and skill notes. No push occurs.

Next: SPR-T4-MIX4 (CPU profile; optimization only, needs WR-009 approval),
startup review before SPR-T5, then SPR-T6 integration. The setup drain
timeout occurs three times in this continuation, at one and two CPUs;
investigate it if it recurs in SPR-T6.

## Startup review, 2026-10-21

A single review pass of the [startup spec](2026-10-20-startup-readiness-spec.md#review-record)
finds 4 HIGH, 3 MEDIUM, and 1 LOW issue; all are fixed in the spec. The
spec now gates `/background`, defines the four discovery states, covers all
three `_reload_mcp` entries, and bounds pending discovery at exit. Startup
stays DRAFT.

The user requests a review loop. Passes 2–4 use fresh reviewers and find
13, 14, and 10 issues; all are fixed. Pass 3 exceeds pass 1, so pass 4
covers the last diff and shared contracts. The user stops the loop after
pass 4. On user request, passes 5–10 continue with scoped fresh
reviewers and find 7, 7, 3, 4, 6, and 4 issues; all are fixed. Most later
findings concern the SU-3 shutdown rule, which pass 9 restructures. The
initial 10-pass allowance ends without a zero-issue pass, and the pass-10
fixes are not re-reviewed. Startup stays DRAFT, so SPR-T5 cannot start.

The user requests a continuation. Passes 11–15 use scoped fresh reviewers
and find 8, 7, 5, 7, and 5 issues; all are fixed. Every pass centres on
the SU-3 exit-cleanup rule. Pass 12 restructures it: only the
`final=True` exit call changes behavior, under one `_lock` order. Pass 15
defines app retirement as the start of `HermesApp.on_unmount`. The
continuation ends without a zero-issue pass, and the pass-15 fixes are not
re-reviewed. Startup stays DRAFT; the spec is 478 lines. Next: a user
decision on another 5-pass continuation, or a split of the SU-3
exit-cleanup rule into a child spec. SPR-T4-MIX4 still needs WR-009
approval.

## Startup split and continuation, 2026-10-21

The user requests a split and continued review. The startup path becomes an
index with two children: [local readiness](2026-10-21-startup-local-readiness-spec.md)
and [MCP exit cleanup](2026-10-21-mcp-exit-cleanup-spec.md). Repeated findings
centre on exit cleanup, so each child now has a separate behavior owner.
The startup index retains passes 1–15 and owns the next five-pass allowance,
passes 16–20. The split resets no counter and authorizes no implementation.

Pass 16 uses a fresh reviewer without prior conversation and finds zero HIGH,
MEDIUM, or LOW issues in the split, pass-15 fixes, and shared contracts.
No findings are rejected. The startup index and both children become APPROVED.
SPR-T1 completes; the series index becomes APPROVED with partial implementation
and acceptance. Startup implementation remains not started and acceptance
remains unverified. The loop stops after one continuation pass.

SPR-T5-EXIT precedes SPR-T5; explicit implementation authorization remains
required. SPR-T4-MIX4 still needs WR-009 approval. No production code or tests
change, and no tests run. The document check preserves all 14 original named
tests, finds each criterion in one child, and checks local link targets and
whitespace. Skill and memory writes are skipped: the split and review record
contain the new facts, with no reusable skill change or fact absent from git.


## Startup implementation and acceptance, 2026-10-22

The user authorizes both approved startup children on 2026-10-21 and the
third owner selection under WR-009. SPR-T5-EXIT and SPR-T5 are complete.
The startup index and both children are IMPLEMENTED with complete code and
passed synthetic acceptance. The full series remains partial under SPR-T6.
The [startup report](session-presentation-verification/startup/SUMMARY.md)
and [sanitized evidence](session-presentation-verification/startup/verified.json)
own exact procedures, source hashes, versions, limits, results, and exclusions.

The CLI now shares one background discovery job and gates chat before
credentials, archive input, and agent construction. Pending sends retain
prompt and attachments. Interrupt and session-replacement paths cancel the
wait; queued actions preserve it. Reloads serialize, and failed reloads
post no success hint. Retirement releases waiters and refuses late UI state.
Only final CLI cleanup closes tracked, unregistered MCP tasks and refuses
new admission. Ordinary reload keeps its existing shutdown behavior.

The initial owner baseline has 339 passed and 12 failures. The first final
selection adds three cache-worker failures and one attribute-owner guard
failure. The repairs preserve zero-argument refresh workers and declare the
CLI owner without raising guard limits. All six focused repairs pass.
The approved final renewal records **654 passed, the same 12 baseline
failures, zero errors, and zero skips across 14 serial files**. All 31 startup
cases and 248 invariant cases pass. Source hashes match; memory events stay
zero. The full default suite stays excluded under the targeted Textual rule.

Both original-dispatch comparisons miss the 30-second readiness deadline
while the handshake stays held, then paint after release. All four renewed
candidate native cases pass at 80×24 and 160×48, with local readiness at
2.870–2.994 s. Saved history, typing, clearing, scrolling, resize, held exit,
and exactly one released provider-stub request pass. The final SDK stdio
case closes its child and grandchild in 2.113 s, preserves the control
process, and leaves no open session or running MCP loop.

The canonical skill records gate APIs, deferred echo admission, cache worker
compatibility, and complete provider stubs. Relative links, compilation,
whitespace, and shared skill links pass. New-file Ruff checks pass; four
pre-existing CLI encoding findings remain. Existing pass-only catches are
recorded and remain unchanged. Memory updates are skipped because tracked
owners contain the new facts. No dependency, concept, gateway, schema,
branch, or remote service change occurs.

Recover by reverting the complete startup change. No data migration occurs.
Raw XML, logs, terminal bytes, cell captures, scratch profiles, and old
unrelated evidence remain local. The commit contains runtime, tests,
harnesses, sanitized evidence, tracking, and skill notes. No task process
remains and no push occurs.

SPR-T6 is next: integration, clean-checkout checks, recovery, real providers,
and the post-turn `/quit` stale-stream diagnostic remain unverified. The
native send cases use Ctrl+C; passing held `/quit` and Ctrl+C checks do not
explain that diagnostic. Earlier geometry exclusions, fallback causes,
SLL improvement, and the separate 33 ms paint gate retain their owners and
thresholds. SPR-T4-MIX4 remains a separate optimization task.

## Series integration continuation, 2026-10-22

SPR-T6-I1 through SPR-T6-I4 are complete. The
[integration report](session-presentation-verification/integration/SUMMARY.md)
and [sanitized record](session-presentation-verification/integration/verified.json)
own the source trees, environment, commands, results, and exclusions.
The series remains APPROVED with partial implementation and acceptance.

The post-turn `/quit` failure has a proven command-reader cause. Native
`/status` reproduces it before dispatch: its event retains the closed turn
ID while the current archive turn is `None`. The CLI now drains the accepted
prefix with the existing policy deadline and binds the serialized command
reader before output. Late provider readers keep stale validation. The new
native regression fails before repair and passes afterward, including in a
fresh tracked-source snapshot. The existing isolated late-reader case passes.

Baseline: 445 passed across seven files. The first clean renewal records
445 passed and one probe timeout. Its trace shows Enter accepting the stale
`/agents ` completion without command submission. The revised probe checks
typed command text and uses native Ctrl+S. After the user's WR-009 approval,
the final renewal passes all 446 cases with zero failures, errors, or skips.
Source hashes match; memory events stay zero. Earlier focused attempts and
the clean renewal failure remain recorded.

All four startup and four rendering PTY cases pass. Geometry passes three
settings initially; 160×48 with effects hits the recorded five-second writer
setup timeout and repeats it once alone. Its second, failure-observed rerun
passes the same navigation and resize checks. All 12 settings have passing
coverage, but the initial matrix remains failed evidence. No full matrix
rerun occurs, and the two isolated repeats are exhausted. The observer emits
no failed-drain snapshot, so the delay's cause stays unverified.

Git archives supply clean tracked-source snapshots with the existing virtual
environment. All 9,276 candidate files match their recorded trees. Reversing
startup and the command repair restores all 9,270 files to `6485677acd1`.
The recovered native launch stays blocked during the held handshake, paints
after release at 32.302 s, and exits 0. Recovered public help prints usage
and exits 0. User profiles and the current branch remain unchanged.

SPR-T6-I5 owns the extra 100×32 resize. HermesApp and Textual 8.2.8 both use
`_resize_timer`; this collision needs a causal check before repair.
SPR-T6-I6 owns writer-state capture at the next setup timeout. Both remain
pending. Real providers, independent dependency installation, live-profile
recovery, prior geometry and fallback causes, the separate paint gate,
whole-launch performance, and SPR-T4-MIX4 remain outside passing acceptance.

The canonical TUI skill records command admission and explicit native
submission. Memory writes are skipped because tracked owners contain the
facts. Existing exception handlers and dependencies remain unchanged.
No concept, gateway, archive schema, branch, or remote service change occurs.
Compilation, 146 local link targets, whitespace, new-file Ruff checks, and
shared skill links pass. Four baseline CLI encoding findings remain. The
whole default suite stays excluded under the targeted Textual rule.

## Resize delivery repair, 2026-10-22

SPR-T6-I5 is complete. The
[resize report](session-presentation-verification/integration/SUMMARY.md#resize-delivery-repair-2026-10-22)
and [sanitized record](session-presentation-verification/integration/resize-verified.json)
own the commands, source hashes, resources, results, and exclusions.

The controlled check starts with a pending Textual screen timer. HermesApp
debounce cancels that timer before repair, so its callback cannot publish
the resize. The negative control passes. A second regression proves that
the app stops the framework timer instead of its prior debounce timer.
Both regressions pass after repair. HermesApp now owns `_app_resize_timer`
in initialization, debounce, flush, and teardown. Textual retains
`_resize_timer`; the 60 ms app debounce remains unchanged.

Baseline: 337 passed, 21 failed, one skipped, zero errors across eight files.
Final: 343 passed, the same 21 failures, the same skip, zero errors across
nine files. All six new cases pass, including mounted 100×32 and return
checks from both accepted sizes. The skip reports unavailable Ruff in the
test environment; separate Ruff checks pass for the new files.

All four native settings pass: 80×24 and 160×48, default and mono skins.
Each checks app, screen, and archive-pane delivery at 100×32 and return,
waits for paint, and exits 0. Source hashes match; memory events remain
zero. Serial checks use two CPUs, 6 GiB RAM, zero added swap, Nice 15,
idle I/O, and unchanged test deadlines.

This proves the controlled cancellation path and current native delivery.
The exact event order in the historical failure remains unverified.
SPR-T6-I6 remains pending; neither exhausted writer-timeout check repeats.
Earlier geometry timings, performance gates, provider checks, dependency
installation, historical fallback causes, and full suites remain excluded.
Series implementation and acceptance stay partial.

Recover by reverting this bounded repair. No stored data, dependency,
concept, gateway, branch, or remote service changes. Existing exception
handlers remain unchanged. The canonical TUI skill and module map record
timer ownership. Memory writes are skipped because code, evidence, and
tracked owners contain the facts. Raw logs and terminal bytes remain local.

## Writer observer preparation, 2026-10-22

SPR-T6-I6-PREP is complete. The
[preparation report](session-presentation-verification/integration/SUMMARY.md#writer-observer-preparation-2026-10-22)
owns source findings, controlled checks, limits, and the prepared command.
SPR-T6-I6 remains pending. Both earlier isolated native repeats remain used.
The current continuation performs source analysis and observer preparation;
it does not authorize itself to repeat the exhausted check under WR-009.

The earlier local observer reacquires the writer condition after the failed
drain returns. A writer can advance before that snapshot. The opt-in observer
holds the existing reentrant condition across the return and state capture.
Condition waits still release all recursion levels. It records deadline
budget, pending and committed operation numbers, writer flags, database-lock
state, and stack locations. It writes no source text, identities, locals,
exception messages, or absolute paths. Stack sampling is sequential; a
locked database does not identify its owner.

Six controlled real-writer cases pass: success, held write, failed write,
held callback, expired deadline at entry, and database-lock contention.
All original return values remain intact; five failed returns produce
snapshots, success produces none, and every worker exits. Patch restoration,
exception cleanup, and successful artifact suppression pass separately.
The controlled runner verifies one CPU, 2 GiB RAM, zero added swap, Nice 15,
and idle I/O. All memory-limit event counters remain zero.

No production code, archive schema, dependency, concept, gateway, branch,
or provider changes. The fixture retains its workload, barrier order, and
five-second deadline. Full suites and native matrices do not run; this
diagnostic does not renew acceptance. The canonical TUI skill records the
observer contract. Memory writes are skipped because source, evidence, and
tracking contain the new facts. Next: request direction for one observed
160×48 effects-on native repetition using the prepared command. A passing
repetition without a failed snapshot cannot explain the historical delay.

## Observed writer timeout, 2026-10-22

SPR-T6-I6-RUN1 performs the one repetition approved by the user. The native
160×48 effects-on case fails at the unchanged five-second writer-drain
assertion. SPR-T6-I6 completes its snapshot criterion; native acceptance
fails, and series acceptance remains partial. The
[observed report](session-presentation-verification/integration/SUMMARY.md#observed-writer-timeout-2026-10-22),
[run record](session-presentation-verification/integration/writer-observed-run.json),
and [snapshot](session-presentation-verification/integration/writer-observed/160x48-1/writer-timeout.json)
own procedures, source hashes, limits, and evidence.

The failed boundary retains 300 pending operations and 110,250 queued bytes.
Operation 1759 is committed; operation 1760 is the pending head. The writer
is alive, accepting, and not failed or stopping. Its stack is inside
`SessionDB._execute_write` at SQLite `commit()`, while a navigation reader
waits for the database lock. The entry deadline budget is 4,999.942 ms;
the drain spends 5,000.009 ms before returning false.

This observation excludes an expired entry budget and a latched writer
failure at the captured boundary. It does not measure cumulative commit
cost, establish a five-second individual commit, or explain disk latency
and scheduling. The stack samples are sequential. No production repair
follows from this snapshot alone.

Two CPUs, 6 GiB RAM, zero added swap, Nice 15, and idle I/O are verified
before launch. Four source hashes match afterward; all memory-limit events
remain zero. The service exits. No second repetition, matrix, pytest run,
provider request, or production change occurs. The skill records the
snapshot interpretation; memory writes are skipped because tracked owners
contain the facts. Further runtime work requires new user direction.

## Cumulative writer-cost preparation, 2026-10-22

SPR-T6-I7-PREP completes. The
[cost preparation report](session-presentation-verification/integration/SUMMARY.md#cumulative-writer-cost-preparation-2026-10-22)
owns the contract, commands, limits, control results, and next native command.
The [verification record](session-presentation-verification/integration/writer-costs-verified.json)
retains eight matching source hashes and zero memory-limit events.

The opt-in observer records fixed counters for nested writer phases at
drain entry and return. Interval costs include active work and exclude
elapsed work before entry. Completed maxima cover the observer lifetime.
The first failure artifact survives later failed drains; success writes
none. Original calls, exceptions, deadlines, and SQLite settings remain.
Phase totals overlap and cannot be added. Disk and scheduling attribution
remain outside the measurements.

Six existing controls, 11 phase controls, and three intercepted forwarding
checks pass. One 256-operation control pair takes 151.529 ms without
observation and 188.765 ms with observation. This exposes observer cost;
it neither reproduces the native workload nor bounds native overhead.
Ruff, compilation, local links, whitespace, and shared skill links pass.

No production repair or native repetition runs. WR-009 still requires
approval for the prepared 160×48 effects-on run. A passing repetition
without a failed snapshot cannot explain the historical delay. The five-
second deadline, barrier order, workloads, and prior acceptance gates stay
unchanged. Series acceptance remains partial. Skill notes are updated;
memory writes are skipped because tracked owners contain the new facts.

## Approved native cost observation, 2026-10-22

SPR-T6-I7-RUN1 completes the one approved 160×48 effects-on repetition.
The [observed report](session-presentation-verification/integration/SUMMARY.md#approved-native-cost-observation-2026-10-22)
and [run record](session-presentation-verification/integration/writer-cost-observed-run.json)
retain the procedure, limits, source hashes, native result, and exclusions.

The case passes wheel, keyboard, stationary grab, and moving drag. All 60
recorded paints pass eligible source-row checks. Late hints, late body
paging, pinned resize to 80×24, and complete source bytes pass. The parent
exits 0; the existing probe does not retain a separate child exit status.
Eight source hashes match, memory events remain zero, and the service exits.

No failed-drain snapshot is produced. Successful drains write no artifact,
so this run supplies no cumulative phase costs or individual commit maxima.
The earlier timeout, its cause, native observer overhead, and separate
performance gates remain unverified. Series acceptance stays partial.

The approved attempt is consumed; no second repetition or runtime repair
runs. Further investigation needs new user direction and a measurement
target. Skill notes are updated; memory writes are skipped because tracked
owners contain the facts. No production code or dependencies change.

## Successful-drain observation preparation, 2026-10-23

SPR-T6-I8-PREP completes from `516f38e3911` on `dev`. The
[preparation report](session-presentation-verification/integration/SUMMARY.md#successful-drain-observation-preparation-2026-10-23)
owns the measurement contract, commands, results, and exclusions. The
[verification record](session-presentation-verification/integration/writer-drains-verified.json)
retains matching source hashes and zero memory-limit events.

The opt-in cost observer now accepts `summary_path`. It retains the first
two selected-database drain returns, their phase costs, the total return
count, and final phase counters. It writes this separate summary during
context cleanup, outside drain calls and after patch restoration. The first
failed-drain artifact remains unchanged. Ordinary probe runs remain
uninstrumented; failure-only observer calls keep their earlier contract.

The native parent previously sent SIGTERM immediately after requesting
exit when the child had not exited. Cost observation now allows a five-
second grace before that cleanup and retains `child-exit.json`. Parent
success requires an unforced exit code 0 and `writer-drains.json`. The
original setup deadline, workload, barrier order, and SQLite settings stay
unchanged. Native delivery and shutdown remain unverified until execution.

The 20 baseline controls pass. All 29 final controls pass, including six
new summary controls and three synthetic child-exit controls. The first
focused summary check used an incorrect commit count; capture closure
adds the third commit. Its corrected focused check passes. No native
repetition, provider request, or production repair runs. The report gives
one prepared 160×48 effects-on command; WR-009 requires user approval.

The canonical TUI skill records summary retention and shutdown limits.
Memory writes are skipped because tracked source and evidence own the
facts. Series implementation and acceptance stay partial.

## Approved successful-drain observation, 2026-10-23

SPR-T6-I8-RUN1 completes the one approved 160×48 effects-on observation
at `b466a4dd3ac`. The
[observed report](session-presentation-verification/integration/SUMMARY.md#approved-successful-drain-observation-2026-10-23)
and [run record](session-presentation-verification/integration/writer-drain-observed-run.json)
retain the procedure, resource limits, eight matching source hashes,
native result, drain costs, child exit status, and artifact hashes.

Wheel, keyboard, stationary grab, and moving drag pass all 50 eligible
source-row checks. Late hints, late body paging, pinned resize to 80×24,
and complete source bytes pass. Parent and child exit 0; the child needs
no forced termination. Both successful drain samples and final inactive
phase counters survive context cleanup. Memory-limit events stay zero,
and the service exits. No failed-drain or native-failure artifact exists.

The first drain takes 4,885.004 ms and leaves 114.834 ms. Its body phase
costs 2,898.591 ms, commit costs 1,068.458 ms, and lock waiting costs
392.088 ms. These overlapping measurements include scheduling and observer
cost. The lifetime's 2,072 completed commits total 1,085.795 ms, with a
10.126 ms maximum. The second drain takes 22.744 ms. This passing case
does not explain the earlier timeout or establish native observer overhead.

The approved attempt is consumed; no second run or production repair runs.
The historical cause, separate performance gates, and series acceptance
stay unverified. Skill notes record successful delivery and causal limits.
Memory writes are skipped because tracked source and evidence own the facts.

## Isolated writer attribution, 2026-10-23

SPR-T6-I9 completes from `3d00fd85a7b` on `dev`. The
[attribution report](session-presentation-verification/integration/SUMMARY.md#isolated-writer-attribution-2026-10-23)
and [replay record](session-presentation-verification/integration/writer-replay.json)
retain the command, verified limits, nine matching source hashes, complete
source checks, and the separate writer-thread profile.

The retained native first drain completes 2,053 appends, from six completed
at entry to 2,059 at return. Production-generated isolated submissions also
number 2,059 for the synthetic user turn and unsealed 512-line code block.
That count does not establish identical historical operation records.
The diagnostic freezes one generated operation stream and reuses it in
baseline/observed/observed/baseline order, then profiles one separate replay.

All five cases pass contiguous durable receipts and complete 5,532-byte
source checks. The four unprofiled cases take 2.004–2.215 s. Their observed
mean is 4.7% above baseline; two samples per mode cannot bound observer
overhead. The profile records 1.057 s in SQLite execution and 0.743 s in
commit, with 1.338 s of worker-lifetime CPU. Profile costs measure elapsed
time and include waiting; those intervals cannot be subtracted directly.

The isolated workload omits rendering, ingress delivery, native event
ordering, and service commit callbacks. It does not reproduce the timeout
or prove that UI contention caused the native delay. No native repetition,
runtime repair, deadline change, transaction batching, or durability change
runs. The existing five-second drain check passes in every replay.

Next diagnostic target: compare writer CPU and elapsed time at native drain
boundaries without per-operation hooks. That target remains unimplemented;
another native attempt retains WR-009 authorization requirements. Series
acceptance stays partial. Skill notes record the method and limits; memory
writes are skipped because tracked owners contain the new facts.


## Writer CPU observation preparation, 2026-10-23

SPR-T6-I10-PREP completes from `be257bca8d0` on `dev`. The
[preparation report](session-presentation-verification/integration/SUMMARY.md#writer-cpu-observation-preparation-2026-10-23)
owns the contract, commands, controlled results, and prepared native command.
The [CPU record](session-presentation-verification/integration/writer-cpu-verified.json)
and [compatibility record](session-presentation-verification/integration/writer-cpu-compatibility.json)
retain matching source hashes, verified limits, and zero memory events.

The opt-in observer patches only drain calls. It retains writer CPU ticks,
task lifetime, elapsed time, sample envelopes, and pending/committed counts.
Two attempts reserve samples; returned calls increment a fixed counter.
Missing counters produce null CPU and a reason. The 100 Hz counters have
10 ms resolution; zero ticks do not prove inactivity. CPU samples cover
a wider interval than the original call, so exact CPU/elapsed subtraction
is invalid. No operation, transaction, commit, or callback receives a hook.

All 29 baseline controls pass. All 21 new controls and 29 compatibility
controls pass after edits. The busy writer records 50 ms CPU across
120.429 ms elapsed; the blocked writer records zero ticks across
60.359 ms elapsed. These controlled cases distinguish work from waiting
without explaining the historical native timeout or bounding overhead.

The native flag `--observe-writer-cpu` rejects stack and phase observers.
Its parent requires unforced child exit 0 plus `writer-cpu.json`. The
existing five-second exit grace preserves cleanup; setup deadlines stay
unchanged. Native delivery remains unverified. SPR-T6-I10-RUN1 awaits
explicit approval under WR-009. The report gives one prepared 160×48
effects-on command and the stopping rule.

No native repetition, production repair, dependency, or concept change
runs. Series implementation and acceptance stay partial. Skill notes are
updated; memory writes are skipped because tracked owners contain the facts.


## Native writer CPU observation, 2026-10-23

SPR-T6-I10-RUN1 completes its single diagnostic attempt at `a8e89386191`.
Native acceptance fails at `pty_probe.py:109`, the unchanged five-second
writer-drain assertion. The
[observed report](session-presentation-verification/integration/SUMMARY.md#native-writer-cpu-observation-2026-10-23)
and [run record](session-presentation-verification/integration/writer-cpu-observed-run.json)
own commands, verified limits, measurements, hashes, and causal limits.

The first drain records 4,999.927019 ms elapsed and 1,790 ms writer CPU.
It commits 1,813 operations and returns false with 244 operations pending.
The writer failure flag remains false. The second sampled drain runs during
cleanup: it commits 15 operations in 25.960077 ms with 20 ms sampled CPU,
and returns true with an empty queue. Counter resolution is 10 ms;
sampling excesses are 0.249536 ms and 0.235171 ms. All CPU arithmetic,
sampling envelopes, operation counts, artifact hashes, and nine source
hashes pass validation. Effective limits hold and memory events stay zero.

The parent exits 1. The child exits 0 without forced termination and
retains its CPU summary. No navigation, eligible-paint, late-hint,
late-body, resize, or complete-source assertion runs. The observed
writer CPU does not account for the full setup interval. The measurement
cannot distinguish storage waits, locks, scheduling, or observer effects,
and cannot explain the historical timeout or bound observer overhead.

The current continuation authorizes this prepared single attempt under
WR-009. That attempt is consumed. No second run or runtime repair follows.
Any further native repetition requires WR-009 approval. The next analysis
must distinguish waiting from scheduling before selecting a runtime
repair. Series implementation and acceptance remain partial; all earlier
exclusions remain open. Skill notes are updated. Memory writes are skipped
because tracked evidence and history own the facts.

## Writer scheduler attribution preparation, 2026-10-23

SPR-T6-I11-PREFLIGHT and SPR-T6-I11-PREP complete from `d525cba68d9`
on `dev`. The
[preparation report](session-presentation-verification/integration/SUMMARY.md#writer-scheduler-attribution-preparation-2026-10-23)
owns the counter contract, host capability, commands, limits, evidence,
and single prepared native command. The
[verified record](session-presentation-verification/integration/writer-scheduler-verified.json)
and [compatibility record](session-presentation-verification/integration/writer-scheduler-compatibility.json)
retain matching current hashes and zero memory events.

The observer retains runtime, completed runqueue wait, and timeslice deltas
through the existing `--observe-writer-cpu` mode. A runqueue contains
runnable tasks waiting for a CPU. Missing, invalid, decreasing, and
replaced-task counters produce null scheduler deltas with explicit reasons.
Available CPU tick evidence survives missing scheduler counters. Drain
deadlines, results, exceptions, sample bounds, and receipt checks remain.

All 21 CPU and 29 compatibility baseline controls pass before edits.
Focused checks pass. The first 37-control final result becomes stale after
an explicit encoding fix; all 37 then pass again with matching hashes.
All 29 compatibility controls pass. Known same-CPU contention records about
250 ms runtime and 249–250 ms runqueue wait per worker while
`kernel.sched_schedstats=0`. No kernel setting changes.

The counters retain separate accounting and sampling boundaries. An
unfinished runqueue wait can enter a later delta. No exact elapsed remainder
is calculated or labeled as storage time. Native overhead and the
historical writer-delay cause remain unverified.

SPR-T6-I11-RUN1 awaits approval under WR-009 for one 160×48 effects-on
native observation. No native repetition, matrix, performance renewal,
production repair, dependency, or concept change runs here. Series
implementation and acceptance stay partial; all earlier exclusions remain
open. Skill notes are updated. Memory writes are skipped because tracked
evidence and history own the new facts.

## Native writer scheduler observation, 2026-10-23

SPR-T6-I11-RUN1 completes its single approved attempt at `d7d32d38917`.
Native acceptance fails at `pty_probe.py:109`, the unchanged five-second
writer-drain assertion. The
[observed report](session-presentation-verification/integration/SUMMARY.md#native-writer-scheduler-observation-2026-10-23)
and [run record](session-presentation-verification/integration/writer-scheduler-observed-run.json)
retain the command, verified limits, nine matching source hashes, zero
memory events, counter validation, artifact hashes, and child status.

The first drain takes 4,999.769935 ms. It records 1,712.627130 ms scheduler
runtime, 1,700 ms CPU ticks, 5.663518 ms completed runqueue wait, and
20,073 timeslices. It commits 1,843 operations and leaves 212 pending,
without a writer failure. Cleanup's sampled drain commits six operations
in 15.415910 ms and returns true with an empty queue. Its runtime is
11.117814 ms and completed runqueue wait is 0.102541 ms.

The parent exits 1; the child exits 0 without forced termination. No
navigation, eligible-paint, late-hint/body, resize, or complete-source check
runs. Recorded completed runqueue wait does not account for the setup
delay. Counters have separate sampling and update boundaries; unfinished
waits can enter later deltas. No exact storage remainder is calculated.
Storage, locks, interpreter waits, observer overhead, and historical
causation remain unresolved. No production repair follows from this result.

The user grants approval for the prepared single attempt on 2026-10-23.
That attempt is consumed. No second run, matrix, or performance renewal
occurs. The next analysis must isolate blocking within SQLite, interpreter,
and condition waits before selecting a runtime repair. Series acceptance
stays partial; earlier exclusions remain open. Skill notes are updated.
Memory writes are skipped because tracked evidence and history own the facts.

## Isolated writer blocking attribution, 2026-10-23

SPR-T6-I12 completes from `0c4ef7b16fd` on `dev`. The
[report](session-presentation-verification/integration/SUMMARY.md#isolated-writer-blocking-attribution-2026-10-23)
owns commands, verified limits, six-case results, parser controls, and the
separate failed C stack attempt. Runtime, SQLite settings, and five-second
deadlines remain unchanged.

The untraced idle, Python-thread, and separate-process drains take
1.836 s, 4.385 s, and 1.913 s. All six comparison cases retain identical
operations, contiguous receipts, complete source bytes, and writer cleanup.
The traced thread case returns false at five seconds, then passes cleanup.
Nine I12 source hashes match; memory-event counters remain zero.
Writer-lifetime syscall durations have different scope from drain samples
and include tracing effects. Futex latency alone identifies no lock.

Eight parser controls, compilation, and installed Ruff pass. The additional
futex C stack attempt fails its cleanup drain and exits 1. It writes no
child result, so writer identity, receipts, and complete source remain
unverified for that attempt. No retry replaces the failure. Raw traces
remain local; sanitized evidence retains hashes and causal limits.

The next check needs bounded lock-specific observation with verified writer
identity and retained failure state. Narrow the failed full-stack method
before repetition. Further native repetition requires WR-009 approval.
No native acceptance, performance renewal, or runtime repair occurs.
Series implementation and acceptance remain partial. Skill notes are
updated; memory writes are skipped because tracked owners contain the facts.

## Diagnostic failure retention, 2026-10-23

SPR-T6-I13 repairs result writing after the I12 stack attempt loses its
failure snapshot. The [report](session-presentation-verification/integration/SUMMARY.md#diagnostic-failure-retention-2026-10-23)
owns the baseline, seven passing controls, verified limits, and evidence
limits. The child now writes atomic partial results before exiting.
The parent retains failed child status and available results before raising.
Original assertions, deadlines, receipt checks, and runtime remain unchanged.

The controls verify real-store success, initial false drain, cleanup false
drain, initial exception, final shutdown failure, and two failed parent
paths. Writer identity and completed checks survive each controlled failure.
Unperformed receipt and complete-source checks remain null. Nine current
hashes match; memory events stay zero. Compilation and Ruff pass.

No native case or failed stack attempt repeats. I12's diagnostic hash is
historical after this repair; its runtime hashes stay unchanged. The next
check still needs bounded lock-specific observation. Historical native
causation and series acceptance remain unverified. Skill notes are updated;
memory writes are skipped because tracked code and evidence own the facts.

## Bounded writer stack observation, 2026-10-23

SPR-T6-I14 verifies bounded interpreter-lock observation through
[the standalone probe](session-presentation-verification/integration/writer_stack_bound.py).
The [report](session-presentation-verification/integration/SUMMARY.md#bounded-writer-stack-observation-2026-10-23)
owns exact commands, source hashes, child status, and the first failed
launch-control attempt. The corrected small control and full isolated pair
preserve complete receipts and source bytes. All writers stop; actual
children exit 0. Both comparisons retain 256 completed syscall records,
with incomplete boundary records reported separately.

The full pair records 59 writer `take_gil` stacks, selected with the actual
writer native ID. This identifies interpreter-lock acquisition in the
synthetic thread-contention case. The twelve-frame limit truncates stacks;
missing symbols cannot prove the absence of other locks. Both full drains
pass, so this result does not establish the native timeout's cause or
observer overhead. Eight full-run before/after hashes match, verified
limits hold, and memory events stay zero.

The cap applies to all traced tasks from process launch. A native application
can consume the cap before writer creation. Next, prepare writer-targeted
bounded observation before requesting another native attempt under WR-009.
No native attempt runs here. Runtime, transactions, deadlines, performance
gates, and series acceptance remain unchanged.

## Writer-targeted stack preparation, 2026-10-23

SPR-T6-I15 prepares attachment to one selected writer thread. The
[report](session-presentation-verification/integration/SUMMARY.md#writer-targeted-stack-preparation-2026-10-23)
owns commands, failures, and partial evidence. Six of seven runtime controls
pass. Attachment from a background thread, database isolation, body errors,
permission errors, and missing-writer rejection have passing evidence.
The final control detaches and revokes permission, but strict parsing rejects
its unterminated final futex line. The parser repair passes ten offline
controls and reads five retained traces; the final runtime control remains
unverified. WR-009 requires approval before a third runtime verification.

The first attempt also exposes a control ordering error: queue removal
precedes receipt Future completion. The new control waits for the original
receipt acknowledgement before reading it. Runtime and native deadlines
remain unchanged. CPU, scheduler, and default forwarding controls pass
before and after dispatch changes. Native acceptance does not run.

The observer verifies `TracerPid`, authorizes only its tracer PID, restores
the constructor patch, detaches during cleanup, and revokes its permission.
It reuses the I14 cap and parser. Earlier I14 parser hashes remain historical
after the explicit detach-EOF extension. The new native flag requires CPU
observation and its existing unforced-child-exit contract. A native attempt
requires passing controlled verification and WR-009 authorization.

## Independent installation verification, 2026-10-23

SPR-T6-I16 verifies a new editable installation from a tracked source archive
in a fresh virtual environment. The
[report](session-presentation-verification/integration/SUMMARY.md#independent-installation-verification-2026-10-23)
and [record](session-presentation-verification/integration/independent-installation.json)
separate the two cases. Existing user configuration rejects lock reuse under
its cutoff, then fails resolution with source builds prohibited. A read-only
configuration-neutral lock check passes without changing the lock.

The separate `--no-config --locked --extra all` install passes. All 116
installed distributions match locked versions. Python isolation, disabled
system site-packages, three snapshot-local imports, dependency consistency,
and six archive-store tests pass, with zero failures, errors, or skips.
Both 9,328-file snapshots remain unchanged; resource limits hold and memory
events stay zero. No dependency or shared configuration changes.

This proves configuration-neutral Linux installation and bounded archive
checks. Existing user-configured installation remains failed. Wheel
packaging, native acceptance in the fresh environment, real providers, and
the other series exclusions retain their prior states. The third targeted
writer verification and conditional native case remain stopped for approval.

## Integration acceptance audit, 2026-10-23

SPR-T6-I17 verifies ownership and recorded acceptance for all twelve child
criteria. The [audit report](session-presentation-verification/integration/SUMMARY.md#integration-acceptance-audit-2026-10-23)
and [record](session-presentation-verification/integration/acceptance-audit.json)
link each criterion to its leaf owner and inspect six evidence records.
They preserve baseline failures, setup flakes, and original revision limits.
No runtime test, provider request, or native repetition occurs.

Git confirms that production source is unchanged since `c810f68e741` and
matches both `b466a4dd3ac` and `d7d32d38917`. Passing and failed writer
observations therefore use the same production source. This does not resolve
the intermittent setup timeout or renew acceptance after it.

The next writer action remains the pending third controlled verification
under WR-009. A native attempt requires passing controls and explicit or
conditional authorization. Real-provider lifecycle remains unverified under
SPR-T6; synthetic provider stubs do not supply that evidence. Earlier
historical causes, live-profile recovery, user-configured installation, and
separate performance gates retain their existing owners and results.

The audit changes no requirement, concept, implementation, threshold, or
child acceptance state. The series remains APPROVED with partial
implementation and acceptance. Completion remains unproven.

## Configured-provider prerequisites, 2026-10-23

SPR-T6-I18 checks the real-provider prerequisite without inference. The
[report](session-presentation-verification/integration/SUMMARY.md#configured-provider-prerequisites-2026-10-23)
and [record](session-presentation-verification/integration/provider-prerequisites.json)
retain two HTTP 404 catalogue results. The second uses Hermes' production
provider resolver. Runpod CLI authentication succeeds; a read of the pod
named by the resolved proxy reports `runtimeStatus: stopped` and
`desiredStatus: EXITED`. This is terminal pod state, not a live job wait.

The existing pod reports $1.19/hour compute and a 60 GB network volume
mounted at `/workspace`. The metadata exposes no verified model/cache path,
and data contents remain unverified. Endpoint identity, resource IDs,
credentials, account details, and raw provider responses stay outside the
committed evidence. Runpodctl 2.14.0 is used without update or installation.

No pod starts, stops, or changes; no model download, inference, or writer
repetition runs. Starting the pod requires authorization for billable
startup work. The third writer verification still requires the earlier
WR-009 approval. The integration goal therefore needs user input or an
external provider-state change before further runtime evidence can pass.
Series implementation and acceptance remain partial.

## Authorized local verification, 2026-10-24

SPR-T6-I19 completes the approved writer controls and localhost lifecycle
check. The [report](session-presentation-verification/integration/SUMMARY.md#authorized-local-verification-2026-10-24)
links sanitized results and exact commands. All seven writer controls and
five forwarding checks pass. The one 160×48 effects-on native attempt
fails its unchanged five-second setup drain with 77 operations pending.
Targeted tracing detaches, revokes permission, and retains capped stacks;
cleanup finishes with the actual child exiting zero. Navigation, resize,
and complete-source checks do not run. Frames containing `take_gil` do
not prove the timeout's cause or observer overhead. No repetition follows.

The local server passes health and model-catalogue checks. A real public
Textual turn uses a scratch profile and original credential, agent, and
stream paths. The first attempt saves the exact response in 74.443 s, then
fails because the probe expects visible output while browsing history.
The probe now checks the saved response and explicitly returns to live
output before checking visibility. The second attempt passes one API
call in 71.151 s, visible output, `/status`, `/quit`, and exit zero.
Verified resource limits hold, source hashes match, and memory-limit
events remain zero. No user setting or server setting changes. Runpod
remains excluded throughout this continuation.

Synthetic startup checks pass before and after real-provider mode is
added. The passing real case exercises the final follow repair. Compilation,
focused Ruff, local links, privacy, whitespace, and skill links pass.
Default pytest and single-test runs are skipped because only standalone
diagnostics change. TUI skill guidance is updated; memory additions are
skipped because code and tracked evidence own the facts.

Real-provider lifecycle now has passing local evidence. Series acceptance
stays partial because writer setup acceptance fails. Earlier historical
diagnoses and external performance gates retain their owners. Narrow the
writer diagnosis from retained evidence before another proposed runtime
attempt; further native repetition requires new authorization.
