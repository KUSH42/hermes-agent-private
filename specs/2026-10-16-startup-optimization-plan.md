# Startup optimization — execution index

**Status:** APPROVED
**Implementation:** partial
**Acceptance:** unverified
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `28aa05f02738`
**Concept owners:** `docs/motion-concept.md`: BANNER, M-3, M-5, M-7,
D-10, and FM-M-3

## Scope and document owners

This index separates two user-visible delays. Banner composition has measured
cost. The delay between command launch and terminal takeover has no attribution.
Each child owns its requirements and acceptance; this index owns execution only.
Document approval covers measurement procedures, the scratch-candidate
contract, and selection gates. It selects no production change and authorizes
no code, investigation, or benchmark run. The launch proposal must return to
DRAFT for review after SOP-T4 supplies the measured decisions.

| Child | Scope | Dependency |
| --- | --- | --- |
| [Prepared banner composition](2026-10-16-startup-banner-composition-spec.md) | Reuse static strips while keeping TTE effects and existing playback behavior. | Sampled profile and equivalence evidence before production selection. |
| [Launch latency](2026-10-16-startup-launch-latency-spec.md) | Measure command launch through terminal takeover, first paint, and input readiness; specify the measured fix. | Independent measurement; production selection awaits the measured diff and fresh review. |

The split permits independent verification and rollback. It does not start a
review loop. No requirement moves out of the
[timing spec](2026-10-16-startup-tte-timing-spec.md) or
[completed investigation](2026-10-16-startup-tte-performance-spec.md).
The [investigation summary](startup-tte-performance-verification/SUMMARY.md)
owns prior observations. STT-3-AC3 passes after the [timing repair](startup-tte-verification/repair-2026-10-17/SUMMARY.md).
The composition and launch criteria remain separate and open.

## Implementation order

The user authorizes implementation on 2026-10-16. Execution starts with
SOP-T1. Production selection retains both children's measurement gates and
the launch child's fresh-review gate. Each child needs separate evidence.

| Task ID | Criterion or owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SOP-T1 | SBC-1-AC1; SLL-1-AC1 | None | Collect startup thread profiles and launch milestones in an external harness. | complete | Child measurement procedures distinguish sleep, composition, callbacks, and terminal takeover. | [Launch evidence](startup-launch-verification/SUMMARY.md): 30 validated starts; all relevant profile owners covered. Delay does not reproduce; callback cause remains unresolved. |
| SOP-T2 | SBC-1-AC2 | SOP-T1 | Build a scratch static-strip compositor and compare identical raw frames. | complete | Exact cell/style parity and composition target pass. | [Composition evidence](startup-composition-verification/SUMMARY.md): 1,054 fixture comparisons, 309 public-entry comparisons, 74.2% lower median composition time. |
| SOP-T3 | SBC-1-AC3 | SOP-T2 | Route the startup frame preparation paths through the accepted compositor. | complete | Focused tests, bounded regression set, and real terminal gates pass. | Integration present; 17 new cases and two repaired legacy cases pass individually. Third bounded regression: 758 passed, 37 baseline failure IDs, no new failure IDs or skips. Terminal batch: 12 of 12 starts pass on both TTE versions (see the composition report). Code is uncommitted. |
| SOP-T4 | SLL-2-AC1 | SOP-T1 | Amend the launch child with the measured owner, bounded diff, and recovery. | blocked | Every required decision in SLL-2 has an evidence-backed answer. Partial 2026-10-17: owner measured, user chose 2026-10-17 to wait for a reproduced delay; SOP-T5 not started. | Production selection awaits measured decisions and fresh review of the amended child. |
| SOP-T5 | SLL-2-AC2 | SOP-T4 | Implement only the reviewed launch change after explicit authorization. | pending | Launch target and readiness checks pass without shifting delay after takeover. | No production diff is selected. |
| SOP-T6 | SBC-1-AC3; SLL-2-AC2 | SOP-T3, SOP-T5 | Verify the combined revision and record acceptance separately. | pending | Both child gates pass on the same revision and environment. | Individual results do not prove combined behavior. |

## Progress and verification evidence

Implementation starts from `bbb25f9289c` on `dev`, with the existing
`AGENTS.md` edit untouched. The external recorder lives in
`startup-launch-verification/`. Pilot controls reach terminal takeover and
banner completion. The readiness pilot preserves synthetic input and verifies
Ctrl+U clearing. The sampler pilot produces a py-spy 0.4.1 speedscope artifact
and garbage-collection markers. Pilot results prove neither sampler coverage
nor acceptance. The user authorizes remaining reads on 2026-10-16. Replacement
collection supplies 30 validated starts and three covered all-thread profiles.
Post-observation metadata replaces unreliable exit hooks. Approximately
one-second takeover does not reproduce the reported several-second delay;
SOP-T4 retains open launch decisions and selects no guessed patch.
The scratch compositor passes selection and now supplies the production
integration. The baseline bounded regression has 739 passes and 39 failures;
the first post-change run has 756 passes and 39 failures, with two new failure
IDs. Both tests now inspect displayed frames and pass individually. All 17 new
cases pass individually. The authorized third bounded run on 2026-10-17 has
758 passes and 37 baseline failure IDs, with no new failure IDs, skips, or
xfails. Command, environment, output, and comparison links are in the composition
report. Runtime acceptance remains open. The terminal batch stops during its second start; one first start passes the
visual/timing predicate. Remaining runtime and same-process version evidence
are unverified. The [composition report](startup-composition-verification/SUMMARY.md)
owns trial values, failure IDs, fixes, and the next verification procedure.

The draft uses source revision `28aa05f02738` on `dev`. The working tree already
contains an unrelated `AGENTS.md` edit. This draft leaves that edit untouched.
The drafting commit records document checks; it provides no runtime evidence.
Each child accounts for its criteria in its own evidence table.

## Open decisions and concept fit

The launch child records the unresolved cause and exact fix. Banner composition
records a candidate, not a proven speedup. These unknowns prevent a completion
claim. No terminal paint-rate claim follows from successful frame submissions.

The current BANNER concept fits this bounded change. No new shared vocabulary,
motion channel, or lifecycle contract is proposed. New interpolation must follow
M-7; the candidate needs no new interpolation. Persistent prepared-strip caches,
engine replacement, or moving application initialization across ownership
boundaries require a revised child and a concept-fit assessment before
production selection.

## Rollout and recovery

Each child owns recovery for its production scope. Keep the two changes in
separate commits so either change can be reverted without the other. Preserve
the existing raw-frame cache format. Deploy no service while drafting.

## Review record

This record tracks the authorized review loop. It proves document review only;
production selection, runtime acceptance, and task execution remain unverified.

| Pass | Findings | Disposition | Document lines after fixes | Evidence and remaining work |
| --- | --- | --- | --- | --- |
| 1 | 1 HIGH from the fresh reviewer; 2 MEDIUM from source checks | Fixed HIGH first: separate readiness trials from no-input completion pairs. Then preserve original plain text apart from formatted strips, map reference offsets to cells, and define the PTY first-paint predicate. No finding rejected. | Banner 246; launch 279; plan 78 | Reviewer checked printable-input skip and cache guards; parent checked Rich splice offsets and installed Textual formatting. Fresh pass required. |
| 2 | 2 MEDIUM from the fresh reviewer | Define document approval separately from production selection. Include fresh preparation and retained frames in every composition benchmark trial. No finding rejected. | Banner 254; launch 288; plan 82 | Reviewer checked shared contracts and benchmark gates. Fresh pass required. |
| 3 | 0 HIGH; 0 MEDIUM; 0 LOW | Fresh reviewer finds no remaining issue. Approve both specs and this plan; retain unverified acceptance and pending execution tasks. | Banner 254; launch 289; plan 95 | Review covers shared contracts and integration. No runtime claim follows. |

Review verification uses `8eef3dd4777` plus this documentation diff on `dev`.
Local Python 3 checks pass for metadata, balanced code fences, and all 15 local
link targets across the three documents. `git diff --check` passes. Baseline,
focused tests, full tests, benchmarks, and terminal runs are skipped because
this task changes documentation only. All runtime evidence remains unverified.

Skill and memory updates are skipped under the spec-review edit boundary;
this pass adds no production API or behavior. The catalog refresh is deferred
under the same boundary. Its DRAFT snapshot remains historical; each document's
header owns current status.
