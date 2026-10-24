# Startup launch — select and accept the measured launch fix (SLL-2)

**Status:** APPROVED
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `28aa05f02738` for line numbers outside the SOP-T4 section; the SOP-T4 section uses `94f172e6b9f` (stated in that section).
**Concept owners:** `docs/motion-concept.md`: BANNER and D-10 (the fix must not move the delay after terminal takeover or change animation); M-3 and M-5 as context;
`docs/composer-concept.md`: MODE and "Keys by state" (early typed text must survive; see the tests)
**Addresses:** user-reported delay before Textual replaces the shell display
**Parent:** [launch measurement spec](2026-10-16-startup-launch-latency-spec.md) (SLL-1); split out by user decision on 2026-10-17 so the measurement spec can reach `APPROVED` while this selection stays blocked
**Test file:** `tests/tui/test_app_startup_thread.py` (extend after selection)
**Estimated tests:** 4 minimum; revise after selecting the measured fix

## Summary

Select and accept one production change that removes the measured launch delay without moving it after terminal takeover. The parent spec owns the measurement procedure (SLL-1) and its evidence. This child owns the fix-selection contract, the SOP-T4 decisions, and the acceptance criteria SLL-2-AC1 and SLL-2-AC2. SLL-2 moved here from the parent on 2026-10-17.

## Scope and owners

The [execution index](2026-10-16-startup-optimization-plan.md) owns execution (SOP-T4 to SOP-T6). The parent spec owns SLL-1 and the shared source-owner facts (`hermes_cli.main.main`, `cli.main`, `HermesCLI.run`, `HermesApp.compose`, `on_mount`, `_run_startup`). This spec selects no production change. Document approval grants no code or measurement run by itself; the user authorization of 2026-10-16 (plan, execution section) separately grants the measurement runs. Unmeasured facts block production selection, not approval of this contract.

## SLL-2 — Remove the measured delay without moving it after takeover

### Problem and required decision

No measured owner or bounded production change exists for the spawn-to-takeover interval (the parent's milestone table defines it).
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

Measurement revision: `94f172e6b9f`. The raw import-profile data was not retained, so every duration and percentage in this section (for example 0.137 s, 0.18 s, 0.29 s) is unretained and unreproducible until SOP-T4 reruns the profile and stores the output under `specs/startup-launch-verification/`.

Line numbers in this section are for `94f172e6b9f`, not `28aa05f02738`.

Outcome: SOP-T4 is blocked with no production change selected. SLL-2 stays open. It resumes when a reproduced launch delay is published under SLL-1 (see "Open decisions"). SLL-2-AC1 is deferred (user decision 2026-10-17) until then; the SOP-T4 task is blocked.

Evidence: scratch `HERMES_HOME`, `venv/bin/python`, source revision `94f172e6b9f`,
one `-X importtime` run per trial (3 trials) and 5 timed scans. Raw `-X importtime` output and the timing loop were not retained, so these figures are not reproducible from the repository. Values are
unprofiled-launch context only; the hooked stage medians in the
[launch report](startup-launch-verification/SUMMARY.md) own the pre-takeover split.

1. **Owner.** `import cli` costs 0.44-0.45 s (one trial 0.76 s with cold cache).
   `model_tools` costs 0.29 s of it, of which 0.18 s is its own body: the call
   `discover_builtin_tools()` at `model_tools.py:180`. The figures come from different methods (`-X importtime` and a warm-cache scan loop), so the 0.29 s and 0.18 s terms may double-count. Inside it,
   `_module_registers_tools` (`tools/registry.py:44-56`) reads and parses 77
   `tools/*.py` files at `94f172e6b9f` (the current tree also has 77 after the scan skips `__init__.py`, `registry.py`, and `mcp_tool.py`) with `ast.parse` on every start: 0.137 s median (range
   0.136-0.139 s over 5 runs). `discover_plugins()` at `model_tools.py:198` adds
   about 0.08 s (1 run). `_module_registers_tools` has one caller, `discover_builtin_tools` (`tools/registry.py:66`). Callers of `discover_builtin_tools`: `model_tools.py:180`, `tests/tools/test_registry.py`,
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
takeover (about 13%; unverified, because the raw data is not retained). It cannot meet SLL-2-AC2's 70% gate. Together with
`discover_plugins()` (0.08 s, not covered by any candidate) the unselected upper bound is about 0.22 s (about 21%); the summed terms are the 0.137 s scan and the 0.08 s call, and they may double-count (see decision 1). The reported
several-second delay still does not reproduce. The user decision of 2026-10-17 is to wait for a reproduced delay (see "Open decisions").

### Behavior table

These outcomes constrain the later selected implementation.

| Condition | Required outcome |
| --- | --- |
| No reproduced delay or an attribution gap without explicit user acceptance | Report the gap; select no production change. |
| First startup with empty application caches | Render correctly without cached data; meet the selected launch target. |
| Second startup with preserved caches | Report actual lookups; do not assume a hero hit. |
| Early input or exit | Preserve typed text and normal shutdown; no callback targets a retired app. |
| Initialization failure | Log the traceback and show the existing failure state; retain required setup checks. |
| Terminal takeover improves but readiness regresses | Reject the candidate; it only moved the delay. |

### Acceptance criteria

SLL-2-AC1 is deferred and SLL-2-AC2 is unverified until a delay reproduces and a production diff is selected.

- **SLL-2-AC1 — Implementable decision.**
  - Precondition: passing SLL-1-AC1 evidence, with an explicit user acceptance for each retained attribution gap; a reproduced delay declared by the user (see "Open decisions").
  - Action: SOP-T4 amends this section with all six decisions and named tests, checked against source owners and shared concepts.
  - Result: each decision links its supporting evidence; behavior, ownership, test scope and rollback are stated. The decision lives here, not in memory or a second plan.
  - Fail: any decision lacks evidence, or any of behavior, ownership, test scope or rollback is missing. That blocks production selection.
  - Verification: the amended section and the evidence links. Review gate: a fresh review reports zero findings before SOP-T5 starts.
- **SLL-2-AC2 — Launch improvement and preserved readiness.**
  - Precondition: the SLL-2-AC1 decisions are recorded; selected baseline and candidate revisions exist; local TTE 0.14.2 is available without a change to tracked dependencies (the [timing spec](2026-10-16-startup-tte-timing-spec.md) owns the TTE version setup).
  - Action: through the real `hermes` entry point in a PTY, repeat SLL-1's paired procedure without child hooks or profilers. The [parent spec](2026-10-16-startup-launch-latency-spec.md) (Measurement procedure) owns the trial counts, the environment record and the 10% hook-overhead bound. Use readiness trials for the launch medians. Repeat the comparison with TTE 0.14.2. Run the selected focused tests. Repeat STT-3-AC3 in separate no-input completion pairs on the combined accepted revision, using the real tmux capture procedure it requires; the PTY readiness observations do not replace it.
  - Result: in both first-state and second-state readiness groups, the candidate median of the declared milestone (default: spawn-to-takeover) is at most 70% of baseline. The two guarded milestones are all milestones in the parent's table (takeover, first application paint, and input-ready) except the declared target. Their candidate medians exceed baseline by at most the parent's 10% bound. Every candidate readiness trial passes the composer text check. The completion pairs prove the cache outcomes.
  - Fail: missing cache proof, changed animation parameters, input loss, shifted readiness, or any bound above exceeded.
  - Verification: published values and captures under `specs/startup-launch-verification/`, with the environment record the parent requires.
  - Threshold status: the 70% bound (a 30% reduction) gates acceptance until the user records another threshold in "Open decisions". The user has set no absolute launch target. The user declares the milestone and may change the threshold when a delay reproduces; record both in "Open decisions".

### Tests (4 minimum)

Finalize these tests around the selected production owner before production
selection.
Use the public app/CLI entry point and a mounted app where input is involved.

- `test_startup_preserves_input_before_initialization_finishes` — users type during startup, so early typed text must survive the selected change.
- `test_startup_exit_retires_pending_initialization` — a late callback on a retired app would crash or corrupt the terminal, so exit must leave none.
- `test_startup_initialization_failure_logs_traceback` — a startup failure must stay diagnosable, so the selected error path logs its traceback.
- `test_startup_without_cached_artifacts_remains_usable` — a first run has no cache, so missing optional data must not block a usable composer.

## Implementation order

Use [SOP-T4 through SOP-T6](2026-10-16-startup-optimization-plan.md#implementation-order). SOP-T4 amends this spec with the measured decisions, then a fresh review runs before SOP-T5. Before production edits, run the selected owner tests as a baseline. After edits, run each added test alone, then the selected set once. Use `scripts/run_tests.sh`. Do not run the full TUI directory.

## Verification evidence

The [launch report](startup-launch-verification/SUMMARY.md) is the parent's SLL-1 evidence. No production launch change is selected.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SLL-2-AC1 | deferred | `94f172e6b9f`, no production diff | Python 3.11.13 | `-X importtime` (3 runs), 5 timed `_module_registers_tools` scans | Decision 6 answered; decision 3 answered (none); decision 1 provisional (figures not retained); 2, 4, 5 open. Owner: AST scan, 0.137 s of about 1.05 s takeover. | Candidate cannot meet the provisional 70% target. Deferred by user decision 2026-10-17: wait for a reproduced delay. Next action: repeat SLL-1 when the user declares a delay reproduced. |
| SLL-2-AC2 | unverified | No candidate | Not measured | Paired launch procedure and selected tests | No startup speedup demonstrated. | Run after selection and authorized implementation. |

## Rollout and recovery

The production decision must specify a reversible commit and a scratch-profile rollback check before production selection. Keep its rollback independent of banner composition. Select no persistent cache or deployment during drafting.

## Open decisions

OD-SEL-1 resolved for this continuation: document approval follows the
`AGENTS.md` lifecycle. A zero-finding review approves this selection procedure;
SOP-T4 remains blocked until the user declares a reproduced delay and the six
selection decisions have evidence. Any later behavior change returns this
spec to `DRAFT` for review. Approval selects no production patch and does not
prove SLL-2 acceptance. No workflow exception is required.

"Reproduced" is the user's declaration of which milestone is the reported delay: takeover (about 1.05 s), first paint (about 2.6 s), or input-ready (about 2.7 s). SLL-2-AC2 owns the rule: the declared milestone takes the target and the others are guarded against regression. The user has not yet declared one; takeover is the default.

SOP-T4 (user decision 2026-10-17, recorded in the plan's SOP-T4 row): wait for a reproduced delay and select no production change. Effect on SLL-2-AC2: it stays unverified and its 70% gate stays as set. SLL-2 reopens when the user declares a delay reproduced, or when an SLL-1 run publishes a median spawn-to-takeover the user accepts as the reported delay; then repeat SLL-1 and re-evaluate the AST-scan candidate against the reproduced owner.

The launch-delay cause, exact replacement, affected owner tests, and recovery
details remain unknown. SLL-1 evidence must resolve them before production
selection and review of the SOP-T4 amendment. These are investigation outputs;
document approval covers only how to collect and assess them.
The 30% relative target is the SLL-2-AC2 gate (its Threshold status owns the rule); the user has supplied no absolute
time budget. Terminal paint rate and callback-stall causation remain separate
unknowns. Normal runtime diagnostics must not be confused with the opt-in STP
probe. No diagnostic removal is selected.

## Change control

Use the [template change-control rules](../docs/spec-template.md#change-control). Approval and an explicit implementation instruction are separate gates.

## Review closure — 2026-10-17

Pass 13 reports zero HIGH, MEDIUM, and LOW findings in the fix and shared
gates. Approval covers the procedure; measurements and production selection
retain their unverified or deferred evidence states. The
[continuation record](2026-10-17-spec-review-continuation-plan.md) owns review
evidence.
