# THQ-D4 retry and parent terminal stop

The real-session log check and all four corrected parent terminal settings
pass on runtime source `daa1ffb9b90`. THQ-D4, THQ-P1, and THQ-T3 are complete.
All five THQ acceptance criteria pass their scoped checks. The spec stays
`DRAFT`; THQ-D14 remains blocked on its frame-gap result, and THQ-D12 targets
remain undecided. Full repository suites and real-provider behavior remain
unverified. Runtime source and tests are unchanged. Nothing is pushed.

## Log retry

The user asks to continue from `.handoff/HANDOVER.md` on 2026-10-20.
This continuation applies the handover's proposed local harness patch and
runs the two-turn harness once in a new repository directory. The patch
copies the complete log before tmux teardown. It changes no production
code, test, acceptance rule, or threshold.

`command.json` records the actual harness command and scratch directory.
The command runner is:

```bash
systemd-run --user --same-dir --quiet --wait --pipe --unit=thq-d4-retry-20261020 -p CPUQuota=200% -p MemoryMax=6G -p MemorySwapMax=0 -p Nice=15 -p IOSchedulingClass=idle venv/bin/python specs/transcript-query-scaling-verification/thq-d4-final-20261020/retry-20261020/run.py
```

The unfiltered 42,316-byte pre-teardown log contains one startup freeze,
zero `ERROR` records, and zero `Traceback` records. Its size is below
`cli.py:_TUI_LOG_MAX_BYTES`. The trace contains 490 `PASS-END` lines.
The harness exits 0. The retained log and trace use deterministic gzip.
The separate post-teardown log preserves shutdown records.

`result.json` records the original monitor's false failure: its pattern
counts the tmux server because that command contains the Hermes path.
`process-samples.json` retains every sample. Excluding only the tmux
command yields exactly one Hermes process at a time, and no process after
cleanup. `result-corrected.json` records the corrected passing result.
No second harness run occurs.

The runner verifies its resource limits before launch. Tmux starts Hermes
in a separate systemd scope, which initially escapes those ceilings.
[Scope correction](scope-correction.md) records the time and read-back
when this task applies the ceilings to that owned scope. Nice 15 and idle
I/O priority remain effective throughout. Resource ceilings before that
correction remain unverified. This run adds no benchmark evidence.

## Parent terminal failure — initial attempt

The existing parent probe runs once at 80×24 with effects off. Its child
verifies the same resource limits before probe startup. The evidence-only
launcher wraps the existing tmux command in a bounded systemd scope;
`parent.py` changes no probe or application source. `parent-commands.json`
records the one invocation. The resource record is
`terminal/80x24-effects-0/resources.json`.

The parent exits 1. The child reports:

```text
AssertionError: ('resize-anchored', {'compensation-end', 'source-resolution-end'})
```

The events establish this order:

| Sequence | Event | Frame |
| --- | --- | --- |
| 2442 | resize requested | 272 |
| 2450 | resize delivered | 274 |
| 2458 | resized paint | 274 |
| 2461 | reconcile begins | 276 |
| 2465 | page selection ends | 276 |
| 2466 | reconcile ends during failure cleanup | 276 |

`FrameRecorder.resize_painted` signals matching application and pane sizes.
It does not wait for the required source-resolution and compensation
events. Inference: the probe asserts its causal trace before the resized
reconcile finishes. This evidence does not prove that restoration later
succeeds. The assertion starts cleanup; the child also records
`WidgetError` at `window.py:1486` when `_live_anchor()` supplies no widget.
Whether that second error occurs outside teardown remains unverified.
No production defect or harmless instrumentation failure is declared.

The initial stop proposes a bounded harness diagnosis. Preserve the
first-paint and every-frame marker assertions, the required causal events,
and the five-second resize budget. Determine whether waiting for the
matching reconcile within that budget completes all events. Then obtain
one corrected four-setting run. Do not weaken or filter the causal gate.
The user then authorizes the correction and one four-setting selection below.

At the initial stop, three settings remain unverified: 80×24 effects on,
and 160×48 effects off and on. The corrected selection below covers them. The failed child's database closes; its tmux
session and all task-created processes exit. Raw terminal bytes, frames,
and events remain in gzip form, with hashes in
`parent-artifact-manifest.json`. The failed command and child logs remain.

## Remaining acceptance

The previously passing 32-case matrix and 736-case combined selection
remain valid: source and tests still match `daa1ffb9b90`. THQ-AC1, AC2,
AC4, and AC5 retain their passing evidence. THQ-AC3 now passes with the
corrected parent frames below. THQ-D14 still fails the accepted 33 ms frame-gap gate, and THQ-D12
targets still need the user's decision. `docs/motion-concept.md` M-9 rule 4
owns the scheduling boundary; this continuation changes no concept rule.

Full repository baseline/final suites and single-test runs are skipped:
this continuation changes only local harness and evidence files. The
project's TUI suite restriction also remains effective. The matrix and
combined selection do not rerun. No formatter, dependency change,
deployment, archive, or push runs. New memories and index writes are
skipped because the spec, report, skill, and Git history own these facts.

## Authorized timing correction — complete

The user authorizes the diagnosis and one corrected four-setting selection.
`timing-diagnosis.json` proves that the first post-delivery resized paint
(sequence 2458) precedes the reconcile begin (2461) by 3.234 ms.
The existing size signal therefore does not prove completed reconciliation.

`specs/tvv-verification/terminal_probe.py` now waits for a reconcile that
begins after resize delivery and ends before checking the anchored frames
and required causal trace. One five-second timeout covers both the first
resized paint and that completion wait. All frame and causal assertions
remain unchanged. Runtime source and tests remain unchanged.
`parent-corrected.py` records the corrected invocation in a separate output
directory, preserving the failed attempt. THQ-P1 owns this bounded task.
No full repository suite runs because the default test command does not
exercise this evidence-only parent probe. The failed first setting is the
pre-change baseline; the authorized corrected selection verifies the change.

The one corrected selection passes all four settings. Each reports exact
source, stable anchored growth, stable anchored resize, pinned resize, and
final `scroll_y == max_scroll_y`. Each child verifies its effective CPU,
memory, swap, nice, and I/O limits before probe startup. No child log has
an `ERROR` record. Each database and tmux session closes; no task-created
process remains. The transient runner reports `Result=success` and is inactive.

| Setting | Paints | Source, anchor, resize, pinned follow, cleanup |
| --- | --- | --- |
| 80×24, effects off | 314 | pass |
| 80×24, effects on | 341 | pass |
| 160×48, effects off | 264 | pass |
| 160×48, effects on | 305 | pass |

`corrected-parent/results.json` records all four results. Raw bytes, frames,
and causal events use deterministic gzip, with round-trip checks and hashes
in `corrected-parent/artifact-manifest.json`. The initial failed evidence
remains separate. No second corrected selection runs. The probe contains
no new exception block; its existing handlers log and re-raise.

The corrected runner command is:

```bash
systemd-run --user --same-dir --quiet --wait --pipe --unit=thq-d4-parent-corrected-20261020 -p CPUQuota=200% -p MemoryMax=6G -p MemorySwapMax=0 -p Nice=15 -p IOSchedulingClass=idle venv/bin/python specs/transcript-query-scaling-verification/thq-d4-final-20261020/retry-20261020/parent-corrected.py
```

The correction supplies no new application behavior. The earlier passing
matrix, combined selection, SQL, and preparation evidence remain valid.
The maximum retained untraced frame gap is still 70.155 ms against 33 ms;
this continuation does not renew or resolve that separate gate.

## Closing static checks

The user approves an allowance of 180 files for the final artifact audit.
All 118 staged files before the audit record pass syntax, added-link, JSON,
gzip integrity, and credential/email checks. The audit parses 88 JSON or
JSONL documents and decompresses 18 gzip artifacts. Abstract syntax tree
comparison proves that every existing parent-probe assertion is unchanged.
Runtime source and tests match `daa1ffb9b90`. Staged whitespace and all four
TUI skill links pass. The staged set excludes the unrelated SVG edits and
earlier untracked evidence. The final file audit is `file-audit.json`.

Skill maintenance is complete in the canonical repository directory. New
project, feedback, user, and reference memories and index rewrites are
skipped: no separate lasting fact needs an owner outside the source,
evidence, skill notes, and Git history. No concept or dependency changes.

Direct file audit: 172 files read and 136 files written.
Counts include the resource telemetry reads and task-created raw artifacts
replaced by gzip; they exclude skill reads, implicit imports, and application
scratch fixtures. Reads exceed twice the final report citation count because
the task inspects contracts, harness code, failure traces, and staged evidence.
