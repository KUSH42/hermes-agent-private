# Transcript paint checkpoint handover — 2026-10-20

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
