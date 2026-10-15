# Archived continuation state

Superseded by `hermes-agent/docs/transcript-panel-integration.md` on 2026-10-13.
The failures and pending steps below describe the retained baseline only.

# Transcript panel integration handover

Last updated: 2026-10-13.

The implementation is partial and uncommitted on `feat/textual-migration`.
Final verification has **450 passed, 3 failed, and 1 skipped**.
The next agent must continue the existing work and fix all three failures,
including the pre-existing invariant failure.

## User instruction and scope

The user requested implementation of
`~/.hermes/2026-10-13-transcript-panel-integration-repair-spec.md`.
The spec is `APPROVED`; its review loop ended with zero findings.

The previous implementation turn stopped at the user's request after final
verification failed. The user then requested this handover and instructions
for the next agent to continue and fix all three failures. Continue from the
retained working tree. Do not restart the implementation or request another
spec review. This handover update does not fix production code or tests.

Preserve Textual as the supported interface. Keep gateway work and Ink out of
scope. Do not spawn subagents without explicit user approval.

## Retained changes

The working tree contains these implementation changes:

- `hermes_cli/tui/transcript/window.py`: turn hosts, cold shell reservations,
  centralized `host_for`, chronological insertion, reasoning ownership,
  collapse state, yield checks, capacity state, and unavailable body views.
- `hermes_cli/tui/transcript/replay.py`: `HistoricalTurn`, reasoning region
  controls, effective collapse state, stored headers, and subtree counts.
- `hermes_cli/tui/transcript/live.py`: `resolve_body` reads composed bodies.
- `hermes_cli/tui/transcript/parser.py`: blank paragraphs keep `None` keys
  instead of reserving entries. Reasoning children use channel identity even
  when the captured title is empty.
- `hermes_cli/tui/services/transcript.py`: complete turn entry tracking,
  shell-based tool binding, bounded header metadata, and active-turn retention.
- `hermes_cli/tui/app.py`: final metrics capture the response header for storage.
- `hermes_cli/tui/hermes.tcss`: shared message and cold shell selectors.
- `tests/tui/test_transcript_panel_integration.py`: 33 named tests, expanded
  to 39 cases through parameterization. The file is currently untracked.
- `docs/concept.md`, `docs/reference_output_panel_mount_order.md`, and
  `docs/streaming-concept.md`: approved TPI-9 documentation changes.
- `skills/tui-development/SKILL.md` and its output-history reference:
  implementation APIs and test details.

Local updates also exist in `.claude/CLAUDE.md` and the external
`tui-development` skill source. These updates are outside the tracked diff.
The source and repository skills already differ. Preserve both versions'
existing knowledge when completing skill synchronization.

Do not reset, discard, or stage all retained changes without reviewing them.
No implementation commit exists.

## Three failures to fix

Each failure below remains open. Read the exact output in `/tmp/tpi-final.log`
when that local artifact is available.

### 1. Collapse test service lacks the new API

The failing test is
`tests/tui/test_transcript_window.py::test_reasoning_can_collapse_without_internal_prose_labels`.

The exception is:

```text
AttributeError: 'types.SimpleNamespace' object has no attribute 'defer'
```

`HistoricalEntry.on_button_pressed` in `transcript/replay.py` calls
`service.defer(service.update_overrides, entry_id, None, collapsed)`.
The `setup_window` test fixture supplies only `store`, `ledger`, and
`generation`. The test also retains the original body and toggle references
across clicks. Reconciliation can replace those widgets under TPI-4.

Update the test service contract and assertions to verify the intended archive
collapse behavior. Re-query the current view when reconciliation replaces it.
Preserve the checks for collapse, expansion, and omitted internal prose labels.
Do not add a production fallback solely to accommodate an incomplete test stub.
The relevant contract is TPI-4 in the approved repair spec.

### 2. Live message children sometimes appear out of order

The failing test is
`tests/tui/test_transcript_panel_integration.py::TestTurnShellOwnership::test_mixed_turn_keeps_bodies_in_owning_panels[size0]`.
The case uses an 80×24 application.

The assertion reports:

```text
AssertionError: [5, 6, 2, 7]
expected:       [2, 5, 6, 7]
```

The test passes in isolated runs but fails in the combined run. Treat the
failure as an unresolved ordering defect, not as permission to weaken the test.
Investigate both archive insertion and live tool insertion during yields.

Start with `TranscriptWindowController._mount_ordered` and the unchanged-view
shortcut in `transcript/window.py`. Also read
`MessagePanel._mount_nonprose_block` in `widgets/message_panel.py`; the live
producer uses its bootstrap and append branches. A live mount can occur while
archive reconciliation awaits a body read or projection admission.

The exact cause is unverified. Add a deterministic regression that controls
that interleaving before changing the owner logic. Preserve `entry_seq` as the
single ordering owner. Do not pin whole turns or raise residency limits.
The relevant contracts are TPI-1 and TPI-6, plus
`docs/reference_output_panel_mount_order.md`.

### 3. Pre-existing exception-comment invariant failure

The failing test is
`tests/tui/test_invariants.py::test_il8_justification_specificity`.

The assertion reports:

```text
hermes_cli/tui/animation_workers.py: 1 terse justifications (baseline=0)
```

This failure exists in both baseline and final verification. The user now
explicitly requests its repair. Find the offending exception comment and add
an accurate explanation that meets the invariant's word-count rule. Preserve
runtime behavior. Do not increase the invariant baseline or disable the test.

## Verification evidence and limits

The original baseline has **412 passed, 2 failed, and 1 skipped**.
Its failures are replay glyph literals and the exception-comment invariant.
The replay glyph gate passes after the integration changes.
Final verification has **450 passed, 3 failed, and 1 skipped** in 94.05 seconds.
The skip is `tests/tui/test_tool_panel.py:1548`:
`action_copy_html had no rich content to copy`.

The required Ruff selection reports 39 existing diagnostics. Comparison with
`HEAD` finds the same file, code, and message tuples. Do not claim Ruff is green.
The new integration test file passes that Ruff selection. The implementation
turn did not run the whole TUI directory, as project instructions prohibit it.

Real tmux checks used `HermesApp`, `tmux-256color`, and a real pseudo-terminal
on Linux 6.8.0 at 80×24 and 160×48. Streaming, tool completion, automatic shell
unload, cold reload, session resume, and keyboard scrolling produced grouped
views and stored headers. These checks do not disprove the combined-run race.
Wheel-scroll acceptance was not verified.

Local artifacts are under `/tmp/tpi-pty/`. Successful runs produced JSON tree
records, SVG screenshots, and terminal captures for `streaming`, `completed`,
`cold`, and `resumed` states at both sizes. The first scratch attempt failed
on a screenshot API call; its error logs provide no successful acceptance
proof. No tmux acceptance session remains running.

U1 is verified: completion reaches `DONE` through the real ingress path with
the live view's attempt token. The original scratch script's failure cause
is unknown. U2 remains unproven: inspection found no documented link to
upstream gap recovery. Paragraph spacing, O2, remains outside this spec.

The spec header is stale: it still says `Implementation: not started` and
`Acceptance: unverified`. Do not interpret those fields as the working-tree
state. Update them from evidence when completing the implementation.
`docs/concept.md` is now v3.10; this change restarts the convergence clock.

## Instructions to continue

Use the retained final result as the known baseline for this working tree.
Fix the complete failure batch before another combined verification pass.

1. Read the approved spec, project instructions, and each failing test's owners.
2. Fix the collapse fixture and verify that single test.
3. Reproduce the ordering interleaving, fix its owner, and verify the regression
   and both terminal-size cases through the single-test syntax.
4. Fix the exception comment and verify its invariant test.
5. Run the combined verification command below once after all three fixes.
6. Record every remaining failure and skip. Follow the project's test-run limit
   before starting any further combined run.
7. Repeat affected terminal acceptance checks, including wheel scrolling.
8. Complete spec lifecycle fields, documentation evidence, skill updates, and
   memory synchronization. The new skill reference links to
   `docs/transcript-panel-integration.md`, but that evidence file does not exist
   yet. Create the report or correct the link when finishing the documentation.
9. Review the complete diff and commit verified work at a natural stopping
   point. Do not push unless the user requests it.

Run the combined pass with the canonical wrapper:

```bash
scripts/run_tests.sh \
  tests/tui/test_transcript_window.py \
  tests/tui/test_transcript_replay.py \
  tests/tui/test_transcript_live.py \
  tests/tui/test_transcript_rollout.py \
  tests/tui/test_transcript_capture.py \
  tests/tui/test_transcript_lifecycle.py \
  tests/tui/test_tool_panel.py \
  tests/tui/test_invariants.py \
  tests/tui/test_transcript_panel_integration.py -rs
```

Run the required lint selection separately:

```bash
ruff check --select=F841,F821,F811 hermes_cli/tui/
```

Do not run `python -m pytest tests/tui/`. Do not use Ink or npm commands as
Textual verification. Do not mark acceptance passed while a required test fails.

## Continuation checkpoint (2026-10-13)

The deterministic projection-admission regression reproduces misplaced entry
order (`[6, 2, 5, 7]`). The controller now repairs child order after each
descriptor pass, including unchanged views, using the same `entry_seq` owner.
The collapse fixture supplies deferred override publication and releases focus
before checking replaced widgets. The exception comment now explains traceback
publication. All five targeted cases pass, including collapse, deterministic ordering, both
terminal sizes, and the exception-comment invariant (3.86 seconds). Combined verification passes: 454 passed, 1 skipped in 95.18 seconds.
The copy-HTML skip remains. Required lint has 39 diagnostics; terminal
wheel-scroll checks remain pending.
