# Transcript timer-to-paint follow-up

This plan owns the bounded continuation authorized on 2026-10-20. It does
not reopen the stopped paint-checkpoint candidate or close its failures.

## Scope and success

Investigate the timer-to-paint handoff after compensated transcript work.
First reproduce the delay with controlled timer deadlines. Change runtime
code only when that reproduction identifies the cause. Preserve the
[checkpoint contract](2026-10-20-transcript-paint-checkpoints-spec.md),
including request, attachment, batch, reading-anchor, and pinned-follow
guards. Keep THQ-D6's accepted 33 ms limit and current latency policy.

The owners remain [motion M-3 and M-9](../docs/motion-concept.md#invariants),
[history B](../docs/output-history-b.md#owners-and-behavior), and
[history C](../docs/output-history-c.md#contract-owners). Add no frame clock,
periodic animation owner, capacity change, or concept amendment. Stop if
the proven cause requires those changes or a split geometry transaction.

TPC-F1 remains blocked on a reproducing eligible-row frame. Its next
occurrence must retain the offending-frame report. Unchanged retries do
not explain that failure. Full repository and real-provider acceptance
remain outside this local continuation; the project prohibits a full TUI run.

## Execution and verification

Use the existing resource wrapper: two CPU equivalents, 6 GiB memory,
zero cgroup swap, nice 15, idle I/O, and one serial test process. Retain
30-second functional controls and the benchmark-only 600-second override.

| ID | Owning criterion | Depends on | Bounded change | State | Verification and expected result | Evidence and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TPH-1 | TPC-AC5; causal diagnosis | None | Record scope, baseline, and deterministic timer reproduction | complete | Controlled deadlines reproduce the extra wait; retain unchanged-runtime scoped baseline | `timer-diagnostic/timer.json` records a 33.241 ms screen-timer sleep after a no-op callback, with dirty delivery 0.049 ms later. Both controlled late-wake cases fail before runtime edits. Baseline: 431 passes, one eligible-row failure, zero skips, 32 deselections. |
| TPH-2 | TPC-AC1–AC4; TPH-1 | TPH-1 | Disable skipped deadlines on the existing demand-driven screen timer; benchmark the production screen | in-progress | Regression fails before repair and passes afterward; existing viewport guards pass | `_HermesScreen` owns the screen setting. Textual still pauses after each callback; no dirty notification means no replay burst. Both regressions pass in `timer-regression-after`; final guards remain unverified. The window helper now uses the production screen to exercise this repair. |
| TPH-3 | TPC-AC5 | TPH-2 | Run three independent untraced cold 160×48 active-bash timing cases | complete | Every cycle meets current latency policy and THQ-D6; each run completes 200 movements | `timer-timing-1` through `-3` pass all 600 movements and policy p95. Maximum gaps: 29.016/22.472, 27.029/28.099, and 22.201/30.342 ms. All six cycles meet the unchanged limit. |
| TPH-4 | TPC-AC6; parent acceptance | TPH-3, all three passes | Renew split timing/memory matrix and four terminal settings | in-progress | Existing assertions and thresholds pass on the tested source hashes | Matrix finishes during handover at `2026-10-20T12:25:13.039534Z`: 32 passed, zero skips, failures, or errors. Five source/helper hashes match before and after that matrix; rendering changes postdate the evidence. No limit or OOM event occurs. Terminal checks remain unverified; the handover owns their command. |
| TPH-5 | TPC-AC1–AC6 | TPH-2–TPH-4 | Record final scoped tests, evidence, skill maintenance, and handover | in-progress | Each criterion has passing or explicit unresolved evidence; no task process remains | Commit checkpoint, 2026-10-20: `timer-commit-check` passes all 29 scheduler cases, zero failures, errors, or skips, with unchanged source hashes and zero memory events. The current rendering owner selection also passes 562 tests and four terminal settings; those checks do not renew this timer plan's frame or timing acceptance. The timer, production-screen helper, diagnostic plugin, runner, and skill notes form a separate commit. Ruff retains the existing PLW1514 error at runner line 15; HEAD reproduces it, while the other four Python files pass. Full timer functional and terminal renewal remain unverified; earlier timing/matrix evidence predates rendering changes. Keep TPC-F1 open. Memory writes are skipped because existing owners contain the facts. |

## Evidence

Evidence belongs under `transcript-paint-checkpoints-verification/timer-*`.
Record commands, source hashes, controls, results, and skipped checks in the
continuation report. Runtime edits invalidate earlier timing, matrix, and
terminal results. No deployment or durable-data migration occurs; recovery
is a normal revert of this continuation's source change.
