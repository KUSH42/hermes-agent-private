# Transcript history audit — Remediation index

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `850b2de741f61889aff3cc9de777c5c6d25e3704`
**Addresses:** All six findings in the [audit](../docs/reports/2026-10-18-transcript-history-audit.md).
**Concept owners:** See the owner map and linked specs.

## Scope and evidence

This index links requirements and execution owners. It adds no requirements
or second task list. The split separates visual repair, archive storage,
search, and model-context restoration. These scopes need independent review;
the storage migration also needs independent recovery.

Drafting authorizes no implementation or review loop. All new specs remain
DRAFT. Existing dirty code, tests, evidence, and specs remain intact.
Source locations refer to the inspected working tree above the source revision;
that revision alone cannot reproduce the dirty tree. Future runtime evidence
must record the commit and hashes of changed owner files.

The audit reports 76 passed and 16 benchmark cases deselected. This task does
not repeat those checks. Current terminal continuity, whole-process memory,
and large-session resume latency remain unverified. The earlier isolated
terminal evidence fails visual acceptance. Passing settled-state checks do
not close that failure.

## Finding and owner map

Each finding has one change owner. Existing visual requirements stay in TVV.

| Finding | Severity | Requirement and execution owner |
| --- | --- | --- |
| Blank code frames and failed live-edge restoration | HIGH | [TVV-3 and TVV-T5](2026-10-18-transcript-visibility-viewport-spec.md#implementation-order), with [TVV continuation dependencies](2026-10-18-tvv-remaining-issues-index.md#implementation-order-and-dependencies); [TVF-AC1/AC2](2026-10-18-tvv-pinned-follow-spec.md#acceptance-criteria) cover the delayed blank-frame and final pinned-gap cases |
| Archive query work grows with total history | HIGH | [THQ-1](2026-10-18-transcript-query-scaling-spec.md#thq-1--index-selected-order-and-maintain-extents) |
| Resume decodes all model messages before browsing | MEDIUM | [THR-1](2026-10-18-transcript-resume-readiness-spec.md#thr-1--separate-browse-readiness-from-context-readiness) |
| Unloading removes matches | MEDIUM | [THS-1](2026-10-18-transcript-history-search-spec.md#ths-1--search-the-session-archive-with-bounded-pages) |
| All-session mode stays loading | MEDIUM | [THS-2](2026-10-18-transcript-history-search-spec.md#ths-2--remove-the-unavailable-all-session-mode) |
| Formatted matches jump to wrong source bytes | MEDIUM | [THS-3](2026-10-18-transcript-history-search-spec.md#ths-3--map-match-positions-through-the-canonical-source-map) |

The [streaming concept I-1](../docs/streaming-concept.md#i-1--single-chokepoint)
owns archive and preview writers. The [tool concept UX guarantees 4 and 8](../docs/concept.md#ux-guarantees-the-contract-these-intents-create)
own focused-block reflow and live-tool placement. [Output history B](../docs/output-history-b.md#owners-and-behavior)
owns reservations and source maps. [Output history C](../docs/output-history-c.md#contract-owners)
owns archive queries, locators, lineage, and session transitions.

No PHASE, KIND, or DENSITY value changes. The new specs recommend reference
amendments under existing approval rules. This task changes no concept.

## Implementation order

Use execution tables in the linked owners for state and evidence.

1. Complete the existing TVV continuation dependencies and parent visual
   acceptance. Preserve the failed isolated traces as before-fix evidence.
   No capacity reduction or more aggressive eviction belongs to these drafts.
2. Implement THQ after visual acceptance passes. Establish indexed queries
   and migration recovery, then repeat the existing visual checks.
3. Implement THS on THQ's bounded query interface. Keep search independent
   of mounted views, map source positions, and remove unavailable mode entry.
4. Implement THR after the query path passes. Measure browse readiness and
   context restoration separately. Preserve complete model replay semantics.

Review can proceed before these execution dependencies pass. A failed visual
check blocks downstream runtime rollout; it does not block drafting or review.
Search and resume each rerun the relevant parent TVV acceptance procedure.
Neither owns a replacement frame contract or a new integration matrix.

## Draft checks and remaining work

Check local links, required headers, unique criterion/task definitions,
criterion evidence coverage, finding coverage, and whitespace before commit.
Runtime baseline, focused tests, final tests, benchmarks, and terminal checks
are excluded because this task changes documentation only. Runtime acceptance
stays with each owner; document checks cannot approve a DRAFT spec.

Skill changelog and memory updates are skipped. This task adds no runtime
API, diagnosis, external constraint, or fact absent from source and Git history.
The tracked specs preserve the proposed decisions and evidence gaps.

Draft verification at `2026-10-18T16:26:29Z` checks four DRAFT documents,
12 unique acceptance criteria with unverified evidence rows, execution task
IDs, six finding-to-owner mappings, and local link targets. The check finds
one proposed verification filename without a matching existing test file;
it is corrected to `tests/tui/test_transcript_copy.py`. Final checks cover
all named existing test paths and whitespace. No runtime result is inferred.
