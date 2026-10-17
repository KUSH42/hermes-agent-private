# TUI — Archive Pre-Turn Capture Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `aa4d718f9fd`
**Concept owners:** `docs/streaming-concept.md`, I-1 "Archive path" and "Stream preview"
**Addresses:** PTC-1, PTC-2; completion plan row P3 ("Preserve startup output before capture"); OHM "Follow-up" startup-output clause
**Test file:** `tests/tui/test_archive_pre_turn_capture.py`
**Estimated tests:** 7
**Parent:** [Archive-only display (spec 6)](spec_archive_only_display.md) lists this spec as its prerequisite.
**Depends on:** the completion plan row 4 prerequisite (pairing/boundaries and ORD archive gates pass), recorded in the parent's "Index and order"; no other spec.

Review log: the parent spec, [AOD](spec_archive_only_display.md), owns the review log for all three files.

---

## Summary

The archive display drops text that the CLI prints before the first user
message. Archive capture starts only when the first user turn begins, and
the display consumer does not render the text that arrives earlier. This
spec starts capture when the archive preflight succeeds. The text before the
first turn then becomes archived `status` entries, which the history window
already renders. The user chose this behavior on 2026-10-15 ("Archive as
status"). This spec also replaces the silent drop in `write_output` with a logged
drop for the period before capture can start.

## Scope and owners

In scope: `TranscriptService.preflight`, a new latch-reset method on `StreamIngress`
(`hermes_cli/tui/services/stream_ingress.py`), and the pre-capture branch of
`IOService.write_output`. The user authorized the 2026-10-17 scope expansion
to `TranscriptService.bind_turn_entry`, response-shell display keys in
`TranscriptWindowController._entry_order`, startup status inheritance in
`ArchiveParser.new_entry`, and the skills-print gate in `cli.py`
`HermesCLI.run()` so AC2 and AC5 can pass.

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

1. Add `StreamIngress.clear_preflight_failure` next to `recover_turn`
   (`stream_ingress.py:766`). A failed preflight runs `_writer_failed`
   (`transcript.py:596-601`), which calls `ingress.fail('storage')`. That call
   sets `failure` and `accepting = False`, and sets `transcript._capture_gap`.
   No capture and no queued item exist then, and `writer` is `None`, so
   `_record_gap` returns without recording a gap (`stream_ingress.py:743-744`) and
   `recover_turn` would raise (`stream_ingress.py:769-771`). The admission
   worker can hold `inflight` above zero for a moment while it tries
   `_record_gap` (`stream_ingress.py:633-646`). The new method does nothing if
   `failure is None`. Otherwise it waits on `self.condition` until `pending`
   and `inflight` are zero, for at most `policy.shutdown_drain_ms / 1000`
   seconds, and on timeout raises `StreamDeliveryError`. After the wait it
   sets, under the condition, `failure = None`, `gap_recorded = False`,
   `gap_receipt = None`, and `accepting = not self.stopping`, and sets
   `transcript._capture_gap = False`. At a first-launch preflight the method
   does nothing.

2. In `preflight` (`transcript.py:549-577`), make these two changes:
   - As the first statement inside the `try`, before `self.store` and
     `self.writer` are assigned, call `ingress.clear_preflight_failure()` on
     `getattr(self.app, '_stream_ingress', None)` when it is not `None`. The
     latch is then clear before a writer exists, so `_record_gap` cannot
     write a gap entry between the clear and the capture start. If the call
     raises `StreamDeliveryError`, the existing `except Exception` block logs
     it, runs `_writer_failed()` (which latches again), and returns False.
     `writer` stays `None`, so the next Retry runs `preflight` again.
   - After `self.failed = False` (line 570) and before
     `self._post(self.activate_reader)` (line 571), set
     `capture_started = True` under `self._lock`.

   `preflight` runs on the startup worker before `_startup_fn`
   (`app.py:1344-1347`), so capture is active before the first startup line.
   `retry` calls `preflight` when no writer exists (`transcript.py:689-692`),
   so a successful retry also starts capture and posts `activate_reader`.
   `retry` does not change.

   The change does not call `bind_turn`. `StreamIngress.event` gives an event
   the identity that `bind_reader` stored for the calling thread
   (`stream_ingress.py:237-239`). A binding made on the startup worker would
   keep `turn_id=None` for that thread after `begin_turn` assigns a turn, and
   `_current` (`stream_ingress.py:478`) would then drop its events as stale.
   Without a binding, `event` uses the live `_identity()`, which is
   `turn_id=None` before the first turn and the new turn after it.
   `turn_id` stays `None` before the first turn, so `write_assistant` reserves
   a `status` entry (`transcript.py:1088`). If PTC-1-AC2 fails because an
   unset `turn_binding` rejects the event, stop and amend this spec; do not
   add the bind without a decision.

3. Keep pre-turn `status` entries independent of response shells. In
   `bind_turn_entry`, return when the entry has no turn and its kind is
   `status`, before selecting a response widget. The parser's
   `projection_kind` does not make a startup entry belong to a later turn.
   Otherwise `refresh_bindings` adds the startup entry to the first response
   shell and its earlier display key moves that shell above the user entry.
   `docs/reference_output_panel_mount_order.md` "Dynamic mount order" owns
   the user-before-response contract.

4. In `TranscriptWindowController._entry_order`, exclude `user` descriptors
   when choosing the key for a shell with a non-None `_history_turn_id`.
   Keep user entries in the response shell's tracking map: unload checks
   depend on that membership. `UserMessagePanel` keeps its user entry key.
   Verify the existing `TestTurnShellOwnership` tracking tests unchanged.

5. In `ArchiveParser.new_entry`, retain `status` as the durable kind for
   later entries when the initial entry is `status`. Keep the requested
   grammar kind in `projection_kind`, so formatting still follows the parser.
   Verify with
   `test_startup_paragraphs_stay_status_so_first_response_follows_user`.

6. In `HermesCLI.run()`, add `not _will_use_textual` to the pre-runtime
   skills-print condition. `_tui_startup_display()` then prints and marks
   the line after preflight. The prompt-toolkit path retains its print.

7. Do not change `begin_turn`. Its assignment at line 1063 is redundant after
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
  same producer thread that wrote the startup line. The test uses one
  single-worker `ThreadPoolExecutor` for both writes, because `produce` runs
  each call through `asyncio.to_thread`, which does not keep one thread. Result:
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
  later `write_output` line is archived as `status` and shown in the history
  window, the ingress `failure` is `None`, and `accepting` is True.
  Failure: capture stays off, or the line raises `StreamDeliveryError` in
  the producer, after a successful retry. Verification:
  `test_ptc_1_retry_after_failed_preflight_starts_capture`, headless.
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
- **PTC-1-AC6.** Precondition: AC4 state after the failed startup
  preflight. The test then wraps `clear_preflight_failure` once: the first
  call raises `StreamDeliveryError`, and later calls run the real method.
  Action: press Retry twice. Result: after the first Retry,
  `capture_started` is False, `writer` is `None`, and the log holds one new
  ERROR "Archive startup preflight failed" record; after the second Retry,
  `capture_started` is True and a later `write_output` line is archived and
  shown. Failure: any Result item is false. Verification:
  `test_ptc_1_busy_ingress_latch_fails_preflight_and_second_retry_starts_capture`,
  headless.

### Tests (6)

- `test_ptc_1_startup_line_before_first_turn_is_archived_and_visible` —
  asserts AC1. Why: startup and early command output is lost without it.
- `test_ptc_1_first_user_turn_follows_startup_status_entry` — asserts the
  AC2 store order and screen order. Why: archive entries must keep admission
  order, or startup lines move below the answer.
- `test_ptc_1_startup_lines_survive_cold_reload` — asserts AC3. Why: the
  user accepted archived startup lines; reload must show them.
- `test_ptc_1_busy_ingress_latch_fails_preflight_and_second_retry_starts_capture` —
  asserts AC6. Why: a busy latch must neither hang the startup worker nor
  strand capture off with no retry path.
- `test_ptc_1_retry_after_failed_preflight_starts_capture` — asserts AC4,
  including the cleared ingress latch. Why: Retry is the only recovery path
  after a failed preflight (OHM Summary), and a stale latch rejects the
  next line.

- `test_startup_paragraphs_stay_status_so_first_response_follows_user` —
  keeps parser-created startup paragraphs as `status` and verifies screen
  order after the first response. Why: startup paragraph splitting must not
  make the response shell inherit an earlier display key.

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
| PTC-T1 | PTC-1-AC1..AC4, AC6, PTC-2-AC1 | None | Add the six tests; confirm that each fails at `aa4d718f9fd`. | complete | `scripts/run_tests.sh tests/tui/test_archive_pre_turn_capture.py`; expected: 6 failures before the fix. | Six expected failures at the current revision: `ptc-verification/red.log`; focused order failure: `ptc-verification/red-order.log`. |
| PTC-T2 | PTC-1-AC1..AC4, AC6 | PTC-T1 | PTC-1 steps 1-2, including `StreamIngress.clear_preflight_failure`. | complete | Same file; the five PTC-1 tests pass. | Original five PTC-1 tests pass; `ptc-verification/results.json`, verified-focused run. |
| PTC-T3 | PTC-2-AC1 | PTC-T2 | PTC-2 insertion. | complete | Same file; all seven tests pass. | PTC-2 test passes; `ptc-verification/results.json`. |
| PTC-T2a | PTC-1-AC2, AC5 | PTC-T2 | Apply the user-authorized status-binding, parser status inheritance, and CLI skills-print fixes. | complete | Focused AC2 check and AC5 live check pass. | Authorized 2026-10-17; 11 focused cases and the final live check pass. Earlier failing attempts are retained in the evidence summary. |
| PTC-T4 | Regression | PTC-T3 | No code change. | complete | Baseline and final runs of `test_transcript_rollout.py`, `test_transcript_panel_integration.py`, `test_transcript_capture.py`, `test_transcript_window.py`, `test_stream_ingress.py`, `test_io_service.py`, `test_output_history_single_mode.py`, `test_invariants.py`; no new failures against the baseline. | Baseline: 411 passed. First final: 416 passed, one AC2 failure fixed afterward. User declines a third set run; final ownership edits have 11 focused passes. Broad comparison after those edits is unverified. |
| PTC-T5 | PTC-1-AC5 | PTC-T4 | Live-check script and evidence under `specs/ptc-verification/`. | complete | Real PTY run as stated in AC5. | `ptc-verification/live-result.json`: passed; startup, first-turn, and resume captures retained. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| PTC-1-AC1 | passed | `a553b9a55bb` + source hashes in `ptc-verification/results.json` | Linux; Python 3.11.13; Textual headless 120x40 | `scripts/run_tests.sh` with seven PTC tests and four ownership regression cases | `ptc-verification/results.json`, `verified-focused`: 11 passed, no skips. | Third scoped regression-set run declined by user; broad comparison after PTC-T2a is unverified. |
| PTC-1-AC2 | passed | `a553b9a55bb` + source hashes in `ptc-verification/results.json` | Linux; Python 3.11.13; Textual headless 120x40 | `scripts/run_tests.sh` with seven PTC tests and four ownership regression cases | `ptc-verification/results.json`, `verified-focused`: 11 passed, no skips. | Third scoped regression-set run declined by user; broad comparison after PTC-T2a is unverified. |
| PTC-1-AC3 | passed | `a553b9a55bb` + source hashes in `ptc-verification/results.json` | Linux; Python 3.11.13; Textual headless 120x40 | `scripts/run_tests.sh` with seven PTC tests and four ownership regression cases | `ptc-verification/results.json`, `verified-focused`: 11 passed, no skips. | Third scoped regression-set run declined by user; broad comparison after PTC-T2a is unverified. |
| PTC-1-AC4 | passed | `a553b9a55bb` + source hashes in `ptc-verification/results.json` | Linux; Python 3.11.13; Textual headless 120x40 | `scripts/run_tests.sh` with seven PTC tests and four ownership regression cases | `ptc-verification/results.json`, `verified-focused`: 11 passed, no skips. | Third scoped regression-set run declined by user; broad comparison after PTC-T2a is unverified. |
| PTC-1-AC5 | passed | `a553b9a55bb` + source hashes in `ptc-verification/results.json` | Linux; Python 3.11.13; tmux 120x40, xterm-256color | `venv/bin/python specs/ptc-verification/live_check.py` | `ptc-verification/live-result.json` and `.term` captures; all live checks pass. | Third scoped regression-set run declined by user; broad comparison after PTC-T2a is unverified. |
| PTC-1-AC6 | passed | `a553b9a55bb` + source hashes in `ptc-verification/results.json` | Linux; Python 3.11.13; Textual headless 120x40 | `scripts/run_tests.sh` with seven PTC tests and four ownership regression cases | `ptc-verification/results.json`, `verified-focused`: 11 passed, no skips. | Third scoped regression-set run declined by user; broad comparison after PTC-T2a is unverified. |
| PTC-2-AC1 | passed | `a553b9a55bb` + source hashes in `ptc-verification/results.json` | Linux; Python 3.11.13; Textual headless 120x40 | `scripts/run_tests.sh` with seven PTC tests and four ownership regression cases | `ptc-verification/results.json`, `verified-focused`: 11 passed, no skips. | Third scoped regression-set run declined by user; broad comparison after PTC-T2a is unverified. |

## Rollout and recovery

Durable data changes: each launch writes `status` entries to the session
archive. The entries use the existing archive format; no schema or format
version changes. Rollback: revert the PTC commit. Entries that earlier
launches wrote stay in the archive and keep rendering, because `status` is an
existing entry kind (`transcript/policy.py:16`). No migration runs.

## Open decisions

The user chose the archive-as-status behavior on 2026-10-15.

Implementation findings resolved on 2026-10-17:

- Pre-turn status binding and response-shell user keys reversed screen order.
  Startup status stays independent. Response tracking retains user entries
  for unloading, while display keys use response entries. The 11-case
  focused run and final live check pass.
- `HermesCLI.run()` marked the skill line shown before Textual started.
  The Textual startup worker now owns that print. The final live check
  shows the line before a user message and twice after resume.
- Parser-created startup paragraphs became `prose`. They now inherit
  `status`; the regression passes.
- The initial live harness captured while streaming. The final harness
  waits for idle and records a read-only widget snapshot before assertions.

The user authorized these changes on 2026-10-17. No open behavior decision
remains. The user declined a third scoped regression-set run and selected
focused verification only. The initial baseline has 411 passes; the first
final run has 416 passes and the AC2 failure fixed afterward. That broad
comparison predates PTC-T2a. Two CLI failures match their separate baseline.
`ptc-verification/results.json` owns counts, test IDs, source hashes, and
existing pass-only exception handler locations. No existing handler changed.
Runtime logs stay local; the result summary and terminal captures are tracked.

Skill hygiene: the canonical TUI skill records the new APIs and test facts;
`agents-links check` passes. Memory updates are skipped because code and
this evidence record contain the durable facts. Nothing is pushed.

---

## Change control

Follows the "Change control" section of `docs/spec-template.md`.

---

## Test file layout

```python
# tests/tui/test_archive_pre_turn_capture.py
# Fixtures: make_app and ready from tests.tui.test_transcript_rollout;
# make_store from tests.tui.test_transcript_store; settle and produce from
# tests.tui.test_transcript_panel_integration.

# Seven top-level async tests: six PTC-1 checks and one PTC-2 check.
# The original seven runtime criteria include the separate live check.
```
