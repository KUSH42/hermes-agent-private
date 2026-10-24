# Streaming effects: TerminalTextEffects producer retirement

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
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
owns suspend serialization, caller cancellation, and the shutdown drain.
`HermesApp` orders that drain before terminal-driver teardown.
`tte_runner` owns frame iteration and its terminal writes; `_run_effect_sync`
owns wrapper output and suspended producer-exit acknowledgement.
Each path receives a cooperative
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
`app_utils.py:83` adds wrapper writes after the runner returns. Textual's
`App.suspend` resumes its driver only after normal context exit; exceptions
through its yield skip resume. Its message-loop teardown cancels workers
without awaiting their executor cleanup. `HermesApp.shutdown_services:1407`
runs synchronously after driver teardown, so it cannot order restoration.

### Fix

Add an optional keyword-only stop token to `_run_effect_sync` and
`run_effect`, and thread it through IO's executor call. Preserve callers
that omit it. Check before iterator advancement, after advancement, and
immediately before every terminal write. The runner's `finally` closes its
terminal output context and restores terminal state. `_run_effect_sync`
signals producer exit in its own `finally`, after runner cleanup and all
wrapper output. Suppress its decorative newline writes after stop; no
wrapper write can follow producer-exit acknowledgement.
One terminal write already in progress can finish after a stop request.
After the runner observes the stop token, no new animation write begins;
terminal-restoration writes still run during cleanup.

Retain `_suspend_lock` and the Textual suspend context while awaiting a
shielded executor result. Capture cancellation and runner failures inside
that context. On cancellation, set the stop token and await the actual
executor result; repeated cancellation must not release ownership early.
After wrapper exit, leave the suspend context normally so Textual resumes
its driver exactly once. Then clear `_suspend_busy`, release the lock, and
propagate cancellation or return the existing failure result with a
traceback log. Cancellation takes precedence over a concurrent runner
failure; log that failure before propagating cancellation. A blocking
caller can return timeout earlier, but replacement remains busy until
cleanup completes.

Add a `HermesApp._process_messages_loop` wrapper that awaits the inherited
loop and drains IO in `finally`, before returning to Textual's worker
cancellation and driver teardown. IO's drain first closes playback admission,
then sets the active stop token and awaits playback cleanup through driver
resume and lock release. Repeated cancellation cannot bypass this drain.
Keep the event loop running; do not join an executor thread on the UI loop.
The synchronous `shutdown_services` and `on_unmount` paths are too late to
own this barrier. A blocked `next` delays graceful app exit until it returns.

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
Verify normal completion, repeated cancellation, and runner exceptions.
Assert driver resume occurs once before cancellation propagates or failure
returns, and no wrapper output follows producer-exit acknowledgement.
Exit a mounted app with a blocked runner; assert admission closes and
driver teardown waits for restoration, resume, and lock release after the
runner is released. Then run real-terminal cancel/play and runner-failure
cycles at both SEA-3 sizes; verify cursor/input restoration and no late ANSI
writes. Record terminal type, OS, timestamps, and measured
exit/restoration times in `stream-effects-verification/tte.md`.

### Tests (3)

These tests use runner barriers and observable terminal writes.

- `test_set_suspended_cancel_waits_for_terminal_restoration` — checks token,
  lock, suspend context, and repeated cancellation.
- `test_set_blocking_timeout_keeps_replacement_busy_until_exit` — prevents
  overlapping terminal writers, including blocked `next`.
- `test_set_suspended_failure_and_shutdown_restore_terminal` — checks normal
  and failure completion, one driver resume, and the mounted app's shutdown
  barrier; its companion PTY procedure verifies real input.

## Implementation order

Use [STE-T2](2026-10-16-streaming-text-effects-plan.md#execution-plan).
Discover existing TTE callers and test filenames before editing signatures.
Run this bounded baseline and final set, adding the proposed lifecycle file
only after creation. Run changed tests individually between passes.

```bash
scripts/run_tests.sh tests/tui/test_tte_runner.py tests/tui/test_tte_banner_race.py tests/tui/test_startup_tte_pipeline.py -q
```

## Verification evidence

Implementation evidence replaces the source-only audit findings below.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SET-1-AC1 | passed | `bc67931a571` plus SET task diff | Linux; Python 3.11.13; mounted Textual and real PTY | See linked commands and procedure | [SET evidence](stream-effects-verification/tte.md): Mounted replacement, stale drain, setup failure; five inline checks pass | Full default suite excluded; arbitrary blocked iterator termination stays outside scope |
| SET-1-AC2 | passed | `bc67931a571` plus SET task diff | Linux; Python 3.11.13; mounted Textual and real PTY | See linked commands and procedure | [SET evidence](stream-effects-verification/tte.md): 100-cycle retention, pacing stop, unmount, and thread baseline pass | Full default suite excluded; arbitrary blocked iterator termination stays outside scope |
| SET-2-AC1 | passed | `bc67931a571` plus SET task diff | Linux; Python 3.11.13; mounted Textual and real PTY | See linked commands and procedure | [SET evidence](stream-effects-verification/tte.md): Cancellation, timeout, shutdown, runner checkpoints, and both real PTY sizes pass | Full default suite excluded; arbitrary blocked iterator termination stays outside scope |

## Rollout and recovery

No durable data changes. Validate inline playback first, then suspended
playback in a terminal that can be closed after a failed restoration.
Stop rollout on late writes or replacement corruption. Revert caller and
runner signature changes together. Do not solve a failed stop by hiding
the widget alone. No code here force-kills a thread.

## Open decisions

None. The user approved the proposed design choices on 2026-10-16,
subject to review fixes. Guaranteed exit of a permanently blocked
third-party iterator remains outside scope and unverified. Graceful shutdown
waits for that iterator; process isolation requires a separate scope.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
SEA-3 records combined live-terminal results without replacing these criteria.
