# TVV diagnostic follow-up

Two local mechanisms reproduce. Offscreen removal and range-spacer updates
paint before source-anchor compensation. A context-free archive mount fails
while composing code controls. The original upstream context-loss trigger
remains unconfirmed. No runtime fix or third scoped-suite run executes.

## Runs and results

The runs use the dirty `dev` worktree based on `029a1291613`, Linux, Python
3.11.13, and Textual 8.2.8. `metadata.json` records the environment.
Synthetic source text enters the supported Textual app through existing
archive test helpers. These are diagnostic procedures, not passing acceptance.

| Directory | Setup | Observed result |
| --- | --- | --- |
| `assistant/` | 120 code lines, 80×24, anchored, effects off | `print(93)` moves from row 0 to row 1 at frames 40, 41, 57, 68, and 75. |
| `reasoning/` | Same size and source length, reasoning channel | Anchored marker disappears at frames 25–26 and moves one row at frames 32, 46, 58, and 70. |
| `context/` | Effects on, 160×48, unforced paging scenario | Scenario returns without a recorded error or timeout; mounts and composition retain app context. |
| `context-observed/` | Unforced paging with schedule-call tracing | Scenario completes; recorded archive mounts and composition retain app context. |
| `context-missing/` | Forced empty context around the whole scenario | Rejected as an archive-mount reproduction: the test driver's resize/render path raises `LookupError`. |
| `context-mount-control/` | Forced empty context only around archive mounting | `HistoricalEntry.compose` records absent app context. `Horizontal.__enter__` raises `NoActiveAppError`; reconciliation waits in `restore_anchor` at the 12-second bound. |

## Confirmed geometry ordering

The assistant marker remains at row 0 through frame 39. At frame 40, the top
spacer grows from 60 to 61 rows. The code view remains revision 121 with the
same identity, but its top moves from -94 to -93 while scroll remains 159.
Frame 42 restores scroll to 160 and returns the marker to row 0.

The reasoning trace isolates removal. Frames 23–24 show revision 120 at
y=-95 with scroll 164. The user entry above it leaves the active views before
frame 25. The same code view then moves to y=-99 while scroll remains 164.
Frames 25–26 omit the marker. Frame 27 restores scroll to 160 and returns
the code view to y=-95. Both probes record `anchored` at measurement start.

`window.py::reconcile` calls `hold()` after asynchronous removals. It also
updates range spacers and page controls before the final `restore_anchor`,
which waits for a refresh before correcting scroll. Restoration after those
paints cannot meet the every-paint requirement. The revised TVV-2 section
owns the proposed synchronous compensation boundaries and named assertions.

## Confirmed context boundary and remaining unknown

The mount-only control records `active_app=false` for the archive mount and
the attached `HistoricalEntry` composition. The new `Horizontal` has no
parent from which to recover app identity. Textual's message-pump context
sets `active_message_pump`; its app context also sets `active_app`.
Child tasks inherit the context used while registering their widgets.

The TVV-3 proposal establishes app context at `_mount_ordered`. The two
unforced completions do not explain the earlier natural failure. The
receipt callback in `ArchivePresentation._load` is a lead: it schedules a
retry from the writer thread without entering app context. This report does
not claim that callback caused the recorded failure.

## Evidence and limits

`metadata.json` records exact invocations, environment, and current source
hashes. Each run retains compressed frame and event payloads, source bytes,
result JSON, and a sanitized process log. Read compressed files with
`gzip -dc PATH.gz`. Existing raw evidence outside this directory is unchanged.

Probe instrumentation changes between runs. The first assistant/context runs
precede schedule tracing. The rejected control clears the whole scenario
context; the final probe clears only mounting context. Source hashes are
recorded after execution, not from immutable before-run snapshots. The
retained evidence supports diagnosis; it does not replace acceptance on a
fixed runtime revision. The script exits successfully after recording an
expected diagnostic failure; inspect each result file for the flow outcome.

No runtime source, existing test, resource policy, follow-state owner, or
live-tool placement rule changes. The new regression tests and runtime fixes
remain proposed. The third scoped-suite approval remains pending.

## Verification and next action

Final document checks confirm local link targets, eight criterion evidence
rows, five task IDs, and the revised 34-case estimate. All 32 retained
evidence/report files parse and contain no absolute home-directory path.
The diagnostic probe passes a Python syntax check. `agents-links check` and
scoped `git diff --check` pass. The project default test search covers
`tests/`, so it does not exercise this new probe under `specs/`. Existing
tests remain unchanged; baseline, single-test, final-suite, and PTY checks
are skipped for this diagnostic-only change.

Review the revised TVV-2 geometry and TVV-3 mounting-context proposals before
implementing either change. Keep the original context-loss trigger open.
The canonical TUI skill and handover record the diagnosis. Memory, feedback,
role, and reference additions are skipped: tracked owners contain these
findings, and no new lasting fact requires another owner.
