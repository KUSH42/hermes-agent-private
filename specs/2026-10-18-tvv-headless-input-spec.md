# TVV — Headless input delivery

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `aa8729036042e98e1467e42e46134a8dfe226887`
**Concept owners:** `docs/output-history-c.md`, Contract owners; `docs/output-history-b.md`, Owners and behavior.
**Addresses:** TVI-1; continuation of TVV-3
**Test files:** `tests/tui/test_transcript_frame_continuity.py`.
**Estimated tests:** 4 strengthened overflow cases: 2 sizes × 2 effect settings

## Summary

Make the overflow scenario prove that PageUp and End reach the output pane.
Separate input delivery from follow recovery and response finalization.

## Scope and owners

TVI owns the overflow fixture correction under parent TVV-T4. It changes no
key binding or runtime follow rule. Output history C owns End returning to
the live tail. [SL-1](2026-10-10-output-pane-scroll-lock-spec.md), amended by
[SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md), owns follow state.
SRJ-2 keeps the separate Space-resume investigation. The
[parent TVV-3 criteria](2026-10-18-transcript-visibility-viewport-spec.md#acceptance-criteria-2)
own overall headless and pseudo-terminal acceptance. No concept change is needed.

## TVI-1 — Prove keyboard delivery before judging recovery

### Problem

`test_transcript_frame_continuity.py:234–241` hovers the pane, posts a wheel
message, and sends PageUp and End without establishing keyboard focus.
The [approval report](tvv-verification/approval-followup/SUMMARY.md#trace-review-and-dispositions)
finds every overflow trace anchored after attempted End. Hover is not proof
of keyboard focus. The focused terminal replay rejoins; these observations
do not prove a runtime End defect.

### Fix

Change only the overflow scenario and its assertions after authorization.
Use the existing ready app and real archive store from `mounted`.

1. Wait for existing startup readiness before setting pane focus. Focus
   OutputPanel without scrolling; record focus identity and scroll position.
2. Record separate wheel, PageUp, append, End, and finalization phases.
   Record each key's focused receiver and pane action entry using test-only
   wrappers that delegate unchanged. Send keys through `Pilot.press`.
3. Require wheel movement to leave the live bottom. Before PageUp and End,
   assert OutputPanel focus again. Assert PageUp reaches its pane action and
   moves upward while preserving ANCHORED on overflowing content.
4. Append `print(120)` through the existing app entry point. Record the
   reader's source anchor and verify parent anchored-growth behavior.
5. Send End once. Observe its pane action before waiting for reconciliation.
   Require PINNED, controller `at_live_edge`, and `scroll_y == max_scroll_y`
   at completed recovery. Keep recording through flush and finalization.
   Do not call `return_to_live` directly to rescue the keyboard case.
6. Keep the existing 12-second scenario bound. On failure, record the phase,
   focus, action delivery, source retention, and recovery state. Retain partial
   traces. Do not repeat keys or rerun the suite to hide a failed delivery.

| Observation | Disposition |
| --- | --- |
| Focus or expected action entry is absent | Input-delivery failure; no runtime End conclusion |
| End action enters but recovery does not complete | Runtime recovery finding with first bad frame and owner |
| Recovery succeeds but finalization regresses | Finalization finding; preserve successful delivery evidence |
| End and finalization preserve the live edge | Overflow scenario passes; Space behavior remains outside scope |

### Acceptance criteria

- **TVI-AC1:** In all four overflow settings, send PageUp and End through
  Pilot with focus proven before each key. Action-entry records must match
  the key order. PageUp must move the overflowing pane upward. Missing
  delivery or unchanged PageUp position fails this criterion.
- **TVI-AC2:** After appending below the anchored reader, send End and observe
  completed recovery and finalization. The pane reaches PINNED at the true
  live maximum, retains source bytes, and satisfies parent frame criteria.
  A recovery timeout, blank eligible row, or final anchored state fails.
- **TVI-AC3:** Repeat overflow with real keyboard bytes in the existing
  Textual pseudo-terminal harness under parent TVV-3-AC2. Record focus,
  readiness, action delivery, terminal bytes, and cleanup. Compare with the
  headless trace; missing terminal evidence remains unverified.

## Tests

Strengthen `test_investigation_flows_retain_painted_frame_traces[overflow]`
across its existing settings; the docstring must state why key delivery
matters. Run the matrix selection through `scripts/run_tests.sh` with
`-k overflow`; use an exact collected node ID for each changed case between
baseline and final scoped checks. No new framework is required.

## Implementation order

This table owns the fixture correction; parent TVV-T4 consumes the result.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TVI-T1 | TVI-AC1 | Review and implementation authorization | Establish focus and record actual key delivery | pending | Four settings prove PageUp/End action entry | Existing delivery is unverified |
| TVI-T2 | TVI-AC2 | TVI-T1 | Assert recovery and finalization separately | pending | True live maximum and continuous eligible rows | Classify any runtime failure before proposing a fix |
| TVI-T3 | TVI-AC3 | TVI-T2 | Replay real keyboard delivery | pending | Headless/terminal comparison with retained bytes | Follow parent terminal procedure |

## Verification evidence

These strengthened checks have not run.

| Criterion | Result | Tested revision/worktree | Environment | Command or procedure and evidence target | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- |
| TVI-AC1 | unverified | Not run | Not recorded; TVP manifest required | Overflow matrix; `tvv-verification/remaining/input/` | Draft only |
| TVI-AC2 | unverified | Not run | Not recorded; TVP manifest required | Same trace through finalization | Existing assertion set does not prove delivery |
| TVI-AC3 | unverified | Not run | Not recorded; TVP manifest required | Parent terminal procedure with delivery recording | Existing terminal success lacks this renewed comparison |

## Open decisions

No runtime End cause is established. If delivery succeeds but recovery fails,
record and review its exact runtime repair before changing production code.
This draft approves no follow-state changes.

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
