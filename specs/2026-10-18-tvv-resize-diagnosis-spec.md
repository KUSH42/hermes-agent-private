# TVV — Resize diagnosis and repair gate

**Status:** DRAFT
**Implementation:** partial
**Acceptance:** partial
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
| TVR-T1 | TVR-AC1 | Review and implementation authorization | Correct service navigation and state assertions | complete | Both actual states proven across four settings | Four paging cases pass in the 443-test continuation |
| TVR-T2 | TVR-AC2 | TVR-T1; TVP manifest for the new run | Record every-paint source/geometry chain | in-progress | Trace identifies first failure or explicit non-reproduction | Source-row checks pass; complete causal instrumentation remains open |
| TVR-T3 | TVR-AC3 | TVR-T2; reviewed repair amendment and authorization | Implement only the diagnosed repair and renew terminal evidence | in-progress | Failing-before/passing-after evidence and terminal comparison | Bounded repair and terminal replay pass; complete resize causal trace stays open |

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

## Authorized blank-frame continuation — 2026-10-18

The user selects `Fix the remaining blank frames and pinned scroll gap`.
The pinned repair passes its targeted checks and terminal replay, but final
trace review still finds blank 80×24 anchored-resize frames. TVR-T1 now
corrects the fixture before attributing a runtime cause. The prior paging
scenario enters the phase labelled resize-pinned while still ANCHORED.
It also expands code without waiting for the archive state to finish.

Use completed service return-to-live before asserting PINNED. Prove ANCHORED
and a visible mapped code row before the next resize. The existing task
table owns execution. Preserve the earlier traces and the pre-pinned-repair
owner snapshots; the pinned repair is not original resize baseline evidence.
The 376-pass run precedes this fixture correction and does not prove its
new assertions. No new resize runtime repair is authorized by a guessed
cause. The current user request authorizes fixing a diagnosed blank frame;
record the concrete proposal and regression here before its runtime edit.

## User stop — 2026-10-18

The user says `no next pass`. No further diagnostic, review, or test pass
runs. The repair remains uncommitted.

The corrected resize check first fails because Pilot resize returns before
a paint. A test-only paint receipt fixes that observation gap; the corrected
80×24 effects-off case then passes. A later focused run reports four passes
and two failures across the paging matrix and two rapid expansion cases:

- Effects off, initial 160×48 paging: the pinned resize observes scroll 86
  with maximum 102.
- Effects on, initial 80×24 paging: service return-to-live leaves PINNED
  with controller at_live_edge false.

The focused command uses scripts/run_tests.sh with
`test_transcript_frame_continuity.py::test_rapid_expand_resize_keeps_mapped_reader_visible`
and `test_transcript_frame_continuity.py::test_investigation_flows_retain_painted_frame_traces`,
filtered by `-k 'paging or rapid_expand'`. Raw traces and JUnit remain in
`/tmp/tvv-resize-focused/`. These failures remain unresolved.

Source inspection finds two leads, neither implemented: service return-to-live
duplicates controller reset logic without setting the controller's live-request
flag, and same-revision reuse can retain a historical body page. The resize
handler also resolves layout outside the measured archive geometry scope.
A separate compatibility gap remains unverified: the new geometry path reads
_follow_generation unconditionally, while the existing anchored WindowPanel
test fixture does not define that attribute. No broader window test runs.

The preceding 376-pass result predates the corrected resize fixture and its
rapid expansion tests. It does not verify the current test file. The terminal
replay passes against the runtime repair, but does not close these newly
asserted paging failures. Resume only when the user requests more work.

## Authorized continuation and bounded repair — 2026-10-18

The user requests `update fix commit` and `push after commit`. This resumes
TVR-T1 through TVR-T3. The current baseline reproduces paging and rapid-resize
failures and the anchored WindowPanel compatibility failure. Evidence:
`/tmp/tvv-resume-baseline.log` and `/tmp/tvv-resume-baseline.xml`.

The repair has three owners. `TranscriptService.return_to_live` delegates
navigation to `TranscriptWindowController.return_to_live_edge`, which owns
navigation ordering and `_live_request`. Controller reconciliation reloads
same-revision historical segment pages during explicit live navigation.
`OutputPanel.on_resize` measures its layout inside `_geometry_update`, so
pinned follow uses the completed maximum before paint. Anchored geometry
must not read the pinned-only `_follow_generation` attribute.

| Condition | Required result and named regression |
| --- | --- |
| Explicit service return from a historical page | Controller selects its live body page; paging matrix proves PINNED and at_live_edge |
| Pinned resize after expansion | First completed paint uses the new maximum; paging matrix and rapid expansion regression |
| Anchored minimal WindowPanel | Existing window tests mount and navigate without pinned-only attributes |
| Anchored resize | Existing mapped marker remains at its viewport row; paging matrix and rapid expansion regression |

Review of this amendment finds no new follow transition or concept change.
The existing task table owns execution. Run the failing cases separately,
then the scoped window, continuity, scroll, anchor, and invariant checks.
Run the existing terminal probe and inspect its replay assertions. The full
TUI suite remains excluded by project policy. Preserve unrelated edits and
prior evidence. Runtime acceptance remains open until the checks pass.

The first focused repair run passes six cases and fails rapid expansion with
scroll 49 and maximum 169 (`/tmp/tvv-resume-single.log`).
`HistoricalEntry.set_code_collapsed` changes child display outside the archive
geometry scope. Child refresh invalidation can therefore follow resize's
measurement. Include the entry and its changed children in `_geometry_update`
while changing collapse presentation. Preserve the unattached/controller-free
rendering path. The existing rapid expansion regression must pass without an
extra settle or timer. This bounded amendment changes no collapse semantics.

## Continuation verification — 2026-10-18

The scoped final command passes 443 tests in 87.26 seconds, with zero skips.
The command covers window, continuity, anchor, scroll integration, scroll
rejoin, replay, archive code controls, and invariants. The baseline reports
23 failures and nine passes; failures include pinned-only fixture access,
paging, and both rapid expansion settings. Six focused repair cases pass
before the final collapse change; the remaining rapid expansion case passes
alone after that change. The final run verifies all four paging settings and
both rapid expansion settings together.

TVR-T1 is complete. TVR-T2 remains in-progress: the mapped-row assertions pass,
but this continuation does not add the complete ordered causal event trace
required by TVR-AC2. TVR-T3's bounded runtime repair passes headless checks;
terminal replay is next. TVR-AC1 passes, TVR-AC2 and TVR-AC3 remain partial.
The task does not establish full parent visual acceptance or production
readiness. No deployment or durable application data changes occur.

Evidence lives in `tvv-verification/remaining/continuation/results.json`.
Raw traces and JUnit stay under `/tmp/tvv-resume-*`. The full suite does not
run because project policy requires targeted Textual checks. Existing
exception-swallowing paths remain unchanged; this repair adds none.
Skill guidance and link checks are updated. Memory updates are skipped:
the repair facts are present in code, this spec, and the commit history.

## Post-commit terminal replay — 2026-10-18

The terminal probe passes after runtime commit `fc12dea55ce`. It records
484 paints, exact source retention, and no anchored-growth marker failures.
The final 80×24 viewport is PINNED with scroll and maximum both 151.
The probe resizes to 100×32 and back and verifies child/database and tmux
cleanup. Effects are disabled; this is not the full parent visual matrix.
The replay result and exact invocation are in
`tvv-verification/remaining/continuation/results.json`; the reusable probe is
`tvv-verification/terminal_probe.py`. Complete causal resize tracing remains
open under TVR-T2/TVR-T3. No additional test-suite run is required because
only evidence and documentation change after the 443-test verification.
Skill and memory hygiene add no further entries for this evidence-only step.
