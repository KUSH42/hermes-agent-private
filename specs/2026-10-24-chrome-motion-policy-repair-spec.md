# CHROME motion policy repair: follow-up index

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `a6afdd70d1f` plus the existing working-tree changes
**Concept owners:** [Motion](../docs/motion-concept.md), design voice, CHROME owners, M-1 through M-3, and M-9

## Summary

Repair production policy failures exposed by the observational CHROME demo.
The user requests this follow-up draft on 2026-10-24. Drafting authorizes no
production code, tests, concept edits, or review loop for these follow-ups.
The demo can be approved independently under its observational contract.

## Scope and split

Shared accounting and three caller groups need independent review. This
index owns discovery and order; the children own requirements and evidence.
Spinner and status share one child with separate issue sections. Nameplate
and thinking have distinct visibility and activation lifecycles.

| Child | Scope | Dependency |
| --- | --- | --- |
| [Shared accounting](2026-10-24-chrome-motion-accounting-repair-spec.md) | CMP-1; admission, ownership, continuation, and release | User approval of the proposed M-2 amendment before concept edits |
| [Spinner and status](2026-10-24-chrome-spinner-status-policy-repair-spec.md) | CMS-1/CMS-2; frame gating and static status | CMP-1 contract approved |
| [Nameplate](2026-10-24-chrome-nameplate-policy-repair-spec.md) | CMN-1; hidden producer visibility, restart, self-denial | CMP-1 contract approved |
| [Thinking](2026-10-24-chrome-thinking-policy-repair-spec.md) | CMT-1; explicit modes, fallback, and retained work | CMP-1 contract approved |

The [demo index](2026-10-24-chrome-motion-demo-spec.md) retains observational
acceptance. The [host child](2026-10-24-chrome-motion-demo-host-spec.md)
retains its isolated fixture and report. The
[thinking demo child](2026-10-24-thinking-motion-demo-spec.md) retains its
host replacement contract. Production repairs must not silently change
those approved contracts; follow their change-control rules separately.

## Shared owners and exclusions

`MotionService` owns accounting through CMP-1. Callers must not add local
budgets, channel sets, or independent environment checks. Existing M-1,
M-3, and M-9 remain owners of reduced motion, scheduling, and geometry.
Banners, overlays, tool blocks, gateway, Ink, STREAM capture, new skins,
and motion-algorithm tuning remain outside this follow-up.

## Implementation order

Resolve CMP-O1 and CMN-O1; review the shared contract and integration before
approving dependent children. Explicit implementation authority is separate.
Implement CMP-T1 first, then each caller child's tasks. Run the combined
caller regression set after the last caller change. Each child owns its
execution and evidence table; this index duplicates no task list.

## Open findings and evidence

CMP-O1 needs an approved public ownership/continuation API and a concept
amendment. CMN-O1 needs an idle-beat design decision. All headers remain
DRAFT. No runtime tests, terminal checks, or production readiness claims
exist. Source findings come from demo review pass 1 and bounded source
inspection on 2026-10-24; they are source evidence, not reproduced runtime
failures. The existing dirty motion concept and production files remain
outside this drafting task.
