# TVV — Context-loss trigger diagnosis

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `aa8729036042e98e1467e42e46134a8dfe226887`
**Concept owners:** `docs/streaming-concept.md`, I-1; `docs/output-history-b.md`, Owners and behavior; `docs/concept.md`, UX guarantee 8; `docs/motion-concept.md`, M-3 (DRAFT).
**Addresses:** TVC-1; continuation of TVV-3
**Test files:** `tests/tui/test_transcript_frame_continuity.py`; proposed diagnostic probe under `specs/tvv-verification/remaining/context/`.
**Estimated tests:** 5 scoped cases: 4 unforced paging settings and 1 forced mount control

## Summary

Find the natural task or callback boundary that loses Textual app context.
Preserve the existing mount-boundary protection. A forced empty-context test
proves that protection, not the original trigger.

## Scope and owners

TVC owns diagnosis for parent TVV-T4. It does not prescribe another runtime
context wrapper. The [parent context clause](2026-10-18-transcript-visibility-viewport-spec.md#context-hardening-proposal)
owns the existing mount protection and forced control.
[TVV-3](2026-10-18-transcript-visibility-viewport-spec.md#tvv-3--classify-remaining-disappearance-and-layout-reports)
owns recording and disposition. No new concept or vocabulary is required.

## TVC-1 — Trace the first loss of app context

### Problem

`transcript/window.py:326` now enters `parent.app._context()` around mounting.
`services/transcript.py:554–569` also enters app context for `_post` delivery.
`transcript/presentation.py:209–222` schedules receipt retries from the writer
thread. That callback is a lead, not an established cause.
The [diagnostic report](tvv-verification/diagnostic-followup/SUMMARY.md#confirmed-context-boundary-and-remaining-unknown)
contains two unforced successes and a forced mount-only failure. The rejected
whole-scenario empty-context control fails in the driver and is not a valid
archive-mount reproduction.

### Required procedure

Instrument the existing test harness and a separate diagnostic probe after
execution authorization. Do not patch production scheduling or clear context
in the unforced runs.

1. Run the paging flow at the sizes and effect settings owned by TVV-3.
   Observe context before and after service delivery, presentation retry,
   controller scheduling, task entry, mount registration, and composition.
2. Record `active_app` presence and equality to the attached parent's app,
   thread identity, task identity, scheduling parent, session/generation,
   attachment, and monotonic event order. Record no user source content.
   Use narrow wrappers around named boundaries; do not scan the object graph.
3. Distinguish absent entry context repaired by `_mount_ordered` from absent
   composition context after that guard. Neither observation alone proves
   the historical failure used that path. Record the first observed boundary
   and the task's scheduling origin when available.
4. Repeat the existing forced mount-only control separately, labelled forced.
   Keep the context reset confined to the mount task. Preserve driver context.
5. If an unforced run fails, reduce it to the same real callback path and
   record a deterministic reproducer. Draft an exact runtime repair and
   regression assertion here before review and implementation authorization.
   If all unforced runs succeed, report non-reproduction and keep the original
   trigger open. Do not remove the existing guard to manufacture a failure.

| Observation | Disposition |
| --- | --- |
| Unforced composition loses context | Candidate natural reproduction; trace scheduling origin and reduce it |
| Mount entry lacks context but composition retains the correct app | Guard works for that caller; historical trigger remains unproven |
| Only forced control reproduces missing input context | Boundary protection verified; natural trigger unresolved |
| Driver fails before archive mounting | Invalid archive reproduction; retain failure separately |

### Acceptance criteria

- **TVC-AC1:** Retain all four unforced paging settings with exact invocation,
  runtime/harness identity, and ordered boundary events. Record whether any
  mount or composition loses context. Missing boundary data fails diagnosis
  coverage; a successful run does not close the trigger.
- **TVC-AC2:** Run the forced mount control through real archive admission.
  Controls compose with the attached app and owned charges release on close,
  as required by the parent clause. Keep forced and unforced results separate.
- **TVC-AC3:** Close the original-trigger investigation only when an unforced
  trace establishes its first loss boundary and a deterministic reduction
  follows the same callback path. Otherwise leave this criterion unverified
  and name the next probe. A different context fault needs a separate finding.

## Tests and verification procedure

Extend diagnostics around
`test_investigation_flows_retain_painted_frame_traces` with `-k paging` for
TVC-AC1. Preserve
`test_archive_mount_retains_app_context_during_effect_projection` for TVC-AC2.
A new regression name and exact assertion depend on TVC-AC3's observed cause;
that runtime repair remains outside this diagnostic draft.

## Implementation order

This table owns context diagnosis; it feeds parent TVV-T4.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TVC-T1 | TVC-AC1 | Review and execution authorization | Add narrow diagnostic boundary recording and run unforced matrix | pending | Four retained dispositions with task origins | No natural trigger established |
| TVC-T2 | TVC-AC2 | TVC-T1 | Run separate forced control | pending | Controls compose and owned charges release | Existing control is passing evidence only for existing protection |
| TVC-T3 | TVC-AC3 | TVC-T1 | Reduce an observed natural failure and propose repair | blocked | Same-path unforced reproduction identifies first loss | Need an observed natural failure; otherwise retain non-reproduction |

## Verification evidence

Proposed diagnostics have no new execution evidence.

| Criterion | Result | Tested revision/worktree | Environment | Command or procedure and evidence target | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- |
| TVC-AC1 | unverified | Not run | Not recorded; TVP manifest required | Paging matrix; `tvv-verification/remaining/context/` | Draft only |
| TVC-AC2 | unverified | Not run | Not recorded; TVP manifest required | Existing forced test with new run manifest | No renewed control run |
| TVC-AC3 | unverified | Not run | Not recorded; TVP manifest required | Same-path reproduction and cause report | Natural trigger unknown |

## Open decisions

The natural scheduling path and any additional runtime repair remain unknown.
Do not approve a runtime repair until TVC-AC3 supplies the cause and named
regression. Non-reproduction is a valid diagnostic result, not issue closure.

## Rollout and recovery

This draft authorizes no implementation, deployment, or durable-data change.
Use synthetic sessions and separate evidence directories during authorized
execution. Preserve prior evidence. Revert only the task's patch if its checks
fail; do not alter unrelated working-tree changes or delete archive sources.

## Change control

Review and explicit implementation authorization precede execution. Follow
[the spec template](../docs/spec-template.md#change-control). A runtime cause
found during diagnosis requires a concrete repair proposal, named failing
assertions, and review before runtime edits. No review loop runs for drafting.
