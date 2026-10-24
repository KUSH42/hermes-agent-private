# Clear timeout recovery specification and execution plan

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `370b5d19463`
**Concept owners:** `docs/output-history-c.md`, Contract owners, session transition barrier
**Test file:** `tests/tui/test_clear_session_failure.py`
**Estimated tests:** 3 minimum

The user requests a fix for the `/clear` crash shown in the screenshot.
This combined specification and plan owns the recovery criteria and their
execution. The existing file path stays stable for incoming links.

Owner: this document owns C1a, C1b, and C2. The session-transition barrier in
`docs/output-history-c.md`, Contract owners, owns archive commit and failure
gating. This specification preserves that contract and adds clear-worker
recovery; it changes no archive lifecycle rule.
Base: `dev`, `370b5d19463`. At review time the tree also holds an uncommitted edit to `hermes_cli/tui/services/commands.py` (it removes the `op.remove_children()` call from the clear path); whether the 78-pass run included it is unrecorded, so C2 evidence holds for an unrecorded tree. `clear-timeout-verification/tree-state.txt` records HEAD and the diff at review time only. Task C-T6 owns that edit. Fix commit: `5b5f7ec4a42`. The `clear-timeout-verification/` directory is untracked until the next commit. Baseline and final runs used a working tree with uncommitted changes in other files; the per-run tree state is unrecorded, so the 14-failure comparison holds for that tree only.
Date: 2026-10-17 (user request: fix the `/clear` crash shown in a screenshot; the screenshot is not retained).

Status: C1a, C1b, and C2 pass on the recorded completion tree. This document is the single owner specification; no second criteria list is required.
## Recovery criteria

This specification owns the following checks. Historical unit evidence remains
bounded by the unrecorded test trees described above.

- **C1a — Failed reset recovery (unit).** Precondition: the existing mock app,
  mocked message and composer widgets, and `cli.new_session` raising the
  injected `TimeoutError` or `RuntimeError`. Action: directly await
  `CommandsService.handle_clear_tui()`. Result: the method returns without
  raising, assigns message opacity 1.0, calls composer focus and the failure
  flash, logs the traceback, and clears the animation guard. Fail if any
  result is absent. Verification: `tests/tui/test_clear_session_failure.py`
  and `clear-timeout-verification/regression.log`. This unit criterion does
  not establish command dispatch, mounted behavior, or terminal usability.
- **C1b — Terminal failure recovery.** Precondition: a scratch profile in a
  real terminal with the C-T4 timeout injection. Action: submit `/clear` and
  wait for the worker's failure. Result: the app remains open, messages have opacity 1.0, composer focus
  returns, the animation guard clears, the failure flash appears, and
  subsequent typing appears in the composer without a fatal `WorkerFailed`.
  Fail if the app exits, focus or opacity is wrong, or typing is lost.
  Verification: C-T4 retains captures, OS, terminal type, dimensions, revision,
  injected wrapper, and observed state under `clear-timeout-verification/`.
- **C2 — Successful reset.** Precondition: a mounted Textual app with messages
  and a successful session reset. Action: submit `/clear` through command
  dispatch and await completion. Result: `new_session(silent=True)` is called once, the prior visible transcript clears through its archive
  owner, the existing "✨  Fresh start!" flash appears, the composer receives focus,
  and the animation guard clears. Fail if any result is absent. Verification:
  C-T5 names the completing regression and C-T7 records its output on the
  recorded tree. Historical partial checks do not prove this criterion.

The archive service (`prepare_session_transition` in the transition barrier) owns failed-transition gating; preserve that state. The Retry path is out of scope: it recovers a gated transition, and this plan covers only the clear worker failure (owner of Retry: the archive service).

## Execution tasks

The table owns execution order and evidence for these criteria.

| Task | Criterion | Dependencies | Change | State | Verification | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| C-T1 | C1a, C2 | None | Record targeted baseline | complete | 76 pass; 14 failures (listed by node ID) | `clear-timeout-verification/baseline-summary.txt` |
| C-T2 | C1a | C-T1 | Recover clear worker failure | complete | Both parametrized cases pass (`TimeoutError()` and `RuntimeError("synthetic failure")`) | `clear-timeout-verification/regression.log` |
| C-T3 | C1a, C2 | C-T1, C-T2 | Run the final test command | complete | Scope: the test run only. 78 pass, same 14 baseline failures (stored). The diff, skill-update and skill-link checks passed but their output was not stored, so they are unverified and move to C-T7 | `clear-timeout-verification/final-summary.txt` |
| C-T4 | C1b | C-T2 | Verify live-terminal timeout recovery | complete | Scratch profile, one-shot archive timeout; app stays open, opacity 1.0, focus and typing restored, guard clear, flash visible, traceback logged, no WorkerFailed | `clear-timeout-verification/live-result.json`, `live-recovered.json`, `live-typed.json`, corresponding `.term` captures and `live_probe/sitecustomize.py` |
| C-T5 | C2 | C-T3, C-T6 | Verify successful reset through slash dispatch | complete | `test_clear_success_removes_prior_archive_and_restores_composer` passes alone and in the final run; checks archive removal, new session, flash, focus and guard | `clear-timeout-verification/success-regression.log`, `completion-tests.log` |
| C-T6 | C2 | None | Review clear-path removal of `op.remove_children()` | complete | Retain the hunk: `complete_session_transition` owns retired transcript removal. C-T5 proves removal through that owner | Completion work below; `completion-tree-state.txt` |
| C-T7 | C2 | C-T5, C-T6 | Verify the recorded completion tree | complete | 95 passed, no failures or skips; one existing resource warning. Diff and skill-link checks pass | `clear-timeout-verification/completion-tests.log`, `completion-tree-state.txt`, `skill-links.log` |

## Evidence

Test mapping for C1a: `tests/tui/test_clear_session_failure.py` asserts `new_session` is called with `silent=True`, opacity returns to 1.0, composer focus, the failure flash, the logged traceback (`log.exception`), and the animation guard reset.

The local error log (path not retained) records archive preflight `TimeoutError` followed by fatal
`WorkerFailed` on 2026-10-17. The storage timeout cause is unverified.
The full TUI directory is excluded by repository instructions; use targeted tests.
No deployment or durable schema change occurs. Revert this patch to roll back.

Baseline: `scripts/run_tests.sh tests/tui/test_slash_command_overlays.py
tests/tui/test_inline_image_bar_lifecycle.py tests/tui/test_transcript_sessions.py`.
Result: 76 passed, 14 failed; `clear-timeout-verification/baseline-summary.txt` records the failed node IDs. The full log was in `/tmp` and is not durable.
The baseline log showed image-bar `NoneType.color` errors; the full log is lost, so this cause is unverified. The 14 failing node IDs are in `baseline-summary.txt`.

Regression: `scripts/run_tests.sh tests/tui/test_clear_session_failure.py::test_clear_reset_failure_preserves_messages_and_focus_for_recovery`.
Result: 2 passed; `clear-timeout-verification/regression.log` records output.
Environment: repository test wrapper, local virtual environment, Python 3.11.
`git diff --check` passed on 2026-10-17 (output not stored). Live-terminal state: see task C-T4.

Final: baseline command plus `tests/tui/test_clear_session_failure.py` reports
78 passed and the same 14 failed tests, with no skipped tests, in
`clear-timeout-verification/final-summary.txt`. C1a passes injected-failure checks; C2 retains
passing slash/session coverage (`test_clear_returns_true` and `test_clear_prevents_reentry_while_in_progress` in `tests/tui/test_slash_command_overlays.py`; a test that runs a successful reset to completion is not named, so C2 is partial). Live terminal acceptance remains unverified.
`~/.agents/bin/agents-links check` passed on 2026-10-17 (revision not recorded).
Existing `NoMatches` catches in the clear command remain unchanged; missing
optional widgets explain those catches. No dependency changes occur.

Hygiene: the TUI skill records reusable failure handling. Project, feedback,
user, and reference memory updates are skipped: no new fact absent from code
and this evidence requires a separate memory record.

## Review closure — 2026-10-17

Pass 12 reports zero findings. Implementation and acceptance remain partial; pending execution tasks retain their states.
The [continuation record](2026-10-17-spec-review-continuation-plan.md) owns review evidence.

## Completion work — 2026-10-17

Success requires current-tree evidence for C1a, C1b, and C2. The targeted
baseline runs before test changes. The full repository suite is excluded
because repository instructions require targeted Textual checks.
Archive ownership review: `TranscriptService.complete_session_transition`
removes retired children and retains live infrastructure. Retain the command
hunk that removes the obsolete disabled-archive branch; C2 verifies archive
removal through the owner. No archive lifecycle change is required.

Current-tree baseline: the C-T3 command reports 94 passed and one resource
warning, with no failures or skips (`clear-timeout-verification/current-baseline.log`).
The historical 14 failures no longer reproduce. C-T7 compares against this
baseline; its expected result is 95 passed after C-T5 adds one test.
The successful-reset regression passes individually. Its first assertion used
Textual's retained `is_mounted` flag and failed after successful reset. The
corrected assertion checks membership in the current output tree.

## Completion evidence

C1a passes both injected exceptions in the final targeted run. C2 passes
`test_clear_success_removes_prior_archive_and_restores_composer` through real
slash dispatch and an archive-backed reset callback. The callback substitutes
for the CLI method and performs the real archive preflight and completion.
C1b passes the supported CLI launcher in a tmux terminal at 120×40 with
`TERM=xterm-256color`, Python 3.11.13, and reduced motion. The scratch-only
wrapper raises one `TimeoutError` from `prepare_session_transition`; the real
CLI bridge delivers it to the clear worker. One mounted message panel returns
to opacity 1.0. The terminal captures show preserved messages, the failure
flash, and subsequent composer typing. The probe checks the traceback and
absence of `WorkerFailed`. It removes its tmux session after the check.

`completion-tree-state.txt` records the source revision, workspace status,
diff check and SHA-256 runtime file fingerprints. Unrelated runtime edits
remain outside this commit; this evidence applies to the recorded workspace.
The final targeted run reports 95 passed, zero skipped, and one pre-existing
`coroutine 'AsyncMockMixin._execute_mock_call' was never awaited` resource warning. The baseline
reports the same warning. Production storage-delay causes and Retry behavior
remain outside this specification; this acceptance uses an injected timeout.
No launch timing or slash-confirmation acceptance is claimed.

Skill hygiene: the canonical TUI skill records worker selection and current
widget-tree assertions; skill-link checks pass. Memory updates are skipped:
no new project fact absent from code, this specification, or git history
requires a separate record. Existing optional-widget `NoMatches` catches in
the clear command remain unchanged. No dependency changes occur.
