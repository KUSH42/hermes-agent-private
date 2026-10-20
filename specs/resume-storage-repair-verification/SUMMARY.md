# Resume storage repair verification

The repair lets the history reader prepare the resumed archive before the
session service reads its extent. All 65 final owner tests pass without skips.
Live-provider dispatch and the separate timer-paint handover remain
unverified. The repair changes no stored archive or model-message format.

## Cause and change

The runtime traceback reports `ArchivePreparing` from
`TranscriptService.complete_session_transition` before reader activation.
The old code removes the previous panel, then reads an unprepared index
outside its binding error handler. That exception leaves the new panel blank
and the transition gate closed. Input reports
`History storage pending; input paused`.

The extent read now follows the initial reader task, runs in a worker, and
remains inside the existing binding error handler. The reader retains
ownership of bounded preparation and its progress display.

## Checks and evidence

Base: `78d954a499a` on `dev`, with unrelated working changes preserved.
Environment: Python 3.11.13, Textual 8.2.8, Ruff 0.15.4, Linux.

| Check | Result | Evidence |
| --- | --- | --- |
| Four-file baseline | 61 passed, zero skips | `../transcript-paint-checkpoints-verification/resume-repair-baseline/` |
| Reproduction before runtime repair | Both 65-entry cases raise the runtime's `ArchivePreparing`; two empty cases pass | `reproduction.log`, `reproduction.xml` |
| Final focused regression | Four cases pass at 80×24 and 160×48 | `focused-bounded.log`, `focused-bounded.xml` |
| Four-file final | 65 passed, zero skips, failures, or errors | `../transcript-paint-checkpoints-verification/resume-repair-final/` |
| Ruff, syntax, whitespace, skill links | Pass | Commands below |

The final regression resumes empty and 129-entry archives. It verifies
multiple worker preparation batches, visible saved text, released input,
one queued message, user echo, assistant output, and target archive ownership.
Assistant output uses the mounted application with synthetic producer data;
the regression makes no provider request.

Earlier `red*` runs fail test-fixture assertions. Fresh appends keep a new
index ready, and preparation returns phase names such as `entries`.
The first repaired `focused` run reaches a fixture-count assertion: the
65-entry setup leaves only one reader batch after opening the capture.
The final fixture uses 129 entries. These runs remain local and do not count
as passing verification or separate reproductions.

The baseline collects the rollout file before the new test is written.
Its 13 rollout cases exclude the four new cases. Runtime hashes stay fixed
through the baseline; the test edit explains its test-file hash difference.

## Procedure and limits

The baseline and final use the existing
`transcript-paint-checkpoints-verification/run.py` runner with these files:

```text
tests/tui/test_transcript_sessions.py
tests/tui/test_transcript_rollout.py
tests/tui/test_transcript_query_scaling.py
tests/tui/test_session_resume.py
```

The focused command selects
`tests/tui/test_transcript_rollout.py::test_unprepared_resume_renders_history_and_admits_the_next_turn`
through `scripts/run_tests.sh`. Every run uses one worker, serial files,
CPUQuota=200%, MemoryMax=6G, MemorySwapMax=0, Nice=15, and idle I/O.
The runner or focused wrapper asserts the effective CPU, memory, and swap
limits before tests. The 30-second per-test timeout stays unchanged.
The baseline peaks at 175.7 MiB; the final run peaks at 213.8 MiB. Both runs
use zero swap. Final runtime and test hashes stay fixed through verification.
The 29 checked local documentation links resolve.

```bash
ruff check hermes_cli/tui/services/transcript.py tests/tui/test_transcript_rollout.py --output-format concise
venv/bin/python -m py_compile hermes_cli/tui/services/transcript.py tests/tui/test_transcript_rollout.py
git diff --check
~/.agents/bin/agents-links check
```

The full repository command includes the prohibited whole TUI selection,
so it does not run. No benchmark or timer-paint acceptance is renewed.
Existing exception handlers in the changed runtime file log, re-raise, or
document why the expected exception can be swallowed. No silent catch is
added. No dependency changes apply. Skill guidance is updated; new memory
entries are skipped because source, this report, and history own the facts.

Restart the Textual application to load the repair, then resume the stored
session. Recovery uses the earlier code revision and the same database;
never clear saved messages to recover from this failure.

The [execution plan](../2026-10-20-resume-storage-repair-plan.md) owns task
state and acceptance. Raw logs and XML remain local.
