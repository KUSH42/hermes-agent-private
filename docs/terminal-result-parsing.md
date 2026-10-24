# Terminal result parsing verification

The [terminal parsing spec](../../2026-10-10-b-terminal-result-parsing-spec.md)
is IMPLEMENTED. The [pipeline handover](../../2026-10-10-textual-pipeline-handover.md)
records the external spec lifecycle and the approved archive-owner expansion.
Evidence date: `2026-10-10T08:44:17Z`.

## Behavior

`cli.py::_parse_terminal_result` owns terminal display parsing. Valid empty
objects return `[]`. Malformed JSON, non-object JSON, and invalid text fields
return `None`. Visible text retains its existing line layout. Completion keeps
its existing warning and live-stream gate, raw result, and execution outcome.

Empty archive display projections remain sealed and empty. Raw final JSON
remains intact in its separate source. Regression checks exposed an A/C defect:
tool source-copy selected the result envelope despite capture recording a
`stream-copy` owner. The user approved fixing that owner on 2026-10-10.
`SessionDB.transcript_freeze_copy_plan` now prefers the recorded `stream-copy`
source and retains the existing display-source fallback for other entries.
Display-copy still reads its projection. No schema or stored source changes occur.

## Verification

The implementation adds 13 test functions: the 12 specified regressions plus
one regression for stream-copy when visible final projection text differs.

- Specified targeted baseline: 412 passed in 14.47 seconds.
- Archive store baseline before its owner change: 6 passed in 1.00 second.
- Six focused checks, including the individual warning test: 6 passed in
  1.16 seconds.
- Final targeted verification: 459 passed in 14.22 seconds. No skipped tests
  or expected failures.

The final command includes the archive store because the approved expansion
changes its source-copy query.

```bash
scripts/run_tests.sh tests/tui/test_term_completion_fallback.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_tool_call_state_machine.py tests/tui/test_transcript_capture.py tests/tui/test_transcript_replay.py tests/tui/test_transcript_copy.py tests/tui/test_invariants.py tests/tui/test_transcript_store.py
```

The final log is `/home/xush/.hermes/term-parse-verification/final.log`.
Initial focused tests exposed fixture errors: off mode bypasses parsing, and
`Tool loop guidance` is not a recognized guardrail suffix. Corrected fixtures
use compact mode and the regex owner's warning suffix. Initial archive checks
exposed the source-selection defect; the approved owner fix resolves those checks.

The full TUI tree is excluded by the project testing rule. The broad non-TUI
suite was not run for this scoped TUI change. Existing silent exception catches
remain in `cli.py` and `hermes_state.py`; the changed blocks add no silent catch.
The concept document remains unchanged. No dependency or configuration changes
occur. Skill entries record the parser and archive-copy contracts. Feedback
memory is skipped because the task introduces no reusable user correction.
