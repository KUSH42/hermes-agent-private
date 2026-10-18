# TVV — Pinned geometry and finalization

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `aa8729036042e98e1467e42e46134a8dfe226887`
**Concept owners:** `docs/output-history-b.md`, Owners and behavior; `docs/output-history-c.md`, Contract owners; `docs/concept.md`, UX guarantee 8; `docs/motion-concept.md`, M-3 and M-6 (DRAFT).
**Addresses:** TVF-1; continuation of TVV-3
**Test files:** `tests/tui/test_transcript_frame_continuity.py`; existing scroll and invariant checks.
**Estimated tests:** 8 scoped cases: 4 delay settings and 4 validity cases

## Summary

Prevent a completed pinned geometry update from publishing a stale viewport.
Keep visible eligible source rows continuous through fault recovery and
response finalization. Prove the proposed mechanism before runtime edits.

## Scope and owners

TVF owns the pinned repair proposal formerly held in the parent TVV-3 repair
table. The [parent](2026-10-18-transcript-visibility-viewport-spec.md) retains
TVV-1/TVV-2 replacement and anchor contracts, TVV-3 frame recording, and overall
acceptance. [SL-1](2026-10-10-output-pane-scroll-lock-spec.md), as amended by
[SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md), owns state transitions.
TVF changes neither those transitions nor Space behavior. Resize diagnosis
belongs to [TVR](2026-10-18-tvv-resize-diagnosis-spec.md).

No new concept is required. Keep the parent's recommendation to amend output
history B under explicit approval; this draft changes no concept.

## TVF-1 — Publish pinned geometry at the measured live edge

### Problem

`transcript/window.py:677–695` processes layout caches only for an anchored
reader. Its pinned restoration path at lines 712–715 calls the deferred follow
owner. `widgets/output_panel.py:430–451` defers that follow twice.
The [approval report](tvv-verification/approval-followup/SUMMARY.md#trace-review-and-dispositions)
records blank delay frames at 80×24, effects on and off. Both isolated cases
end pinned 61 rows below the live edge. This establishes failure, but not a
complete causal chain from the deferred callback to every blank frame.

### Required reproduction and repair

After authorization, first strengthen the existing delay assertions on the
unchanged pinned runtime snapshot. Start finalization recording before flush,
retain it through settlement, and keep explicit receipt/readiness barriers.
Record geometry-scope entry/exit, changed-widget layout, follow generation,
source positions, and first published paint. Preserve the original
`app._display` call before sampling. Tests must fail for the retained failure.

The proposed runtime repair is bounded as follows:

1. Process changed-widget layout caches and measure layout in the existing
   `_geometry_update` batch for pinned panes too. Do not require a reading
   anchor merely to process pinned geometry. Keep anchored compensation under
   its existing owner and keep all I/O and awaited mounts outside the batch.
2. Extract the validated follow callback from `scroll_end_if_pinned` into one
   OutputPanel method that accepts the captured follow generation and animation
   argument. Reuse it from both ordinary deferred callbacks and the synchronous
   geometry path; keep one definition of follow checks and scroll action.
3. After synchronous measurement, invoke that owner only for a current pinned
   live-edge request. Validate generation, attached/live host, startup hold,
   PINNED state, absence of a user-scroll token, and true controller live edge.
   Apply `scroll_end(..., immediate=True)` and refresh scroll layout before
   leaving the batch. Recheck request/session validity before compensation.
4. Preserve deferred follow for changes outside that geometry scope. Keep
   existing pending-count behavior for anchored panes. Do not add a timer,
   increase capacity, change presentation eligibility, or move a live tool.
5. If the failing trace uses another path, stop before its runtime edit.
   Add the exact cause, bounded repair, and named assertion to this spec,
   then review that change. Do not claim the proposed batch repair covers
   finalization merely because a settled screen passes.

| State at commit | Required result |
| --- | --- |
| Current attached PINNED pane at true live edge | First published completed-geometry paint uses measured maximum |
| User moves up or follow generation changes during preparation | Pending automatic follow performs no scroll |
| Request/session changes or host detaches | Old request performs no compensation in the destination |
| ANCHORED reader or historical local bottom | Existing anchor/navigation owner decides position; no forced live rejoin |

### Acceptance criteria

- **TVF-AC1:** In the four delay settings, keep assertions active through
  barrier release and finalization. Each previously visible source row that
  remains in the expected post-layout viewport appears exactly once per paint.
  Determine eligibility from source-map positions at the measured live maximum,
  not from the possibly stale actual scroll. Exclude only recorded intentional
  navigation or collapse. A missing eligible row fails before settlement.
- **TVF-AC2:** For each completed pinned geometry update with valid follow
  checks, the first published paint has `scroll_y == max_scroll_y` for the
  measured layout. Record all lag intervals outside that scope under TVV-3.
  After finalization, remain PINNED at the live maximum with exact source bytes.
  A persistent gap, including the retained 61-row case, fails.
- **TVF-AC3:** Exercise four deterministic validity cases: upward user movement,
  stale request/session, detached host, and historical local bottom. The
  automatic callback must not scroll any invalid destination. Preserve parent
  live-tool placement and ledger checks. Any forced rejoin or stale scroll fails.

## Tests

Strengthen `test_investigation_flows_retain_painted_frame_traces[delays]`
for TVF-AC1/AC2. Add
`test_pinned_geometry_follow_respects_changed_reader_intent` with the four
TVF-AC3 conditions. The names/docstrings must explain reader authority.
Run exact collected cases alone between baseline and final scoped checks.
Parent TVV-T5 owns the 13-file integration and terminal procedure; no second
integration suite is defined here.

## Implementation order

This table owns the bounded repair; parent TVV-T4 consumes its evidence.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TVF-T1 | TVF-AC1; TVF-AC2 | User fix authorization on 2026-10-18; TVP manifest for the new run | Strengthen unchanged-runtime delay reproduction | complete | Named assertion fails with retained blank/gap evidence | Mechanism remains unconfirmed |
| TVF-T2 | TVF-AC1; TVF-AC2 | TVF-T1 establishes proposed path | Apply bounded batch/follow-owner repair | complete | Every eligible row survives; completed pinned geometry paints at maximum | Deterministic geometry and delay checks pass; broader visual acceptance stays open |
| TVF-T3 | TVF-AC3 | TVF-T2 | Verify invalid follow and integration safeguards | complete | No stale follow; parent integration evidence renewed | Validity cases pass in 443-test continuation; parent acceptance stays open |

## Verification evidence

Current frame and terminal evidence verifies the bounded pinned repair.

| Criterion | Result | Tested revision/worktree | Environment | Command or procedure and evidence target | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- |
| TVF-AC1 | passed | `e53e999cce4` plus retained patch | Linux; Python 3.11.13; Textual 8.2.8 | Four delay settings retain every eligible source marker and exact source bytes; visual-acceptance report | Performance benchmarks remain excluded |
| TVF-AC2 | passed | Same captured snapshot | Per-run manifests | Completed pinned geometry and finalization use the live maximum; four terminal settings pass | Transient lag outside completed batches is retained under TVV-3 |
| TVF-AC3 | passed | Same captured snapshot | Same environment | Intent, generation, startup, active-scroll, historical, detached, and stale-request checks pass in the 669-pass integration run | Full TUI directory excluded by project policy |

## Open decisions

No bounded TVF repair decision remains open. The deterministic geometry
regression and current delay matrix verify this repair. TVR retains the
original unconfirmed upstream resize trigger. Transient lag outside completed
geometry batches has separate recorded causes and is not one shared defect.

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

## Authorized failure repair — 2026-10-18

The user requests `fix watchdog and failures`. The 28 existing cases pass
against the current dirty working tree at `850b2de741f` in 22.51 seconds,
with no skips or watchdog abort. These cases include all 13 failures from
the separate pre-fix baseline. Their historical failures remain unchanged.

Current delay traces still finish PINNED with a 62-row gap at 80×24, with
effects off and on. Both 160×48 cases finish at the live maximum. TVF-T1
now strengthens the assertions for this remaining current-runtime failure.
TVF-T2 and TVF-T3 retain the bounded repair and validity checks above.
The task table remains the sole execution list. No historical artifact,
concept, unrelated working-tree edit, or watchdog limit changes.

Success requires the delay matrix to retain the measured live edge and
source bytes, and follow callbacks to reject changed reader intent. Run
relevant targeted checks before and after runtime edits; use exact cases
between those runs. The unrestricted default suite is excluded by the
project's targeted TUI policy. Record omitted visual or terminal criteria
explicitly. Evidence lives in `tvv-verification/remaining/pinned/repair/`.
No deployment or durable application-data change requires rollout. Recovery
reverts only this task's runtime, test, skill, and evidence patch.

The unchanged-runtime targeted baseline passes 368 cases in 67.12 seconds,
with no skips. The strengthened single delay case passes alone, which
confirms that the original gap depends on scheduling. A deterministic mounted
geometry regression grows the measured maximum from 173 to 180 while scroll
stays at 173; it fails before the runtime edit and passes afterward. The
runtime now measures pinned geometry and invokes the shared validated follow
owner inside the same batch. The 12-second scenario bound remains unchanged.
TVF-T1 completes; TVF-T2 is in-progress pending the delay matrix and validity
checks. These checks do not establish all source-eligibility or terminal
criteria from the parent.

## User stop — 2026-10-18

The user says `no next pass`. No further pass runs and no commit or push
occurs. The measured pinned-geometry repair passes its deterministic case,
12 focused checks, the preceding 376-case targeted run, and terminal replay.
Subsequent resize fixture changes expose two unresolved paging failures;
the [TVR stop record](2026-10-18-tvv-resize-diagnosis-spec.md#user-stop--2026-10-18)
owns those failures and the unverified WindowPanel fixture compatibility gap.
The 376-case result does not verify the current test file. TVF and parent
acceptance remain incomplete; skill changes and repair files stay uncommitted.

## Resumed verification — 2026-10-18

The user resumes repair and authorizes commit and push. The final scoped run
passes 443 tests with zero skips, including pinned geometry, follow validity,
paging, rapid expansion, and existing window fixtures. TVF-T2 and TVF-T3
complete their bounded runtime and validity checks. Broader source-eligibility
and terminal criteria remain subject to parent TVV acceptance. See the
[resize continuation](2026-10-18-tvv-resize-diagnosis-spec.md#continuation-verification--2026-10-18)
and `tvv-verification/remaining/continuation/results.json`. Terminal replay
runs after the runtime commit. This record supersedes the stop's unresolved
paging and fixture results; it preserves all historical failures.

The post-commit terminal replay passes with 484 paints, exact source bytes,
and final pinned scroll 151 at maximum 151. Effects are disabled in this
terminal case. The complete parent visual matrix remains unverified.

## Final bounded acceptance — 2026-10-18

The renewed integration reports 669 passed and 16 benchmark skips. All four
delay settings, completed geometry checks, and invalid-follow safeguards pass.
Four terminal size/effect settings pass actual-cell comparison and final live
maxima. [The visual report](tvv-verification/remaining/visual-acceptance/SUMMARY.md)
retains source identity, traces, all lag intervals, and exclusions. TVF's
bounded repair is implemented and accepted. Parent TVV and TVR retain their
separate historical causal gate; this lifecycle change does not close it.
