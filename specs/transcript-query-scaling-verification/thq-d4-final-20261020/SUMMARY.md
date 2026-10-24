# THQ-D4 final verification — 2026-10-20

THQ-D4 is complete on source `daa1ffb9b90`: the 32-case matrix, one
combined selection, and one harness-only log retry pass. All four corrected parent terminal settings pass after the user authorizes
a probe timing correction. All five THQ acceptance criteria pass their
scoped checks. THQ-T3 is complete; THQ-D14 stays blocked on its separate
frame-gap result. The
[retry report](retry-20261020/SUMMARY.md) owns the latest commands, results,
and next decision. The [spec](../../2026-10-18-transcript-query-scaling-spec.md)
owns task state. The sections below retain the original failed log attempt.

## Execution

Run the 32-case resource matrix, then the one approved combined functional
selection, then the THQ-D13 real-session check. Run tests serially in one
process, with no concurrent benchmark or Hermes session. Keep source and
tests unchanged. No implementation or review pass belongs to this task.
The spec row owns expected results; this report records evidence.

Before launch, available RAM is 12,820 MiB; swap use is 9,470 MiB.
The resource preflight verifies CPU `200000 100000`, memory 6,442,450,944
bytes, swap 0 bytes, nice 15, and idle I/O priority. These limits leave
capacity for desktop use; responsiveness is unverified.
An initial preflight verifies the three cgroup limits but fails its PID
checks because `systemd-run` expands `$$`. The corrected check uses
`os.getpid()` and passes. Neither preflight starts pytest.
The Hermes background terminal tool is unavailable; the command tool
tracks the waiting transient service.

Full repository baseline and final suites are excluded by the project's
Textual testing rules. No code or test changes occur, so there is no new
single-test regression to run. Parent terminal frames and real-provider
behavior remain unverified. No push runs.

## Resource matrix

All 32 cases pass in 1,164.90 seconds, with zero failures, errors, or
skips. Each case completes two cycles of 100 movements. The result is
16 untraced timing cases and 16 traced memory cases.
Worst warm p95 is 65.778 ms; worst cold p95 is
176.103 ms. The largest untraced frame gap is
70.155 ms, which fails the accepted 33 ms
gap. That gap does not fail THQ-AC3; THQ-D14 stays blocked.

| Timing case | p95 ms, cycles 1/2 | Largest gap ms, cycles 1/2 |
| --- | --- | --- |
| active-bash 160×48 cold | 127.766/176.103 | 54.263/70.155 |
| active-bash 160×48 warm | 47.630/45.931 | 47.968/34.458 |
| active-bash 80×24 cold | 55.402/78.890 | 46.015/34.602 |
| active-bash 80×24 warm | 36.792/36.306 | 18.002/30.201 |
| large-assistant 160×48 cold | 79.710/85.140 | 32.423/56.252 |
| large-assistant 160×48 warm | 39.379/37.756 | 34.045/21.216 |
| large-assistant 80×24 cold | 51.700/62.919 | 31.005/29.278 |
| large-assistant 80×24 warm | 36.613/35.910 | 19.244/21.795 |
| large-tool 160×48 cold | 35.576/33.754 | 28.770/14.704 |
| large-tool 160×48 warm | 38.543/37.309 | 20.112/17.747 |
| large-tool 80×24 cold | 34.700/34.476 | 20.686/29.057 |
| large-tool 80×24 warm | 36.129/36.133 | 21.130/17.251 |
| mixed-session 160×48 cold | 126.634/126.796 | 52.581/57.632 |
| mixed-session 160×48 warm | 36.456/36.116 | 24.582/28.949 |
| mixed-session 80×24 cold | 51.502/83.659 | 35.372/51.454 |
| mixed-session 80×24 warm | 65.778/37.143 | 33.475/33.847 |

`matrix-results.json` records all 32 results. `matrix-command.json`
records the invocation. Raw measurement JSON uses deterministic gzip
compression (`mtime=0`); each compressed payload passes an in-memory
round trip before writing. `artifact-manifest.json` records raw hashes
and byte counts. Commands name raw output paths; retained files add `.gz`.

The SQL owners and query-scaling test match `7424c908725`;
`git diff --name-only 7424c908725..HEAD -- hermes_state.py
hermes_cli/tui/transcript/store.py tests/tui/test_transcript_query_scaling.py`
prints no path. THQ-AC2 and THQ-AC5 retain their linked evidence.

The user approves up to 80 file reads for this task on 2026-10-20.

## Combined functional selection

The one approved selection passes: 736 passed, 32 benchmark cases
deselected, zero failures, errors, or skips in 803.40 seconds.
`combined-command.json` records the original 18 files plus
`tests/tui/test_gc_policy.py`, with the new XML path and serial runner
options. The running service verifies the same CPU, memory, swap, nice,
and I/O settings as the matrix. No second combined selection runs.

## Real-session result — original attempt

The harness exits 0, but the accepted log check fails. The 47,842-byte
log has one `Froze 237880 startup objects` line, zero `ERROR` records, and
two `Traceback` records. The trace has 444 `PASS-END` lines. The log is
below the cap owned by `cli.py:_TUI_LOG_MAX_BYTES`.

Both tracebacks belong to DEBUG records:

- `services/watchers.py:start_workspace_tracker` catches `git rev-parse`
  exit 128 and falls back to the working directory. The harness starts
  Hermes in its new `OUT` directory under `/tmp`, outside a Git repository.
- `kitty_graphics.py:_cell_px` logs `TIOCGWINSZ` failure with
  `OSError: [Errno 5] Input/output error` after the hangup signal.

These records still fail the accepted no-`Traceback` check. No log filter,
production change, threshold change, or retry occurs. The raw copies are
`real-session-tui.log.gz` and `real-session-trace.log.gz`.
`real-session-command.json` records the new scratch directory, private tmux
socket directory, fake server, and exact command. The running service
verifies the same resource limits as the test selections. Credentials are
removed before the harness starts.

The process monitor samples once per second. It observes exactly one
Hermes entry-point process and no other Hermes process. The owned process
is still exiting when the log is copied; a later process check confirms
that it exits. That cleanup observation is separate from acceptance.
The service is inactive, and no task-created Hermes process remains.

The four parent terminal settings do not run after this failure. Full
repository suites and real-provider behavior remain unverified. THQ-D14
stays blocked on the 33 ms frame-gap decision; this run does not change
that gate. No further review pass runs.

## Retry and parent verification — complete

The user asks to continue from the handover on 2026-10-20. The continuation
applies `proposed-harness-copy.patch` to the local harness and runs it once
in a new repository directory. The pre-teardown unfiltered log passes every
accepted check. The first parent setting fails an early causal assertion;
the user authorizes the timing correction, and all four corrected settings
pass. Read the
[retry report](retry-20261020/SUMMARY.md) before further work. Only the parent probe wait changes in the repository; production code,
tests, thresholds, and concepts remain unchanged. No second matrix, combined
selection, or log retry runs in this continuation.

## Maintenance — original attempt

The TUI skill records the resource-check and harness observations.
New memory entries and index writes are skipped: the spec, evidence,
skill, and Git history own these facts. No distinct user preference or
correction needs a new memory. The 80-file read approval is task-specific.
No dependency, schema, deployment, or durable-data change occurs.
No formatter runs; no applicable Markdown format command exists.
No production exception block changes. No push runs.

## Closing static checks — original attempt

The retry patch passes `patch --dry-run`; the local harness stays unchanged.
All 17 added local links resolve. The four TUI skill links pass
`agents-links check`. Staged whitespace checks pass. The added-text
credential and email scan passes; its first attempt misclassifies the
standard systemd UID unit as an email address. The corrected scan permits
that cgroup context only.

The staged change contains 51 files. Source and tests match the measured
revision. Existing SVG edits and earlier untracked evidence stay outside
the staged change. No runtime verification resumes after the failed
real-session check. The proposed retry awaits the user's decision.

Direct task-file audit: 72 files read and 88 files written, including raw
measurement files and compressed replacements. Counts exclude `SKILL.md`
reads, memory, search output, implicit runtime imports, and runtime scratch
creation. The harness also creates 639 scratch files outside the evidence
set; the scratch home stays outside the commit. Extra reads cover contracts,
test commands, harness code, and measurement data.
