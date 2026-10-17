# Clear timeout recovery specification and execution plan

**Status:** APPROVED
**Implementation:** partial
**Acceptance:** partial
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

Status: C1a complete (unit evidence); C2 partial (no named test runs a successful reset to completion); C1b unverified. This document is the single owner specification; no second criteria list is required.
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
| C-T4 | C1b | C-T2 | Reproduce the failure in a live terminal and confirm recovery | pending | Precondition: a live-terminal run is authorized. Next action: run `/clear` against a scratch `HERMES_HOME` with a forced archive timeout. Injection method: patch `TranscriptService.prepare_session_transition` (`hermes_cli/tui/services/transcript.py`; the clear worker reaches it through `cli.py` `run_coroutine_threadsafe(...).result()`) to raise `TimeoutError` through a scratch-only wrapper; do not edit production code. Expected: TUI stays open, opacity 1.0, composer focused, and the failure flash that `handle_clear_tui` shows (its source string in `services/commands.py` is the check; record the exact text in the evidence). | none yet |
| C-T5 | C2 | C-T3, C-T6 | Add or name a test that runs a successful reset to completion | pending | The named test passes. It asserts that `new_session(silent=True)` is called once, the existing "✨  Fresh start!" flash shows, and the composer is focused | none yet |
| C-T6 | C2 | None | Review the uncommitted clear-path removal of `op.remove_children()` within the clear-timeout workstream; retain or revert that hunk only after checking archive ownership and C2 | pending | This workstream owns the hunk for review; authorship and whether the old run included it remain unknown. Record its disposition and successful-reset evidence before C-T5/C-T7 complete | `clear-timeout-verification/tree-state.txt` (review-time HEAD and diff only; untracked until commit) |
| C-T7 | C2 | C-T5, C-T6 | Rerun the C-T3 command on a recorded tree and store `git rev-parse HEAD`, `git status --short`, `git diff --check` and `~/.agents/bin/agents-links check` output in `final-summary.txt` | pending | pass count equals 78 plus the tests C-T5 adds, with the same 14 baseline failures, on the recorded tree | none yet |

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
