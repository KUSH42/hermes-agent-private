# Archive navigation race execution plan

The user reports intermittent missing history, stalled loading, and scroll
jumps during archive loading and unloading. The existing contract in
`docs/output-history-c.md`, Contract owners, requires the latest request to
win and failed reads to preserve the viewport and focus.

This plan tracks diagnosis and a bounded correction, without changing that
contract. Storage latency and live-terminal acceptance remain unverified.

| Task | Criterion | Dependencies | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| AN-1 | Newest navigation wins | None | Reproduce delayed lookup ordering | complete | Baseline window, anchor, lifecycle, navigation tests pass; delayed older lookup cannot replace newer target |
| AN-2 | Newest navigation wins | AN-1 | Correct confirmed stale request mutation | complete | New regression fails before correction and passes afterward |
| AN-3 | Existing residency and navigation remain valid | AN-2 | Verify correction and record evidence | complete | Same targeted baseline passes without skips; skill links and scoped diff check pass |

Evidence begins at revision `2c7db39dc78` plus unrelated working tree edits.
No deployment, schema, or dependency change is planned. Recovery reverts only
this task's correction. The full TUI suite is excluded by repository rules.
A passing regression does not establish the cause of all reported symptoms.

AN-1 evidence: 43 baseline tests pass in 6.61 seconds, no skips.
All four delayed-lookup regressions fail before correction: an older seek
returns success after a newer seek or return to live output completes.
Commands use `scripts/run_tests.sh` with the four transcript test files,
then `tests/tui/test_transcript_window.py::test_delayed_seek_cannot_replace_newer_navigation`.

AN-2 evidence: all four initial regressions pass after correction in
2.00 seconds, no skips. Page-control cases extend the same regression.
The controller now owns navigation order before asynchronous reads.
No concept change is required; the existing latest-request contract applies.

AN-3 evidence on 2026-10-17: Python 3.11.13, local virtual environment,
repository hermetic wrapper with four workers. The expanded regression passes
6 cases in 2.67 seconds, no skips. Final command:

```bash
scripts/run_tests.sh tests/tui/test_transcript_window.py tests/tui/test_transcript_anchor.py tests/tui/test_transcript_lifecycle.py tests/tui/test_transcript_navigation.py -q
```

Result: 49 passed in 7.61 seconds, no skips. Scoped `git diff --check` and
`/home/xush/.agents/bin/agents-links check` pass. The baseline command is the
same final command before this correction: 43 passed, no skips. No unrelated
working tree files are included in this task's commit.

Acceptance is partial: controlled lookup ordering and existing targeted
behavior pass. Live-terminal symptoms, blocked storage calls, and the cause
of every reported loading or unloading symptom remain unverified. Next action:
restart Hermes with this correction and reproduce archive scrolling and page
changes in a live terminal. Capture the action sequence and archive reader
state if loading still stalls. Canceled reads continue to hold reservations
until their worker returns; this correction does not change that resource rule.

Hygiene: the canonical TUI skill records the new navigation owner and test
pattern. Project, feedback, user, and reference memory updates are skipped:
the findings are recorded in source, tests, the skill, and git history.
Existing cancellation catches log or explain expected cancellation. No new
error-handling block or silent catch is added. No dependency changes occur.
