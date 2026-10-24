# Archive session barrier execution plan


The current user requests the archive timeout fix after log inspection.
The session barrier contract in `docs/output-history-c.md`, Contract owners,
requires accepted archive work to commit before the session changes.
The shutdown drain interval must not reject a healthy pending session receipt.
A failed or stopped writer must still reject the transition and retain recovery
gating. The existing clear worker failure handler remains the crash guard.

| Task | Criterion | Dependencies | Change | State | Verification | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| C-T8 | Healthy writer completes the session barrier after a drain interval | None | Record baseline and reproduce a delayed receipt | complete | Delayed receipt test fails before the fix | Baseline: `scripts/run_tests.sh tests/tui/test_transcript_sessions.py tests/tui/test_clear_session_failure.py tests/tui/test_transcript_capture.py -q`: 29 passed, no skips |
| C-T9 | Failed writer preserves the parent session and recovery gate | C-T8 | Wait for healthy receipts and reject failed writers | complete | Focused delayed and failed receipt tests pass | Both named tests pass (2 passed, no skips) |
| C-T10 | Existing capture and clear behavior passes | C-T9 | Run targeted final checks and update the TUI skill | complete | Baseline command passes with new tests; diff and skill links pass | 31 passed, no skips; diff and skill links pass |

The full suite is excluded because repository instructions require targeted
TUI tests. Live terminal acceptance remains unverified. No schema, deployment,
or dependency change occurs. Revert only this follow-up patch for recovery.

Related work: [clear failure recovery](2026-10-17-clear-timeout-plan.md)
owns the existing clear worker exception guard. This follow-up tracks the
archive receipt wait independently.

Evidence: Python 3.11.13, local virtual environment, repository test wrapper.
The delayed-write regression fails before the fix with the preflight timeout
logged. Both new regressions pass after the fix. The original storage delay
cause remains unverified; the log contains no writer stack at timeout.

Final verification on 2026-10-17 uses HEAD
`75e526cfb78033d099fd054058fc1197d9723ba6` plus the working tree changes.
Command: `scripts/run_tests.sh tests/tui/test_transcript_sessions.py
 tests/tui/test_clear_session_failure.py tests/tui/test_transcript_capture.py -q`.
Result: 31 passed in 4.31 seconds, no skips. `git diff --check` and
`~/.agents/bin/agents-links check` pass. Other working tree changes remain
outside this commit; these results describe that combined local tree.

The healthy writer wait has no fixed overall deadline. Input stays gated while
its durable commit remains outstanding. A storage call that never returns and
reports no failure still requires external diagnosis; this patch does not prove
storage health. The existing clear exception guard covers a rejected transition.

Hygiene: the TUI skill records the reusable policy and fixture details.
Project, feedback, user, and reference memory updates are skipped because this
change adds no lasting fact absent from source, the skill, and git history.
No new silent catch is added. Existing shutdown-loop and unavailable-widget
catches in the changed service remain unchanged.
