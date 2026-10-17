# Startup launch — measure and remove terminal takeover delay

**Status:** DRAFT
**Implementation:** partial
**Acceptance:** partial
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `28aa05f02738`
**Concept owners:** `docs/motion-concept.md`: BANNER, M-3, M-5, and D-10;
`docs/composer-concept.md`: MODE and "Keys by state"
**Addresses:** user-reported delay before Textual replaces the shell display
**Test file:** `tests/tui/test_app_startup_thread.py` (extend after selection)
**Estimated tests:** 4 minimum; revise after selecting the measured fix

## Summary

Measure command launch through terminal takeover, first paint, and usable
input. Remove only work that evidence identifies on that path. Keep normal
startup free of investigation instrumentation. Do not treat faster banner
composition as proof of faster terminal takeover.

## Scope and owners

The [execution index](2026-10-16-startup-optimization-plan.md) owns execution.
Document approval covers the SLL-1 measurement procedure and the SLL-2
selection and acceptance contract. It selects no production change and permits
no code or measurement run. SOP-T4 must fill in the measured production
proposal, return this spec to DRAFT, and obtain fresh review before SOP-T5.
Unmeasured facts block production selection, not approval of this procedure.
`hermes_cli.main.main` owns public dispatch; `cmd_chat` calls `cli.main`.
`cli.main` constructs `HermesCLI`; `HermesCLI.run` constructs and runs
`HermesApp`. `HermesApp.compose`, `on_mount`, and `_run_startup` own widget
composition, mounted initialization, and the startup worker respectively.

The [composition child](2026-10-16-startup-banner-composition-spec.md) owns
prepared banner work after its geometry resolves. TTE rate, effects, stop
checks, and cache rules remain owned by the
[timing spec](2026-10-16-startup-tte-timing-spec.md). This child changes none
of those requirements. Gateway and Ink paths remain excluded.

The BANNER owner and M-3/M-5/D-10 fit measurement without a concept amendment.
`docs/composer-concept.md` owns MODE and "Keys by state"; readiness observes
normal typing and Ctrl+U without changing composer behavior. Printable input
sets `STARTUP_TTE_SKIP` at `input/widget.py:728-737`. The harness must retain
that behavior and separate readiness from uninterrupted animation trials.
A measured fix that moves initialization between owners needs a concept-fit
assessment in SLL-2 before production selection. Propose a concept only if that
fix adds shared readiness, lifecycle, or ownership rules; a missing concept alone does
not block the measurement. Never serialize live Textual widget trees.

## SLL-1 — Locate the delay before the first usable frame

### Problem

The user reports several seconds between executing `hermes` and replacement
of the shell display. Existing STP evidence begins too late to attribute that
whole interval. It does not establish an import, widget-construction, style,
layout, provider, or animation-engine cause.

At `hermes_cli/main.py:1479`, dispatch imports `cli`. At `cli.py:18163`,
`cli.main` constructs `HermesCLI`. At `cli.py:17725-17813`, `run` imports and
constructs `HermesApp`, applies skin settings, starts the prelaunch worker,
and calls `run`. `app.py:888` defines widget composition; `app.py:985` begins
mounted initialization. `_run_startup` at `app.py:1340` runs the startup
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
| First application paint | Earliest received byte offset whose parsed screen contains the composer and output-pane borders in a fixed Hermes-skin fixture. Record exact glyph and coordinate predicates before trials. This measures visible application content, not a Textual flush boundary or physical paint. |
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
  logs, actual hero/logo cache outcomes, and the existing STT terminal gate.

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
controls and profiled runs to bound harness effects. The shared all-thread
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
  exceed 10% of the corresponding control median, reduce hooks or use sampling
  before selecting a fix. Publish
  raw events, exact procedure, coverage, and attributed critical path in
  `specs/startup-launch-verification/SUMMARY.md`. A material missing milestone
  leaves the gate unverified; an unreproduced user delay must be reported and
  cannot justify a guessed production patch.

### Tests

This measurement has no new production test. Validate harness timestamps,
process cleanup, terminal event classification, and complete artifacts before
accepting measurements. Keep harness code outside normal startup imports.

## SLL-2 — Remove the measured delay without moving it after takeover

### Problem and required decision

No measured owner or bounded production change exists for this interval.
Selecting deferred widget construction, persistent rendered data, import
changes, or removal of diagnostics now requires a guess.

### Fix-selection contract

Before selecting a production change, amend this section with the
following evidence-backed decisions. This list is a selection gate, not
permission for arbitrary changes.

1. Name the measured owner, exact source range, immediate callers, and cost.
2. State the exact replacement, dependencies, failure path, and bounded diff.
3. If work moves after mount, name its first consumer and readiness condition.
   Define input, early exit, and initialization-failure behavior. Preserve
   required setup before its first use; an empty screen is not completion.
4. If data is reused, name the existing cache owner and every validity input.
   Define invalidation, corruption, and missing-data behavior. Do not store
   widgets, credentials, session text, or personal data in caches. Persistent
   rendering reuse requires its own reviewable storage scope and recovery.
5. Name regression assertions that fail when the selected behavior changes.
   Add the exact focused commands and rollback procedure to this child.
6. Record whether a concept amendment is required and obtain its separate
   approval before changing a concept. Keep unrelated initialization untouched.

### SOP-T4 decisions (measured 2026-10-17)

Evidence: scratch `HERMES_HOME`, `venv/bin/python`, source revision `94f172e6b9f`,
one `-X importtime` run per trial (3 trials) and 5 timed scans. Values are
unprofiled-launch context only; the hooked stage medians in the
[launch report](startup-launch-verification/SUMMARY.md) own the pre-takeover split.

1. **Owner.** `import cli` costs 0.44-0.45 s (one trial 0.76 s with cold cache).
   `model_tools` costs 0.29 s of it, of which 0.18 s is its own body: the call
   `discover_builtin_tools()` at `model_tools.py:180`. Inside it,
   `_module_registers_tools` (`tools/registry.py:44-56`) reads and parses 77
   `tools/*.py` files with `ast.parse` on every start: 0.137 s median (range
   0.136-0.139 s over 5 runs). `discover_plugins()` at `model_tools.py:197` adds
   about 0.08 s (1 run). Callers: `model_tools` import, `tests/tools/test_registry.py`,
   `tests/tools/test_video_generation_dynamic_schema.py`.
2. **Replacement.** Not selected. Candidate: skip the AST scan with a validated
   result (path, size, mtime) so only registering modules are imported. Failure
   path: on any mismatch, rescan. Bounded diff: `tools/registry.py` only.
3. **Moved work.** None. The candidate moves nothing after mount.
4. **Data reuse.** The candidate needs a persistent scan cache. No cache owner
   exists. It needs its own storage scope (location, invalidation, corruption
   recovery). Not defined.
5. **Assertions and rollback.** Not selected. Revert is a single commit
   independent of banner composition.
6. **Concept amendment.** Not required for the candidate (no readiness,
   lifecycle, or ownership change).

Finding: the largest measured removable cost is about 0.14 s of about 1.05 s
takeover (about 13%). It cannot meet SLL-2-AC2's 70% target. Together with
`discover_plugins()` the ceiling is about 0.22 s (about 21%). The reported
several-second delay still does not reproduce. Production selection waits for
a user decision on the target (see "Open decisions").

### Behavior table

These outcomes constrain the later selected implementation.

| Condition | Required outcome |
| --- | --- |
| No reproduced delay or missing attribution | Report the gap; select no production change. |
| First startup with empty application caches | Render correctly without cached data; meet the selected launch target. |
| Second startup with preserved caches | Report actual lookups; do not assume a hero hit. |
| Early input or exit | Preserve typed text and normal shutdown; no callback targets a retired app. |
| Initialization failure | Log the traceback and show the existing failure state; retain required setup checks. |
| Terminal takeover improves but readiness regresses | Reject the candidate; it only moved the delay. |

### Acceptance criteria

The following criteria remain unverified until the production diff is selected.

- **SLL-2-AC1 — Implementable decision.** Given passing SLL-1 evidence, amend
  this section with all six decisions and named tests. Check them against
  source owners and shared concepts. Missing behavior, ownership, test scope,
  or rollback blocks production selection. Store the decision here and link
  its supporting evidence; do not duplicate it in memory or a second plan.
- **SLL-2-AC2 — Launch improvement and preserved readiness.** With the selected
  baseline/candidate revisions, repeat SLL-1's paired procedure without child
  hooks or profilers. Use readiness trials for the launch medians. In both
  first-state and second-state readiness groups, candidate
  median spawn-to-takeover must be at most 70% of baseline. Candidate median
  spawn-to-input-ready and spawn-to-first-paint must not increase; each
  candidate readiness trial must pass the composer text check. Repeat the
  comparison with local TTE 0.14.2 without changing tracked dependencies. Run the selected
  focused tests and repeat STT-3-AC3 in separate no-input completion pairs on
  the combined accepted revision. Use the real tmux capture procedure required
  by STT-3-AC3; the PTY readiness observations do not replace it. Prove cache
  outcomes from those completion pairs. Missing cache proof, changed animation
  parameters, input loss, or shifted readiness
  delay fails acceptance. Publish all values and captures. The 30% reduction
  is a proposed relative target; no absolute launch target is established.

### Tests (4 minimum)

Finalize these tests around the selected production owner before production
selection.
Use the public app/CLI entry point and a mounted app where input is involved.

- `test_startup_preserves_input_before_initialization_finishes` — early typed text survives the selected change.
- `test_startup_exit_retires_pending_initialization` — exit leaves no callback updating a retired app.
- `test_startup_initialization_failure_logs_traceback` — the selected error path remains diagnosable.
- `test_startup_without_cached_artifacts_remains_usable` — missing optional data does not prevent a usable composer.

## Implementation order

Use [SOP-T1, SOP-T4 through SOP-T6](2026-10-16-startup-optimization-plan.md#implementation-order).
Measure first, amend this draft, then seek review and explicit implementation
authorization. Before production edits, run the selected owner tests as a
baseline. After edits, run each added test alone, then the selected set once.
Use `scripts/run_tests.sh`. Do not run the full TUI directory.

## Verification evidence

The [launch report](startup-launch-verification/SUMMARY.md) records execution
after user authorization on 2026-10-16. Takeover measures about one second;
the reported several-second delay does not reproduce. No production launch
change is selected.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SLL-1-AC1 | passed | `bbb25f9289c` plus external harness | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 | Twenty-four baseline starts, three profiles and controls, raw PTY replay | [Launch evidence](startup-launch-verification/SUMMARY.md): zero replay failures; hook overhead below 10%; import/construction stages precede takeover. | Reported delay does not reproduce; public dispatch remains partly unattributed. No guessed launch patch. |
| SLL-2-AC1 | partial | `94f172e6b9f`, no production diff | Python 3.11.13 | `-X importtime` (3 runs), 5 timed `_module_registers_tools` scans | Decisions 1 and 6 answered; 2-5 open. Owner: AST scan, 0.137 s of about 1.05 s takeover. | Candidate cannot meet the 70% target; awaits user decision. |
| SLL-2-AC2 | unverified | No candidate | Not measured | Paired launch procedure and selected tests | No startup speedup demonstrated. | Run after selection and authorized implementation. |

## Rollout and recovery

The measurement harness stops only its recorded child processes and its own
terminal sessions. Preserve evidence and remove only disposable scratch data.
Select no persistent cache or deployment during drafting. The production
decision must specify a reversible commit and a scratch-profile rollback check
before production selection. Keep its rollback independent of banner
composition.

## Open decisions

SOP-T4 (2026-10-17): the user must choose one. (a) Accept the AST-scan
candidate with a relaxed target (about 13% takeover gain), then define its cache
scope and tests. (b) Keep the 70% target and select no change; close SLL-2 as
not reproduced. (c) Wait for a reproduced delay. Earlier text below still applies.

The launch-delay cause, exact replacement, affected owner tests, and recovery
details remain unknown. SLL-1 evidence must resolve them before production
selection and review of the SOP-T4 amendment. These are investigation outputs;
document approval covers only how to collect and assess them.
The 30% relative target is proposed for review; the user has supplied no absolute
time budget. Terminal paint rate and callback-stall causation remain separate
unknowns. Normal runtime diagnostics must not be confused with the opt-in STP
probe. No diagnostic removal is selected.

## Change control

Use the [template change-control rules](../docs/spec-template.md#change-control).
Approval and an explicit implementation instruction are separate gates.
