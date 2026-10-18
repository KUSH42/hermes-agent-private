# TVV — Resize diagnosis and repair gate

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `aa8729036042e98e1467e42e46134a8dfe226887`
**Concept owners:** `docs/output-history-b.md`, Owners and behavior; `docs/output-history-c.md`, Contract owners; `docs/concept.md`, UX guarantees 4 and 8; `docs/motion-concept.md`, M-3 and M-6 (DRAFT).
**Addresses:** TVR-1; continuation of TVV-3
**Test files:** `tests/tui/test_transcript_frame_continuity.py`; existing terminal probe.
**Estimated tests:** 4 strengthened paging cases; 8 resize-state checks across 2 states × 2 starting sizes × 2 effect settings

## Summary

Correct the resize scenario's state setup and identify the first frame that
loses a source row. Specify a runtime repair only after the trace proves its
cause. The runtime cause and repair remain unresolved.

## Scope and owners

TVR owns resize diagnosis under parent TVV-T4. It owns no new follow-state
transition. [SL-1](2026-10-10-output-pane-scroll-lock-spec.md) and
[SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md) keep follow ownership.
The [parent TVV-2](2026-10-18-transcript-visibility-viewport-spec.md#tvv-2--resolve-source-boundaries-to-the-correct-reading-row)
owns source matching and compensated geometry. TVF owns pinned follow repair;
TVR cites TVF when a resize failure reaches that same mechanism.
No new concept is required; do not amend shared contracts during diagnosis.

## TVR-1 — Diagnose resize with proven reader state

### Problem

`test_transcript_frame_continuity.py:242–257` calls controller navigation,
then labels the next resize `resize-pinned` without proving PINNED.
`services/transcript.py:507–520` provides `return_to_live`, which sets the
service/controller live-tail request and pinned state.
The [approval report](tvv-verification/approval-followup/SUMMARY.md#trace-review-and-dispositions)
finds every purported pinned resize still anchored. Prior 80×24 effects-on
frames 76–77 also omit code during anchored resize. Retained sources are exact.
`widgets/output_panel.py:764–786` resolves layout, captures the archive anchor,
and schedules reconciliation. The trace does not establish which operation
causes the blank frame; capture timing and geometry ordering are leads only.

### Required fixture correction and diagnosis

After authorization, change only the fixture and diagnostic recording first.

1. Complete the paging and collapse/expand phases, recording intentional
   hidden content separately. Call `TranscriptService.return_to_live`, await
   completed navigation, and assert PINNED, controller live edge, and live
   maximum before the first resize. Do not manually assign follow state.
2. For each TVV-3 starting size/effect setting, resize to the existing 100×32
   target while pinned. Record the actual state before and after each paint.
3. Move upward through the existing user-scroll entry point. Assert ANCHORED,
   then capture an exact mapped source row in the pane's interior before
   resizing to the existing 90×28 target. Store source identity, byte offset,
   entry/revision, viewport row, body width, and user-scroll counter.
4. Record resize delivery, layout resolution, anchor capture, reconciliation,
   page selection, batch measurement, source-map resolution, and compensation
   in monotonic order. Record both old and new geometry, spacers, and controls.
   Keep every-paint sampling active; add no unforced delay or production timer.
5. Identify the first bad frame and compare it with the last valid source-map
   result and geometry event. Classify it using parent TVV-3 categories.
   Preserve full invocation and runtime/harness manifests for both traces.
6. If the failure reproduces, add an exact owner, bounded runtime change,
   behavior table, failing named regression, and recovery check to this spec.
   Review that amendment before runtime edits. If the failure does not
   reproduce, preserve the prior failure and mark the cause unconfirmed.

| Proven state and event | Expected observation |
| --- | --- |
| Pinned resize | Preserve PINNED and evaluate completed pinned geometry under TVF |
| Anchored resize without new user movement | Retain captured source content at the captured viewport row, subject to physical viewport bounds |
| User movement after capture | Apply the existing parent counter-delta rule; record the admitted movement |
| Captured row cannot fit the new viewport | Record the constraint and existing clamped fallback; do not label it a proven drift repair |
| No natural reproduction | Diagnosis report remains open; no invented runtime fix |

### Acceptance criteria

- **TVR-AC1:** In all eight state/size/effect combinations, record the actual
  pre-resize state and first subsequent paint. Both resize phases must prove
  their state before resize delivery. Any mislabeled state fails the fixture.
- **TVR-AC2:** For the anchored cases, select a mapped row that fits at the same
  viewport row at both geometries. With no new user movement, every paint
  after resize retains that source row and row position. Record pinned cases
  against TVF-AC1/AC2 instead of duplicating their contract. Retain each first
  bad frame and source/geometry event chain; missing trace data fails diagnosis.
- **TVR-AC3:** Close resize cause/repair only after a natural failure has an
  exact bounded repair, reviewed regression, and passing before/after evidence.
  Compare actual terminal resize bytes/frames with headless evidence under
  parent TVV-3-AC2. If cause, repair, or terminal evidence is absent, this
  criterion remains unverified and parent visual acceptance remains open.

## Tests

Strengthen `test_investigation_flows_retain_painted_frame_traces[paging]`
with separate pinned and anchored phase assertions across existing settings.
These are eight state observations across four scenario cases. A dedicated
runtime regression name depends on the observed cause and must be added
before runtime repair. Use exact collected test node IDs between baseline
and final checks; parent TVV-T5 owns integration and terminal acceptance.

## Implementation order

This table owns resize diagnosis and the repair gate, not a guessed repair.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TVR-T1 | TVR-AC1 | Review and implementation authorization | Correct service navigation and state assertions | pending | Both actual states proven across four settings | Current pinned phase is mislabeled |
| TVR-T2 | TVR-AC2 | TVR-T1; TVP manifest for the new run | Record every-paint source/geometry chain | pending | Trace identifies first failure or explicit non-reproduction | Cause unknown |
| TVR-T3 | TVR-AC3 | TVR-T2; reviewed repair amendment and authorization | Implement only the diagnosed repair and renew terminal evidence | blocked | Failing-before/passing-after evidence and terminal comparison | Exact runtime repair is not defined |

## Verification evidence

No corrected resize scenario or runtime repair runs during drafting.

| Criterion | Result | Tested revision/worktree | Environment | Command or procedure and evidence target | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- |
| TVR-AC1 | unverified | Not run | Not recorded; TVP manifest required | Paging matrix; `tvv-verification/remaining/resize/` | Draft only |
| TVR-AC2 | unverified | Not run | Not recorded; TVP manifest required | Ordered anchor/layout events and painted rows | Existing prior blank frames remain unresolved |
| TVR-AC3 | unverified | Not run | Not recorded; TVP manifest required | Reviewed repair, regression, and parent terminal procedure | Cause and repair absent; runtime task blocked |

## Open decisions

The resize runtime cause and exact repair remain unknown and block approval
of the runtime repair. Passing fixture state assertions cannot remove this
blocker. Record any required shared-contract amendment here and request
explicit approval before editing a concept.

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
