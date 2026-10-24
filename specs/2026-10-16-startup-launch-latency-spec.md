# Startup launch — measure the terminal takeover delay (SLL-1)

**Status:** APPROVED
**Implementation:** partial (the external measurement harness counts as implementation; no production change exists)
**Acceptance:** unverified
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `28aa05f02738`
**Concept owners:** `docs/motion-concept.md`: BANNER, M-3, M-5, and D-10;
`docs/composer-concept.md`: MODE and "Keys by state"
**Addresses:** user-reported delay before Textual replaces the shell display
**Test file:** none (the measurement adds no production test)
**Estimated tests:** 0

## Summary

Measure command launch through terminal takeover, first paint, and usable
input. Remove only work that evidence identifies on that path. Keep normal
startup free of investigation instrumentation. Do not treat faster banner
composition as proof of faster terminal takeover.

## Scope and owners

The [execution index](2026-10-16-startup-optimization-plan.md) owns execution.
Document approval covers the SLL-1 measurement procedure. It selects no production change. Document approval grants no code or measurement run by itself; the user authorization of 2026-10-16 (plan, execution section) separately grants the measurement runs. The [selection child](2026-10-17-startup-launch-selection-spec.md) owns SLL-2 (fix selection and acceptance), split out by user decision on 2026-10-17. Unmeasured facts block production selection, not approval (see Open decisions).
`hermes_cli.main.main` owns public dispatch; `cmd_chat` calls `cli.main`.
`cli.main` constructs `HermesCLI`; `HermesCLI.run` constructs and runs
`HermesApp`. `HermesApp.compose`, `on_mount`, and `_run_startup` own widget
composition, mounted initialization, and the startup worker respectively.

The [composition child](2026-10-16-startup-banner-composition-spec.md) owns
prepared banner work after its geometry resolves. TTE rate, effects, stop
checks, and cache rules remain owned by the
[timing spec](2026-10-16-startup-tte-timing-spec.md). This child changes none
of those requirements. Gateway and Ink paths remain excluded.

`docs/motion-concept.md` BANNER and D-10 are the clauses this measurement must not violate (the measured path adds no startup hook and no animation change). M-3 and M-5 are cited as context only. None needs an amendment.
`docs/composer-concept.md` owns MODE and "Keys by state"; readiness observes
normal typing and Ctrl+U without changing composer behavior. Ctrl+U cuts to line start ("Keys by state").
Each trial runs in its own scratch process. The process discards the cut buffer.
Printable input sets `STARTUP_TTE_SKIP` (`input/widget.py`, cited by symbol).
Line numbers in this spec are for `28aa05f02738`. The harness must retain
that behavior and separate readiness from uninterrupted animation trials.
A measured fix that moves initialization between owners needs a concept-fit
assessment in SLL-2 (selection child) before production selection. Propose a concept only if that
fix adds shared readiness, lifecycle, or ownership rules; a missing concept alone does
not block the measurement. Never serialize live Textual widget trees.

## SLL-1 — Locate the delay before the first usable frame

### Problem

The user reports several seconds between executing `hermes` and replacement
of the shell display. Existing STP (startup TTE performance, `2026-10-16-startup-tte-performance-spec.md`) evidence begins too late to attribute that
whole interval. It does not establish an import, widget-construction, style,
layout, provider, or animation-engine cause.

Line numbers in this paragraph are for `28aa05f02738`. At `hermes_cli/main.py:1479`, dispatch imports `cli`. At `cli.py:18163`,
`cli.main` constructs `HermesCLI`. At `cli.py:17725-17813` (inside `HermesCLI.run`), the code imports and
constructs `HermesApp`, applies skin settings, starts the prelaunch worker,
and calls `run`. `app.py:888` defines widget composition; `app.py:985` begins
mounted initialization. `_run_startup` at `app.py:1341` (decorator at 1340) runs the startup
callback on a worker. These are boundaries, not proven bottlenecks.

Normal dispatch does not load the STP AST probe. That probe installs its hook
only from its own executable entry point. Runtime diagnostic probes in
`HermesApp.on_mount` are separate objects; their cost is not measured here.
Do not disable either diagnostics or animation without comparative evidence.

### Measurement procedure

Create an opt-in harness under `specs/startup-launch-verification/`. Keep all
hooks inside the child process launched by that harness. Add no normal-startup
environment flag, wrapper, import hook, synchronous frame log, or profile file.
Use a pseudoterminal (PTY) recorder that timestamps output bytes at receipt.
Use monotonic time for all durations, UTC RFC 3339 with `Z` for metadata, and
correlate child markers with the parent clock using a recorded handshake.
Send markers through a separate pipe, outside the recorded terminal stream.

Record these milestones separately. Nested stages and threads can overlap.

| Milestone | Observation |
| --- | --- |
| Command spawn | Parent timestamp immediately before spawning the existing `hermes` executable. Record interpreter and dispatch path. |
| Python entry and imports | Child entry; public dispatcher entry; before and after `cli` import. Record stage wall time; run import profiling separately. |
| CLI construction | Entry and exit of `HermesCLI.__init__`. |
| Application setup | Entry of `HermesCLI.run`; before and after `HermesApp` construction; before `HermesApp.run`. |
| Widget composition and mount | Entry and exit of `compose`, including generator consumption; entry and exit of `on_mount`. |
| Terminal takeover | First received terminal-control bytes that switch to the alternate screen. Report absent alternate-screen use explicitly. |
| First application paint | Earliest received byte offset whose parsed screen contains the composer and output-pane borders in a fixed Hermes-skin fixture. The predicate owner is `specs/startup-launch-verification/SUMMARY.md` (zero-based rows and glyphs); record any change there before trials. This measures visible application content, not a Textual flush boundary or physical paint. |
| Input ready | Inject synthetic `startup-ready-check` and observe it intact in the composer before clearing it. Send no Enter and make no model request. |
| Banner progress | First startup banner frame and the existing completion log. Keep these separate from takeover and input readiness. |

Use two trial types because readiness input deliberately skips the banner:

- **Readiness trial:** send the text once, immediately after first application
  paint. Timestamp its first intact appearance in the composer. Clear it with
  Ctrl+U and verify the composer is empty. Record disappearance or absence as
  input loss. Record the normal skip outcome; require no banner-completion log
  or cache write from this trial. Never send Enter or make a model request.
- **Completion pair:** send no input. Wait for banner completion and cache
  writers before the second start. Use only these trials for full-animation
  logs, actual hero/logo cache outcomes, and the existing STT (startup TTE timing, `2026-10-16-startup-tte-timing-spec.md`) terminal gate.

Apply a 30-second deadline from spawn to each trial. If a required observation
is missing, record its name without inventing a duration. At the deadline, stop
only harness-owned processes, preserve partial evidence, and mark the affected
gate unverified. A normal readiness skip is not a missing completion event.

Use the supported public Textual dispatch and synthetic loopback provider setup
from the STP summary. Verify that no Ink flag or environment selection changes
dispatch. Record OS, CPU, Python, Textual, TTE, terminal type, 140-by-45 terminal
size, profile, cache classification, revision, sampler, and loaded module paths.
Redact machine paths that identify users and never dump credentials.

For each revision and observation mode, run three sequences. Each sequence
contains a no-input completion pair plus two independent readiness trials:

1. Start the completion pair with an empty scratch cache root. Preserve that
   root for its second start after producers and cache writers finish.
2. Give the first-state readiness trial its own empty scratch cache root.
3. Give the second-state readiness trial a disposable copy of the cache root
   after step 1. Record its actual lookups; a prior write does not prove a hit.

A sequence has four starts. Thus each revision and mode has twelve starts:
six completion starts and six readiness starts. Hooked and unhooked baseline
modes total twenty-four starts. Candidate comparisons use twelve unhooked
starts per revision and TTE version. Use readiness trials for takeover,
first-paint, and input-ready comparisons; use completion pairs for cache and
animation claims. Preserve trial type, sequence, cache lineage, raw PTY events,
and per-run milestone offsets. Never pool trial types in launch medians.

Keep OS filesystem caches uncontrolled and state that limitation; do not call
a fresh process a cold machine. Use the same machine and config without
concurrent tests or benchmarks. When comparing revisions, alternate
baseline/candidate sequence order. When checking hook overhead, alternate
hooked/control sequence order. All scratch cache roots remain independent.

Use the locked TTE 0.14.0 for initial attribution. Use separate unhooked
controls and profiled runs to bound harness effects. The 10% overhead rule covers hooked versus control runs only; profiled runs are context and stay out of the medians. The shared all-thread
profile from SOP-T1 can supply overlapping evidence. If stage wall time is
large but CPU samples are sparse, investigate waits rather than claiming a CPU
hotspot. State missing coverage. Do not add overlapping spans as elapsed time.

### Acceptance criteria

The measurement gate establishes what is known before choosing a change.

- **SLL-1-AC1 — Reproduction and attribution.** With the scratch setup above,
  execute the twenty-four baseline starts defined above through the public
  dispatcher. Record every applicable milestone or a missing-observation reason;
  mark completion logs in readiness trials and input-ready in completion trials
  inapplicable. Controls retain PTY observations without child hooks. Report
  first and second cache states separately within each trial type. Compare
  median takeover and input-ready durations. If hooked/control differences
  in takeover, first paint or input-ready exceed 10% of the corresponding control median, reduce hooks or use sampling
  before selecting a fix. Publish
  raw events, exact procedure, coverage, and attributed critical path in
  `specs/startup-launch-verification/SUMMARY.md`. A material missing milestone (any milestone between spawn and takeover)
  leaves the gate unverified, unless the user accepts the gap (see Open decisions; the accepted gap is named in the SLL-1-AC1 evidence row); an unreproduced user delay must be reported and
  cannot justify a guessed production patch.

### Tests

This measurement has no new production test. Validate harness timestamps,
process cleanup, terminal event classification, and complete artifacts before
accepting measurements. The pass threshold is the validation section of `specs/startup-launch-verification/SUMMARY.md` (`SUMMARY.md` validates 30 starts: the 24 baseline starts above plus the additional starts it lists; `SUMMARY.md` owns the breakdown). Keep harness code outside normal startup imports.

## Implementation order

Use [SOP-T1](2026-10-16-startup-optimization-plan.md#implementation-order); the execution index owns tasks SOP-T4 through SOP-T6, and the selection child owns their criteria.
Measure first, then hand the evidence to the selection child. The selection child's "Implementation order" owns the test-run order. Use `scripts/run_tests.sh`. Do not run the full TUI directory.

## Verification evidence

The [launch report](startup-launch-verification/SUMMARY.md) records execution
after user authorization on 2026-10-16. Takeover measures about one second;
the reported several-second delay does not reproduce. No production launch
change is selected. SLL-2-AC1 and SLL-2-AC2 results live in the selection child.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SLL-1-AC1 | unverified | `bbb25f9289c` plus external harness | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 | Twenty-four baseline starts, three sequences in hooked and control modes, raw PTY replay | [Launch evidence](startup-launch-verification/SUMMARY.md): zero replay failures; hook overhead below 10%; import/construction stages precede takeover. | Reported delay does not reproduce. Public dispatch before `cli` import stays partly unattributed. Nested stage spans must not be summed, so the unattributed size is not derived. The "material missing milestone" rule leaves the gate unverified for that interval; measured parts are in the launch report. No guessed launch patch. |

## Rollout and recovery

The measurement harness stops only its recorded child processes and its own
terminal sessions. Preserve evidence and remove only disposable scratch data.
Select no persistent cache or deployment during drafting. The production
decision must specify a reversible commit and a scratch-profile rollback check
before production selection. Keep its rollback independent of banner
composition.

## Open decisions

SLL-1 gap exits resolve only the unattributed public-dispatch interval:
add a public-dispatch entry marker and repeat SLL-1, or record an explicit
user decision accepting that named interval. The marker mechanism is a
harness-only child wrapper that records its entry timestamp and then calls
`hermes_cli.main.main`; normal startup gains no hook. Retain the wrapper's
launch-path differences in the evidence and validate its overhead against the
public executable before using its markers. Neither exit alone passes
SLL-1-AC1: every other observation, artifact, and overhead check must pass.
Record each accepted gap in the criterion's evidence row. No gap acceptance
is inferred from approval of this procedure.

Approval: this spec holds only SLL-1, so it can reach `APPROVED` when a review reports zero findings (user decision 2026-10-17: SLL-2 split into the selection child).

The launch-delay cause, exact replacement, affected owner tests, and recovery details remain unknown. SLL-1 evidence must resolve them before production selection in the selection child. These are investigation outputs. Unmeasured facts block production selection, not approval of this procedure (Scope owns the approval boundary). Terminal paint rate and callback-stall causation remain separate unknowns. Normal runtime diagnostics must not be confused with the opt-in STP probe. No diagnostic removal is selected.

## Change control

Use the [template change-control rules](../docs/spec-template.md#change-control).
Approval and an explicit implementation instruction are separate gates.

## Review closure — 2026-10-17

Pass 13 reports zero HIGH, MEDIUM, and LOW findings in the fix and shared
gates. Approval covers the procedure; measurements and production selection
retain their unverified or deferred evidence states. The
[continuation record](2026-10-17-spec-review-continuation-plan.md) owns review
evidence.
