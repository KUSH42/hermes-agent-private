# Textual — Expensive animation worker isolation spec C2 (recovery and shutdown)

**Status:** DRAFT
**Deferred:** 2026-10-12, by user decision. Reason: the Drawbraille engines are optional decoration, and the user can turn them off if they cause problems. All 28 worker adapters stay disabled. Review stopped after 10 passes without convergence; the pass-10 fixes are unreviewed. Do not review or implement this spec unless the user reopens it.
**Date:** 2026-10-11
**Branch base:** `feat/textual-migration`
**Source revision:** `6e09df89e5c`

**Addresses:** stuck samples, crashed worker processes, and shutdown of compute workers
**Test files:** `tests/tui/test_animation_worker_recovery.py`; C1a's test file, one edited test (`test_spawn_failure_moves_owner_to_static_uncounted`)
**Estimated tests:** 5 new, 1 edited
**Implementation:** not started
**Acceptance:** unverified
**Series:** split from the original C1 on 2026-10-11. [C1a](2026-10-10-textual-animation-workers-spec-C.md) owns the controller,
commands, schemas, `WorkerPolicy`, eligibility, and the `_tick` contract. [C1b](2026-10-11-textual-animation-workers-spec-C1b.md)
owns publication, memory limits, owner lifecycle, and failure counting.
**Dependencies:** C1a and C1b must land first (both are APPROVED). [Frame B](2026-10-10-textual-frame-pipeline-spec-B.md)
and [Stream A](2026-10-10-textual-stream-isolation-spec-A.md) are IMPLEMENTED.

## Summary

C1b disables owners when a worker process dies and terminates workers at app
unmount without a deadline or a join. C2 adds timeout detection for stuck samples, bounded
recovery after a crash, and a bounded shutdown drain.

## Scope and evidence limits

C2 changes these files: `hermes_cli/tui/animation_workers.py`, the overlay's `on_reduced_motion_changed` (`drawbraille_overlay.py`), and the app's `on_unmount` call (`app.py`), which C1b owns. It also edits one C1a test and adds four pointer lines to C1a, adds its own test file, and records a result in `docs/frame-scheduling-b.md`. Cite functions, not line numbers; lines move. C2 adds `sample_timeout`, `shutdown_deadline`, and `kill_grace` to C1a's `WorkerPolicy` and owns all three fields. The C2 commit adds the three fields and their defaults to `WorkerPolicy` and adds a policy-values pin to its own new test file (no C1a test pins them today). The first two fields default to two seconds. `kill_grace` defaults to 0.5 s. All behavior is unmeasured. A hung spawn, create, or update command has no timeout in C1a, C1b, or C2; that is a non-goal. Archive writers, other applications'
workers, and transcript storage failures stay outside this spec. C1a's "Related
specs and failure ownership" section owns the rules that a decorative worker
failure never becomes a transcript storage failure and that archive barriers
never wait for compute workers.

## AW-4 — Recover from stuck samples and crashed processes

### Problem

C1b counts engine and validation failures but has no rule for a sample that never
returns, and no rule for when a new worker may start after a crash. A stuck
engine freezes its overlay silently. Restarting continuously would loop.

### Fix

A sample runs from the worker's begin message (defined in C1a) until its result.
A sample that runs longer than `WorkerPolicy.sample_timeout` is a timeout. The controller thread owns the check. It records a monotonic time when it receives the begin message.

Only a begun, unfinished sample is timed, including one whose owner was released. The controller keeps a per-process, per-sample begin record in a new structure `sample_begins`, keyed by slot as `{slot: (owner_id, tick, t0)}`; the stale-result filter does not touch it. The record survives owner release and failure paths. (`self.begins` is keyed by owner and is cleared on release, so it cannot serve.) The controller clears the record on the sample's result, its acknowledgement, or process death. The clear runs before the stale-result filter, so a released or stale sample cannot leave a record. The controller also discards the slot from its local `busy` set for every result from that slot, before the stale-result filter, so a stale result cannot leave a slot busy. A process that dies before its begin message has nothing to time.

The controller thread keeps its existing 5 ms `wake` wait and runs the timeout check on every loop pass. The worst-case kill latency is `sample_timeout` plus 5 ms plus loop time (unmeasured). The check does not wait for a UI tick. Only the controller thread reads results and decides timeouts. On each pass it drains the pipes first and checks timeouts after, so a result that was already readable wins. A result that arrives after the timeout decision is dropped.

On a timeout the controller logs the failure first with `_log.warning`, naming the owner id, the process slot, and the elapsed time. Owners are disabled at the terminate call: the controller runs `_dead()` first, then `terminate`, then the bounded `join`. If the process is alive `kill_grace` after `terminate`, the controller kills it and waits one more `kill_grace` to reap it. If it still lives, the controller logs and abandons it. Either way the controller handles it as a process death of that process. The failure count does not change, because process death disables the owners at once. Co-hosted owners on that process share the outcome.

C1a and C1b own crash scope: one process, `_failsafe_disable` on its owners (C1b), no new owners on a dead process (C1a), and no replacement process (C1a). C2 adds a pool crashed flag. Any process death, timeout kill, or failed spawn sets it, except after `closed` is set; no flag is set during shutdown.

Slot states are derived predicates over the code's states (`unattempted`, `pending`, `live`, `dead`). Due is `unattempted`. Started is `pending` or `live`. Dead is `dead`, which includes a failed spawn. Replaceable is `dead` while the flag is clear. This supersedes C1a's "A failed attempt is not retried" sentence.

When the flag is clear, a create starts at most one slot: the lowest-index due slot, else the lowest-index replaceable slot, while the number of started slots is below `process_count`. It binds the owner to the slot it started. To replace a dead slot, the controller moves it from `dead` to `pending`. The old process must be reaped or abandoned first: a slot is replaceable only when its process is reaped or abandoned, so a timeout-killed process still in its `kill_grace` windows keeps its slot non-replaceable even though its owners are already disabled. The controller then increments a per-slot generation, empties that slot's `queues` items, removes its `processes` entry, and removes the slot from the controller thread's local `busy` set, so `_run` spawns it like a first attempt. Owners bound to the dead slot keep their `owners` entries until released, so `owner_limit` and `retained_bytes` accounting stay unchanged. Each owner records the slot generation at bind. `submit` rejects a command whose owner generation differs from the slot generation, so a stale, disabled owner never reaches the new process. A stale-generation `release` sends nothing to the worker; it still pops the `owners` entry locally and returns the owner's charges.

If a create starts no slot, it binds by C1a's fewer-owners rule among started, non-dead slots (ties go to process 1). C2 changes only which slot a create may start. If no slot is started, the owner is `static` and uncounted, and a due slot stays due.

While the flag is set, the controller makes no transition out of `unattempted` or `dead`. A `pending` spawn proceeds. After a failed first spawn the flag is set, so the second create is `static` when no slot is started, and process 2 does not start. After the flag clears, the next create makes the due attempt, up to two live processes.

The C2 implementation commit edits C1a's test `test_spawn_failure_moves_owner_to_static_uncounted` in C1a's test file. It replaces the assertion that the second create binds to process 2, and it renames the test to `test_spawn_failure_second_create_is_static_while_flag_set`. The same commit adds four pointer lines to C1a, citing this section. They sit at the policy sentence (replace it with "C2 adds `sample_timeout`, `shutdown_deadline`, and `kill_grace`, and owns all three"), the "not retried" sentence, the test entry, and the `stop` routing sentence (at shutdown, `stop` goes directly on the connection). C1a stays APPROVED because C2 owns the change.

The crashed flag clears on the next reduced-motion off transition only. Closed admission outranks the flag: after shutdown begins, no create starts a process whatever the flag says. `clear_crashed()` takes the controller lock and never constructs the controller. The overlay reaches the controller through `getattr(app, "_animation_workers", None)`, not through the lazy `animation_workers()` property; if none exists, it does nothing. The overlay's `on_reduced_motion_changed` calls the controller's
`clear_crashed()` on every off transition, before its visibility check and before
`_start_anim`, so a re-shown owner sees the cleared flag. Overlays already in `_failsafe_disable` stay disabled; C1b provides no
reset. Production has one overlay, so today only a test can create an owner after
the flag clears. The controller never restarts a process on its own. Non-goal: if both processes die, every later create is `static` until the next reduced-motion off transition; no timed recovery exists, by design.

Production effect: none after a crash. The only overlay stays disabled by `_failsafe_disable`, so this recovery is bounded and test-only today.

### Tests (3 new, 1 edited)

- `test_sample_timeout_terminates_process_and_disables_owners` — a stuck sample, timed from the begin message, logs the failure, ends its process, and disables its owners without a failure-count increment. It also covers a released owner's stuck sample, the terminate-then-kill escalation after `kill_grace`, and a result that arrives after the timeout decision being dropped.
- `test_crashed_flag_blocks_process_replacement` — while the flag is set, creating an owner starts no process, and owners on the surviving process keep publishing.
- `test_crash_flag_clears_only_on_motion_reenable` — after a crash no replacement starts until reduced motion turns off; the clear runs before `_start_anim`; disabled overlays stay disabled.
- `test_spawn_failure_second_create_is_static_while_flag_set` — C1a's renamed and edited test: after a failed first spawn the second create is `static` and uncounted, no process 2 starts, and the slot stays due until the flag clears.

## AW-5 — Shut down compute workers within a deadline

### Problem

Unmount must not wait indefinitely on a stuck compute process, and a hung join on
the UI thread would block teardown.

### Fix

The single shutdown owner is the app's `on_unmount` (`app.py`). C2 replaces
C1b's terminate call with the controller's `close()`, called once at C1b's call point: after `prepare_close()` returns and before `shutdown_services()`. `on_unmount` awaits `close()` in a worker thread (for example `asyncio.to_thread`), so the loop stays free. If Textual cancels the await, the controller thread continues the sequence to its end.

`close()` is idempotent. It keeps its current effects: it sets `closed` under the lock, clears pending samples and results, and sets `wake`. C2 adds the handshake. `close()` then waits on a new `shutdown_done` event for at most B, on a monotonic clock. If the event is not set by B, `close()` logs a warning and returns. B includes a margin of `kill_grace` over the controller's worst case; the sequence worst case is `shutdown_deadline` plus 2 × `kill_grace`, so B is `shutdown_deadline` plus 3 × `kill_grace`. B is the only wait bound; the test asserts it.

C2 replaces the early `if self.closed: return` in the controller thread's `_run` loop with a shutdown sequence. The controller thread is the sole owner of terminate, kill, and reap, and it takes over any process already terminated by a timeout, using the original terminate time. Kill waits are non-blocking deadlines checked on each loop pass, never a blocking sleep. The sequence is:

1. `closed` skips every `pending` spawn that has not started. The spawn path re-checks `closed` after `process.start()` returns, and a process started that way joins step 2. B does not cover time spent inside `start()`.
2. Send `stop` directly on each live process's connection from a short-lived helper thread per process; the controller does not wait for a helper that is still blocked and goes to terminate after the deadline, ignoring the busy gate and the `closed` dispatch gate. Keep reading and discarding pipe messages while waiting, so a worker blocked on a full pipe can read `stop`. Wait up to `shutdown_deadline` for every compute process to exit, using the process sentinels. A process that exits after `stop` is a clean exit. Drop late results.
3. Terminate each remaining process, then wait `kill_grace`. A process already terminated by a timeout skips the terminate call and uses its original terminate time.
4. Kill each process still alive, then wait `kill_grace` to reap it.
5. Log and abandon any process still alive. Then set `shutdown_done`. The controller's `_run` also sets `shutdown_done` in a `finally` that replaces the existing blocking `terminate` and `join` with the same bounded sequence, and `close()` sets it at once when no controller thread is alive.

Terminations during shutdown do not set the crashed flag. Terminate only application-owned compute workers. Never terminate archive writers or another application's workers. A release after `closed` is set follows C1b's rule "A release after shutdown has begun, or after the controller has terminated its workers, is a no-op and never raises" (C1b, owner lifecycle section), so overlay `on_unmount` release calls never raise.

### Tests (2)

- `test_stuck_worker_shutdown_cannot_join_ui_thread` — the deadline reaps owned workers within B (`shutdown_deadline` plus 3 × `kill_grace`), sends `stop` and sees a clean exit for a healthy worker, sets `shutdown_done` at once when no controller thread is alive, without blocking the event loop.
- `test_release_after_shutdown_is_a_noop` — covers only release after shutdown has begun: a release after admission closes raises nothing and leaves no owner entry. C1b's `test_unmount_invalidates_late_worker_result` covers release after termination.

## Implementation order and rollback

Implement AW-4 first and AW-5 second. Roll back both together with C1b's worker
publication; do not restore expensive synchronous work as an automatic failure
fallback.

## Verification

Run `test_animation_worker_recovery.py`, C1a's and C1b's test files, `test_anim_overlay.py`,
`test_drawbraille_overlay.py`, `test_drawbraille_cleanup.py`, and
`test_invariants.py`. Do not run `tests/tui/` whole. Use a real spawn-process smoke
test that kills a worker, in addition to deterministic controller fakes. Report
unavailable process tests explicitly.

After C2 lands, run B's deterministic load fixture and record the result in
`docs/frame-scheduling-b.md`; this series step does not gate C1a or C1b.

Before implementation, confirm approval of this spec. Update TUI development
skills and memory mirrors after verified behavior changes, then mark IMPLEMENTED.

## Fresh-agent handover

Use [the implementation handover](2026-10-10-textual-pipeline-handover.md) to
resume work. Update its current state and append a checkpoint after every step
or milestone. Spec requirements remain owned by this file; the handover records
execution state and evidence only.
