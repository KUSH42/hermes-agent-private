# Clear timeout recovery execution plan

The user requests a fix for the `/clear` crash shown in the screenshot.
This plan tracks implementation, not a new behavior specification.

Owner: `docs/output-history-c.md`, Contract owners, session transition barrier.
Base: `dev`, `370b5d19463`, with existing working changes preserved.

Acceptance C1: A failed session reset leaves the TUI running, restores message
opacity and composer focus, resets the animation guard, and reports failure.
Acceptance C2: A successful reset retains existing clear behavior.
The archive service owns failed-transition gating and Retry; preserve that state.

| Task | Criterion | Dependencies | Change | State | Verification |
| --- | --- | --- | --- | --- | --- |
| C-T1 | C1, C2 | None | Record targeted baseline | complete | 76 pass; 14 existing image-bar failures |
| C-T2 | C1 | C-T1 | Recover clear worker failure | complete | Both failure regression cases pass |
| C-T3 | C1, C2 | C-T2 | Verify and update TUI skill | complete | 78 pass, same 14 baseline failures; diff and skill links pass |

## Evidence

The local error log records archive preflight `TimeoutError` followed by fatal
`WorkerFailed` on 2026-10-17. The storage timeout cause is unverified.
The full TUI directory is excluded by repository instructions; use targeted tests.
No deployment or durable schema change occurs. Revert this patch to roll back.

Baseline: `scripts/run_tests.sh tests/tui/test_slash_command_overlays.py
tests/tui/test_inline_image_bar_lifecycle.py tests/tui/test_transcript_sessions.py`.
Result: 76 passed, 14 failed; `/tmp/hermes-clear-baseline.log` records output.
All failures are existing image-bar `NoneType.color` errors.

Regression: `scripts/run_tests.sh tests/tui/test_clear_session_failure.py::test_clear_reset_failure_preserves_messages_and_focus_for_recovery`.
Result: 2 passed; `/tmp/hermes-clear-regression.log` records output.
Environment: repository test wrapper, local virtual environment, Python 3.11.
`git diff --check` passes. No live terminal reproduction has run.

Final: baseline command plus `tests/tui/test_clear_session_failure.py` reports
78 passed and the same 14 failed tests, with no skipped tests, in
`/tmp/hermes-clear-final.log`. C1 passes injected-failure checks; C2 retains
passing slash/session coverage. Live terminal acceptance remains unverified.
`~/.agents/bin/agents-links check` passes.
Existing `NoMatches` catches in the clear command remain unchanged; missing
optional widgets explain those catches. No dependency changes occur.

Hygiene: the TUI skill records reusable failure handling. Project, feedback,
user, and reference memory updates are skipped: no new fact absent from code
and this evidence requires a separate memory record.
