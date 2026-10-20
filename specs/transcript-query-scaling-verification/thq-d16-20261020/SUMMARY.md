# Remaining frame-gap diagnosis — 2026-10-20

Diagnosis is complete. The user authorizes focused diagnosis and keeps
the accepted frame-gap limit (THQ-D6). THQ-D12 targets remain undecided.
The [THQ-D16 row](../../2026-10-18-transcript-query-scaling-spec.md#implementation-order)
owns the execution plan. This report records evidence, not another task list.

The governing clause is `docs/motion-concept.md`, M-9 rule 4. Runtime source,
tests, limits, and concept rules stay unchanged. No review pass runs.

## Environment and method

Source revision before diagnosis: `7f50b04ab5f`; runtime source remains
`daa1ffb9b90`. Python and Textual versions are recorded with each result.
Before launch, available memory is 8,120 MiB, used swap is 9,809 MiB, and
the host exposes 28 logical CPUs. No other Hermes or pytest process runs.

The focused case is the existing cold 160×48 active-bash `timing` case.
Each run has two cycles of 100 movements. The existing `gap_units` plugin
records callbacks, paint gaps, and garbage collections. Its optional stack
sampler changes timing, so sampled results are diagnostic evidence only.

Each transient service verifies a two-CPU quota, a 6 GiB memory ceiling,
zero swap, nice 15, and idle I/O priority before starting one serial test
process. The command tool tracks the waiting service because the Hermes
background terminal tool is unavailable. These limits do not prove desktop
responsiveness. Full repository suites, the combined selection, terminal
acceptance, and real-provider checks do not run for this diagnosis.

## Uninstrumented baseline

The focused case passes in the `baseline` service. Both cycles complete
100 movements. P95 is 161.077/158.943 ms; maximum paint gaps are
59.080/58.388 ms. The accepted gap fails in both cycles. This run reproduces
the gap without a probe; it does not renew the full acceptance matrix.

`baseline/command.json.gz` records the command, UTC start/end, revision, and
exit status. `baseline/resources.json.gz` verifies the effective limits before
pytest starts. `memory.events` has no ceiling hit or out-of-memory event;
`cpu.stat` has no throttled period. `baseline/resources.log`,
`baseline/resources.xml`, and the benchmark JSON retain the complete result.

## Callback attribution

The `callbacks` service passes the same case. P95 is 135.540/147.418 ms;
maximum paint gaps are 61.442/61.700 ms. The callback probe records 200
movements and 243 gaps above the accepted limit. Run-to-run differences
prevent a precise probe-overhead estimate from this pair; the probe does
not cause the reproduced failure, which also exists in the baseline.

The largest gap contains 55.735 ms inside callbacks and 5.965 ms outside
their recorded spans. Its longest callback is 25.159 ms, resuming
`_mount_ordered:351` and suspending at `restore_anchor:930` in
`hermes_cli/tui/transcript/window.py`. Collections occupy 2.922 ms of this
gap. Several callbacks accumulate before the next paint; the largest
callback alone does not explain the full gap.

`callbacks/gaps.json.gz` owns the attribution. Its top callback groups end at
`restore_anchor:930`; batches and layout spans need a finer diagnostic
record before assigning the remaining cost. The `detailed` probe adds
those spans without changing production code or the benchmark. It shares
the existing probe's accepted-gap constant rather than copying it.

## Batch and layout attribution

The `detailed` service passes the case. P95 is 178.665/178.154 ms; maximum
paint gaps are 67.708/65.736 ms. The probe records 1,714 outer batch holds;
the maximum is 31.148 ms, with zero above the accepted gap. All 20 retained
largest gaps contain both the final group-reveal layout at
`_geometry_update:755` and the final anchor layout at `restore_anchor:916`.
The detailed trace has greater p95 than the callback-only run; these runs
do not isolate instrumentation overhead from host and run variation.

The largest gap spans 67.709 ms between compositor entry timestamps.
`detailed/details.json.gz` records this sequence, relative to the first entry:

| Work | Start ms | End ms | Duration ms |
| --- | --- | --- | --- |
| Previous compositor call finishes | 0.000 | 1.059 | 1.059 |
| Hidden-view slice 1 batch | 1.203 | 9.435 | 8.232 |
| Hidden-view slice 2 batch | 9.527 | 18.617 | 9.090 |
| Hidden-view slice 3 batch | 18.745 | 27.006 | 8.261 |
| Final slice and group-reveal batch | 27.127 | 55.081 | 27.954 |
| Group-reveal full layout, inside that batch | 36.294 | 54.234 | 17.940 |
| Final anchor batch | 59.304 | 66.383 | 7.079 |
| Final anchor full layout, inside that batch | 60.043 | 66.144 | 6.101 |
| Next compositor call begins | 67.709 | 67.709 | 0.000 |

Nested rows overlap their enclosing batch and must not be added again.
Outer batches occupy 60.615 ms of the gap. Garbage collections occupy
3.128 ms, included in the work intervals. The next compositor call takes
9.192 ms after the gap ends; that render duration is outside this gap.

## Cause and proposed next scope

Measured cause: short batches accumulate without an intervening paint.
The group reveal and final anchor restoration then run before the next
paint. A bound on each batch or callback does not bound the paint gap.
Garbage collection contributes but does not explain the largest gap.
No service reports CPU throttling, memory-ceiling hits, or out-of-memory
events. A stack-sampled run is unnecessary: the spans identify the work
and its call sites without the sampler's additional timing distortion.

Code inspection explains the scheduling gap. In
`TranscriptWindowController._end_paint_slice`, the explicit timer update
runs only when `group=True`, after the slice work, and only when elapsed
time reaches `1 / FRAME_POLICY.hz`. The final call from `reconcile` uses
`group=False`. Its reveal layout and the pass-end anchor layout can thus
finish in one callback before `restore_anchor` reaches its paint wait.
The deadline check after an earlier short slice cannot protect the time
consumed by those later layouts.

Recommended next scope: design a paint checkpoint before the final reveal
when the remaining frame budget cannot cover it, and another after its
geometry compensation before final pass-end work. Preserve compensation
before every paint. A safe checkpoint for a requested target anchor or a
pinned live edge remains unverified; those states need explicit guards
and first-paint regressions before implementation. This diagnosis changes
no scheduling code and does not prove that these checkpoints meet 33 ms.

The frame ticker uses `FRAME_POLICY.hz`, while the accepted exact limit
belongs to THQ-D6. This diagnosis changes neither owner. THQ-D14 and D-11
remain open. THQ-D12 latency targets remain undecided. All five THQ
acceptance criteria retain their earlier evidence; diagnostic results do
not replace it.

## Verification and maintenance

All three focused invocations exit 0, each completing 200 movements.
Each `command.json.gz` records the invocation, UTC timestamps, and service
resource counters. Each `resources.json.gz` verifies the effective boundaries
before tests start. The benchmark JSONs, callback attribution, and
detailed spans use deterministic gzip, with JSON parse and in-memory
round-trip checks on all 12 documents. The runner writes raw paths;
retained files append `.gz`. Command and await-frame paths replace the
home directory with `~` in committed records. Raw runner logs and JUnit XML
remain local; they are excluded from the commit.

The runner and detailed plugin execute successfully in the recorded runs.
No regression test changes, so no added-test run applies. Runtime source
and tests still match `daa1ffb9b90`. Full-suite baseline/final runs, another
matrix, live terminal checks, a review pass, and push are excluded. No
deployment or durable data changes require rollout or recovery checks.
No dependency or exception handler changes. The repository has no
applicable Markdown format command.

The canonical TUI skill records the reusable paint-gap diagnostic finding.
New memories and memory-index edits are skipped: the source, evidence,
skill, and Git history own these facts. No lasting preference or correction
needs a separate memory. Archival is skipped while the THQ gap stays open.

Static checks pass: staged whitespace, new relative-link targets, TUI skill
links, JSON parsing, and gzip round trips. Runtime and test paths have no
diff against the accepted runtime revision. No task-created process remains.
