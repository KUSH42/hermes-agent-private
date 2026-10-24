# CHROME motion repair: shared policy accounting

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `a6afdd70d1f` plus the existing working-tree changes
**Concept owners:** [Motion](../docs/motion-concept.md), M-1/M-2/M-3 and drift D-2/D-9
**Addresses:** CMP-1
**Test file:** `tests/tui/test_motion_arbiter.py`

## Summary

Give shared CHROME channels explicit ownership so one caller cannot release
another caller's motion or deny its own already admitted work.

## Scope and owners

`hermes_cli/tui/services/motion.py` owns this contract. The
[follow-up index](2026-10-24-chrome-motion-policy-repair-spec.md) lists callers.
This draft proposes an M-2 amendment; it does not change the concept.
Legacy callers must retain their current behavior until explicitly migrated.

## CMP-1 — Separate admission, continuation, and release

### Problem

`MotionService.should_animate` (`services/motion.py:45–63`) checks the total
active-channel count even for an admitted caller. `register` and `unregister`
use a channel set (`:117` onward), so shared owners cannot release independently.
Nameplate registers SHIMMER and then queries that channel while active;
spinner and thinking also query it without registration. Motion D-2/D-9
records these mismatches.

### Fix

Make `MotionService` the sole owner of caller identity and channel lifetime.
The proposed contract distinguishes admission from continuation. An admitted
caller must not fail only because its own channel fills the budget. Releasing
one owner must retain the channel while another admitted owner uses it.
Release must be idempotent; stale releases must not release a replacement.
Reduced-motion denial must stop nonessential decoration while callers keep
required text visible. Preserve the existing channel and tier enums.

| Case | Required proposed outcome |
| --- | --- |
| New owner at exhausted budget | Deny admission without allocating work |
| Admitted owner fills its own budget slot | Permit continuation unless another policy condition denies it |
| One of two admitted owners releases a shared channel | Retain the other owner's registration |
| Owner repeats release or delivers stale release | Make no change to another owner |
| Reduced motion becomes active | Deny nonessential continuation and retain readable content |

CMP-O1 must settle the API and live budget-reduction arbitration before
approval. Do not implement caller-specific accounting to bypass that decision.

### Acceptance criteria

CMP-1-AC1: Through the approved public policy API, exercise every table row
with two synthetic owners and the minimum budget. Assert admission results,
owner/channel counts, and stale-release isolation. Record revision, Python
version, command, and outcomes in this document.

### Tests

- `test_cmp_admitted_owner_does_not_deny_itself` — preserves admitted liveness.
- `test_cmp_shared_channel_release_keeps_other_owner` — prevents lost ownership.
- `test_cmp_stale_release_cannot_release_replacement` — protects replacement work.
- `test_cmp_policy_denial_keeps_no_unowned_work` — prevents denied decoration.

## Implementation order

This child owns the shared policy task.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMP-T1 | CMP-1-AC1 | CMP-O1; concept approval; spec approval; implementation authority | Add approved ownership semantics and legacy compatibility. | blocked | Named tests pass and existing motion-arbiter behavior remains intact for unmigrated callers. | Resolve CMP-O1; then record baseline using `scripts/run_tests.sh tests/tui/test_motion_arbiter.py -q`. |

## Verification evidence

No runtime evidence exists.

| Criterion | Result | Revision/environment | Procedure | Observed result and next action |
| --- | --- | --- | --- | --- |
| CMP-1-AC1 | unverified | No implementation; not run | Policy ownership table | Source mismatch only; resolve CMP-O1 before implementation. |

## Rollout and recovery

No durable data changes. Keep legacy callers compatible; migrate only the
named CHROME owners. If compatibility fails, stop caller migration and
revert the shared change with its migrated callers together.

## Open decisions

CMP-O1: Approve the public API for owner identity, continuation, release,
and policy-change notification. Decide which admitted channels continue
when the user lowers the budget below the current count. Require deterministic
selection and a documented ESSENTIAL-tier rule. Recommend amending M-2 to
own those decisions; explicit concept-edit approval is required. The API
must preserve legacy callers and must not let a caller release another owner.

## Change control

Keep DRAFT until CMP-O1 and focused review resolve every issue. Approval
and implementation authority remain separate. Mark affected acceptance
unverified after behavior changes.
