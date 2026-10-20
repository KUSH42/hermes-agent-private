# Session presentation repair index

**Status:** DRAFT
**Implementation:** partial
**Acceptance:** partial
**Date:** 2026-10-20
**Branch base:** `dev`
**Source revision:** `eff10328413`
**Concept owners:** Listed in each child.
**Addresses:** Resumed rendering, misplaced controls, scrolling, saved size
hints, and startup stalls reported on 2026-10-20.

## Scope

This index owns links, dependencies, execution order, and diagnostic evidence.
The children own all proposed behavior and acceptance criteria. The user authorizes
rendering implementation and continuation on 2026-10-20. Review and
implementation remain separate actions. Startup review remains pending.

Three children separate presentation, geometry storage, and external-service
readiness. Each can be reviewed and recovered separately. Geometry depends
on the rendering contract because a wrong panel tree gives wrong size hints.
Startup diagnosis can proceed independently.

| Child | Owns | Estimated functional cases |
| --- | --- | --- |
| [Resumed rendering](2026-10-20-session-rendering-spec.md) | Presentation and reasoning-copy children; shared review count and integration | 32 |
| [Saved geometry and scrolling](2026-10-20-transcript-geometry-spec.md) | Reusable size hints; range estimates; stable source anchors and scrollbar movement | 45 |
| [Startup readiness](2026-10-20-startup-readiness-spec.md) | MCP discovery after local presentation; progress, first-turn gating, failure, and shutdown | 16 |

## Existing owners and dependencies

The [remediation index](2026-10-18-transcript-history-remediation-index.md)
continues to own its earlier work. This index does not copy its tasks.

| Existing owner | Boundary |
| --- | --- |
| [Query scaling](2026-10-18-transcript-query-scaling-spec.md) | Selected-order index, archive preparation, policy limits, and navigation performance gates |
| [Viewport visibility](2026-10-18-transcript-visibility-viewport-spec.md) | View replacement and source-anchor continuity; new geometry checks extend coverage without replacing its acceptance |
| [Paint checkpoints](2026-10-20-transcript-paint-checkpoints-spec.md) | Frame continuity and outstanding timer/paint evidence; no gate is relaxed here |
| [Resume readiness](2026-10-18-transcript-resume-readiness-spec.md) | Separate archive browsing from complete model-context restoration; remains DRAFT |
| [Launch selection](2026-10-17-startup-launch-selection-spec.md) | Whole-launch attribution and performance selection; the MCP fix cannot close that owner's readiness or improvement gate |
| [Resume storage repair](2026-10-20-resume-storage-repair-plan.md) | Completed preparation-order fix; its checks do not establish presentation correctness |

## Diagnostic evidence

The three supplied screenshots show repeated reasoning continuation labels,
plain-text fallback, inconsistent controls, and one correctly framed final
reasoning panel. The screenshots establish visible faults. They do not prove
source loss or identify a scroll race.

Read-only archive inspection finds 23 reasoning roots, 342 prose entries,
eight code entries, and no missing parent identities in the reported session.
Of the prose entries, 317 use the reasoning channel and 12 record formatting
fallback. The archive has two captures. These counts identify a replay case;
they do not authorize rewriting saved projections or model messages.

The local startup log records plugin discovery completion at
`2026-10-20T12:37:01.184Z`, Firecrawl MCP retry warnings at
`12:37:21.184Z` and `12:37:41.668Z`, discovery completion at
`12:38:01.336Z`, and the TTE mount wait at `12:38:03.849Z`.
The log's local UTC+02:00 timestamps are converted to UTC here. The 60.152 s
discovery interval precedes Textual startup. Source inspection places
discovery synchronously in public dispatch. A controlled PTY reproduction
must still prove this cause and the repair without using the real service.

### Checks before the user requests specs

The unchanged runtime passes 92 tests across `test_transcript_replay.py`,
`test_transcript_capture.py`, and `test_transcript_window.py`. Separate startup
checks pass 59 tests across `test_startup_plugin_gating.py` and
`test_startup_prelaunch.py`. Both selections have zero skips and failures.

A temporary three-case regression uses 300 entries with reasoning root 1
outside the latest page. Both terminal-size cases find zero reasoning panels.
The unchanged-page case records scroll position changing from 325 to 308.
These checks fail before the prototype changes. The root failure and scroll
change need separate fixes; common causation is unverified.

Raw local evidence lives under
`specs/transcript-paint-checkpoints-verification/` in `rendering-baseline/`,
`startup-rendering-baseline/`, and `rendering-regression-before/`. Each run
records commands, source hashes, limits, results, and XML. The runner verifies
CPUQuota=200%, MemoryMax=6G, MemorySwapMax=0, Nice=15, and idle I/O before
serial files. The default 30-second test timeout remains unchanged.
The first wrapper attempts fail before pytest: `.venv` is absent, and scope
units reject `Nice=`. The successful wrapper uses `venv/bin/python`,
`nice -n 15`, and `ionice -c 3` within the limited scope.

The incomplete runtime prototype and temporary test are removed after the
user selects spec-first work. No production repair or passing acceptance
follows from these diagnostics. Existing timer, test, skill, runner, and SVG
working changes remain outside this series.

## Implementation order

This table is the only execution list for the three children. Every task
starts after its child's approval and explicit implementation authorization.

| Task ID | Criterion owner | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPR-T1 | All child open-decision sections | None | Review the child contracts and integration boundaries | in-progress | Resolve behavior and ownership; keep unrun acceptance unverified | Rendering index and both resulting children APPROVED after pass 6 on 2026-10-20. Geometry index and both children APPROVED after pass 13 on 2026-10-20. Each review record owns its pass counts. Startup review remains pending. |
| SPR-T2 | Rendering presentation SR-AC1 through SR-AC3 | SPR-T1 rendering review | Repair replay grouping, controls, and fallback presentation | complete | Named mounted and PTY checks pass across captures and pages | Final selection: 562 passed across 12 serial files, zero failures, errors, or skips; matching source hashes and zero memory events. All four renewed PTY settings pass. Equal-ID source identity, focused reveal, inherited body paging, and code-first controls pass. See [verified report](session-presentation-verification/rendering/SUMMARY.md) and [handover](2026-10-20-session-rendering-implementation-handover.md). |
| SPR-T2-COPY | Rendering copy RC-AC1 | SPR-T2 | Connect complete reasoning-source copy and frozen export through the existing snapshot owner | complete | Root-only and descendant-only actions copy exact selected source bytes; cutoffs and failure rules hold | Exact-byte snapshots, complete fences and unloaded fragments, frozen cutoffs and export, source-session separation, capacity, and cancellation pass in the final selection and four PTY settings. Evidence: [verified report](session-presentation-verification/rendering/SUMMARY.md). |
| SPR-T3 | Geometry TG-AC1 | SPR-T2 | Implement the hints child's items, as the geometry index's Children table lists them | complete | TG-AC1 passes: stale inputs miss; caps and the error table hold | All 22 geometry cases pass. Renewed owner selection: 288 passed, two unchanged baseline failures, zero errors or skips; matching hashes and zero memory events. See the [report](session-presentation-verification/geometry/SUMMARY.md). Spacers retain existing estimates at this stopping point; their separate acceptance and recovery checks remain unverified. |
| SPR-T4 | Geometry TG-AC2 through TG-AC4 | SPR-T3 | Add the slot table and its preparation worker; apply estimates to spacers, `_spacer_target`, and scrollbar drag | pending | Before TG-2 code, on the baseline revision: the TG-AC3 causal reproduction, which can stop this task, and the TG-AC4 gap baseline. Then TG-AC2 through TG-AC4 pass: unmounted exact hits avoid body reads; every eligible painted frame keeps its source | Preserve earlier viewport and paint gates |
| SPR-T5 | Startup SU-AC1 through SU-AC3 | SPR-T1 | Move network discovery off local launch; gate first turn once | pending | Held MCP fixture leaves local UI usable; no early provider call or lost prompt | Independently reviewable; do not wait for geometry |
| SPR-T6 | All child criteria | SPR-T2, SPR-T2-COPY, SPR-T4, SPR-T5 | Verify integration and record handover | pending | Resume, resize, scrolling, pending discovery, and failure checks pass with explicit exclusions | Renew evidence affected by later changes |

## Integration and acceptance

Rendering and persisted-hint acceptance pass; range geometry and startup
remain unverified. The
final series integration check uses
a synthetic saved session with long reasoning, mixed prose and code, fallback
segments, and an MCP server held pending. Browse and resize before discovery
settles; move between old and new transcript pages; then submit one prompt.
Verify the child's source, geometry, readiness, and cancellation criteria
together. Use Textual and a real PTY; no provider request is required for the
synthetic check. Real-provider behavior stays explicitly unverified until run.

## Open decisions

Child documents state the recommended behavior. Existing DRAFT concept
clauses and resume-readiness proposals retain their status. A missing concept
does not block review; conflicting ownership or unresolved behavior does.
No concept amendment, production change, or data migration is authorized by
this index.

## Drafting verification

The four new documents have the required DRAFT, not-started, and unverified
headers. All 20 relative file/anchor links pass the local checker.
`git diff --check` and `agents-links check` pass. The canonical TUI skill
records the outside-page-root fixture and unchanged-scroll checks. Project,
feedback, user, and reference memory updates are skipped because this task
adds no fact absent from the source, specs, evidence, or recorded history.

The retained changes are documentation only. No final runtime suite or PTY
acceptance runs after the user selects drafting; there is no retained runtime
change to verify. The whole repository suite is also excluded under the
project's targeted TUI test rule. The earlier baseline and diagnostic
failures remain recorded above. No approval or production readiness follows
from document checks.

## Rendering continuation verification, 2026-10-20

SPR-T2 and SPR-T2-COPY pass their child criteria. The
[verified report](session-presentation-verification/rendering/SUMMARY.md)
records the baseline, intermediate failures, corrected paging diagnostic,
final owner selection, four-setting terminal matrix, and exclusions.
The earlier drafting-only record above remains historical evidence.
At the rendering stopping point, geometry, startup, SPR-T6, earlier paint
gates, clean-checkout verification, real providers, and historical fallback
causes remain unverified. The geometry continuation below updates that scope.

## Geometry continuation, 2026-10-20

The user authorizes SPR-T3 continuation and reads beyond 25 files for geometry
implementation and verification. The approved hints child owns TG-AC1.
The start tree is `7f5064a7277`; prior rendering and timer repairs are committed.
The baseline runs six owner files serially through the canonical test wrapper.
The runner verifies CPUQuota=100%, MemoryMax=2G, MemorySwapMax=0, Nice=15,
and idle I/O before starting tests. Existing untracked evidence stays local.
SPR-T4's causal reproduction and gap baseline must precede its production code.
The baseline records 265 passed and two failed, with zero skips; both failures
also fail individually. The first final selection stops at a new immediate
close-ledger assertion. The corrected test waits for the existing hint writer,
as the pending-worker contract requires. Its isolated check and the held-write
check pass. The user authorizes a third owner selection under WR-009 on
2026-10-20. That selection passes all 22 geometry cases and records 288 passed,
two unchanged baseline failures, and zero errors or skips. Source hashes match;
memory events stay zero. SPR-T3 is complete with TG-AC1 passed. The
[report](session-presentation-verification/geometry/SUMMARY.md) preserves
earlier results and exclusions. SPR-T4 is the next approved scope; its causal
reproduction and three-run gap baseline remain unrun. Startup, SPR-T6,
earlier paint gates, providers, clean-checkout checks, fallback causes, the
SPR-T3 spacer-state check, and recovery procedures remain unverified.
