# Textual tool-rendering follow-up plan

This plan turns the assessment into bounded verification, fix specs, and
acceptance checks. Execute one stage per agent session. Update this file before
stopping so the next session can continue without another explanation.

The user requests planning only. This file does not approve production changes
or draft specs. Physical-terminal appearance and complete CLI behavior remain
unverified. The assessment records 745 passing tests and 20 failing tests.

## Current handoff

The active agent maintains this section as the current handoff. Keep completed
stage evidence in the stage log rather than repeating it here.

| Field | Current value |
| --- | --- |
| Next stage | 4 — draft and review bounded fix specs |
| Active stage | None |
| Blocker | None for Stage 4 drafting; policy choices must remain explicit |
| Implementation authorization | Not granted |
| Approved specs | None |
| Stage 4 review method | Lifecycle: fresh-reviewer fix/review loop; normalization and baseline corrections: one review each |
| Baseline evidence | Assessment commit `3a2c2a3bd55`; source revision and dirty-copy limits are in the assessment |
| Preserved user changes | No initial dirty paths at stage 3; check again at session start |
| Last completed stage | 3 — classified all 20 failures; see stage log |
| Next user message | Use the continuation prompt below |

## Reusable continuation prompt

Send this same prompt to each agent session. The agent must select the stage
from the current handoff rather than assume that earlier sessions finished.

```text
Continue docs/reports/2026-10-08-tool-rendering-follow-up-plan.md.
Read the current handoff, applicable instructions, and the selected stage.
Execute only the next eligible stage. Preserve existing user changes.
Update the plan with evidence, remaining work, and the next exact prompt.
Commit verified task-owned changes. Do not push.
Use the selected stage's review method. Before the lifecycle review loop,
obtain explicit approval for reviewer subagents in the execution turn.
Do not start other subagents.
If approval or physical-terminal evidence is required, finish independent
work first and return one concrete request that explains the requirement.
```

For a blocked stage, record the missing input and a ready-to-send prompt.
Do not advance a blocked stage by treating silence as approval.

## Rules for every stage

These rules keep evidence and authorization separate. Applicable repository
instructions remain controlling, including file-read limits and spec gates.

1. Read `git status` and record HEAD before work. Preserve all existing changes.
   The assessment used a dirty CLI; compare current source before reusing claims.
2. Read the [assessment](2026-10-08-tool-rendering-assessment.md), then only the
   owners needed for the stage. Before tool-subsystem work, read
   [the concept](../concept.md). Use the project's Textual references.
3. Set the stage to IN_PROGRESS. State its success criteria and assumptions.
4. Use synthetic data and recording stubs. Boundary and lifecycle probes must
   invoke real callbacks or UI handlers; replace runtime dispatch and providers.
   Use a temporary `HERMES_HOME`. Do not execute real tools or contact providers.
5. Label evidence as observed, source-only, or unverified. Record exact commands,
   test node IDs, source revision, dirty paths, and relevant output locations.
6. Follow the project test wrapper and owner-file mapping. Do not run the whole
   TUI suite or use npm checks as Textual evidence. Keep failures and skips visible.
7. Send checkpoints after changes and verification. Stop expanding the audit
   when the selected stage has enough evidence to meet its success criteria.
8. Update the handoff and stage log. Complete the required skill and memory
   checks, and report skipped updates. Commit only task-owned, verified files.
   Record the resulting commit in the final message; the next agent records it
   in the log if the plan does not yet contain the commit hash.

Instruction conflicts in the assessment remain open. Do not silently change
the concept, instruction files, or restricted remediation behavior. Record the
exact conflict and request a decision only when that conflict blocks the stage.

## Stage 1 — Verify the CLI result boundary

The result boundary determines whether summary parsing and body classification
receive equivalent content. Start here before specifying normalization.

**Status:** DONE

Replay `read_file`, truncated `search_files`, files-mode search, count-mode
search, and exact empty search through the current CLI completion callbacks.
Use the producer wire shapes identified by the assessment. Read the existing
capture fixture before reusing it; its service injection does not prove the CLI
path. Preserve the user's dirty `cli.py` and record which version is exercised.

For each case, record callback inputs, forwarded result lines, summary, actions,
resolved KIND, selected renderer, mounted renderer, and visible body text.
Distinguish picker results from the mounted body. Record verbose-preview
conditions for reads and trailer handling for searches.

**Success:** Every case has an observed trace or an explicit blocker. Each
confirmed mismatch has an identified owner and a candidate regression assertion.
State whether normalization before the summary/body split solves the observed
mismatches. Explain any alternative supported by the traces. Do not implement it.

**Deliverable:** A bounded stage-1 evidence note linked from the stage log,
plus a reusable probe when execution needs one. Update next stage to 2.

## Stage 2 — Verify lifecycle actions

Lifecycle probes determine what retry and approval actually do through the UI.
Use stage-1 infrastructure when suitable; do not introduce a second harness
without a stated reason.

**Status:** DONE

Exercise ERROR completion followed by the block's retry action, call-ID reuse
and late output, and approval preview through the real UI handlers. Record
runtime dispatch requests with a stub. Inspect live and archived view lookup,
state transitions, retained evidence, and preview eligibility. Opening the
approval overlay is required to claim approval-preview acceptance.

**Success:** Each action has an observed dispatch/state trace or an explicit
blocker. Name the smallest fix candidates. Separate current behavior from
policy choices about retention, terminal states, and retry semantics.

**Deliverable:** A stage-2 evidence note with proposed assertions. Update next
stage to 3. Do not rewrite lifecycle contracts or production behavior.

## Stage 3 — Classify the 20 recorded failures

Classify the recorded failures before changing tests or treating the baseline
as an accepted contract. The assessment's failure record owns the exact node IDs.

**Status:** DONE

Use the assessment's linked `test-results.txt`. Trace the seven search-list,
one URL-action, two recovery, three motion, and seven theme failures. Reproduce
one representative mounted search-list failure before proposing search changes.
Use targeted single-test commands for diagnosis; do not probe with suite reruns.

For each node ID, record one classification: behavior defect, stale fixture,
environment failure, or unresolved. Include evidence, owner, proposed correction,
and acceptance intent. A missing API or invalid color fixture alone does not
prove that the old behavioral assertion can be removed. Keep recovery work
within the instruction restriction on remediation.

**Success:** All 20 node IDs have a classification and evidence. Unresolved
items have an exact missing check and remain open. Propose bounded fixes without
changing production code or weakening tests during this stage.

**Deliverable:** A failure ledger linked from the stage log. If unresolved
evidence blocks a fix spec, record the blocker instead of claiming readiness.
Otherwise update next stage to 4.

## Stage 4 — Draft and review fix specs

Draft only fixes supported by stages 1–3. Existing drafts, including the envelope
draft named in the assessment, need comparison with current evidence before use.

**Status:** PENDING

Use `~/.hermes/spec-template.md` and the project's spec location and
status convention. Separate normalization, lifecycle, and baseline corrections.
Split further when the project subsystem, test-count, or rollback rule requires it.
Do not prescribe unobserved fixes. Leave blocked work outside approved scope.

Each issue must name current file/line references, the exact change, behavior
cases, tests with expected assertions, and dependencies. Name one owner for each
rule. Record policy questions with a recommendation and the evidence behind it.

Review normalization and baseline-correction specs once in the current session.
Fix findings or record blockers before reporting either spec as reviewed.

Use a fix/review loop for lifecycle specs covering retry, stale events, and
approval preview. Each pass must use a fresh reviewer subagent with no context
from earlier passes. The reviewer reads the current spec and required references,
returns HIGH, MEDIUM, and LOW findings, and edits no files. The current session
fixes all HIGH findings, then MEDIUM, then LOW. Record each rejected finding
with a one-sentence reason. A rejected finding does not count as remaining.

Stop the loop when a reviewer reports zero remaining issues of every severity,
or after five passes per spec. At five passes, report remaining issues and keep
the spec unapproved. Unresolved policy choices must remain explicit blockers;
a reviewer must not supply approval by choosing a policy.

Repository instructions require explicit subagent approval in the execution
turn. The Stage 4 continuation prompt below supplies that approval when the user
sends it. This handoff update does not start a loop or authorize other subagents.

During each spec's review/fix work, edit that spec only. After the spec work
ends, update this plan with pass findings, fixes, rejected findings, remaining
issues, and blockers. Set the spec to APPROVED only after zero remaining issues
and no unresolved approval blocker. An APPROVED spec status alone does not
grant this plan permission to implement.

**Success:** Each proposed implementation has a precise reviewed spec, or a
recorded blocker. No production code or tests change in this stage.

**Deliverable:** Spec links, review findings and dispositions, and one bundled
user decision for any policy conflicts and implementation scope. Set stage 5
to BLOCKED until the user explicitly authorizes implementation.

Suggested authorization prompt, completed with actual spec paths:

```text
Implement the reviewed specs listed in the current handoff of
docs/reports/2026-10-08-tool-rendering-follow-up-plan.md, in dependency order.
Resolve only the policy choices explicitly approved in this message.
Complete one spec per session, update the plan, and commit verified changes.
Do not push or start subagents.
```

## Stage 5 — Implement one authorized spec per session

Implementation starts only after the user gives explicit authorization. Record
the authorization scope in the handoff. Do not infer authorization from this plan.

**Status:** BLOCKED — requires reviewed specs and implementation authorization

Select the first authorized, approved spec whose dependencies are complete.
Read exports, callers, and shared utilities before editing. Make the minimum
change. Use the required baseline and verification passes for the selected
owner tests, with the changed-test single run between them. Include invariants
for tool-subsystem changes. Compare failures with the recorded baseline.

Fix new failures before completion. Report pre-existing failures and every skip.
Update the TUI skill and required memory mirrors when the implementation creates
reusable knowledge. Mark the spec IMPLEMENTED only after its acceptance checks
pass. Record changes and evidence, then commit only task-owned files.

**Success:** The selected spec meets its assertions, has no unresolved new
failures, and has a verified commit. Record remaining baseline failures explicitly.

**Deliverable:** One implemented spec and updated handoff. Keep next stage at 5
while eligible authorized specs remain. Move to 6 when authorized work is done;
list deferred defects rather than implying that all 20 failures are resolved.

## Stage 6 — Verify terminal behavior and appearance

Automated captures establish geometry and text. Physical-terminal evidence is
required for claims about actual appearance and interactive behavior.

**Status:** PENDING

Verify the launcher dispatches to Textual before testing. Do not assume that
`hermes --tui` selects Textual. Check the stage-1/2 paths through the actual CLI
integration with synthetic runtime data. Cover read/search completion, live
shell completion without duplicate output, error/retry, and approval preview.

Prepare a bounded acceptance matrix: wide and narrow layouts, an interactive
density cycle, a parent-clamped error, one named skin, and full/reduced motion.
Record the terminal, font, cell dimensions, skin, and motion configuration.
Measure contrast from resolved colors when judging contrast. Separate observed
appearance from policy decisions about density, accessibility, and timing.

If no physical terminal is available, finish automated checks and provide one
short user procedure with the exact Textual launch command and expected results.
Keep physical acceptance BLOCKED until the user supplies results. Do not claim
screen-reader acceptance, complete CLI coverage, or performance-budget compliance
from a headless capture.

**Success:** Every acceptance row has evidence, a defect, or a named blocker.
State precisely which CLI paths were verified. A defect returns to a bounded
fix spec; it does not restart a broad audit.

**Deliverable:** Acceptance record and remaining gaps. If requirements remain
unclear, recommend a separate density/visual policy spec. Propose the concept,
renderer-contract, and style-guide split only if ownership conflicts remain;
do not move documents as part of acceptance. Do not close the convergence plan
without its required 14-day evidence.

## Stage log and update format

Append one entry after each session, including sessions that stop with a blocker.
Use UTC RFC 3339 timestamps. Keep the assessment unchanged as historical evidence.
This plan owns progress; linked notes and specs own detailed evidence.

```text
Stage / status: <number> / DONE | PARTIAL | BLOCKED
Updated: <UTC RFC 3339 timestamp>
Source: <HEAD; dirty paths and tested-copy limits>
Changes: <task-owned paths, or none>
Evidence: <note/spec/log links; commands; results; skips>
Decisions: <observed facts; chosen policy; unresolved choices>
Remaining: <exact unmet success criteria, or none>
Hygiene: <skill/memory updates, or skipped with reasons>
Commit: <hash, or not committed with reason>
Next stage: <number and first action>
Next prompt: <ready-to-send prompt; exact approval/input if required>
```

Before stopping, update both this log and the current handoff. A stage is DONE
only when its success criteria are met. Evidence gathering can finish while an
implementation or terminal check remains blocked; retain that distinction.

### Plan creation — DONE

The plan is ready for stage 1. No investigation or implementation stage has run.

- Updated: `2026-10-08T20:36:31Z`.
- Source: `3a2c2a3bd55`; the three user-owned dirty paths remain preserved.
- Changes: this plan only.
- Evidence: reviewed the assessment, spec template, and convergence plan;
  checked local links and staged whitespace. Tests are skipped for prose only.
- Decisions: one stage per session; one explicit implementation authorization
  after reviewed specs; physical acceptance stays open until evidence exists.
- Hygiene: skill updates skipped because no qualifying user-authored domain
  skill exists in the checked locations. Project `.codex` is a file, so it has
  no skill directory. Memory updates skipped because this plan records the
  handoff and no additional durable fact needs a separate copy.
- Commit: `7f0123e0af7`.
- Next stage: 1; trace the current CLI result boundary with synthetic data.
- Next prompt: use the reusable continuation prompt above.

### Stage 1 — DONE

The CLI result boundary has observed traces for every required case. The
evidence note owns callback details and candidate regression assertions.

- Updated: `2026-10-08T20:48:59Z`.
- Source: `73f91c366208289b929ff7412794394e5b885689`; initial working tree clean.
  Callbacks exercise committed source. Assessment dirty-copy claims were
  compared with the current callback region.
- Changes: this plan, the [stage-1 note](2026-10-08-tool-rendering-stage-1.md),
  and its [probe and traces](assets/2026-10-08-tool-rendering-stage-1/probe.py).
  Seven SVG exports record headless text and geometry.
- Evidence: seven callback replays complete; five required cases plus verbose
  read and completion-only preview diagnostics. The existing
  `TestCompletionLifecycle::test_cli_completion_search_web_passes_result_lines`
  check passes through `scripts/run_tests.sh`: `1 passed in 1.07s`.
  The note records the initial setup error and incorrect test class command.
- Decisions: started reads receive no body content; truncated searches lose
  summary offset metadata; files/count modes report zero and mount JSON; exact
  empty search mounts its raw envelope. Normalization alone does not repair
  forwarding or mounted-body behavior. No implementation or policy is approved.
- Remaining: none for stage 1. Lifecycle actions, baseline classification,
  implementation, and physical acceptance remain outside this stage.
- Hygiene: skill updates skipped because no qualifying user-authored domain
  skill exists in the checked locations. Memory updates skipped because the
  linked note and plan record the findings and handoff. Full-suite and
  changed-test runs skipped because production code and tests are unchanged.
- Commit: `341798397b9`.
- Next stage: 2; replay ERROR completion and the block retry action through
  the real UI handler with a recording runtime stub.
- Next prompt:

```text
Continue docs/reports/2026-10-08-tool-rendering-follow-up-plan.md.
Execute stage 2 only. Reuse the stage-1 callback probe where suitable.
Verify retry, call-ID reuse and late output, and approval preview through
real UI handlers with recording runtime stubs. Open the approval overlay.
Preserve existing changes. Update the handoff and stage log with evidence.
Record the stage-1 commit from the preceding session.
Commit verified task-owned changes. Do not push or start subagents.
Do not implement production fixes.
```

### Stage 2 — DONE

Lifecycle actions have observed traces. The
[stage-2 note](2026-10-08-tool-rendering-stage-2.md) owns the findings,
source-only limits, policy choices, and candidate regression assertions.

- Updated: `2026-10-08T21:04:09Z`.
- Source: `341798397b9f9b1a11fb2d0d7628be675f427f5a`; initial working tree
  clean. Stage-1 commit is now recorded above.
- Changes: this plan, the stage-2 note, and its
  [probe and traces](assets/2026-10-08-tool-rendering-stage-2/probe.py).
  Two SVG exports capture the opened approval overlays.
- Evidence: four headless replays and trace checks pass. The existing
  `TestLiveOutputLifecycle::test_append_tool_output_terminal_state_noops`
  check passes through `scripts/run_tests.sh`: `1 passed in 0.99s`.
  The note records the corrected error fixture and retry-route assertion.
- Decisions: block retry reaches the session fallback because the panel lacks
  its view binding. The separate service diagnostic rejects the archived ID.
  Stale events affect a replacement after ID reuse. Approval overlays open,
  but preview is unavailable; `o` resolves `once` and returns `allow`.
  No runtime request, implementation, or policy approval occurs.
- Remaining: none for stage 2. Actual retry execution, successful preview,
  retention policy, baseline classification, and physical acceptance remain
  outside this stage's evidence-gathering completion.
- Hygiene: skill updates skipped because no qualifying user-authored domain
  skill exists in the checked locations; project `.codex` is a file.
  Memory updates skipped because the note and plan record the findings in git.
  Full-suite and changed-test runs skipped because production code and tests
  are unchanged. No npm check, push, or subagent is used.
- Commit: `250de6d71d6`.
- Next stage: 3; read the assessment's linked failure log and classify all
  20 node IDs using targeted diagnosis.
- Next prompt:

```text
Continue docs/reports/2026-10-08-tool-rendering-follow-up-plan.md.
Execute stage 3 only. Classify the assessment's 20 recorded failures.
Reproduce one representative mounted search-list failure.
Use targeted single-test commands; do not rerun the whole TUI suite.
Preserve existing changes. Update the handoff and stage log with evidence.
Record the stage-2 commit from the preceding session.
Commit verified task-owned changes. Do not push or start subagents.
Do not implement production fixes or weaken tests.
```

### Stage 3 — DONE

The [failure ledger](2026-10-08-tool-rendering-stage-3.md) classifies all
20 historical node IDs. Stage 4 can draft bounded specs from the evidence.

- Updated: `2026-10-08T21:12:17Z`.
- Source: `250de6d71d6dcb13b3b499ed7a7fb4f53c3fd47f`; initial working tree
  clean. Stage-2 commit is now recorded above.
- Changes: this plan, the failure ledger, and four diagnostic/probe assets.
- Evidence: 20 isolated wrapper single-test commands reproduce 20 failures.
  The mounted search-list failure reproduces before editor/footer/sticky
  assertions. Supplemental synthetic probes observe URL dispatch, the motion
  service setter, valid theme loading, fallback, polling, and worker reload.
- Decisions: 8 behavior defects and 12 stale fixtures; no environment failures
  or unresolved classifications. Preserve each test's acceptance intent.
  Keep monochrome rendering enabled and retain the remediation restriction.
- Remaining: none for Stage 3 classification. Corrected test acceptance,
  startup motion integration, raw browser URL policy, physical appearance,
  and actual retry execution remain open. No implementation is authorized.
- Hygiene: skill updates skipped because no qualifying user-authored domain
  skill exists in the checked locations. Memory updates skipped because git
  records the findings. Full-suite and changed-test runs skipped because
  production code and tests are unchanged. The whole TUI suite is prohibited.
  No npm check, push, or subagent is used.
- Commit: `ed28379f64e`.
- Next stage: 4; compare Stage 1–3 evidence with existing drafts and draft
  separate normalization, lifecycle, and baseline-correction specs.
- Next prompt:

```text
Continue docs/reports/2026-10-08-tool-rendering-follow-up-plan.md.
Execute stage 4 only. Use Stage 1–3 evidence to draft bounded fix specs.
Read the spec template and status convention. Keep normalization, lifecycle,
and baseline corrections separate. Preserve the remediation restriction.
Review normalization and baseline-correction specs once in the current session.
Run a fix/review loop for each lifecycle spec. I explicitly approve reviewer
subagents for those loops in this turn. Use a fresh reviewer with no context
from earlier passes. Reviewers report findings only; the current session fixes
HIGH, then MEDIUM, then LOW. Record rejected findings with reasons.
Stop at zero remaining issues of every severity or after five passes per spec.
At five passes, report remaining issues and keep the spec unapproved.
Record policy choices and blocked scope explicitly. Update the handoff and
stage log with review results. Commit verified task-owned changes.
Do not implement production fixes, change tests, push, or start other subagents.
Set Stage 5 to BLOCKED until implementation is explicitly authorized.
```

### Stage 4 handoff review-method update

Stage 4 remains PENDING. The user requests the recommended review-method change.

- Updated: `2026-10-08T21:17:03Z`.
- Changes: this plan only; Stage 3 commit `ed28379f64e` is recorded above.
- Decisions: lifecycle specs use fresh-reviewer fix/review loops, stopping at
  zero remaining issues or five passes per spec. Normalization and baseline
  corrections keep one review each. Reviewer approval must be explicit in the
  execution turn; the updated continuation prompt supplies that wording.
- Evidence: checked the Stage 4 instructions, current handoff, continuation
  prompts, and whitespace. No spec review or subagent starts in this update.
- Hygiene: skill and memory updates skipped because this plan records the
  task-specific workflow and no reusable domain fact requires another file.
  Tests are skipped for prose only. No production or test files change.
- Next stage: 4; use the updated continuation prompt above.
