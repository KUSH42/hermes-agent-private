# Startup optimization — execution index

**Status:** DRAFT
**Implementation:** not started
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
Drafting these documents authorizes no production changes or benchmark runs.

| Child | Scope | Dependency |
| --- | --- | --- |
| [Prepared banner composition](2026-10-16-startup-banner-composition-spec.md) | Reuse static strips while keeping TTE effects and existing playback behavior. | Sampled profile and equivalence evidence before production selection. |
| [Launch latency](2026-10-16-startup-launch-latency-spec.md) | Measure command launch through terminal takeover, first paint, and input readiness; specify the measured fix. | Independent measurement; an exact production diff remains an approval blocker. |

The split permits independent verification and rollback. It does not start a
review loop. No requirement moves out of the
[timing spec](2026-10-16-startup-tte-timing-spec.md) or
[completed investigation](2026-10-16-startup-tte-performance-spec.md).
The [investigation summary](startup-tte-performance-verification/SUMMARY.md)
owns prior observations. STT-3-AC3 remains failed.

## Implementation order

All tasks remain pending. Review and explicit implementation authorization must
precede code changes. The shared profile can support both children, but each
child needs its own acceptance evidence.

| Task ID | Criterion or owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SOP-T1 | SBC-1-AC1; SLL-1-AC1 | None | Collect startup thread profiles and launch milestones in an external harness. | pending | Child measurement procedures distinguish sleep, composition, callbacks, and terminal takeover. | No new measurements; authorize investigation after review. |
| SOP-T2 | SBC-1-AC2 | SOP-T1 | Build a scratch static-strip compositor and compare identical raw frames. | pending | Exact cell/style parity and composition target pass. | No candidate or paired benchmark exists. |
| SOP-T3 | SBC-1-AC3 | SOP-T2 | Route the startup frame preparation paths through the accepted compositor. | pending | Focused tests, bounded regression set, and real terminal gates pass. | Production selection remains conditional on SOP-T2. |
| SOP-T4 | SLL-2-AC1 | SOP-T1 | Amend the launch child with the measured owner, bounded diff, and recovery. | pending | Every required decision in SLL-2 has an evidence-backed answer. | The launch child cannot receive approval for production implementation yet. |
| SOP-T5 | SLL-2-AC2 | SOP-T4 | Implement only the reviewed launch change after explicit authorization. | pending | Launch target and readiness checks pass without shifting delay after takeover. | No production diff is selected. |
| SOP-T6 | SBC-1-AC3; SLL-2-AC2 | SOP-T3, SOP-T5 | Verify the combined revision and record acceptance separately. | pending | Both child gates pass on the same revision and environment. | Individual results do not prove combined behavior. |

## Progress and verification evidence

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
boundaries require a revised child and a concept-fit assessment before approval.

## Rollout and recovery

Each child owns recovery for its production scope. Keep the two changes in
separate commits so either change can be reverted without the other. Preserve
the existing raw-frame cache format. Deploy no service while drafting.
