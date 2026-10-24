# Transcript paint checkpoints — continuation, 2026-10-20

## Timer-to-paint continuation

The bounded [timer follow-up](../2026-10-20-transcript-timer-paint-plan.md)
repairs a proven screen-timer delay. Three independent untraced timing runs
pass the unchanged THQ-D6 gap gate. During the user-requested handover,
the matrix completes at `2026-10-20T12:25:13.039534Z`: all 32 cases pass,
with zero skips, failures, or errors. Terminal and final scoped functional
renewal remain unverified.
TPC-F1 remains open. The handover owns exact resume commands.

### Commit checkpoint, 2026-10-20

The user requests the remaining changes committed. `timer-commit-check`
runs `tests/tui/test_frame_scheduler.py` through the existing limited runner:
29 passed, zero failures, errors, or skips. Source hashes match before and
after; all memory-event counters are zero. The 30-second timeout stays fixed.
The preceding rendering selection passes 562 owner tests and four terminal
settings on the same timer code. Those checks do not renew the timer plan's
full frame, timing, or terminal acceptance. Earlier timing and matrix results
predate the rendering changes. TPC-F1 remains open.

Ruff passes on the screen, two test files, and diagnostic plugin. The runner
retains PLW1514 at line 15, an unchanged `read_text()` call without an explicit
encoding. The same check fails on HEAD, so this commit leaves that issue.

The commit includes the timer, production-screen test helper, trace runner,
referenced diagnostic plugin, and existing skill notes. Raw evidence remains
local. No runtime edit occurs during this commit task, so a new implementation
baseline and another full owner run are skipped. The existing pre-change
baseline above remains recorded. Memory and further skill writes are skipped
because no new reusable fact needs an owner beyond these files.

### Cause and regression

Textual 8.2.8 `Timer._run` skips an overdue deadline by advancing its count.
After a late screen callback, the next sleep can span two update periods.
`timer-diagnostic/timer.json` records a no-op timer update at +0.142 ms,
a 33.241 ms timer sleep at +0.150 ms, and dirty delivery at +0.199 ms.
The next timer update starts at +34.929 ms; paint follows at +35.024 ms.
Both timer callbacks record zero batches and no pending layout.
This confirms the timer's skipped deadline delays already queued paint.
The diagnostic's largest gap, 35.398 ms, also includes a suppressed timer
under a batch. The timer repair does not claim that every gap has one cause.

`test_late_screen_update_cannot_skip_an_extra_paint_period` controls the
timer module's clock and sleep. Both late-wake cases fail on the old screen
with a 33.167 ms wait. Both pass after `_HermesScreen._update_timer` sets
the existing timer's `_skip=False`. The test also checks that a clean timer
parks without replaying overdue callbacks. No frame clock or timer is added.
Textual retains its batch, active-screen, layout, dirty, and pause checks.

`WindowApp` now uses the production screen. Its old default was Textual's
base screen, which does not exercise this setting. The benchmark and mounted
history guards therefore use the repaired owner. The runner records both
the screen and helper hashes. Transcript controller, follow validation, and
source-byte processing stay fixed.

### Timing gate

Each invocation completes two cycles of 100 movements, without tracing or
`tracemalloc`. The benchmark checks policy p95; the separate THQ-D6 gate
checks the maximum gap. Benchmark exit status alone does not prove that gate.

| Invocation | Cycle p95, ms | Maximum paint gaps, ms | THQ-D6 |
| --- | --- | --- | --- |
| `timer-timing-1` | 136.484 / 142.559 | 29.016 / 22.472 | passed |
| `timer-timing-2` | 142.203 / 159.337 | 27.029 / 28.099 | passed |
| `timer-timing-3` | 126.624 / 170.384 | 22.201 / 30.342 | passed |

### Baseline and eligible-row failure

Before runtime edits, `timer-baseline` passes 27 scheduler cases and
65 window cases. The frame file passes 58 cases and fails
`test_investigation_flows_retain_painted_frame_traces[False-size1-delays]`.
`timer-baseline-remaining` passes 33 resource and 248 invariant cases.
The total is 431 passed, one failed, zero skipped, and 32 deselected.

The failure reports one bad frame, event sequence 1297, `anchor=None`,
`at_live_edge=True`, and missing `print(84)` at eligible row zero. This is a
new occurrence of the open failure in the effects-disabled 160×48 case.
No unchanged retry runs. Pytest's short tuple rendering truncates the full
dictionary, and this baseline lacks `TVV_TRACE_DIR`; its complete frame
cannot be recovered from that log. The runner now enables the recorder's
existing frame and event files for functional checks, including final renewal.
Benchmark controls stay unchanged. No eligible-row repair is claimed.

### Controls and pending checks

All invocations use the existing `run.py` resource wrapper: `CPUQuota=200%`,
`MemoryMax=6G`, `MemorySwapMax=0`, nice 15, idle I/O, and one serial pytest
process. The runner checks effective limits before pytest. Functional
timeouts stay at 30 seconds; benchmark cases use the existing 600-second
override. The environment uses Python 3.11.13 and Textual 8.2.8.
Ruff remains the host executable, version 0.15.4; tracked 0.15.10 is untested.

The default repository suite and real-provider behavior remain unverified.
The project prohibits a full TUI invocation; the affected five-file
selection is the scoped baseline and final check. The baseline uses 253.2 MiB
peak memory in its first service and zero cgroup swap. Limits preserve an
explicit ceiling; they do not prove desktop responsiveness.

The diagnostic plugin is `timer_probe.py`. It records deadlines, dirty
delivery, batch state, and paints without changing scheduling. Raw evidence
uses immutable `timer-*` output directories. Runtime and benchmark hashes
stayed fixed on base `f36027452ffc5a492dce416cc6f0a2732e1122eb` plus the
uncommitted changes. The completed matrix service is
`hermes-timer-matrix.service`; exec session 77640 is closed. All five
source/helper hashes match before and after that matrix. Rendering changes
postdate that evidence. Matrix
duration is 34 min 14.974 s; its 32 cases complete without skipped tests.

At handover, the observed matrix memory peak is 3,102,498,816 bytes,
with zero cgroup swap and zero memory-limit or OOM events. No task-created
process remains. Terminal and final functional evidence remain pending. The commit checkpoint
above records the source commit boundary. Canonical skill updates and link checks pass. New project,
feedback, user, and reference memory writes are skipped because source,
spec, report, and history own the facts. Syntax, local Markdown links, Ruff
on changed runtime/tests and the diagnostic helper, and whitespace checks
pass. The runtime file's existing right-click catch has an explicit
swallowing reason; this continuation changes no error-handling block.
The stopped candidate's historical results below stay valid.

## Failure investigation continuation

The user requests continuation starting with the failing test. Its cause does
not reproduce in the unchanged isolated node or the unchanged four-file
baseline. The assertion now reports the first complete bad frame and the
bad-frame count. Runtime source stays unchanged. This is a diagnostic change,
not a repair claim. The original failure and the separate failed timing gate
remain open; TPC-F1 tracks the investigation.

`failure-start` passes the effects-enabled 80×24 delay node with 106 captured
paints and no eligible-row mismatch. `failure-baseline` passes 405 tests,
with zero skips and 32 benchmark deselections. Its same delay scenario records
102 paints without a mismatch in file order. Passing invocations do not
replace the earlier failed selection or identify its cause.

After the assertion change, `failure-focused` passes that node again.
A synthetic check executes the changed assertion: a valid frame passes,
and a missing eligible row fails with the original message, mismatch count,
and complete first bad frame. The actual intermittent defect is not reproduced
by that synthetic check. `failure-final` passes the same four files:
65 window, 59 frame-continuity, 33 resource, and 248 invariant tests.
Both baseline and final total 405 passes, zero skips, and 32 benchmark
deselections. These passes leave the original failure unresolved. TPC-F1
stays blocked on a reproducing frame; no runtime repair is claimed.

All invocations use `run.py` and the existing resource wrapper, with host PATH
and `TVV_TRACE_DIR` pointing to each invocation's `frames/` directory. Effective
limits are two CPUs, 6 GiB memory, zero swap, nice 15, and idle I/O priority.
Files run serially with `-n 0`. Both functional timeout controls stay at
30 seconds. The baseline reports `Memory peak: 745.6M` and uses zero swap;
its memory event counters are zero. Final verification reports
`Memory peak: 739.8M`, zero swap, and zero memory event counters.
Available host memory before the baseline is 7,236 MiB; used host swap is
14,525 MiB. Source hashes match before and after
each completed invocation. Raw commands, XML, logs, frames, and event traces
remain in the four `failure-*` directories outside the commit.

The exact node is
`tests/tui/test_transcript_frame_continuity.py::test_investigation_flows_retain_painted_frame_traces[True-size0-delays]`.
Baseline and final use the runner's four default files. The unchanged runtime
is `6c10831d992`; only the frame-continuity assertion changes. No further
latency run, matrix, parent terminal check, or real-provider check runs.
The existing failed gap still stops the performance candidate under TPC-AC5.
Full repository suites remain unverified: the approved procedure uses four
targeted files and prohibits the full TUI directory. Ruff 0.15.4 supplies the
invariant check; the tracked 0.15.10 dependency remains unexercised.

All six recorded hashes match before and after final verification. The frame
test hash is `1abb459e4f000131a5e719773b32a4147088bdc5802a9bed20ea94d52ff3b27a`.
The canonical TUI skill and output-history reference record the richer failure
details. Skill-link, syntax, local Markdown file-link, and whitespace checks
pass. No exception block changes; the changed test file has no exception
handlers. Project, feedback, user, and reference memory updates are skipped:
the source, spec, report, and history own these facts. Memory searches find no
stale TPC entry. All task test services exit successfully; no task-created
process remains. Unrelated SVG edits and earlier evidence stay untouched.

## Earlier candidate continuation

Pinned temporary-anchor capture and exact source-byte checks are complete.
Acceptance fails: all six untraced maximum gaps exceed the unchanged THQ-D6
limit of 33 ms. One intermittent eligible-row failure also remains unexplained.
Matrix, terminal, affected parent, full-suite, and real-provider checks remain
unverified. The candidate stops under TPC-AC5; no further runtime fix runs.

The [approved spec](../2026-10-20-transcript-paint-checkpoints-spec.md) owns
requirements and execution state. TPC-T3 is complete; TPC-T4 and acceptance
closure remain blocked. THQ-D14 and motion D-11 stay open. THQ-D12 stays
undecided. No review loop, concept edit, branch switch, push, or rollback runs.

## Final runtime and safety evidence

`capture_anchor(store=False)` now reads the displayed source when pinned.
Storing callers keep their pinned early return. The source change is one
condition in `hermes_cli/tui/transcript/window.py`. The requested-seek test
now covers reading and pinned intent at both terminal sizes. Preparation
holds the old source row and reservations while spacer growth changes geometry.
Cleanup holds the restored destination. Reading and pinned checkpoint tests
compare settled `TranscriptStore.read_source` bytes with producer input.

The interrupted continuation already contains the corrected baseline and
initial regression evidence. `continuation-baseline/` records 402 passes,
one Ruff skip, and 32 benchmark deselections on unchanged runtime.
`pinned-baseline-regression/` fails because the temporary anchor is `None`;
`pinned-capture-fixed/` passes after the fix. The earlier `pinned-before-fix/`
attempt has a fixture assertion failure and is not the regression proof.

`continuation-focused/` passes all eight changed cases. All 38 TPC parameter
cases also pass within the final files. The renewed mutations fail at their
intended assertions: no checkpoint gives zero hidden-group paints; no immediate
follow leaves scroll 263 below maximum 270; no destination compensation fails
the target-frame assertion. `continuation-mutation-*` retains those failures.

The final four-file procedure stops after a frame-continuity failure. The two
unexecuted files then run once, separately. No broad selection repeats.

| File | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| `test_transcript_window.py` | 65 | 0 | 0 |
| `test_transcript_frame_continuity.py` | 58 | 1 | 0 |
| `test_transcript_resources.py` | 33 | 0 | 0 |
| `test_invariants.py` | 248 | 0 | 0 |
| Total | 404 | 1 | 0 |

The resource file deselects 32 opt-in benchmark cases. The failed node is
`test_investigation_flows_retain_painted_frame_traces[True-size0-delays]`.
Its assertion is `Eligible source rows must survive every paint`, at
`tests/tui/test_transcript_frame_continuity.py:523`. The same case passes
baseline and both unchanged isolated retries, in 3.79 s and 3.88 s.
These retries do not replace the failed selection or explain the missing row.
The second retry retains frames through `TVV_TRACE_DIR`; the failing selection
retains its controller work trace only. The first retry used an ineffective
frame-directory variable and retains no frame dump. No third retry runs.

The Ruff invariant passes alone and within the final invariant file. Passing
the host PATH into systemd exposes the existing Ruff 0.15.4 executable.
The tracked dev dependency is 0.15.10; that version is not exercised here.
No dependency is installed or changed. Functional runs clear
`HERMES_TEST_TIMEOUT_SECONDS`, so both timeout owners use 30 seconds.
Benchmarks alone set the authorized 600-second override.

## Untraced candidate gate

Three independent fresh-process invocations run the existing cold 160×48
active-bash timing node. Each completes two cycles of 100 movements without
`tracemalloc` or detailed tracing. Every p95 meets current policy. Every
maximum gap fails THQ-D6; the benchmark's own `acceptance_complete` field
does not include that separate gate.

| Invocation | Cycle p95, ms | Maximum paint gaps, ms |
| --- | --- | --- |
| `continuation-timing-1` | 157.250 / 172.621 | 33.908 / 34.480 |
| `continuation-timing-2` | 176.071 / 176.937 | 33.086 / 33.496 |
| `continuation-timing-3` | 155.192 / 142.797 | 34.421 / 34.418 |

The maximum across six cycles is 34.47953099384904 ms. The gate uses the
unrounded values. No tolerance, rounded frame period, or accepted limit changes.
The split timing/memory matrix and all four parent terminal settings stay
unverified because this failed gate stops the candidate. Earlier THQ-AC1,
THQ-AC3, THQ-AC4, and terminal evidence does not establish acceptance of this
changed runtime. Query and preparation evidence keeps its original scope.

## Separate diagnostic trace

`continuation-diagnostic/` runs the same benchmark with the existing
`detail_units` and `gap_units` probes. This run is diagnostic, not a fourth
uninstrumented gate. It records 2,740 batches, a maximum batch of 20.769 ms,
and zero batches above the accepted gap. Its largest traced gap is 34.414 ms.

In that largest gap, a timer update at +0.555 ms makes no compositor call.
The next compositor call starts at +34.413 ms, inside `Timer._run_timer`.
The batch count is zero, and the gap contains no controller layout span.
The benchmark task resumes from the seek cleanup wait and awaits the painted
frame callback. This trace points to the timer-paint handoff after work
completes. It does not identify an over-budget reveal or final transaction
in that gap. Further runtime work requires a revised scope under TPC-AC5;
this task adds no frame clock or timer and makes no concept change.

## Commands, hashes, and resource limits

Use the resource wrapper in the earlier record below, adding
`--setenv=PATH="$PATH"` before the Python command. Final labels and arguments are:

- `continuation-final`: the four default files, stopping after file two.
- `continuation-final-remaining`: resource and invariant files only.
- `continuation-focused`: the three changed test functions, using `::` nodes.
- `continuation-timing-1`, `-2`, and `-3`: the node below, one invocation each.

```text
tests/tui/test_transcript_resources.py::test_history_workloads_meet_local_latency_targets[cold-terminal_size1-active-bash-timing]
```

The diagnostic adds `PYTEST_PLUGINS=detail_units`, `GAP_SAMPLER=0`, and
`GAP_UNITS_OUT` pointing into its output directory. Its PYTHONPATH contains
`thq-d16-20261020`, `thq-d8-20261020/probes`, and the repository. Each raw
`command.json` retains exact pytest arguments and resource counters.

[Compressed continuation evidence](continuation-evidence.json.gz) retains
the final command record, all three untraced results, and detailed diagnostic
spans. Home prefixes are replaced with `~`; gzip round-trip validation passes
in memory before writing. Original local command records, XML, captured logs,
and retry frames remain in their invocation directories. They are not added
to the commit. The final runtime SHA-256 is
`90f95f2b769e21f11137d3e74a9c505efc8c9126b4824ab0811b79e6479371ee`;
the frame-test SHA-256 is
`f07a726f828b8c9a492e86dec8de34b10f48cee6a6e2f2041074405974bc5948`.
The final selection's six source/test hashes match before and after execution.
No later runtime or test edit runs.

Before the final selection, the host has 28 logical CPUs, 7,930,687,488 bytes
available RAM, and 13,069,266,944 bytes used swap. Before timing, available RAM
is 6,776,676,352 bytes and used swap is 14,130,163,712 bytes. Each test process
checks a two-CPU quota, 6 GiB memory ceiling, zero swap, nice 15, and idle I/O
priority before pytest. Files run serially with one process and `-n 0`.
The final stopped service reports `Memory peak: 515.0M` and zero swap.
No resource-limit stop occurs. These limits do not prove desktop responsiveness.
The environment is Linux x86_64, Python 3.11.13, and Textual 8.2.8.

The canonical TUI skill records capture semantics, barriers, byte assertions,
and the distinct trace variables. Skill links and whitespace checks pass.
New project, feedback, user, and reference memories are skipped: the source,
spec, report, and history own these facts; memory searches find no stale TPC
entry. No changed exception block swallows an error. Existing preparation
catches document retry/discard behavior; cancellation catches log tracebacks.
Full repository suites stay excluded by the approved scoped procedure and
the prohibition on the whole TUI directory. Real-provider checks remain
outside this acceptance. Archive data and unrelated SVG/evidence changes stay
untouched. No task-created process remains after the checks.
Final static checks pass: four added local links resolve, added Markdown lines
contain no personal paths or credentials, changed Python syntax parses, and
`git diff --check` passes. The failed acceptance gates remain unchanged.

## Earlier handover snapshot

The following record describes the state before this continuation. Its pending
capture, byte, timeout, and candidate-timing items are superseded above.

Implementation is partial; pinned temporary-anchor capture remains unfinished.
Byte-equality, latency, matrix, terminal, full-suite, and real-provider evidence
remain unverified. Functional timeout controls need a corrected run. The Ruff
invariant is skipped because its executable is unavailable on the test PATH.
The user requests this handover after the renewed functional selection.

Runtime and test checkpoint: `22b0679bbfdc52a3d6b6d9ef0570fd923ca2eb43`. All six committed source/test
blobs match the renewed selection hashes. The later runner timeout correction
is included in that commit but has static checks only.

The [approved spec](../2026-10-20-transcript-paint-checkpoints-spec.md) owns
requirements and the sole execution list. Resume TPC-T3 at its implementation
gap. TPC-T4 owns the remaining acceptance checks. The accepted frame-gap limit
stays unchanged; THQ-D14 and motion D-11 remain open. THQ-D12 stays undecided.
No review loop, concept change, push, or deployment occurs in this task.

## Implemented scope

The controller services pending paint at compensated slice, reveal, and final
boundaries. It removes the attempt timestamp from scheduling, keeps the group
deadline, and releases only its owned batch. Paint-only service preserves
pending geometry requests and performs no geometry read or dirty-region request.
The final geometry transaction retains one full and one visible reflow.

Requested seeks retain the reading viewport, its hosts, and existing charges
until target publication or cleanup acknowledgment. They validate the target,
switch compensation to the destination before publication, and stop obsolete
work before rollback. Reveal validates attachment, controller, session, service
generation, and screen ownership. Failed seeks keep later user intent. The
existing collapsed-header and nearest-surviving-row fallbacks remain available.

Two safety items remain in TPC-T3: non-storing capture must read the displayed
source when PINNED; explicit retained-source byte equality after settlement
still needs evidence. The mounted requested-seek cases start from a reading
pane, so they do not establish pinned cold-seek retention.

## Functional evidence

The renewed four-file selection has **402 passed, one skipped, zero failures,
and zero errors**. It deselects 32 opt-in benchmark cases. All 36 added parameter
cases pass. The controller, service, and selected test-file SHA-256 hashes match
before and after the selection in `renewed-selection/command.json.gz`.

| File | Passed | Skipped |
| --- | ---: | ---: |
| `tests/tui/test_transcript_window.py` | 65 | 0 |
| `tests/tui/test_transcript_frame_continuity.py` | 57 | 0 |
| `tests/tui/test_transcript_resources.py` | 33 | 0 |
| `tests/tui/test_invariants.py` | 247 | 1 |

The ordered trace has 207 work/layout/paint events:
`renewed-selection/trace/work-layout-paint.json.gz`. XML and complete captured
logs sit beside the command record. Home prefixes are replaced with `~` in
retained evidence; captured lines otherwise remain intact. Raw local authoring
traces are diagnostic evidence, not acceptance of the final candidate.

The unchanged-runtime baseline has 366 passes and the same Ruff skip.
The first final selection stops at 63 passes and one collapsed-target failure;
the unchanged failing test passes after the header-fallback correction.
The user authorizes a corrected selection: 401 passes and the same skip.
A detached-screen regression then reproduces `NoScreen`; its attachment guard
passes alone. The user authorizes the renewed selection recorded above.
Earlier focused failures and fixture corrections remain in their invocation
logs. No failed selection is counted as passing acceptance.

Three mutation checks fail at their intended assertions: removing checkpoint
service leaves zero hidden-group paints; removing immediate follow leaves
scroll 263 below maximum 270; removing destination compensation fails the
first target frame. These checks precede the final attachment guard; renew
them when TPC-T3 changes runtime again. They do not prove latency acceptance.

## Environment and resource boundaries

The runner checks a two-CPU quota, a 6 GiB memory ceiling, zero swap, nice 15,
and idle I/O priority before pytest. Files run serially, with one pytest process
and `-n 0`. Pytest receives `--timeout=30` for functional tests. However,
the runner also sets `HERMES_TEST_TIMEOUT_SECONDS=600`; `tests/conftest.py`
uses that value for its SIGALRM fixture. The recorded functional selections
therefore do not prove the required unchanged timeout control. The longest
renewed testcase is 9.457 s, so no recorded case exceeds 30 s. The runner now
clears that override for functional tests and sets it only for the benchmark.
This correction has static checks only; a corrected invocation remains
unverified. The benchmark retains its authorized 600-second timeout. Python is 3.11.13; Textual is 8.2.8 on Linux x86_64.
The last retained pre-run host sample has 8.154 GB available memory, 11.312 GB
used swap, and 28 logical CPUs. That sample precedes the final renewal. These limits do not prove desktop responsiveness.

The renewed service completes in 5 min 33.222 s and consumes 4 min 27.301 s CPU.
The systemd output reports `Memory peak: 609.5M` and `Memory swap peak: 0B`.
`memory.events` records
no ceiling or out-of-memory event. The CPU quota throttles six periods, with
10.842960 s cumulative throttled time. No resource-limit stop occurs.

From the repository root, this procedure reproduces the resource wrapper;
use a fresh output label because existing evidence directories are immutable:

```bash
systemd-run --user --same-dir --wait --collect --pipe \
  -p CPUQuota=200% -p MemoryMax=6G -p MemorySwapMax=0 \
  -p Nice=15 -p IOSchedulingClass=idle \
  /usr/bin/python3 specs/transcript-paint-checkpoints-verification/run.py NEW_LABEL
```

The command JSON retains exact pytest arguments, UTC RFC 3339 timestamps,
resource counters, and source hashes. Pytest XML retains its original format;
the wrapper sets `TZ=UTC`. The baseline and final full repository suites do
not run because the approved procedure uses the four named files and prohibits
the full TUI directory. The Ruff skip remains unverified; no tool is installed.

## Deferred acceptance

The timing baseline alone completes two cycles of 100 movements. Its p95 is
175.513/172.983 ms and its maximum paint gaps are 55.414/59.129 ms. Both gaps
fail the accepted limit. These are unchanged-runtime measurements; no candidate
latency result exists. No candidate matrix or parent terminal setting runs.
The prepared `terminal.py` preserves the existing parent probe and all its
assertions; it has not executed. Its child verifies the same resource limits.

Use TPC-AC5's three untraced invocations after TPC-T3 is complete. The runner
accepts the existing focused node as an extra argument. Corrected functional
timeout evidence must also be renewed before acceptance. TPC-AC6 owns matrix
and terminal renewal. Do not relax the accepted limit or claim previous THQ
acceptance for the changed runtime. Existing query/preparation evidence keeps
only its recorded runtime scope until changed call paths are checked.

The historical diagnostic constant `gap_units.LIMIT_MS` repeats THQ-D6's exact
limit. THQ-D6 stays authoritative. This implementation changes neither value.
No production animation timer, frame clock, capacity, collection policy,
database format, or direct dependency changes.

## Maintenance and recovery

The canonical TUI skill and its output-history reference record the APIs,
cleanup guard, test patterns, and remaining pinned-capture gap. `agents-links
check` passes. New project, feedback, user, and reference memories are skipped:
source, spec, evidence, and history own these facts. Existing project indexes
have no stale TPC state. No exception is silently swallowed in changed code;
two existing preparation catches explain their retry/discard behavior.

The user asks for a handover before remaining runtime acceptance. Production source and
selected tests stay fixed after the renewed selection. The verification runner
has a later timeout correction that has not executed. No task-created process remains.
Recovery must revert only this candidate's runtime change and preserve archive
data, earlier THQ fixes, and unrelated SVG/evidence changes. No rollback runs.
