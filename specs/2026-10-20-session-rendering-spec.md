# Session replay — rendering review index

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `1a37dbd9298`
**Concept owners:** Listed in the children.
**Addresses:** Resumed reasoning, passive control placement, fallback, and copy.
**Estimated tests:** 32 functional cases and a shared four-setting PTY check.

## Scope and split

This index owns rendering review history, links, and integration. The
[series index](2026-10-20-session-presentation-index.md) owns execution order,
dependencies, and diagnostic evidence. The children own requirements once.

Passes 2 and 3 each find one HIGH issue in complete reasoning copy. The
unchanged count centres on a separable action contract. Split source copy
from presentation under the spec structure rule. The split preserves all
requirements and the recovery-cursor finding; it does not reset the ten-pass
initial allowance, approve either child, or authorize implementation.

| Child | Scope and dependencies | Acceptance owner |
| --- | --- | --- |
| [Regions, controls, and fallback](2026-10-20-session-rendering-regions-spec.md) | Region assembly, placement, collapse visibility, capacity, and saved formatting; depends on the copy child for the region action | SR-AC1, SR-AC2, SR-AC3 |
| [Complete reasoning copy](2026-10-20-session-reasoning-copy-spec.md) | Selected source references, immutable copy target, cutoffs, source bytes, and export; depends on the presentation control | RC-AC1, separated from SR-AC2 |

The control contract belongs to SR-2; the action target belongs to RC-1.
Implementation can construct the presentation before connecting copy.
Neither child alone closes the combined user-visible result.

## Implementation order

Use [the series execution list](2026-10-20-session-presentation-index.md#implementation-order).
SPR-T2 implements presentation; SPR-T2-COPY connects its source action;
SPR-T6 records integration. Geometry still depends on SPR-T2. No second task
list exists here. Each task starts only after its owner's approval and
explicit implementation authorization.

## Shared integration check

Use a closed, multi-fragment reasoning capture with prose, code, fallback,
and an off-page root. At both terminal sizes and default/mono skins, browse
both ways, collapse and expand, copy code and complete reasoning, then resize.
Include a fixed live tool between two runs and an inherited capture cutoff.
Verify the union of SR-AC1 through SR-AC3 and RC-AC1. A correctly placed
control with a partial copy fails integration. A correct copy that moves a
fixed tool or loses focus also fails. No duplicate requirement is defined here.

The PTY procedure uses Linux and production Textual dispatch. Record terminal
type and capture every screen during the actions above. Store synthetic
fixtures and sanitized frame/action evidence under
`specs/session-presentation-verification/rendering/`. Pilot alone does not
prove terminal ordering or resize behavior. Real-provider acceptance remains
outside this synthetic procedure and stays explicitly unverified.

## Review record

The user requests this loop on 2026-10-20. Every pass uses a fresh reviewer
without conversation history. Counts span this index and both children.
All findings below are accepted. No rejected finding remains.

| Pass | Scope | Findings | Resolution | Resulting lines |
| --- | --- | --- | --- | --- |
| 1 | Full rendering contract and shared owners | 2 HIGH, 1 MEDIUM; one live-order assumption | Define source copy, collapsed controls, capacity refusal, fixed-tool runs, and synthetic fallback classification | 361 before split |
| 2 | Full rendering contract and shared owners | 1 HIGH | Define the missing snapshot/store/database extension for a complete-source action | 393 before split |
| 3 | Full rendering contract and shared owners | 1 HIGH | Replace moving recovery-cursor validation with selected revision source references. Split presentation and copy; fixes await pass 4. | Index 86; presentation 331; copy 157 |
| 4 | Both children and shared integration | 1 HIGH | Define the earlier-capture reasoning-collapse service/database extension, ancestor rejection, local-only unsealed state, and failure rollback. Fixes await pass 5. | Index 93; presentation 383; copy 157 |
| 5 | Last fix and shared contracts | 1 MEDIUM | Bound retained view-local choices with per-root ledger charges and a root-count limit; refuse new toggles at capacity and release on session replacement or close. Fixes await pass 6. | Index 94; presentation 402; copy 157 |
| 6 | Last fix and shared contracts | 0 HIGH, 0 MEDIUM, 0 LOW | Close the loop under the trend rule; approve both children and this index. Runtime acceptance remains unverified. | Index 114; presentation 401; copy 157 |

Pass 3 repeats the copy ownership topic after pass 2. The split makes that
contract independently reviewable. Neither scope size nor a new child resets
the review allowance. Pass 3 has fewer issues than pass 1, so the separate
non-decreasing two-pass trend stop rule does not apply yet.

Pass 4 has one issue, equal to pass 2. Later passes therefore review the last
fix diff plus shared contracts and stop at the first pass with no HIGH or
MEDIUM issue. Fix LOW issues without another pass. Collapse persistence stays
with the region state contract because permissions, local state, and rollback
must be checked together; it does not form another independent copy action.

## Evidence and open state

Rendering and complete source copy are implemented and accepted on
2026-10-20. SR-AC1 through SR-AC3 and RC-AC1 pass in the working tree at
`291248b023e` plus the source hashes in the
[implementation report](session-presentation-verification/rendering/SUMMARY.md).
The final owner selection passes 562 tests across 12 serial files, with zero
failures, errors, or skips. All four PTY settings pass. The
[handover](2026-10-20-session-rendering-implementation-handover.md) records
scope, recovery, and the separate work that remains.

The earlier five owner failures are repaired. Equal root IDs across source
sessions, root reentry, focused reveal, inherited body paging, and code-first
collapse eligibility also pass. Historical fallback causes, real providers,
clean-checkout verification, and earlier timer/paint gates remain unverified.
No concept changes or archive migration occur.

SPR-T2 and SPR-T2-COPY are complete. SPR-T1 remains in progress because
startup review is pending. Geometry has its own approved contracts and
pending implementation. This rendering acceptance does not close SPR-T6 or
the whole series.

## Review verification and maintenance, before implementation

Document checks pass on Linux with Python 3.11.13 and Textual 8.2.8:
23 relative file links, internal anchors, lifecycle fields, one requirement
owner per scope, one execution list, and `git diff --check`. Shared-skill
links pass `~/.agents/bin/agents-links check`.
The initial staged whitespace check failed on one trailing blank line in the
new presentation child. The corrected staged whitespace check passes.

Baseline and final runtime suites are skipped because this review changes
only specs and their tracking index. The presentation child records the
two-case unchanged-parser diagnostic. Mounted, PTY, and provider acceptance
do not run. The planned tests remain unwritten.

Skill and catalog writes are skipped under the spec-only edit boundary.
Project, feedback, user, and reference memory writes are skipped because no
lasting fact needs an owner outside source, specs, and recorded history.
No dependency, concept, production, or test file changes in this task.
