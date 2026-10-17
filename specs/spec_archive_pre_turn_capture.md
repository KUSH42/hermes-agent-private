# TUI — Archive Pre-Turn Capture Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `aa4d718f9fd`
**Concept owners:** `docs/streaming-concept.md`, I-1 "Archive path" and "Stream preview"
**Addresses:** PTC-1, PTC-2; completion plan row P3 ("Preserve startup output before capture"); OHM "Follow-up" startup-output clause
**Test file:** `tests/tui/test_archive_pre_turn_capture.py`
**Estimated tests:** 5
**Parent:** [Archive-only display (spec 6)](spec_archive_only_display.md) lists this spec as its prerequisite.
**Depends on:** the completion plan row 4 prerequisite (pairing/boundaries and ORD archive gates pass), recorded in the parent's "Dependencies"; no other spec.

Review log: pass 1 (2026-10-17): 3 HIGH, 8 MEDIUM, 6 LOW, all applied. Pass 2 (2026-10-17): 3 HIGH, 10 MEDIUM, 8 LOW, all applied; findings centre on tests that use `IOService` with mock apps (ATM-3 added) and on PTC-1 latch handling. Pass 3 pending.

---

## Summary

The archive display drops text that the CLI prints before the first user
message. Archive capture starts only when the first user turn begins, and
the display consumer does not render the text that arrives earlier. This
spec starts capture when the archive preflight succeeds. The text before the
first turn then becomes archived `status` entries, which the history window
already renders. The user chose this behavior on 2026-10-15 ("Archive as
status"). This spec also replaces the remaining silent drop with a logged
drop for the period before capture can start.

## Scope and owners

In scope: `TranscriptService.preflight`, a new capture-start method on
`TranscriptService`, a new latch-reset method on `StreamIngress`
(`hermes_cli/tui/services/stream_ingress.py`), and the pre-capture branch of
`IOService.write_output`.

Out of scope: the startup banner, which `StartupBannerWidget` displays, and
the resume recap, which `SessionsService.show_session_recap` mounts
(`cli.py:7330`). Neither uses `write_output`. Session transitions and the
deletion of the non-archive display path are also out of scope; the parent
spec owns that deletion.

Shared definitions: `docs/streaming-concept.md` I-1 "Archive path" owns the
rule that `ArchiveParser` renders archived prose and adds no prose-log writer.
This spec adds no prose-log writer. No concept owns the order between a
`status` entry and a later `user` entry. PTC-1-AC2 defines it: entries appear
in admission order. No concept amendment is required.

User decision (2026-10-15): every launch adds its startup lines to the
session archive. A resumed session shows the startup lines of earlier
launches in its history. This side effect is accepted.

---

## PTC-1 — Archive output written before the first user turn

### Problem

`TranscriptService.capture_started` becomes True only in `begin_turn`
(`hermes_cli/tui/services/transcript.py:1063`). `begin_turn` runs only from
`echo_user` (`transcript.py:1224-1225`), which `HermesApp.echo_user_message`
calls (`hermes_cli/tui/app.py:1632`). Until then, `IOService.write_output`
(`hermes_cli/tui/services/io.py:235-290`) sends text to `_output_queue`
through `_put_or_drop`. The consumer reads that queue
(`io.py:85-88`), but on the archive path it only calls
`controller.schedule()` (`io.py:158-161`). The text reaches no widget.

Affected producers: `_cprint` (`cli.py:2057-2081`) sends every TUI console
line to `app.io.write_output`. `_tui_startup_display` (`cli.py:7395-7423`)
prints the "Activated skills:" line and a blank line through `ChatConsole`.
Slash-command console output before the first user message uses the same
route.

Evidence (scratch probe, headless Pilot, 120x40, revision `aa4d718f9fd`,
not a real terminal; the probe file is not retained, and PTC-T1 reproduces
the defect with the named tests): after archive preflight is ready, with `enabled True`,
`capture_started False`, and an ingress present, `write_output("PROBE-PRECAPTURE-LINE\n")`
and `flush_output()` leave the text off the screen, out of every panel
buffer, and out of the queue. The same probe on `make_non_archive_app()`
shows the text on the screen. A real terminal check of this defect was not
run.

### Fix

1. Add this method to `TranscriptService`, next to `begin_turn`:

   ```python
   def _start_capture(self) -> bool:
       """PTC-1: archive output written before the first user turn as status entries."""
       ingress = getattr(self.app, '_stream_ingress', None)
       if ingress is not None:
           try:
               ingress.clear_preflight_failure()
           except StreamDeliveryError:
               _log.warning("Archive capture start deferred: ingress is busy", exc_info=True)
               return False
       with self._lock:
           self.capture_started = True
       return True
   ```

   `_start_capture` does not call `bind_turn`. `StreamIngress.event` gives an
   event the identity that `bind_reader` stored for the calling thread
   (`stream_ingress.py:237-239`). A binding made on the startup worker
   would keep `turn_id=None` for that thread after `begin_turn` assigns a
   turn, and `_current` (`stream_ingress.py:478`) would then drop its events
   as stale. Without a binding, `event` uses the live `_identity()`, which
   is `turn_id=None` before the first turn and the new turn after it.
   `turn_id` stays `None` before the first turn, so `write_assistant` reserves
   a `status` entry (`transcript.py:1088`). If PTC-1-AC1 fails because an
   unset `turn_binding` rejects the event, stop and amend this spec; do not
   add the bind without a decision.

   Add `StreamIngress.clear_preflight_failure` next to `recover_turn`
   (`stream_ingress.py:766`). A failed preflight runs `_writer_failed`
   (`transcript.py:596-601`), which calls `ingress.fail('storage')`. That call
   sets `failure` and `accepting = False` and sets `transcript._capture_gap`.
   No capture and no queued item exist at that point, so no gap can be
   recorded, and `recover_turn` would raise (`stream_ingress.py:770`). The
   admission worker can hold `inflight` above zero for a moment while it tries
   `_record_gap` (`stream_ingress.py:633-646`). The new method does nothing if
   `failure is None`. Otherwise it waits on `self.condition` until `pending`
   and `inflight` are zero, for at most `policy.shutdown_drain_ms / 1000`
   seconds. On timeout it raises `StreamDeliveryError`. After the wait it
   sets, under the condition, `failure = None`, `gap_recorded = False`,
   `gap_receipt = None`, and `accepting = not self.stopping`, and sets
   `transcript._capture_gap = False`. At a first-launch preflight the method
   does nothing. The method runs before `_start_capture` takes `self._lock`,
   so the wait never holds the service lock.

2. In `preflight` (`transcript.py:549-577`), call `self._start_capture()`
   after `self.failed = False` (line 570) and before
   `self._post(self.activate_reader)` (line 571), and `return True` only if
   it returns True. If it returns False, `preflight` returns False without
   calling `_writer_failed` again; `ready` stays True and the writer stays
   open. `preflight` runs on the startup worker before `_startup_fn`
   (`app.py:1344-1347`), so capture is active before the first startup
   line. `retry` calls `preflight` when no writer exists
   (`transcript.py:689-692`), so a successful retry also starts capture.
   Change `retry` so that, when a writer exists and `capture_started` is
   False, it runs `await asyncio.to_thread(self._start_capture)` and sets
   `_transition = None` on True, instead of `self.writer.retry()`. A busy
   latch therefore stays retryable.

3. Do not change `begin_turn`. Its assignment at line 1063 is redundant after
   a successful preflight, and `flush_assistant` at line 1058 seals the open `status`
   source before the user entry.

### Behavior table

| Output | Condition | Before | After |
| --- | --- | --- | --- |
| `_cprint` text | Preflight succeeded; no user message yet | Dropped without a log | Archived as a `status` entry and shown in the history window |
| `_cprint` text | Inside a user turn | Archived as `prose` | Unchanged |
| `_cprint` text | Preflight not finished or failed | Dropped without a log | PTC-2 |
| Startup banner | Startup | `StartupBannerWidget` | Unchanged |
| Resume recap | `--resume` | `show_session_recap` widget | Unchanged; earlier launches' `status` entries also appear in history |

### Acceptance criteria

- **PTC-1-AC1.** Precondition: archive app on a synthetic store, preflight
  ready, no user message. Action: a producer thread calls
  `app.write_output("Synthetic startup line\n")`, then `flush_output()`.
  Result: `capture_started` is True after preflight; the store holds one
  `status` entry whose source contains the line; the screen shows the line.
  Failure: the line is absent from the store or the screen. Verification:
  `test_ptc_1_startup_line_before_first_turn_is_archived_and_visible`,
  headless; evidence in this spec's evidence table.
- **PTC-1-AC2.** Precondition: AC1 state. Action: send a user message
  through `echo_user_message`, then write `"Synthetic answer\n"` from the
  same producer thread that wrote the startup line. Result:
  the store order is `status`, `user`, `prose`, and the answer is not
  dropped as stale; the screen shows the startup line above the user message
  and the answer below it. Failure: any other
  order. Verification:
  `test_ptc_1_first_user_turn_follows_startup_status_entry`, headless.
- **PTC-1-AC3.** Precondition: AC2 state committed. Action: close the app;
  start a new app on the same database and session. Result: the history
  window shows the startup line. Failure: the line is absent. Verification:
  `test_ptc_1_startup_lines_survive_cold_reload`, headless.
- **PTC-1-AC4.** Precondition: `preflight_output_history` raises once, then
  returns the store. Action: start the app, then press Retry on
  `StorageFailure`. Result: after retry, `capture_started` is True and a
  later `write_output` line is archived as `status`, the ingress `failure` is
  `None`, and `accepting` is True. Failure: capture stays off, or the line
  raises `StreamDeliveryError` in the producer, after a successful retry. Verification:
  `test_ptc_1_retry_after_failed_preflight_starts_capture`, headless.
- **PTC-1-AC6.** Precondition: AC4 state, but `clear_preflight_failure` raises
  `StreamDeliveryError` once (stub `pending` non-zero past the timeout).
  Action: press Retry twice. Result: after the first Retry,
  `capture_started` is False, `ready` is True, and one WARNING "Archive
  capture start deferred" is logged; after the second Retry,
  `capture_started` is True. Failure: capture stays off after the second
  Retry, or the first Retry re-runs `preflight`. Verification:
  `test_ptc_1_busy_ingress_latch_defers_capture_and_second_retry_starts_it`,
  headless.
- **PTC-1-AC5.** Precondition: the real `venv/bin/hermes` entry point in
  tmux, `TERM=xterm-256color`, 120x40, Linux, a temporary `HERMES_HOME`, a
  synthetic provider, and `--skills <synthetic skill>`. Action: start;
  wait for the configured model footer with no connecting indicator;
  capture; send one message; capture; quit; restart with `--resume`;
  capture. Result: the "Activated skills:" line is visible before the first
  message, stays above the user message, and is visible after the resume.
  No capture shows raw escape sequences. The log has no "Output dropped
  before archive capture started" line. Failure: any of these is false.
  Verification: a live-check script under `specs/ptc-verification/`,
  modeled on `specs/order-3-verification/live_check.py`; captures and the
  log excerpt stored there.

### Tests (5)

- `test_ptc_1_startup_line_before_first_turn_is_archived_and_visible` —
  asserts AC1. Why: startup and early command output is lost without it.
- `test_ptc_1_first_user_turn_follows_startup_status_entry` — asserts the
  AC2 store order and screen order. Why: archive entries must keep admission
  order, or startup lines move below the answer.
- `test_ptc_1_startup_lines_survive_cold_reload` — asserts AC3. Why: the
  user accepted archived startup lines; reload must show them.
- `test_ptc_1_busy_ingress_latch_defers_capture_and_second_retry_starts_it` —
  asserts AC6. Why: a busy latch must neither hang the startup worker nor
  strand capture off with no retry path.
- `test_ptc_1_retry_after_failed_preflight_starts_capture` — asserts AC4,
  including the cleared ingress latch. Why: Retry is the only recovery path
  after a failed preflight (OHM Summary), and a stale latch rejects the
  next line.

---

## PTC-2 — Log output that arrives before capture can start

### Problem

Before preflight succeeds, or after it fails, `write_output` still enqueues
text through `_put_or_drop` (`io.py:258-290`). The archive consumer discards
it (`io.py:158-161`) without a log. The `StorageFailure` widget and Retry
action own recovery for a failed preflight (OHM Summary), but the discarded
bytes leave no record.

### Fix

In `IOService.write_output`, after the capture branch that ends at line
256 and before `_submitted_at = time.monotonic()` (line 258), insert:

```python
        if ingress is not None and transcript is not None and transcript.enabled is True:
            # PTC-2: no display path exists before archive capture; StorageFailure owns recovery.
            _log.warning("Output dropped before archive capture started: %d bytes",
                         len(text.encode("utf-8", errors="replace")))
            return
```

The `_put_or_drop` path stays only for hosts without an ingress. The silent
return at `io.py:238` (`_event_loop is None`) is out of scope. The parent
spec's AOD-1 removes the `enabled is True` term with every other `enabled`
read.

### Acceptance criteria

- **PTC-2-AC1.** Precondition: archive app whose `preflight_output_history`
  raises. Action: a producer thread calls `app.write_output("x\n")`.
  Result: one WARNING record "Output dropped before archive capture
  started: 2 bytes"; `_output_queue.qsize()` is 0. Failure: no record, or
  the text is queued. Verification:
  `test_ptc_2_output_before_capture_logs_warning_and_is_not_queued`,
  headless.

### Tests (1)

- `test_ptc_2_output_before_capture_logs_warning_and_is_not_queued` —
  asserts AC1. Why: the project bans silent loss of user-visible output.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| PTC-T1 | PTC-1-AC1..AC4, AC6, PTC-2-AC1 | None | Add the six tests; confirm that each fails at `aa4d718f9fd`. | pending | `scripts/run_tests.sh tests/tui/test_archive_pre_turn_capture.py`; expected: 6 failures before the fix. | Not run. |
| PTC-T2 | PTC-1-AC1..AC4, AC6 | PTC-T1 | PTC-1 steps 1-2, including `StreamIngress.clear_preflight_failure` and the `retry` change. | pending | Same file; the five PTC-1 tests pass. | Not run. |
| PTC-T3 | PTC-2-AC1 | PTC-T2 | PTC-2 insertion. | pending | Same file; all six tests pass. | Not run. |
| PTC-T4 | Regression | PTC-T3 | No code change. | pending | Baseline and final runs of `test_transcript_rollout.py`, `test_transcript_panel_integration.py`, `test_transcript_capture.py`, `test_transcript_window.py`, `test_stream_ingress.py`, `test_io_service.py`, `test_output_history_single_mode.py`, `test_invariants.py`; no new failures against the baseline. | Not run. |
| PTC-T5 | PTC-1-AC5 | PTC-T4 | Live-check script and evidence under `specs/ptc-verification/`. | pending | Real PTY run as stated in AC5. | Not run. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| PTC-1-AC1 | unverified | Not run | Not recorded | PTC-T2 | No evidence yet. | Run PTC-T2. |
| PTC-1-AC2 | unverified | Not run | Not recorded | PTC-T2 | No evidence yet. | Run PTC-T2. |
| PTC-1-AC3 | unverified | Not run | Not recorded | PTC-T2 | No evidence yet. | Run PTC-T2. |
| PTC-1-AC4 | unverified | Not run | Not recorded | PTC-T2 | No evidence yet. | Run PTC-T2. |
| PTC-1-AC5 | unverified | Not run | Not recorded | PTC-T5 | No evidence yet. | Run PTC-T5. |
| PTC-1-AC6 | unverified | Not run | Not recorded | PTC-T2 | No evidence yet. | Run PTC-T2. |
| PTC-2-AC1 | unverified | Not run | Not recorded | PTC-T3 | No evidence yet. | Run PTC-T3. |

## Rollout and recovery

Durable data changes: each launch writes `status` entries to the session
archive. The entries use the existing archive format; no schema or format
version changes. Rollback: revert the PTC commit. Entries that earlier
launches wrote stay in the archive and keep rendering, because `status` is an
existing entry kind (`transcript/policy.py:16`). No migration runs.

## Open decisions

None. The user chose the archive-as-status behavior on 2026-10-15.

---

## Change control

If an `APPROVED` or `IMPLEMENTED` version of this spec changes required
behavior, set `Status` back to `DRAFT`, name the changed issue IDs, and mark
their evidence unverified. Editorial fixes keep approval and evidence.

---

## Test file layout

```python
# tests/tui/test_archive_pre_turn_capture.py
# Fixtures: make_app and ready from tests.tui.test_transcript_rollout;
# make_store from tests.tui.test_transcript_store; settle and produce from
# tests.tui.test_transcript_panel_integration.

class TestPreTurnCapture: ...     # PTC-1, 5 tests
class TestPreCaptureDrop: ...     # PTC-2, 1 test
# Total: 6 tests
```
