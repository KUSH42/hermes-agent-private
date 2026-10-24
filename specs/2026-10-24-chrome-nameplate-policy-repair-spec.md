# CHROME motion repair: nameplate visibility and restart

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `a6afdd70d1f` plus the existing working-tree changes
**Concept owners:** [Motion](../docs/motion-concept.md), design voice, M-1/M-2/M-3/M-9 and drift D-9
**Addresses:** CMN-1
**Test files:** `tests/tui/test_nameplate.py`, `tests/tui/test_nameplate_thinking.py`

## Summary

Keep the hidden nameplate producer connected to its visible title while
restoring motion safely after policy denial.

## Scope and owners

`widgets/nameplate.py` owns frame preparation and lifecycle;
`widgets/renderers.py:TitledRule` owns visible consumption. Use
[CMP-1](2026-10-24-chrome-motion-accounting-repair-spec.md) for policy ownership.
Preserve production effects, colors, and geometry. No demo-only repair counts.

## CMN-1 — Resume through visible consumption and owned policy

### Problem

`AssistantNameplate.on_mount` registers SHIMMER (`nameplate.py:206–210`),
then active ticking queries the full budget again (`:554–564`). At budget
one, its own registration can deny continuation. The reduced-motion restart
path gates the intentionally hidden producer's region (`:255–273`), although
`TitledRule.on_mount` consumes its frames (`renderers.py:1046–1069`).

### Fix

Use CMP-1 admission/continuation/release and evaluate visibility through
mounted visible title consumers, not the hidden producer's zero-area region.
Retain the prepared-frame and production title-link owners; add no second
renderer or independent visibility cache. Stop decoration when policy denies
it or every consumer retires; preserve the static title. Re-admit when policy
permits and a visible consumer exists. A queued callback from a retired owner
must not update a replacement title. Resolve CMN-O1 before retaining idle beats.

| Case | Required outcome |
| --- | --- |
| Hidden producer, visible title, admitted owner | Advance production title without self-denial |
| Reduced motion on | Keep static readable title; release decorative work |
| Reduced motion off with visible title | Re-admit through CMP-1 and resume |
| All title consumers removed or hidden | Stop decorative work |
| One consumer removed while another remains | Retain valid ownership for the remaining consumer |

### Acceptance criteria

CMN-1-AC1: Mount the production hidden nameplate with two real title rules.
Set minimum budget, toggle reduced motion, hide/remove consumers, restore
one, and unmount. Assert the table, unchanged text, admitted ownership,
no stale replacement paint, and baseline owned resources. Record callbacks
and real title output with revision and environment. A real PTY at 80x24
and 160x48 verifies visible recovery and no stale title after resize.

### Tests

- `test_cmn_hidden_producer_resumes_visible_title` — fixes hidden-region denial.
- `test_cmn_minimum_budget_keeps_owned_title_motion` — prevents self-denial.
- `test_cmn_last_consumer_retirement_stops_motion` — prevents invisible work.

## Implementation order

This child owns nameplate execution.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMN-T1 | CMN-1-AC1 | CMP-T1; CMN-O1; approvals and implementation authority | Repair visible-consumer policy lifetime and restart. | blocked | Named tests, existing nameplate files, and real-PTY recovery pass. | Resolve idle-beat decision and record baseline. |

Use `scripts/run_tests.sh` with the two named files and
`tests/tui/test_motion_arbiter.py`, once before and after implementation.
Run changed tests individually between passes; follow bounded serial limits.

## Verification evidence

Runtime behavior remains unverified.

| Criterion | Result | Revision/environment | Procedure | Observed result and next action |
| --- | --- | --- | --- | --- |
| CMN-1-AC1 | unverified | Not run | Mounted consumer matrix and real PTY | Source finding only; resolve CMN-O1 and CMP-1. |

## Rollout and recovery

No durable data changes. Revert nameplate/title integration together if
visibility or title text regresses; preserve CMP legacy compatibility.

## Open decisions

CMN-O1: Motion design voice says Idle is still; production nameplate has
configured idle beats. Decide whether production suppresses those beats or
whether the concept explicitly permits them. The observational demo merely
reports this difference. Recommend suppression under the existing concept;
changing the concept needs explicit approval.

## Change control

Keep DRAFT until the shared accounting and idle-beat decisions resolve and
focused review finds zero issues. Approval does not authorize implementation.
