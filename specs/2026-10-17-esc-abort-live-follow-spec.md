# Output Pane — Esc Abort Keeps Live Follow Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `14aa2214873` for the Problem section and the writer table; `09f6dcce9d2` for Step 2, Step 3 and the criteria (symbols); harness and probe citations are symbols at `18acc35e297`. **Step 1 runs:** `14aa2214873` plus changes that were not committed then and are not reproducible; cite symbols, not line numbers.
**Concept owners:** no concept clause. `docs/project_output_pane_spec.md` is a redirect to `docs/reference_output_panel_mount_order.md`, which owns mount order and has no follow-state clause. Follow-state rules are in [output-pane scroll-lock spec](2026-10-10-output-pane-scroll-lock-spec.md) SL-1 behavior table, rows "User scroll: pane position does not change" and "History restoration", and the two "Explicit history page load" rows (added by this spec, user decision 2026-10-18). That spec (header date 2026-10-10) is APPROVED (2026-10-19) and SRJ-1 amends it; EAF-1-T3 depends on that approval, because rows 4 and 5 cite SL-1 rows.
**Addresses:** STE-T8 finding 5 ([live-terminal.md](stream-effects-verification/live-terminal.md#findings-outside-the-effect-pipeline))
**Test file:** `tests/tui/test_esc_abort_live_follow.py`
**Estimated tests:** 6 (three parameterized: two explicit paths, two direction kinds, three cleanup sites)

---

## Summary

In 1 of 7 STE-T8 smoke runs (on `ce5e94a5540`; 7 of 32 in Step 1, a lower bound because a flip that clears before the 1.5 s read is invisible), `OutputPanel.scroll_state` went from
`pinned` to `anchored` after the Esc abort. That Esc is the cause is unconfirmed until
EAF-1-T1(b). The next turn then streamed below the
viewport ("↓ 678 new" at 44 s). The SL-1 table sets `ANCHORED` on upward user movement. It
preserves state when the pane does not move, on history restoration, and on typing or
submission. An Esc abort is not upward user movement, so the state must stay `PINNED` whatever the cause of the flip. EAF-1 behavior-table row 4 (explicit click and button loads) is outside this rule; the SL-1 row "Explicit history page load", from `PINNED`, owns it. Step 1
found that a scroll direction queued before the rejoin is replayed after it. Step 2 drops that
stale direction. Step 3 fixes an app exit that the EAFB-3 forced sequence exposed: a cancel
during a widget removal stops the app.

## Scope and owners

In scope: the Esc interrupt path (`hermes_cli/tui/services/keys.py:335-358`, which calls
`agent.interrupt()`, `OutputPanel.flush_live()`, and writes "⚡ Interrupting..."), and every
writer of `ScrollState.ANCHORED` at `14aa2214873`, each either fixed or ruled out in the writer table.
The later SL-T5 writer in `TranscriptService.return_to_live` (SL-1 row "Explicit live return (End), failed") runs only
after End, not on the Esc path.

The other `agent.interrupt()` calls (`keys.py:262`, `:694`) are out of scope; the Esc path
(`keys.py:337`) is the only one the live harness exercises (`abort()` in `live_terminal_matrix.py` sends Esc through tmux).

Out of scope: browse mode, browse-driven `JUMPED` transitions, and the Space pause command,
except as candidate writers to rule out. In scope: a replayed `("sequence", n)` tuple on a
`PINNED` pane, which would call `seek` and write `JUMPED` (Step 2 drops it).

The SL-1 table owns the required behavior. EAF-1-T2 found one exception, the explicit click and
button page loads of row 4. SL-1 owns that rule as its two "Explicit history page load" rows ("Amended
by" entry, 2026-10-18), and this spec only cites it.

---

## EAF-1 — Esc abort at the live edge must keep `PINNED`

### Problem

Observed: 80×24, `hermes` skin, normal motion, control run of the `nier` pair. `scroll_state` was
`pinned` immediately before Esc and `anchored` 1.5 s after it, 24 s after the wheel rejoin. Cause
not established.

Writers of `ANCHORED` at `14aa2214873` (source search `grep -rnE "ScrollState.ANCHORED|scroll_state = |\(\"anchored\"\)|\"anchored\"" hermes_cli/tui cli.py`; no other writer found):

| Writer | Location | Condition | Disposition |
|---|---|---|---|
| `_user_scrolled_up` setter | `widgets/output_panel.py:128-140` | Writes `ANCHORED` when set to `True`. A search of `hermes_cli/tui` and `cli.py` finds no caller that sets `True` | Ruled out: no caller |
| `action_pause_scroll` | `widgets/output_panel.py:146-157` | Space while streaming and `PINNED` | Ruled out: not on the Esc path |
| `watch_scroll_y` | `widgets/output_panel.py:251,256` | `_user_scroll_token` set, not a layout clamp, `scroll_y` changed | Ruled out: needs user movement |
| `TranscriptWindowController.load_page` | `transcript/window.py:1359` | Any page load while `PINNED`. The Step 1 stacks name this write | Writer kept for row 4; the fix target is its caller `_scroll_navigation` (Step 2) |
| `TranscriptWindowController.scroll_to_locator` | `transcript/window.py:1459` | Scrollbar range navigation. Writes `anchored` with no guard; a future caller on a `PINNED` pane would flip it | Ruled out: no caller in `hermes_cli` at `14aa2214873`; no Step 1 stack |
| `TranscriptService` reveal | `services/transcript.py:505,529` | Restores the saved state after a failed archive reveal. Not on the Esc path | Ruled out |

Captured writer (Step 1, 2026-10-18, tree `dev` at `14aa2214873` plus uncommitted changes): 7 of
32 live Esc aborts at 80×24 ended `anchored` at the harness read (`live_terminal_matrix.py
--pairs 6` and `--pairs 10`; run directories `~/.hermes/ste-t8-verification/eaf1` and `eaf1b`,
about 1.2 GB, not in the repo; per-run abort states in
`stream-effects-verification/eaf1-evidence/abort-scroll-state.json`). Six of the seven stacks were
inspected (two in `eaf1`, four in `eaf1b`); all name one writer: `TranscriptWindowController.load_page`
(`transcript/window.py:1359` at `14aa2214873`), called from
`TranscriptWindowController._scroll_navigation`. No `scroll_y` change precedes it in the 23 s checked before Esc (the 24 s rejoin-to-Esc interval minus a 1 s margin).
The state returns to `pinned` about 0.8 s after the flip (probe timestamps; the flip came at least 0.7 s after Esc, because the 1.5 s read saw `anchored`). The harness reads the state 1.5 s after Esc and then calls `rejoin()` (a wheel-down; in the pair 1 effect run it took 0.46 s from its call to its return), so the harness rejoin is the likely restoring writer and the flip would persist until user action. EAF-1-T4 records the restoring writer of any flip (EAF-1-T1(c)). If T4 records no flip, this
hypothesis stays unverified.

The caller is `_scroll_navigation` (EAF-1-T1 interim report). In the T1 flip run no writer
restored `pinned`; the harness rejoin restores it only when the wheel succeeds.

Ruled out for non-animated input only: a stale `_user_scroll_token`. A non-animated `_scroll_by_user` clears the
token after the next refresh (Textual 8.2.8, `textual/widget.py:2820-2821` calls `on_complete` through
`call_after_refresh`). `_scroll_by_user` defaults to `animate=True`; the animate mode of the wheel and of the harness `rejoin()` is not checked. The `load_page` hook records the token: in the T1 flip run it was not set when `load_page` ran (T1 report, flip run table).

### Fix

Step 1 (diagnosis, no product change): use the STE-T8 probe
(`specs/stream-effects-verification/live_terminal/probe/sitecustomize.py`), whose wrapper on
`OutputPanel.watch_scroll_state` records every state change with the monotonic time and the
Python stack (`traceback.format_stack()`) into the run's sample dump; the harness function
`follow_flips` selects the `pinned` → `anchored` flips.
EAF-1-T1 owns the remaining Step 1 work; its row lists the open items.

Step 2 (fix for the flip). Code citations in Step 2 and Step 3 are symbols at `09f6dcce9d2`.

Mechanism (EAF-1-T1 flip run `pair7/effect`, [interim report](stream-effects-verification/eaf1-evidence/t1-report.md), and the code):
1. During the 14 s wheel-up the pane is `ANCHORED`. `_refill_near_edge` queues `forward`, and
   `_queue_scroll` starts `_scroll_navigation`, which calls `load_page`.
2. That `load_page` waits in `_replace_request` until the window task ends. In the flip run it
   returned only after Esc ended the stream, about 23 s later. Why the task runs that long is not
   measured; the fix does not depend on it.
3. The wheel-down with the token set calls `scroll_changed`, which queues `forward` again.
   `_queue_scroll` stores it in `_scroll_direction` and starts no task, because the first task
   still runs.
4. The rejoin sets `PINNED`.
5. When the first `load_page` returns, the `_scroll_navigation` loop takes the stored direction
   and calls `load_page` on the `PINNED` pane. `load_page` writes `ANCHORED`. No user movement is
   in progress.

This sequence fits facts 1 to 3 below: the direction was queued while `ANCHORED`, and `pinned`
was restored before the replay. Esc only ends the wait in step 2. Any other end of the window
task replays the direction the same way, so the fix does not depend on Esc.

Predicate: a queued direction or sequence target is caused by user movement only when the pane is not `PINNED` at
the moment `_scroll_navigation` takes it. Reason: `scroll_changed` queues a backward target (`"backward"` or a
sequence tuple from `_spacer_target`) only on an upward movement, and a forward target only on a downward movement while `at_live_edge` is false. In both
cases `watch_scroll_y` writes `ANCHORED` in the same call that calls `scroll_changed` (upward
movement, or downward movement off the live edge), and the `_scroll_navigation` task starts after
that call returns. A `PINNED` pane at pickup therefore means that a later rejoin
replaced the intent of the queue. This matches `_refill_near_edge`, which does not load for a
`PINNED` pane.

Required behavior: when `_scroll_navigation` takes a direction (a `"backward"` or `"forward"`
string or a `("sequence", n)` tuple) and the pane is `PINNED`, it drops the direction and calls
neither `load_page` nor `seek_sequence`. The loop then continues with the next stored direction,
if any. Out of scope: a `PINNED` pane whose window is not at the live edge after the drop. In the
T1 flip run `at_live_edge` was true when the direction was taken (T1 report, flip run table), and
no test in this spec covers the other case. The `PINNED` → `ANCHORED` write in `load_page` stays for the explicit paths of
behavior-table row 4 (SL-1 row "Explicit history page load", from `PINNED`).

Facts that the mechanism accounts for:
1. `scroll_changed` returns early when `_follows_reader()` is true.
2. `watch_scroll_y` writes `ANCHORED` on any decrease while the token is set, no layout scroll is
   active and `authored_scroll` is false, in the same call that calls `scroll_changed`.
3. `scroll_changed` queues `"forward"` only when `at_live_edge` is false, and `watch_scroll_y`
   then writes `ANCHORED` (SL-1 downward rows). So a user movement never leaves the pane
   `PINNED` when it queues; `load_page` sees `pinned` only after another writer restores
   `pinned` between the queue and the replay (step 4).

The explicit paths of row 4 call `load_page` directly, not through `_scroll_navigation`, so
Step 2 does not affect them.

Step 3 (fix for the app exit, Decisions item 6). Cause, reproduced outside Hermes with a
scratch Textual 8.2.8 app
([`eaf1-evidence/cancel_remove.py`](stream-effects-verification/eaf1-evidence/cancel_remove.py)): cancelling a task while
it awaits `Widget.remove()` stops the app. `App._prune` returns an `AwaitRemove` that gathers the
removed widgets' own message-pump tasks, and it also runs that awaitable through `call_next` on
the app. The cancel propagates through `gather` into those tasks. The app's own wait then raises
`CancelledError`, and `MessagePump._process_messages` treats it as a normal loop end. The app
exits with `return_code` `None` and no traceback. Scratch result: without the cancel the app runs
on; with the cancel, `app._running` is false. The failed diagnostic run `pair1/failed/control-1` (80×24; its `tui.log` tail is saved as
[`eaf1-evidence/diag3-pair1-control-1-tui-tail.txt`](stream-effects-verification/eaf1-evidence/diag3-pair1-control-1-tui-tail.txt))
shows the same path just before the shutdown line: `_replace_request` cancels
`self.task`, which waits in `reconcile` → `_drop` → `_dispose` → `view.remove()`.

Inference, not measured: in the diagnostic runs, some failed attempts stopped dumping while the
process stayed alive. They likely hit the same cancel after the app wait had already ended, so
only the removed subtree lost its message pumps. The batch B EAFB-3-AC1 row has the failure count.

Required behavior: a window task that `_replace_request`, `seek` or `close` can cancel must not
let the cancel reach a Textual remove. Each awaited remove in `TranscriptWindowController`, with
the cleanup that follows it, runs as one inner coroutine under `asyncio.shield`. The cancelled
task still raises `CancelledError` at that await; the inner coroutine completes. Scratch result
with the shield: the app keeps running and the view is detached. If the remove raises an `Exception`, the
inner coroutine skips the cleanup that follows it, so no reservation is released (except in
`_clean_cold_turns`, below), logs the error
with `_log.error(..., exc_info=_redacted_traceback())` (owner: `services/transcript.py`; the
exception text can hold transcript content), and re-raises. A caller that was not cancelled
receives that exception through the shield and keeps its current handling; for example,
`_retire_pending_locked` logs and stops (`break`), and the item stays for a later retry. The
error is then logged twice. After a cancel, no caller receives it: the item is not retried, and
its reservations stay charged (except in `_clean_cold_turns`). The controller keeps the inner coroutines that are still running
as tasks in the set `_shielded_cleanups`; `_run` awaits that set with
`asyncio.gather(..., return_exceptions=True)` before it calls `reconcile`, so the next window
task never overlaps a disposal. The sites:
- `_dispose`: the remove, then the reservation release and the clear of `view.segments` and
  `view.descriptor`. Reservations are released after the subtree detaches, as the
  `retire_pending` docstring requires.
- `_prepare_turn`, the `not valid()` branch: `shell.remove()`, then `charge.release()`.
- `_prepare_turn`, the `except BaseException` handler: `shell.remove()` when attached, then
  `charge.release()`. The handler skips both when a shielded remove of that shell has already
  started, then re-raises.
- `_clean_cold_turns`: `shell.remove()`, then `charge.release()`. The existing `finally` release
  moves into the inner coroutine and stays a `finally`, so the charge is released once, also
  after a failed remove. Reason: the method pops the turn and its charge before the remove, so no
  later call can release that charge.

Each widget gets at most one `remove()` call, and each reservation one release. When
`_retire_pending_locked` gets `CancelledError` from `_dispose`, it removes the item from its
region (and an empty region from `pending_retirements`) before it re-raises, because the shielded
coroutine finishes the disposal. A later `retire_pending` therefore does not dispose that view again.

### Behavior table

| # | Event | State before | Expected state after |
|---|---|---|---|
| 1 | Esc abort during streaming | `PINNED` | `PINNED` (AC1, AC2, test 1) |
| 2 | Esc abort during streaming | `ANCHORED` | `ANCHORED` (AC5; a guard against over-fixing) |
| 3 | Queued scroll direction (forward, backward or sequence) taken by `_scroll_navigation` while the pane is `PINNED` (Step 2 predicate; row-4 paths excluded) | `PINNED` | `PINNED`; no page load and no seek (AC2, AC3) |
| 4 | Explicit history page load, as SL-1 "History moves" defines it: a `RangeSpacer` click or a `PageControl` button with no locator (distinct from row 3: an explicit user action) | `PINNED` | `ANCHORED` (SL-1 row "Explicit history page load", from `PINNED`; AC6) |
| 5 | History page load from a string direction that `_scroll_navigation` takes after user movement | `ANCHORED` or `JUMPED` | Unchanged (informational: SL-1 "History restoration"; no test in this spec) |
| 6 | Window task cancelled while it awaits a widget remove | any | The app keeps running; the widget is removed (AC4) |

### Acceptance criteria

- **EAF-1-AC1.** Precondition: the EAF-1-T3 fix applied; the EAFB-3 harness and probe of
  [batch B](2026-10-18-eaf1-verification-batch-b-spec.md) (`18acc35e297` or later), with the `eafb_classify.py` revision from the first step of
  EAF-1-T4; real
  `hermes` in tmux, xterm on Xvfb, Linux, 80×24 and 160×48. Action: the four EAFB-3 batch
  commands (batch B, EAFB-3 Fix step 5): the forced sequence, with and without Esc, at each size.
  All four batches run on one Hermes tree: the run records the output of `T` (batch B "Shared
  commands") before and after each batch, under the batch B tree-record rule ("Scope and
  owners"). Result: in each batch, the first 20 counted runs (batch B "Decision table" counting
  rule) have no flip in the AC1 window. `esc_t` is the Esc time, or the time the Esc would be
  sent in a no-Esc run. It is `result["esc_t"]`, written by `abort()` or `sample_no_esc()` in
  `live_terminal_matrix.py` and copied to `follow_window.start`. The AC1 window runs from
  `esc_t` to the end of the second turn: the time of the first batch B "Second turn ended"
  line. The AC1 flips are the `follow_window.flips` records (batch B "Flips") whose `t` is at
  or before that end, compared without rounding. `second_turn_end` is that end minus `esc_t`,
  printed rounded to 2 decimals like the other row times, or `null` when the run has no such
  line. `counted_used_ac1_flip` is the number of counted runs used that have an AC1 flip;
  `$K` prints it. This spec owns both fields. `follow_window` runs on to the idle dump; the
  report lists a later
  flip, but that flip does not fail AC1. Natural runs do not count, because the T1 report saw the precondition in
  about 1 of 20 runs. Fails when `counted_used_ac1_flip` is not 0, or when a batch has fewer than 20
  counted runs after the batch B rerun rule, or when two `T` records differ. Verification: `venv/bin/python $K` on each batch
  (batch B "Shared commands"); the run directories go in the evidence table row for EAF-1-AC1.
- **EAF-1-AC2** (behavior-table rows 1 and 3). Precondition: a mounted app with a
  `TranscriptWindowController` and pane `ANCHORED`. The archive holds fewer entries than one page
  (`_page_limit()`), so each `forward` page ends at the newest entry and `at_live_edge` is true
  when `_scroll_navigation` takes the stored direction, as in the T1 flip run. The test patches
  `TranscriptWindowController.reconcile` to await an `asyncio.Event` that the test owns before
  it calls the original, so the window task that `load_page` schedules waits there. The test sets
  `app.agent_running = True` and gives `app.cli.agent` a stub whose `interrupt()` records the
  call. Action: call `_queue_scroll("forward")` so that `load_page` waits, call
  `_queue_scroll("forward")` again, set `OutputPanel.scroll_state = ScrollState.PINNED`, press
  Esc with `pilot.press("escape")`, then set the event. `_queue_scroll` is the entry that
  `scroll_changed` and `_refill_near_edge` use; real wheel input cannot hold the load open at a
  chosen moment. The direct state write stands in for the rejoin, because the predicate does not
  depend on the writer that restores `PINNED`. Result: the state stays `PINNED`, and `load_page`
  runs once. Failure: the state is `ANCHORED`, or `load_page` runs twice. The regression test
  fails on `09f6dcce9d2` and passes after the fix. Verification: `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py::test_regression_eaf_1_esc_abort_keeps_pinned`, Linux.
- **EAF-1-AC3** (behavior-table row 3, every direction kind). Precondition: as in EAF-1-AC2,
  with no Esc. Action, one case each: call `_queue_scroll("forward")` so that `load_page` waits
  at the event; queue `"backward"`, or a `("sequence", n)` tuple with `n` inside the archive,
  behind the waiting load; set `OutputPanel.scroll_state =
  ScrollState.PINNED`; set the event. Result: `load_page` runs once (the first `forward` load),
  neither `seek_sequence` nor `seek` runs, and the state stays `PINNED`. Failure: a second
  `load_page`, any `seek_sequence` or `seek` call, or a state other than `PINNED`. Verification: `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py::test_eaf_1_stale_direction_dropped_when_pinned`, Linux.
- **EAF-1-AC4** (behavior-table row 6, Step 3). Precondition: a mounted app with a
  `TranscriptWindowController` and a history view whose subtree has a child with an
  `on_unmount` that awaits an `asyncio.Event` the test owns. Action: start a window task whose
  `reconcile` drops that view (`reconcile` → `_drop` → `_dispose`, the path in the `diag3` log
  tail); while the remove waits, start `load_page` as a task (`asyncio.create_task`), so that
  `_replace_request` cancels the window task while the test keeps running. Then set the event and
  await `asyncio.wait_for(asyncio.gather(*tasks), 5)` (5 seconds), with `tasks` = the snapshot
  of `getattr(controller, "_shielded_cleanups", ())` plus the `load_page` task, so the wait also
  works on `09f6dcce9d2`, where the set does not exist. Result: `app._running` is
  true, and the view is no longer attached. The
  regression test fails on `09f6dcce9d2`, at the `app._running` assertion or with `TimeoutError`
  from that wait; either is the expected failure. Failure: the wait times out, `app._running` is
  false, or the view is still attached. Verification: `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py::test_regression_eaf_1_cancelled_remove_keeps_app_running`, Linux, then the
  EAFB-3 smoke (batch B, Fix step 4) on the fixed tree with no
  `probe state dump did not arrive within 10 s` error.
- **EAF-1-AC5** (behavior-table row 2). Precondition: as in EAF-1-AC2, pane `ANCHORED`, no
  queued direction. Action: press Esc with `pilot.press("escape")`. Result: the state stays
  `ANCHORED` and `scroll_y` does not change. Failure: any other state, or a `scroll_y` change.
  Verification: `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py::test_eaf_1_esc_abort_keeps_anchored`, Linux.
- **EAF-1-AC6** (behavior-table row 4). Precondition: a mounted app with a
  `TranscriptWindowController` that shows a historical page, pane `PINNED`, and the window task
  not gated. Action, one case each: click a `RangeSpacer`, or press a `PageControl` button with no
  locator. `ManualHistoryReader` is not covered: it has no production mount site (SL-1 "Scope
  and owners"). Result: `load_page` runs once and the state is `ANCHORED`. Failure: the state stays
  `PINNED`. Verification: `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py::test_eaf_1_explicit_page_load_anchors`, Linux.
- **EAF-1-AC7** (Step 3 cleanup rules). Precondition: a `TranscriptWindowController` with
  stubbed widgets whose `remove()` awaits a test-owned event and counts calls, and reservations
  that count `release()` calls. The `_prepare_turn` case gets its stub shell by patching
  `hermes_cli.tui.transcript.replay.HistoricalTurn`, because `_prepare_turn` imports it from
  `.replay` at call time. Action, one case each: cancel the task during the remove in
  `_retire_pending_locked` and call `retire_pending` again after the event is set; cancel the
  task during the remove in `_clean_cold_turns`; cancel the task during the `not valid()` remove in
  `_prepare_turn`, so that `CancelledError` enters its `except BaseException` handler. Result in every case: each widget gets one `remove()` call and
  each reservation one `release()` call. Also, in the `_retire_pending_locked` case: the retired
  item is gone from `pending_retirements`. In the `_clean_cold_turns` case: the turn is gone from
  `cold_turns` and `cold_reservations`. In the `_prepare_turn` case: the `CancelledError`
  reaches the caller. Failure: any count above 1, or a case result that does not hold. Verification: `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py::test_eaf_1_cancelled_dispose_releases_once`, Linux.

### Tests (6)

- `test_regression_eaf_1_esc_abort_keeps_pinned` (EAF-1-AC2) — a user who follows the stream
  must see the next turn after Esc, so a stale queued direction must not anchor the pane.
- `test_eaf_1_esc_abort_keeps_anchored` (EAF-1-AC5) — an anchored pane stays anchored; the abort
  must not move a user who scrolled up.
- `test_eaf_1_stale_direction_dropped_when_pinned` (EAF-1-AC3) — a pinned pane follows new
  output, so a replay without user movement must not load an old page or seek (parameterized
  over `"backward"` and a sequence tuple).
- `test_eaf_1_explicit_page_load_anchors` (EAF-1-AC6, parameterized over the two paths) — a user who
  asks for earlier output must stay on it and not be pulled back to the live tail.
- `test_regression_eaf_1_cancelled_remove_keeps_app_running` (EAF-1-AC4) — a page load during a
  history reconcile must not end the user's session.
- `test_eaf_1_cancelled_dispose_releases_once` (EAF-1-AC7) — a double release corrupts the
  history row budget, and a second remove repeats the cancel path (parameterized over the three
  sites in EAF-1-AC7).

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| EAF-1-T1 | EAF-1-AC1, EAF-1-AC2 | None | Edit `probe/sitecustomize.py` and `live_terminal_matrix.py` only. (a) Hook `TranscriptWindowController.load_page` entry (record the calling frame, so all four call sites are covered) and `TranscriptWindowController._queue_scroll` when the class exists, not at the 120 s deadline in `_install_late`; record the call site, the direction, `scroll_y`, the token, `_follows_reader()`, `at_live_edge` and the state at queue time, and the state at `load_page` entry. (b) Add a no-Esc harness mode with the same script, including the 20 s resize and 26 s F1 steps; its run rules are Decisions item 5 and batch B (EAFB-1 to EAFB-3). (c) Record the writer that restores `pinned`. (d) Make the harness write the Esc timestamp (`time.monotonic()`, the same `CLOCK_MONOTONIC` the probe's `_mono()` reads on Linux) into the run result, and extend the `abort_kept_live_follow` assertion in `live_terminal_matrix.py` (a single before/after read at `14aa2214873`) to fail on any `pinned` → `anchored` transition record from `esc_t` to the idle dump (`follow_window`; it contains the AC1 window, EAF-1-AC1). The `watch_scroll_state` wrapper exists (`sitecustomize.py`, stack depth 14). | complete | The caller of `_queue_scroll` is named with its stack; the no-Esc result is recorded; the restoring writer is named; the extended assertion fails on a seeded transition. | (a) done: the `load_page` and `_queue_scroll` hooks exist at `18acc35e297`; the writer is `load_page` (Step 1 evidence in the Problem section) and the caller is `_scroll_navigation`, which replays a direction queued about 23 s earlier ([interim report](stream-effects-verification/eaf1-evidence/t1-report.md)). (b) done: batch B Decisions item 1 replaced the natural control with the forced sequence; the two EAF-1-T4 no-Esc batches have 20 counted runs each, valid at 38 s and with a second turn ([T4 report](stream-effects-verification/eaf1-evidence/t4-report.md)). (c) not applicable: no run in the four EAF-1-T4 batches has a flip (T4 report); in the T1 flip run no writer restored `pinned`. (d) done at `18acc35e297`: `abort()` writes `esc_t` with `time.monotonic()`, and `abort_kept_live_follow` fails on any `follow_flips` record from `esc_t` to the idle dump. (c) and the measured wait behind `load_page` moved to EAF-1-T4, because batch B EAFB-T3 is closed (Decisions item 8). T1 is complete (2026-10-19). |
| EAF-1-T2 | EAF-1-AC2, EAF-1-AC3, EAF-1-AC4 | EAF-1-T1 interim report (the user started T2 on 2026-10-18 before T1 ended) | Write the Step 2 mechanism and predicate into this spec, resolve the TBD behavior-table rows, fix the test list, and review. If an exception is needed, also write the SL-1 "Amended by" entry and take the SL-1 spec through its own review to APPROVED (this task owns that edit; the SL-1 spec is edited only with the user's approval of that entry). Also own the Hermes exit in Decisions item 6: write its cause and fix into this spec. | complete | Spec review reaches zero issues. | Step 2, Step 3, the criteria and the test list are written. Item 7 decided 2026-10-18; the SL-1 "Amended by" entry is written. Review passes 1 to 3 ran on this spec and the SL-1 spec (EAF-1: 15, 13, 12 findings; SL-1: 14, 13, 12); all pass 3 findings are fixed. The user stopped the loop after pass 3 (2026-10-18), so no pass reached zero issues. SL-1 Open decisions item 1 was decided 2026-10-18 (failed End restores the earlier state; SL-T5). Pass 4 ran on both specs (EAF-1: 17 findings; SL-1: 14); all are fixed. Pass 5, scoped to the pass 4 fix diff and the shared contracts, found EAF-1: 8 (2 HIGH, 4 MEDIUM, 2 LOW) and SL-1: 8 (1 HIGH, 5 MEDIUM, 2 LOW); all are fixed, and the user chose the AC1 window. Pass 6, scoped to the pass 5 fix diff, found EAF-1: 5 (0 HIGH, 2 MEDIUM, 3 LOW) and SL-1: 9 (1 HIGH, 3 MEDIUM, 5 LOW); all are fixed. Pass 7, scoped to the pass 6 fix diff, found EAF-1: 6 (0 HIGH, 4 MEDIUM, 2 LOW) and SL-1: 4 (0 HIGH, 3 MEDIUM, 1 LOW); all are fixed. Pass 8, scoped to the pass 7 fix diff, found EAF-1: 5 (0 HIGH, 3 MEDIUM, 2 LOW) and SL-1: 5 (0 HIGH, 3 MEDIUM, 2 LOW); all are fixed. Pass 9, scoped to the pass 8 fix diff, found EAF-1: 3 (0 HIGH, 2 MEDIUM, 1 LOW) and SL-1: 3 (0 HIGH, 2 MEDIUM, 1 LOW); all are fixed. Pass 10, scoped to the pass 9 fix diff, found EAF-1: 2 (0 HIGH, 0 MEDIUM, 2 LOW) and SL-1: 3 (1 HIGH, 1 MEDIUM, 1 LOW); all are fixed. The user approved passes 9 and 10 only, and 10 passes are used. EAF-1 met the scoped stop rule at pass 10. Pass 11, on SL-1 only and scoped to the pass 10 SL-1 fix diff, found 2 (0 HIGH, 2 MEDIUM, 0 LOW); both are fixed. Pass 12, on SL-1 only and scoped to the pass 11 fix diff, found 4 (1 HIGH, 1 MEDIUM, 2 LOW); all are fixed. The user approved a restructure of the SL-1 End exception paragraph into a table plus one scoped pass (2026-10-19); the table is written. Pass 13, on SL-1 only and scoped to the pass 12 fix and restructure diffs, found 5 (0 HIGH, 4 MEDIUM, 1 LOW); all are fixed. Pass 14, scoped to the pass 13 fix diff, found 4 (0 HIGH, 3 MEDIUM, 1 LOW); all are fixed. Pass 15, scoped to the pass 14 fix diff, found 5 (1 HIGH, 2 MEDIUM, 2 LOW); all are fixed. The user approved one `_log.exception` record per End call (2026-10-19). Pass 16, scoped to the pass 15 fix and that change, found 4 (1 HIGH, 1 MEDIUM, 2 LOW); the HIGH fix makes the record use `_redacted_traceback()`, so it holds only the last exception, and that removes the MEDIUM finding. All are fixed. The user accepted the last-exception-only record (2026-10-19). Pass 17, scoped to the pass 16 fix diff, found 2 (0 HIGH, 2 MEDIUM, 0 LOW), both in SL-1-AC4; both are fixed. Pass 18, scoped to the pass 17 fix diff, found 3 (0 HIGH, 2 MEDIUM, 1 LOW), all in SL-1-AC4 log checks; all are fixed. Pass 19, scoped to the pass 18 fix diff, found 1 (0 HIGH, 0 MEDIUM, 1 LOW), which met the scoped stop rule; the LOW is fixed without another pass. Both specs are APPROVED (2026-10-19). |
| EAF-1-T3 | EAF-1-AC2 to EAF-1-AC7 | EAF-1-T2 (no TBD row remains in the behavior table); this spec APPROVED; the SL-1 spec APPROVED | Implement Step 2 and Step 3 in `transcript/window.py` and add the 6 tests. | complete | `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py` passes. With `transcript/window.py` restored to `09f6dcce9d2` (`git show 09f6dcce9d2:hermes_cli/tui/transcript/window.py`), both `test_regression_eaf_1_*` tests fail. The EAFB-3 smoke has no exit. | Code and tests in `da7a0f2aef4` (2026-10-19). The test file passes (10 of 10 cases). With `window.py` from `09f6dcce9d2`, and also from `b474eca659f` (the parent commit), both `test_regression_eaf_1_*` tests fail: 5 cases fail and 2 have teardown errors. The EAFB-3 smoke passed (EAF-1-AC4 row). Next action: EAF-1-T4. |
| EAF-1-T4 | EAF-1-AC1 | EAF-1-T3 | No Hermes code change. First add the per-row `second_turn_end` and the summary field `counted_used_ac1_flip` to `eafb_classify.py`, as EAF-1-AC1 defines them, with a code comment that cites EAF-1-AC1. Batch B is not edited. Then run the four EAFB-3 batch commands on the fixed tree, with `--out` set to `$V/eaf1t4-esc`, `$V/eaf1t4-noesc`, `$V/eaf1t4-esc-160` and `$V/eaf1t4-noesc-160`, with the `T` record before and after each batch. The report also gives the batch B EAFB-3-AC1 fields: the load times and disconnect fields of the forced load in each counted Esc run, and the restoring writer of each flip (EAF-1-T1(c); no flip closes it as not applicable). | complete | 80 of 80 counted runs have no AC1 flip; all `T` records are equal. | Classifier fields in `0921f2acc2e`. The batches ran in a detached worktree at `39830ab1002`, because another session changed `T` during a first attempt in the main checkout (archived, not counted); `39830ab1002` makes the harness import the worktree code. 80 of 80 counted runs have no AC1 flip, and all 16 `T` records are equal (EAF-1-AC1 row). The forced-load fields are in the [T4 report](stream-effects-verification/eaf1-evidence/t4-report.md). These runs replace the batch B EAFB-T3 rerun (Decisions item 8). |
| EAF-1-T5 | Spec template merge task | EAF-1-T4 | Merge the EAF-1-T4 worktree commits into `dev` and remove the worktree. | complete | `git worktree list` no longer lists the worktree. | The worktree held no commits: the classifier and harness commits were made on `dev` before it was created. Worktree removed 2026-10-19. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| EAF-1-AC1 | passed | Detached worktree at `39830ab1002`, no worktree changes; `T` = `250d5ece…b7aa` before and after all 8 commands | Real `hermes` in tmux, xterm on Xvfb, Linux, Python 3.11, 80×24 and 160×48 | The four EAFB-3 batch commands with `--out` `$V/eaf1t4-*`, each with the batch B rerun `--pairs 15`, then `venv/bin/python $K`; 2026-10-19T00:14:07Z to 02:46:35Z | `$V/eaf1t4-esc`, `$V/eaf1t4-noesc`, `$V/eaf1t4-esc-160`, `$V/eaf1t4-noesc-160` (`$V/eaf1t4.log`, `$V/<batch>.classify.txt`): 30 runs per batch, 0 errors, 0 crashes, 22 to 25 counted, `counted_used` 20 and `counted_used_ac1_flip` 0 in each; no run has any flip. [T4 report](stream-effects-verification/eaf1-evidence/t4-report.md). | Not tested on the main checkout with other sessions' uncommitted changes. 27 runs are excluded for lack of the forced precondition (T4 report). |
| EAF-1-AC2 | passed | `da7a0f2aef4` plus uncommitted changes from other work in `services/`, `widgets/`, `transcript/copy.py`, `transcript/live.py` and `app.py`; `window.py` and the test file are unchanged from the commit | Linux, Python 3.11.13, Textual 8.2.8, `scripts/run_tests.sh` (4 xdist workers) | `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py`; the regression test again with `window.py` from `09f6dcce9d2` and from `b474eca659f`. | Passes on the fix. Fails on both earlier versions. | None. |
| EAF-1-AC3 | passed | `da7a0f2aef4` plus uncommitted changes from other work in `services/`, `widgets/`, `transcript/copy.py`, `transcript/live.py` and `app.py`; `window.py` and the test file are unchanged from the commit | Linux, Python 3.11.13, Textual 8.2.8, `scripts/run_tests.sh` (4 xdist workers) | `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py`. | Both cases pass. Both fail on `09f6dcce9d2`. | None. |
| EAF-1-AC4 | passed | `da7a0f2aef4` plus uncommitted changes from other work in `services/`, `widgets/`, `transcript/copy.py`, `transcript/live.py` and `app.py`; `window.py` and the test file are unchanged from the commit | Linux, Python 3.11.13, Textual 8.2.8, `scripts/run_tests.sh` (4 xdist workers) | The test file as for EAF-1-AC2, then the EAFB-3 smoke: `venv/bin/python $H --out $V/eaf1t3-smoke --size 80x24 $C $F --pairs 1` (batch B values; `--pairs 1` overrides `$C`). | Test passes on the fix; on both earlier versions it fails and has a teardown error (the per-test failure text was not kept). Smoke `~/.hermes/ste-t8-verification/eaf1t3-smoke`, 2026-10-19: both runs finished with no `probe state dump did not arrive within 10 s` error; each has `after_up` `anchored`, a `force` record and a `forced: true` `load_page` record; `follow_window.flips` is empty in both. The cell verdict is FAIL only on `input_p95_le_100ms` and `geometry_matches_reference`, which are STE-T8 checks outside this criterion. | None. |
| EAF-1-AC5 | passed | `da7a0f2aef4` plus uncommitted changes from other work in `services/`, `widgets/`, `transcript/copy.py`, `transcript/live.py` and `app.py`; `window.py` and the test file are unchanged from the commit | Linux, Python 3.11.13, Textual 8.2.8, `scripts/run_tests.sh` (4 xdist workers) | `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py`. | Passes. Also passes on `09f6dcce9d2`, as expected for a guard. | None. |
| EAF-1-AC6 | passed | `da7a0f2aef4` plus uncommitted changes from other work in `services/`, `widgets/`, `transcript/copy.py`, `transcript/live.py` and `app.py`; `window.py` and the test file are unchanged from the commit | Linux, Python 3.11.13, Textual 8.2.8, `scripts/run_tests.sh` (4 xdist workers) | `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py`. | Both cases pass. | None. |
| EAF-1-AC7 | passed | `da7a0f2aef4` plus uncommitted changes from other work in `services/`, `widgets/`, `transcript/copy.py`, `transcript/live.py` and `app.py`; `window.py` and the test file are unchanged from the commit | Linux, Python 3.11.13, Textual 8.2.8, `scripts/run_tests.sh` (4 xdist workers) | `scripts/run_tests.sh tests/tui/test_esc_abort_live_follow.py`. | All three cases pass. On `09f6dcce9d2` the `retire_pending` and `prepare_turn` cases fail; the `clean_cold_turns` case passes there, because its old `finally` already released once. | None. |

## Change control

If an `APPROVED` or `IMPLEMENTED` spec changes required behavior, set `Status` back to
`DRAFT`. Name the changed issue IDs and mark their evidence unverified. Reassess
`Implementation` and derive `Acceptance` from the criterion results. Editorial fixes preserve
approval and valid evidence.

## Rollout and recovery

Not applicable: no durable data or deployment change.

## Decisions

1. Closed by EAF-1-T2: the writer is `load_page`, and the caller is `_scroll_navigation` (Step 2).
2. Closed by EAF-1-T2: Step 2 states the mechanism and the predicate.
3. Closed: row 4 is decided in item 7.
4. Closed by EAF-1-T2: row 3 survives with the Step 2 predicate.
5. Decided 2026-10-18 by the user: the no-Esc control uses the AC1 window, from `esc_t` to the end of the second turn, the same as an Esc run (EAF-1-AC1 defines the count). The control gets a second turn from `--turn2-seconds` in [EAF-1 verification batch B](2026-10-18-eaf1-verification-batch-b-spec.md) (EAFB-3). The earlier `flips_before_prompt` rule is withdrawn. Step 2 does not depend on Esc, so the control result no longer triggers a rewrite of the Esc rows; the EAFB-3 batches are the live check of EAF-1-AC1. This rule replaces the batch B decision-table row "at least 15 of 20 | at least 15 of 20" ("EAF-1-T2 rewrites the Esc-specific parts"), because this spec is the later document. Batch B now cites this item in that row. On a tree with the Step 2 fix, the batch B decision table is not evaluated at all (EAF-1-T4); item 8 closes EAFB-T3.
6. Closed by EAF-1-T2 (assigned by the user on 2026-10-18, [batch B](2026-10-18-eaf1-verification-batch-b-spec.md)
   Decisions item 3): the app exit after the EAFB-3 force signal. Step 3 states the cause and
   the fix. Evidence: `~/.hermes/ste-t8-verification/eafb3-smoke` and the batch B EAFB-3-AC1 row.
7. Decided 2026-10-18 by the user: behavior-table row 4 is `ANCHORED`. The SL-1 spec now has
   the two "Explicit history page load" rows and an "Amended by" entry for it. `load_page` already
   writes `ANCHORED` for these paths. SL-1 approval is still required before EAF-1-T3.
8. Decided 2026-10-18 by the user: batch B EAFB-T3 is closed as superseded by EAF-1-T4.
   EAF-1-T3 lands Step 2 and Step 3 together, so no tree with Step 3 only exists, and no
   separate tree is built for the Esc-versus-control answer.

## Open decisions

None.

---

## Test file layout

```python
# tests/tui/test_esc_abort_live_follow.py

class TestEAF1EscAbortFollow: ...   # 6 tests
# Total: 6 tests
```
