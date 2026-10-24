# TVV-T1 reconstructed before-fix baseline

TVV-T1 baseline collection is complete. This new experiment establishes
before-fix attribution; it does not recover the original dirty baseline.
The selection reports 15 passed and 13 failed, with zero skips. One failed
case reaches the harness's 12-second watchdog; no runner timeout occurs.
Overall runtime acceptance remains failed. Full-suite and new terminal
acceptance remain unverified by this experiment.

## Source identity and procedure

The [manifest](manifest.json) owns the exact invocation, source commits,
patches, fixture, matrix, and scope. Runtime `14aa2214873` precedes both
TVV fixes. The unchanged harness comes from `b87d5f20f8f`; its complete
addition is retained in [harness.patch](harness.patch) and
[frame_harness.py](frame_harness.py). The runtime patch is empty. This is a
new clean-runtime reconstruction with later instrumentation. The original
dirty runtime/harness pair and its two timeout dispositions remain unknown
and unchanged. No requirement is waived and no historical run is relabelled.

The separate export uses a pinned Git archive. The archive hash and five
owner/harness hashes precede execution. All five hashes match afterward.
The hashes cover anchor.py, window.py, replay.py, services/transcript.py,
and the harness; they do not certify every exported file after execution.
The [environment](environment.json) records resolved dependencies, local
editable-source handling, executable paths, module origins, and settings.
Module checks select the exported snapshot rather than the shared checkout.
Synthetic HOME and HERMES_HOME directories isolate application data.

The experiment runs once through scripts/run_tests.sh. No repository runtime
or test source changes. The [result](result.json) records UTC boundaries,
monotonic elapsed time, exit status 1, and all 28 outcomes. It retains
28 paint traces and 28 source snapshots, with 1577 painted frames.
The [log](pytest.log.gz) and [JUnit report](junit.xml.gz) retain failures.
The exact command is recorded before execution in the manifest.

## Case dispositions and limits

[The case inventory](dispositions.json) owns all 28 outcomes, trace links,
source links, and failure dispositions. The 16 investigation cases cover
four flows at both required sizes with effects off and on. Fifteen complete.
Overflow at 160×48 with effects on stops at initial settle: the watchdog
records restore_anchor waiting on Event.wait, then teardown raises
NoActiveAppError in HistoricalEntry.compose at the Horizontal code controls.
Its 62-frame trace is incomplete. User input and rejoin in that case remain
unexercised. This new reproduction does not prove the original natural
context-loss trigger or the headless End-delivery contract.

All eight revision cases fail their per-paint marker assertion. Their source
snapshots retain print(101); each inventory row identifies the first bad
frame. This reproduces transient replacement loss rather than accepted-byte
loss. Both unchanged-anchor cases move scroll upward by ten rows. Both
growth cases fail the required located-read assertion; the later painted-row
assertion does not run. Their results prove neither passing growth behavior
nor a measured amount of growth-related drift. The baseline failures remain
retained; no test or runtime change hides them.

The repaired-run [approval report](../../../approval-followup/SUMMARY.md)
records passing scoped assertions at the committed repaired runtime and
separate visual failures. The
[post-repair baseline](../new-baseline-b87d5f20/SUMMARY.md) uses the same
committed harness and reports 16 passing investigation cases. These are
separate experiments, not a new controlled performance comparison.

## Completion boundary and verification

TVV-T1 owns the recorder, failing regressions, and before-fix baseline.
The manifest, regression failures, and all four flow dispositions supply
that evidence. A failed baseline is expected evidence for this task.
TVV-T3/T4/T5 and their child specs retain runtime repairs and acceptance.
TVV-1-AC1, TVV-2-AC2, and TVV-3-AC1 do not become passing through this run.
The earlier historical-provenance gap remains explicit in TVP.

[Validation](validation.json) records document and evidence checks.
The full default suite is excluded by the targeted TUI policy and this
unchanged-runtime evidence scope. No test changes require a single-test run.
No final runtime suite or new PTY run occurs. Existing terminal evidence
remains in the parent; this experiment adds none. No deployment, dependency,
exception-handler, or durable application-data change occurs. Recovery
removes only this experiment's evidence and tracking patch.

Skill changelog, project memory, feedback memory, and user/reference memory
updates are skipped. The tracked evidence owns these findings; no new API,
shared rule, or project fact absent from source and Git history needs a copy.
