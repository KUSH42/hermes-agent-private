# Streaming effects: TerminalTextEffects producer retirement

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-16
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `5a098579d6c`
**Concept owners:** `docs/motion-concept.md`, BANNER layer and M-2, M-3 (DRAFT)
**Addresses:** audit F2
**Test file:** `tests/tui/test_tte_playback_lifecycle.py` (proposed)
**Estimated tests:** 8

## Summary

Retire TerminalTextEffects (TTE) producers when playback stops. Reject stale
frames and cleanup from older playback. Keep suspended terminal ownership
until its producer finishes restoration.

## Scope and owners

`TTEWidget` owns inline playback identity and its UI frame. `IOService`
owns suspend serialization and caller cancellation. `tte_runner` owns frame
iteration and direct terminal writes. Each path receives a cooperative
stop token. No third-party TTE internals, animation-worker deployment,
or banner cache format changes belong here. The
[index](2026-10-16-streaming-text-effects-plan.md) owns execution.

## SET-1 — Retire inline playback by identity

Hiding a widget and stopping its producer are separate events. Playback
completion must distinguish them without allowing an old producer to own
the new widget state.

### Problem

`hermes_cli/tui/widgets/tte_widget.py:64` hides and clears the widget but
does not stop frame production. The loop at line 98 tests mounting only.
`_update_frame:117` accepts stale frames, and worker cleanup removes `active`
without verifying the playback identity. The source proves missing guards;
the audit does not reproduce the race at runtime.

### Fix

Assign each `play` an increasing widget-local identity, a `threading.Event`
stop token, its caller completion event, and a separate producer-exited
acknowledgement. `stop` invalidates the current identity before clearing
the UI, sets its stop token, and signals only that playback's caller event.
Preserve the caller event's existing meaning: playback is no longer active,
not proof that its thread exited. Keep producer-exited evidence separate.
`play` retires the old playback before publishing the new identity.

Replace implicit `for` advancement with stop-aware iteration. Check the
token before `next`, immediately after `next`, before ANSI conversion,
and before publication. Use stop-token waits instead of `time.sleep` so
stop interrupts frame pacing. Capture playback state in the worker; never
read a mutable current completion event from an old worker.

Use one latest-frame slot per widget and at most one pending UI drain.
Tag stored frames and drains with the playback identity. Replacement can
drop a decorative frame. It must not replace a newer playback's frame.
On the UI thread, recheck identity, stop state, and attachment before update.
Only the current playback can remove `active` or clear its frame. Old
cleanup can acknowledge its own producer exit and completion event only.
Close the owned iterator in `finally` when supported. Guard setup failure
before `app` or the UI marshaller exists; always log unexpected exceptions
with tracebacks. Unmount performs the same retirement without blocking UI.

| Event | Current playback | Old playback |
| --- | --- | --- |
| `stop()` | Hidden, cleared, token set, caller event signaled | Cannot publish |
| `play(B)` after `play(A)` | B owns visibility and its event | A stops; cannot clear B |
| Queued old UI drain | Current frame retained | Discard frame by identity |
| Worker exception | Current state closes through guarded cleanup | No mutation of replacement |
| Unmount | Release slot and stop token | No UI calls after retirement |

### Acceptance criteria

SET-1-AC1: Through mounted `play` and `stop`, block iterator A inside
`next`, stop A, start B, then release A. Repeat with an already queued
UI drain and with A failing during setup. Assert B's frame, `active`
class, and completion event remain unchanged by A. A's caller event signals
once and its producer-exited acknowledgement arrives after its iterator
returns. Verify the five tests below with barriers, not race-sensitive sleeps.
Record results in `stream-effects-verification/tte.md`.

SET-1-AC2: Through `stop` and unmount, stop a responsive iterator during
generation and pacing. After a currently running `next` returns, require
producer-exit acknowledgement within 100 ms, no further `next` invocation,
and no stale UI update. The latest-frame slot contains at most one frame
and one pending drain. Repeat 100 start/stop cycles; live producers and
retained frame payload return to baseline. An arbitrarily blocked
third-party `next` has no promised exit deadline; it still cannot publish
after identity retirement. Record that distinction explicitly.

### Tests (5)

These tests isolate publication and producer lifetime failures.

- `test_set_stopped_iterator_cannot_overwrite_replacement` — controls A/B barriers.
- `test_set_stale_cleanup_cannot_complete_new_playback` — protects B's event.
- `test_set_setup_failure_logs_and_retires_own_playback` — checks early failure.
- `test_set_latest_frame_slot_bounds_pending_ui_work` — prevents queue growth.
- `test_set_stop_and_unmount_release_responsive_producers` — checks the exit
  deadline and 100-cycle retention baseline.

## SET-2 — Cancel suspended playback before restoring Textual ownership

The direct-terminal path cannot safely resume Textual while its executor
still writes animation frames to the same terminal.

### Problem

`hermes_cli/tui/services/io.py:381–438` awaits a runner in an executor.
Cancelling the await or timing out its blocking wrapper does not stop the
executor. `tte_runner.py:369` checks no stop token before `terminal.print`.

### Fix

Add an optional keyword-only stop token to the owned runner boundary and
thread it through IO's executor call. Preserve existing callers that omit
it. Check before iterator advancement, after advancement, and immediately
before every terminal write. The runner's `finally` closes its terminal
output context, restores terminal state, and signals producer exit.
One terminal write already in progress can finish after a stop request.
After the runner observes the stop token, no new animation write begins;
terminal-restoration writes still run during cleanup.

Retain `_suspend_lock` and the Textual suspend context while awaiting a
shielded executor result. If the caller cancels or its blocking timeout
cancels the coroutine, set the stop token. Continue asynchronous cleanup
waiting for the actual executor result; repeated cancellation must not
release terminal ownership early. Only after runner restoration finishes
can IO clear `_suspend_busy`, release the lock, resume Textual, and propagate
cancellation. A blocking caller can return timeout earlier, but a replacement
playback remains busy until cleanup completes. Check shutdown cancellation
through this same path, without joining a thread on the UI loop.

Do not invent a finite deadline for a third-party iterator blocked inside
`next`. If a synthetic or real iterator blocks, retain suspended ownership
until it returns. Report this limitation; guaranteed termination of an
arbitrary blocked iterator requires process isolation, outside this draft.
The bounded guarantee applies from `next` returning to restoration.

### Acceptance criteria

SET-2-AC1: Invoke `play_effects_async` and the blocking timeout wrapper
with a controlled runner. Cancel during generation, during a pacing wait,
and while `next` is blocked. Assert no new animation write begins after
the runner observes stop; allow the in-progress write and restoration.
Replacement calls remain rejected until executor
restoration completes. After releasing a blocked `next`, require completion
within 100 ms for the synthetic runner and propagation of cancellation.
Verify normal completion, repeated cancellation, runner exceptions, and
shutdown through the same lock/context assertions. Then run a real-terminal
cancel/play cycle at both SEA-3 sizes and verify cursor/input restoration
and no late ANSI writes. Record terminal type, OS, timestamps, and measured
exit/restoration times in `stream-effects-verification/tte.md`.

### Tests (3)

These tests use runner barriers and observable terminal writes.

- `test_set_suspended_cancel_waits_for_terminal_restoration` — checks token,
  lock, suspend context, and repeated cancellation.
- `test_set_blocking_timeout_keeps_replacement_busy_until_exit` — prevents
  overlapping terminal writers, including blocked `next`.
- `test_set_suspended_failure_and_shutdown_restore_terminal` — checks normal
  and failure completion; its companion PTY procedure verifies real input.

## Implementation order

Use [STE-T2](2026-10-16-streaming-text-effects-plan.md#execution-plan).
Discover existing TTE callers and test filenames before editing signatures.
Run this bounded baseline and final set, adding the proposed lifecycle file
only after creation. Run changed tests individually between passes.

```bash
scripts/run_tests.sh tests/tui/test_tte_runner.py tests/tui/test_tte_banner_race.py tests/tui/test_startup_tte_pipeline.py -q
```

## Verification evidence

The audit's race findings remain source-based until these checks run.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SET-1-AC1 | unverified | Not implemented | Mounted widget and controlled threads | A/B barrier tests | `stream-effects-verification/tte.md`, not created | Reproduce old-frame and cleanup races |
| SET-1-AC2 | unverified | Not implemented | Monotonic exit timing; synthetic iterator | Stop, unmount, mailbox, 100 cycles | Same planned evidence | Measure hiding separately from producer exit |
| SET-2-AC1 | unverified | Not implemented | Async runner harness and real PTY | Cancellation, timeout, restoration procedure | Same planned evidence | Verify terminal ownership before acceptance |

## Rollout and recovery

No durable data changes. Validate inline playback first, then suspended
playback in a terminal that can be closed after a failed restoration.
Stop rollout on late writes or replacement corruption. Revert caller and
runner signature changes together. Do not solve a failed stop by hiding
the widget alone. No code here force-kills a thread.

## Open decisions

Recommend approval of separate caller-complete and producer-exited states,
the one-slot publication bound, and retained suspension during a blocked
iterator. Guaranteed exit of a permanently blocked third-party iterator
remains outside scope and unverified. If that guarantee is required, add
a separately approved process-isolation scope before approval.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
SEA-3 records combined live-terminal results without replacing these criteria.
