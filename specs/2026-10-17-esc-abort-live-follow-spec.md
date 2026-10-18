# Output Pane — Esc Abort Keeps Live Follow Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `14aa2214873` (all code citations; line numbers are at this commit, and the working tree has uncommitted changes in 20 files under `hermes_cli/`, including `window.py` and `output_panel.py`, as `git diff --stat 14aa2214873 -- hermes_cli` shows). **Step 1 runs:** `14aa2214873` plus those changes; the tree is not reproducible and changed after the runs (the `load_page` write is at `:1553` now, was `:1515` during the runs), so cite the symbol, not the working-tree line.
**Concept owners:** `docs/project_output_pane_spec.md` (OutputPanel anchor contract); follow-state rules in [output-pane scroll-lock spec](2026-10-10-output-pane-scroll-lock-spec.md) SL-1 behavior table, rows "User scroll: pane position does not change" and "History restoration" (both: preserve state). That spec (header date 2026-10-10) is DRAFT and SRJ-1 amends it; EAF-1-T3 depends on its approval even when T2 finds no exception, because rows 1 and 3 cite SL-1 rows.
**Addresses:** STE-T8 finding 5 ([live-terminal.md](stream-effects-verification/live-terminal.md#findings-outside-the-effect-pipeline))
**Test file:** `tests/tui/test_esc_abort_live_follow.py`
**Estimated tests:** 2 (the count and the names change if EAF-1-T2 changes the fix)

---

## Summary

In 1 of 7 STE-T8 smoke runs (on `ce5e94a5540`; 7 of 32 in Step 1, a lower bound because a flip that clears before the 1.5 s read is invisible), `OutputPanel.scroll_state` went from
`pinned` to `anchored` after the Esc abort. That Esc is the cause is unconfirmed until
EAF-1-T1(b). The next turn then streamed below the
viewport ("↓ 678 new" at 44 s). The SL-1 table sets `ANCHORED` on upward user movement. It
preserves state when the pane does not move, on history restoration, and on typing or
submission. An Esc abort is not upward user movement, so the state must stay `PINNED` whatever the cause of the flip. EAF-1 behavior-table row 4 (explicit click and button loads) may be an exception outside this rule; T2 owns it. Step 1
found the writer (`TranscriptWindowController.load_page`). The caller that queues it is open; this spec fixes
it after that.

## Scope and owners

In scope: the Esc interrupt path (`hermes_cli/tui/services/keys.py:335-358`, which calls
`agent.interrupt()`, `OutputPanel.flush_live()`, and writes "⚡ Interrupting..."), and every
writer of `ScrollState.ANCHORED`, each either fixed or ruled out in the writer table.

The other `agent.interrupt()` calls (`keys.py:262`, `:694`) are out of scope; the Esc path
(`keys.py:337`) is the only one the live harness exercises (`abort()` in `live_terminal_matrix.py` sends Esc through tmux).

Out of scope: browse mode, `JUMPED` transitions, and the Space pause command, except as
candidate writers to rule out.

The SL-1 table owns the required behavior. This spec adds no follow-state rule unless
EAF-1-T2 finds an exception for the click and button paths; SL-1 then owns that rule as an
"Amended by" entry, and this spec only cites it.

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
| `TranscriptWindowController.load_page` | `transcript/window.py:1359` | Any page load while `PINNED`. The Step 1 stacks name this write | Fix target (Step 2) |
| `TranscriptWindowController.scroll_to_locator` | `transcript/window.py:1459` | Scrollbar range navigation. Writes `anchored` with no guard; a future caller on a `PINNED` pane would flip it | Ruled out: no caller in `hermes_cli` at `14aa2214873`; no Step 1 stack |
| `TranscriptService` reveal | `services/transcript.py:505,529` | Restores the saved state after a failed archive reveal. Not on the Esc path; ruled out | Ruled out |

Captured writer (Step 1, 2026-10-18, tree `dev` at `14aa2214873` plus uncommitted changes): 7 of
32 live Esc aborts at 80×24 ended `anchored` at the harness read. Six of the seven stacks were
inspected (two in `eaf1`, four in `eaf1b`); all name one writer: `TranscriptWindowController.load_page`
(`transcript/window.py:1359` at `14aa2214873`), called from
`TranscriptWindowController._scroll_navigation`. No `scroll_y` change precedes it in the 23 s checked before Esc (the 24 s rejoin-to-Esc interval minus a 1 s margin).
The state returns to `pinned` about 0.8 s after the flip (probe timestamps; the flip came at least 0.7 s after Esc, because the 1.5 s read saw `anchored`). The harness reads the state 1.5 s after Esc and then calls `rejoin()` (a wheel-down, 0.46 s in the pair 1 effect run), so the harness rejoin is the likely restoring writer and the flip would persist until user action. EAF-1-T1(c) confirms this by comparing the restore time with the `rejoin()` call time.

Not yet known: the call that queued the page load, and the writer that restores `pinned`. The
`_queue_scroll` probe did not install: it read `module.HistoryWindow`, a name the window module
does not define, and the `AttributeError` ended the `_install_late` thread in `probe/sitecustomize.py`. Both runs
aborted every turn, so there is no no-Esc control and the link from Esc to the load is not
shown. The `load_page` line moved between the two runs because the working tree changed.

Ruled out for non-animated input only: a stale `_user_scroll_token`. A non-animated `_scroll_by_user` clears the
token after the next refresh (Textual 8.2.8, `textual/widget.py:2820-2821` calls `on_complete` through
`call_after_refresh`). `_scroll_by_user` defaults to `animate=True`; the animate mode of the wheel and of the harness `rejoin()` is not checked, and T1 must record the token when `load_page` runs to cover it.

### Fix

Step 1 (diagnosis, no product change): use the STE-T8 probe
(`specs/stream-effects-verification/live_terminal/probe/sitecustomize.py`), whose wrapper on
`OutputPanel.watch_scroll_state` records, for each `PINNED` → `ANCHORED` transition, the
monotonic time and the Python stack (`traceback.format_stack()`) into the run's sample dump.
EAF-1-T1 owns the remaining Step 1 work: hook `_queue_scroll`, run a no-Esc control, and name
the writer that restores `pinned`. The first transition is already captured (see the evidence
table).

Step 2 (fix), required behavior for the scroll-queued path (EAF-1 behavior-table row 3; the click and
button paths stay unchanged until T2 resolves EAF-1 behavior-table row 4): `load_page` is the "History restoration" case of SL-1 (this spec's reading; the SL-1 table does not name `load_page`). It must not move the state from `PINNED` to `ANCHORED`
when no user movement caused the load (SL-1 rows "User scroll: pane position does not change"
and "History restoration": preserve state; an Esc abort moves no pane). A page load that
follows upward user movement stays `ANCHORED`, because `watch_scroll_y` already writes that
state.

`load_page` has four call sites at `14aa2214873`: `_scroll_navigation` (`window.py:1666`),
`RangeSpacer.on_click` (`:51`), `load_locator_page` (`:1440`, when the locator is `None`), and
`ManualHistoryReader.load_earlier` (`replay.py:604`, from its "Load earlier output" button).
The page-control button (`:69`) reaches `load_locator_page` and always passes `None`, because
`PageControl.set_locator` has no caller. The click and button paths (including `load_earlier`) are explicit user actions with no `scroll_y` change. T2 decides whether SL-1
"History restoration: preserve state" covers them, because a click that loads an old page may
need `ANCHORED`; if it needs an exception, T2 records it in this spec's behavior table and writes it as an "Amended by" entry in SL-1 (T3 waits for SL-1 APPROVED including that entry); otherwise the rows stay under "History restoration". The T2 text must also show the event sequence that yields EAF-1 behavior-table row 3. The facts it must account for:
1. `scroll_changed` returns early when `_follows_reader()` is true (`window.py:1593`).
2. `watch_scroll_y` writes `ANCHORED` on any decrease while the token is set, no layout scroll is active and `authored_scroll` is false (`output_panel.py:245-247`), in the same call.
3. So `load_page` sees `pinned` only after an increase, or after another writer restores `pinned` between the decrease and the task.
If T1 finds no such sequence, T2 removes EAF-1 behavior-table row 3. A backward page load under
`PINNED` must not pull the viewport to the bottom. This spec owns this viewport rule (the "adds no follow-state rule" statement in Scope covers follow-state values only); SL-1 only
says a historical page's local bottom is not the live edge and must not enable follow. T2 must show that dropping the write keeps this and must add a test for it to the test list (the count of 2 then changes).

None of the candidates below fits the Step 1 evidence of no `scroll_y` change before the flip, so the candidate set is unreconciled and the caller may lie outside it (for example `replay.py:604` or a click path). T1 therefore hooks `load_page` entry for every call site as well as `_queue_scroll`.

Candidates for the caller of `_queue_scroll` (`window.py:1598,1600,1626`) are the spacer
checks in `scroll_changed` and `_refill_near_edge`. `_refill_near_edge` returns when the state
is `pinned`, so `:1626` cannot queue from a `PINNED` pane. The `:1598` and `:1600` paths need a
`scroll_y` decrease or increase with a visible spacer (`:1600` also needs `not at_live_edge`, which a `PINNED` pane at the live edge normally fails) (`scroll_changed` does not read the token
itself; `watch_scroll_y` calls it only when the token is set). A non-user decrease such as a
clamp after `flush_live` cannot queue it, because the token is not set. A user decrease writes `ANCHORED` before the queued task runs (fact 2), so a sequence of user decrease, queue, token clear, `load_page` leaves the state `ANCHORED` and cannot explain the flip; T1 must instead find the sequence that fits facts 1 to 3. `_scroll_navigation` calls `seek_sequence`, not `load_page`, when the queued direction is
a `("sequence", n)` tuple, so the T1 hook must also record the direction. EAF-1-T1 must record `scroll_y`, the token and
the state at queue time. The predicate for "caused by user movement" is open (the token may clear between queue and run, so reading it in `load_page` can differ from reading it at queue time): `_user_scroll_token`
or `authored_scroll` are the existing signals, and `load_page` takes only a `direction`, so the
chosen predicate must be readable there. Candidate fix: drop the `PINNED` → `ANCHORED` write in
`load_page` and rely on `watch_scroll_y`.

No code change is allowed until EAF-1-T2 writes the mechanism and predicate into this spec. If
the no-Esc control also flips to `anchored` under Open decisions item 5 (EAFB-3 decision table), EAF-1-T2 rewrites every Esc-specific part (Summary,
the Esc rows of the behavior table, AC1, AC2, test names, T4) to a pinned-pane page load.

### Behavior table

| # | Event | State before | Expected state after |
|---|---|---|---|
| 1 | Esc abort during streaming | `PINNED` | `PINNED` (AC1, AC2, test 1) |
| 2 | Esc abort during streaming | `ANCHORED` | `ANCHORED` (test 2; no acceptance criterion, a guard against over-fixing) |
| 3 | History page load queued by scroll with no user movement (predicate TBD in EAF-1-T2) | `PINNED` | `PINNED` (AC2) |
| 4 | History page load from a spacer click (`RangeSpacer`), the page-control button (`PageControl`) or the `ManualHistoryReader` "Load earlier output" button (distinct from row 3: an explicit user action) | `PINNED` | TBD in EAF-1-T2 |
| 5 | History page load after upward user movement | `ANCHORED` | `ANCHORED` (informational: SL-1 "User scroll upward"; no test in this spec) |
| 6 | Backward page load under `PINNED` with no user movement | `PINNED` | Viewport does not move to the bottom. T2 adds the acceptance criterion and test (the test count of 2 then changes) |

### Acceptance criteria

- **EAF-1-AC1.** Precondition: real `hermes` in tmux (`TERM=tmux-256color`, 80×24 and 160×48,
  Linux), STE-T8 fake server, wheel rejoin at 14 s, pane `pinned`. The script also resizes the window at 20 s (+10 columns, +4 rows) and opens and closes the F1 overlay at 26 s (`live_terminal_matrix.py:413-422`); both are part of the reproduction and are candidate callers of `load_page`. The runs use `--seconds 60`, so all offsets are in seconds. Action: Esc at 38 s (24 s
  after the rejoin), second prompt at 40 s, repeated 30 times per size. Result: the probe
  records no `pinned` → `anchored` transition from Esc until the end of the second turn (the 44 s "↓ new" defect appears in that turn; 40 s is only its start). The
  harness read at 1.5 s after Esc sees only a flip that persists to then, and it calls `rejoin()`
  when the state differs (`live_terminal_matrix.py:399-402`); the transition record also gives
  the writer stack and timing, so it is the check. A screen check can pass in a failing run
  because of that rejoin and is not a criterion. Fails on any transition in that window.
  Verification: STE-T8 harness `abort_kept_live_follow` assertion, extended in EAF-1-T1 to read
  the transition record; the run directory goes in the Verification evidence table row for
  EAF-1-AC1.
- **EAF-1-AC2** (checks EAF-1 behavior-table row 1 only; if row 3 survives T2, T2 adds an AC and a test for it). Precondition: the call path that Step 1 identifies, reproduced in a mounted app.
  Action: drive the caller that EAF-1-T1 identifies, then press Esc through the real key path
  (`keys.py` Esc handler), in one mounted-app test. Result: state stays `PINNED`.
  The regression test must fail on `14aa2214873` and pass after the fix. Verification: Pilot test in the test file.

### Tests (2)

- `test_regression_eaf_1_esc_abort_keeps_pinned` — drives the T1-identified caller, presses Esc
  through the `keys.py` handler, and keeps `PINNED`; a user who is following the stream must see the next turn.
- `test_eaf_1_esc_abort_keeps_anchored` — an anchored pane stays anchored; the abort must not
  move a user who scrolled up.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| EAF-1-T1 | EAF-1-AC1, EAF-1-AC2 | None | Edit `probe/sitecustomize.py` and `live_terminal_matrix.py` only. (a) Hook `TranscriptWindowController.load_page` entry (record the calling frame, so all four call sites are covered) and `TranscriptWindowController._queue_scroll` when the class exists, not at the 120 s deadline in `_install_late`; record the call site, the direction, `scroll_y`, the token, `_follows_reader()`, `at_live_edge` and the state at queue time, and the state at `load_page` entry. (b) Add a harness mode with the same script, including the 20 s resize and 26 s F1 steps, where `abort()` is replaced by a read-only state sample and the agent is still streaming at 38 s; run at least 20 such runs at each size of EAF-1-AC1 (80×24 and 160×48; the 22% rate is measured at 80×24 only, so the 0.78^20 bound holds there and 160×48 is reported without a bound) keep the 40 s second prompt (T1 records whether the running turn queues, interrupts or ignores it, because the AC1 window needs a defined second turn), and read the transition record from 38 s to the end of the second turn (the AC1 window), recording `agent_running` at 38 s and excluding runs where it is false from the 20; if the flip has a cause other than Esc at the observed 22% rate (a lower bound), 20 clean runs give 0.78^20 < 1% chance of a false all-clear (if Esc is the cause the no-Esc rate is expected near 0, and the control then confirms Esc). (c) Record the writer that restores `pinned`. (d) Make the harness write the Esc timestamp (`time.monotonic()`, the same `CLOCK_MONOTONIC` the probe's `_mono()` reads on Linux) into the run result, and extend `abort_kept_live_follow` (`live_terminal_matrix.py:528`, now a single before/after read) to fail on any `pinned` → `anchored` transition record from Esc until the end of the second turn, as EAF-1-AC1 states. The `watch_scroll_state` wrapper exists (`sitecustomize.py:140-144`, stack depth 14). | in-progress | The caller of `_queue_scroll` is named with its stack; the no-Esc result is recorded; the restoring writer is named; the extended assertion fails on a seeded transition. | Writer done (counts in the Step 1 evidence row). Caller found in 1 flip of 20 Esc runs: `_scroll_navigation` replays a direction queued about 23 s earlier ([interim report](stream-effects-verification/eaf1-evidence/t1-report.md)). Open: no-Esc control (6 of 20 valid runs at 80×24, 0 at 160×48), the measured wait behind `load_page`. Open decision 5 decided 2026-10-18. Next batch: [EAF-1 verification batch B](2026-10-18-eaf1-verification-batch-b-spec.md) (APPROVED). |
| EAF-1-T2 | EAF-1-AC2 | EAF-1-T1 | Write the Step 2 mechanism and predicate into this spec, resolve the TBD behavior-table rows, fix the test list, and review. If an exception is needed, also write the SL-1 "Amended by" entry and take the SL-1 spec through its own review to APPROVED (this task owns that edit; the SL-1 spec is edited only with the user's approval of that entry). Also own the Hermes exit in Open decisions item 6: write its cause and fix into this spec. | pending | Spec review reaches zero issues; the EAFB-3 smoke passes on the fixed tree. | Not started. Input: Open decisions item 6. |
| EAF-1-T3 | EAF-1-AC2 | EAF-1-T2 (no TBD row remains in the behavior table); this spec APPROVED; the SL-1 spec APPROVED | Implement and add the tests that T2 lists. | pending | Tests pass; regression test fails on `14aa2214873`. | Not started. |
| EAF-1-T4 | EAF-1-AC1 | EAF-1-T3 | 30 tmux runs per size. | pending | 60 of 60 runs keep `pinned`. | Not started. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| EAF-1-AC1 | unverified | Not run | Not recorded | STE-T8 harness repetitions. | Defect observed in 1 of 7 smoke runs on `ce5e94a5540` (live-terminal.md finding 5). | Run EAF-1-T4. |
| Step 1 (EAF-1-T1) | partial | `14aa2214873` plus uncommitted changes | Linux, tmux, 80×24, `hermes` skin, normal motion, effect `none` | `live_terminal_matrix.py --pairs 6` and `--pairs 10` | `~/.hermes/ste-t8-verification/eaf1` (3 of 12 aborts `anchored`) and `eaf1b` (4 of 20); per-run abort states are copied to `stream-effects-verification/eaf1-evidence/abort-scroll-state.json`. Writer: `load_page`. The inspected stacks stay in those directories (about 1.2 GB) and are not copied into the repo, so the writer claim is unverified from the repo alone; the seventh stack is not inspected. | Caller of `_queue_scroll` not captured. |
| EAF-1-AC2 | unverified | Not run | Not recorded | Pilot regression test. | No evidence yet. | Run EAF-1-T1 first. |

## Rollout and recovery

Not applicable: no durable data or deployment change.

## Open decisions

1. The writer is known (`load_page`). The caller that queues it is unknown until EAF-1-T1 ends.
2. The Step 2 mechanism and the "caused by user movement" predicate are open (owner: EAF-1-T2).
3. The outcome of behavior-table row 4 and any SL-1 "Amended by" entry are open (owner: EAF-1-T2).
4. Whether behavior-table row 3 survives is open (owner: EAF-1-T2, from T1 evidence).
5. Decided 2026-10-18 by the user: the no-Esc control uses the AC1 window, from 38 s to the end of the second turn, the same as an Esc run. The control gets a second turn from `--turn2-seconds` in [EAF-1 verification batch B](2026-10-18-eaf1-verification-batch-b-spec.md) (EAFB-3). The earlier `flips_before_prompt` rule is withdrawn. The EAFB-3 decision table states when the control result triggers the rewrite in "No code change is allowed" above.
6. Hermes finding, assigned to EAF-1-T2 by the user on 2026-10-18 ([batch B](2026-10-18-eaf1-verification-batch-b-spec.md) Decisions item 3).
   In the EAFB-3 forced sequence, a second forward `load_page` is queued while the first load
   runs. Hermes then exits cleanly about 0.2 s after the force signal in some runs: 2 of 2 smoke
   attempts and 7 of 27 diagnostic attempts (5 exits, 2 runs that stopped writing dumps but stayed
   alive). `tui.log` shows `Stopping active agent because the CLI is shutting down`, with no
   traceback; the main loop is idle in `select`. Runs without the force signal had no exit
   (40 of 40). Unverified: the trigger. A swallowed `CancelledError` in `_replace_request`
   (`hermes_cli/tui/transcript/window.py`) appears before each exit, but also once in successful runs. Evidence:
   `~/.hermes/ste-t8-verification/eafb3-smoke` and the batch B EAFB-3-AC1 row. EAFB-T3 stays
   blocked until the fix lands.

The spec cannot be approved before EAF-1-T2 closes items 2 to 4 and 6.

---

## Test file layout

```python
# tests/tui/test_esc_abort_live_follow.py

class TestEAF1EscAbortFollow: ...   # 2 tests
# Total: 2 tests (provisional; T2 owns the final list, which adds tests for rows 4 and 6 if they survive)
```
