# Resume storage repair execution plan

The repair restores saved output and releases input after a session switch.
The user authorizes this repair on 2026-10-20. This plan does not implement
the separate draft model-context readiness proposal.

Owners: [output history A](../docs/output-history-a.md#owners-and-behavior)
owns storage admission; [output history C](../docs/output-history-c.md#contract-owners)
owns bounded resume presentation and transition barriers.

## Acceptance criteria

- **RS-AC1:** Resume an unprepared stored archive through multiple preparation
  batches. Render its saved output without treating preparation as failure.
- **RS-AC2:** After resume, admit one new user message and preserve its output
  in the resumed archive. Keep transition failure reporting for actual errors.

## Execution

| Task | Criterion | Depends on | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| RS-T1 | RS-AC1, RS-AC2 | None | Trace failure and run scoped baseline | complete | Runtime traceback; 61 baseline passes, zero skips |
| RS-T2 | RS-AC1, RS-AC2 | RS-T1 | Read archive extent after reader preparation; add mounted regression | complete | Reproduction fails before repair; four final regression cases pass |
| RS-T3 | RS-AC1, RS-AC2 | RS-T2 | Run owner checks, update skill, and record handover | complete | 65 final passes, zero skips; unrelated changes remain untouched |

## Evidence

Base: `78d954a499a` on `dev`, with existing unrelated working changes.
The runtime traceback at `2026-10-20 14:16:57,023` reports
`ArchivePreparing` from `complete_session_transition`'s extent read before
reader activation. The exception bypasses binding failure reporting and
leaves the transition gated. `TranscriptWindowController.prepare_archive`
already owns bounded preparation and its status display.

Use `scripts/run_tests.sh` with one worker and serial files. The default
repository suite includes the prohibited whole TUI selection, so use scoped
session, rollout, and query-scaling files. Run each changed regression alone
between baseline and final. Apply CPUQuota=200%, MemoryMax=6G,
MemorySwapMax=0, Nice=15, and idle I/O; verify effective limits before tests.
Keep the runner's 30-second test timeout. Raw evidence belongs in
`specs/resume-storage-repair-verification/`.

No durable format or deployment changes apply. Recovery uses the previous
code revision with the existing database; never clear stored messages.
Real-provider checks and the separate timer-paint handover remain unverified.

The four-file baseline passes 61 tests, with zero skips, failures, or errors.
Evidence: `transcript-paint-checkpoints-verification/resume-repair-baseline/`.
The runner verifies the listed resource limits; observed peak memory is
175.7 MiB and peak swap is zero. Runtime source stays unchanged throughout
the baseline. The new test is written after rollout collection; its four
cases do not appear in the baseline's 13 rollout cases. That test-file edit
explains the runner's before/after test-source hash difference.

The corrected regression reproduces `ArchivePreparing` in both 65-entry
cases; the two empty-session cases pass before the repair. Evidence:
`resume-storage-repair-verification/reproduction.log`. Earlier `red*` runs
fail fixture assertions: fresh appends keep the index ready, and rebuild
returns intermediate phase names rather than the page status `preparing`.
Those runs do not count as reproductions. The repair moves the extent read
after the reader task and runs it off the UI thread inside the binding error
handler. The first repaired check reaches a fixture assertion: 65 entries
need only one remaining reader batch after opening the capture. The final
fixture uses 129 entries to require multiple reader batches. All four final
regression cases pass in `resume-storage-repair-verification/focused-bounded.log`.
They verify visible saved output, worker-thread preparation, released input,
one queued message, rendered user and assistant text, and archive ownership.
The scoped final pass reports 65 passed, zero skips, failures, and errors.
Evidence: `transcript-paint-checkpoints-verification/resume-repair-final/`.
The final run peaks at 213.8 MiB, with zero swap. Ruff 0.15.4, syntax,
whitespace, and 29 local-link checks pass. Skill guidance and skill links pass;
memory writes are skipped because code, this plan, and history own the facts.

## Acceptance

| Criterion | Result | Evidence |
| --- | --- | --- |
| RS-AC1 | passed | Four mounted cases; multiple worker batches and visible saved text |
| RS-AC2 | passed | One queued message, rendered user/assistant text, target archive writes; existing storage-failure checks pass |

The [verification report](resume-storage-repair-verification/SUMMARY.md)
records commands, fixture corrections, limits, and exclusions. Live-provider
dispatch, the full repository suite, and timer-paint acceptance stay unverified.
