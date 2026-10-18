# Output pane — Follow-bottom scroll lock spec

**Status:** APPROVED
**Implementation:** partial <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-10
**Branch base:** `dev`
**Source revision:** `7640b513ad2` (code citations are symbols; the Problem sections describe the code before `1a5e9bd4ebb`, the commit that implemented SL-1 and SL-2)
**Concept owners:** no concept clause. `docs/project_output_pane_spec.md` is a redirect to `docs/reference_output_panel_mount_order.md`, which owns mount order and has no follow-state clause; see "Scope and owners".
**Addresses:** User-controlled output-pane follow mode
**Test file:** `tests/tui/test_scroll_integration.py`
**Estimated tests:** 13 (SL-1 9, SL-2 4)
**Amended by:** [SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md), 2026-10-17. Changed rules: the downward-scroll rows from `PINNED`. Evidence: the SRJ-1 "Verification evidence" table.
**Amended by:** [EAF-1](2026-10-17-esc-abort-live-follow-spec.md), 2026-10-18 (user decision on EAF-1 behavior-table row 4). Added rule: the two "Explicit history page load" rows. Evidence: SL-1-AC2 for the row from `PINNED`; the row from `ANCHORED` or `JUMPED` has no test (list below SL-1-AC4).

---

## Summary

The output pane follows new output while follow mode is active. A user scroll
that moves the pane upward disables follow immediately. A downward user scroll
into the bottom zone at the live edge enables follow again. New output cannot
enable follow. Typing and message submission preserve the current follow state.
An explicit history page load from `PINNED` disables follow.

"Scroll lock" means following the bottom, not preventing user navigation.
"Input" means a user action that changes the output pane's vertical position.
Scrolling a nested output widget does not count unless the output pane moves.

## Scope and owners

In scope: `OutputPanel` follow state (`ScrollState`), user scroll input, automatic
follow requests, and the history-window moves that write follow state.

Terms (one definition each, used everywhere in this spec):
- **Bottom zone:** `OutputPanel._in_bottom_zone()`: the clamped `scroll_y` is at most
  `OutputPanel.BOTTOM_TOLERANCE_ROWS` (2) rows above `max_scroll_y`.
- **Live edge:** `OutputPanel._at_live_edge()`: the pane has no history controller, or the
  controller's `at_live_edge` is true and its `authored_scroll` is false. A historical page's
  local bottom is not the live edge.

This spec owns every follow-state row below. SRJ-1 amended the downward rows from `PINNED`,
and EAF-1 added the "Explicit history page load" rows; both cite this spec. EAF-1 Step 2
owns the drop of a queued scroll direction on a `PINNED` pane.

Out of scope: `TranscriptWindowController.scroll_to_locator` (no caller; EAF-1 writer table),
the failed-reveal restore in `TranscriptService`, which writes back the saved state, and
`TranscriptService.complete_session_transition` (`hermes_cli/tui/services/transcript.py`), which
writes `PINNED` on session resume and branch. That write starts a new session view; it is not a
history move, and this spec does not constrain it. `ManualHistoryReader`
(`hermes_cli/tui/transcript/replay.py`) has no production mount site; this spec does not cover it.

Concept recommendation (not a blocker): the follow-state vocabulary (`PINNED`, `ANCHORED`,
`JUMPED`, bottom zone, live edge) is shared by `widgets/output_panel.py`,
`transcript/window.py`, SRJ-1 and EAF-1. Recommend adding it to
`docs/reference_output_panel_mount_order.md`, or to a new concept doc, under the approval rules
of the target document. `docs/project_output_pane_spec.md` is a redirect and is not edited.
This spec does not change the concept.

---

## SL-1 — Make follow state depend on user scroll movement

### Problem

Before `1a5e9bd4ebb`, `OutputPanel.watch_scroll_y` (`hermes_cli/tui/widgets/output_panel.py`) enabled `PINNED` from position
changes without requiring downward user movement. The two-row tolerance was a
literal in that method. Upward movement inside that tolerance could enable follow.

The wheel and keyboard handlers of `OutputPanel` changed state from input events
before confirming movement. Scrollbar movement lacked the same explicit state
transition. Content growth and history restoration also change scroll geometry.
Those changes must not count as user scroll input.

### Fix

Keep `ScrollState` as the owner of follow state. Keep `_user_scrolled_up` as its
compatibility view. Do not add a second follow boolean.

Define the two-row tolerance once in `OutputPanel` and use the bottom-zone
predicate (see "Scope and owners") for every bottom check.

Apply these rules to wheel, trackpad, keyboard, scrollbar drag, and scrollbar
track input. Judge actual output-pane movement, not the requested scroll delta.
Track user scroll origin through the completed movement, including animation.
Cancel pending automatic follow animation when upward user movement occurs.

An upward movement sets `ANCHORED`, even within the bottom zone. Downward
movement follows the downward rows of the behavior table. User movement clears
a browse-jump origin. Input without movement preserves state.

Initial state remains `PINNED`, including empty and non-overflowing content.
Content growth, resize, collapse, and history restoration preserve follow state.
While pinned, layout changes move the pane to the current bottom after layout.
While anchored, retain the existing viewport-anchor behavior.

History moves, by symbol:
- **History restoration:** `TranscriptWindowController.restore_anchor`
  (`hermes_cli/tui/transcript/window.py`), and `load_page` when
  `_scroll_navigation` calls it for a string direction that `scroll_changed` or
  `_refill_near_edge` queued.
- **Scroll-triggered jump:** `_scroll_navigation` takes a `("sequence", n)` tuple from
  `_spacer_target` and calls `seek_sequence`, which calls `seek`.
- **Explicit history page load:** `load_page`, or `load_locator_page` with no locator, called
  from a `RangeSpacer` click or a `PageControl` button ("Load earlier output" or "Load later
  output").
- **Segment page load:** `load_segment_page`, called from a `BodyRangeSpacer` click
  (`transcript/replay.py`). It writes no state.
- **Explicit browse jump:** every other `JUMPED` writer or `seek` caller except
  `scroll_to_locator` (out of scope), including
  `load_locator_page` with a locator, `OutputPanel.action_jump_to_abandoned`,
  `BrowseService.focus_anchor`, `BrowseService.scroll_to_tool`, and the search overlay's
  `_scroll_to_match` (`hermes_cli/tui/widgets/overlays.py`).
- **Explicit live return:** End (`OutputPanel.action_scroll_end`) with a history controller
  runs `TranscriptService.return_to_live`.

Preserve `JUMPED` for explicit browse navigation. A browse jump must not enable
follow merely because its destination falls inside the bottom zone. A later
downward user movement into the bottom zone at the live edge enables follow.

When follow resumes, retain existing badge dismissal, pending-count reset, and
deferred auto-collapse behavior. Perform those effects once per transition.

### Behavior table

The table applies after the pane has completed the relevant movement.

| Input or change | Condition | Result |
|---|---|---|
| New output | `PINNED` | Follow the updated bottom |
| New output | `ANCHORED` or `JUMPED` | Preserve viewport and follow state |
| User scroll upward | Pane moves by any positive distance upward | `ANCHORED` |
| User scroll downward | From `PINNED`; at the live edge | `PINNED` (SRJ-1) |
| User scroll downward | From `PINNED`; not at the live edge | `ANCHORED` (SRJ-1) |
| User scroll downward | From `ANCHORED` or `JUMPED`; in the bottom zone at the live edge | `PINNED` |
| User scroll downward | From `ANCHORED` or `JUMPED`; outside the bottom zone, or not at the live edge | `ANCHORED` |
| User scroll | Pane position does not change | Preserve state |
| Nested widget scroll | Output pane does not move | Preserve state |
| History restoration | Any state, any position, including local bottom | Preserve state |
| Scroll-triggered jump | `ANCHORED` or `JUMPED`; the target entry resolves | `JUMPED` |
| Scroll-triggered jump or explicit browse jump | The target entry does not resolve: `seek` or `seek_sequence` returns before it writes `JUMPED` | Preserve state. A `False` return after the `JUMPED` write keeps `JUMPED` |
| Explicit history page load | From `PINNED` | `ANCHORED` (EAF-1 amendment) |
| Explicit history page load | From `ANCHORED` or `JUMPED` | Preserve state |
| Segment page load | Any state | Preserve state |
| Resize, content shrink or collapse | `ANCHORED` pane that starts inside the bottom zone or enters it | Remain `ANCHORED` |
| Explicit browse jump | The target entry resolves, any destination | `JUMPED` |
| Explicit live return (End) | Any state, with a history controller | `PINNED` is written first, then `return_to_live_edge` loads the live window. Automatic follow waits for the live edge, because `_follow_pinned`, which `scroll_end_if_pinned` schedules, checks `_at_live_edge()` |
| Explicit live return (End), failed | `return_to_live_edge` returned, or raised an `Exception`; End is still current; the state is still `PINNED`; `_at_live_edge()` is false | Restore the state from before End; if that state was `PINNED`, write `ANCHORED` |
| Explicit live return (End), superseded | End is not current, or `return_to_live_edge` raised `CancelledError` from any source (a newer End, or `close()` in a session transition) | End writes no state; the row of the newer request or transition applies |
| Explicit live return (End), other end | End is current; the state is no longer `PINNED`, or `_at_live_edge()` is true | End writes no state |
| Space | Not streaming | Preserve state |
| Space | Streaming; `PINNED` | `ANCHORED`; the pane does not move |
| Space | Streaming; `ANCHORED` or `JUMPED`; `history_window.at_live_edge` is false | `return_to_live_edge`, then the resume below. If a newer follow generation exists after the live load, preserve state |
| Space | Streaming; `ANCHORED` or `JUMPED`; no window, or `history_window.at_live_edge` is true | Resume: if `_at_live_edge()`, scroll to the bottom, then `PINNED` when in the bottom zone. Otherwise preserve state |
| Typing or message submission | Any follow state | Preserve state |

End is current when `controller.closed` is false, `TranscriptService.generation` equals its
value before the call, and `_navigation_id` equals its value before the call plus 1.
`return_to_live` reads `generation` and `_navigation_id` before it awaits
`return_to_live_edge`, which calls `_begin_navigation` once, before its first await.

End exceptions: `return_to_live` re-raises `CancelledError` (the "superseded" row). For any
other `Exception`, it writes the state in the table below, then makes one `_log.exception`
call with `exc_info=_redacted_traceback()` (the redaction owner in `services/transcript.py`)
for the last exception raised, and returns. The worker in group `history-live` then ends without an
error and Hermes keeps running. The record holds the type name and stack frames of that last
exception only; it does not hold an earlier exception from the same End call.

| Raise point | State write | `return_to_live_edge` |
| --- | --- | --- |
| Before the `PINNED` write (for example, `history_window` is `None` after a session transition) | None | Not awaited |
| The `PINNED` write, including `OutputPanel.watch_scroll_state` | The "failed" row result, without checking that row's conditions | Not awaited |
| `return_to_live_edge` | The End row that matches (failed, superseded or other end), unless a check or the restore write raises (rows below) | Awaited |
| The End row checks after `return_to_live_edge` returns or raises an `Exception`: the "End is current" reads, the state read, `_at_live_edge()`. The first check that raises stops the checks | None | Awaited |
| The "failed" row restore write, after the `PINNED` write raised, or after `return_to_live_edge` returned or raised an `Exception` | No further write; the state is what the raising restore write left | Awaited, except when the `PINNED` write raised |

No other statement runs between the `PINNED` write and the await of `return_to_live_edge`.

Space resume never enables follow on a historical page. Scroll input without
movement does not cancel an explicit pause.

### Acceptance criteria

- **SL-1-AC1.** Precondition: a mounted `OutputPanel` in a Pilot app. Action: the inputs
  of the 8 SL-1 tests. Result: these rows hold: new output, user scroll upward, user scroll
  downward from `ANCHORED`, no movement, nested scroll, "Resize, content shrink or collapse" for
  a pane that starts inside the bottom zone (resize and shrink; output growth is the "New output"
  row from `ANCHORED`), the Space rows
  except a failed resume, and history restoration through `authored_scroll`. Failure: any of the 8 tests
  fails, is skipped, or is an expected failure. Verification:
  `scripts/run_tests.sh tests/tui/test_scroll_integration.py`, Linux.
- **SL-1-AC2** (amended rows and the EAF-1 dependency). Result: the SRJ-1 rows pass under
  SRJ-1-AC1, SRJ-1-AC2 and SRJ-1-AC4 (`tests/tui/test_scroll_rejoin_pinned.py`). The
  "Explicit history page load" row from `PINNED` passes under EAF-1-AC6
  (`tests/tui/test_esc_abort_live_follow.py::test_eaf_1_explicit_page_load_anchors`). Those criteria define precondition, action and
  verification.
- **SL-1-AC3** (resize row). Precondition: real `hermes` in tmux on Linux, started by the e2e
  harness in `~/.hermes/tui-e2e-harness/` with `inject/sitecustomize.py` loaded; one finished
  turn; wheel-up scrolls until a tree dump shows `max - scroll_y` = 3, which is one row above
  the bottom zone, and `state` `ANCHORED`. Action: `tmux resize-window` to the original
  window height + 1 row, then take a tree dump. Result: the dump shows `max - scroll_y` of at
  most 2 and `state` `ANCHORED`. Failure: any `state` other than `ANCHORED`. If the pane does
  not enter the bottom zone, restore the original height, place the pane again, and resize to
  the original height + 2 rows; then repeat with + 3 rows. If no height enters the zone, the
  result is unverified. Evidence: the tree dumps under
  `~/.hermes/ste-t8-verification/sl1-ac3/`, cited in the evidence table.
  Pilot sends Textual resize events only and cannot prove this row.
- **SL-1-AC4** (failed End). Precondition: a mounted `OutputPanel` in a Pilot app with a
  history controller, pane `ANCHORED` on a historical page. Action, one case each: press End, with
  `return_to_live_edge` patched to call `controller._begin_navigation()` once and then return
  without reaching the live edge, or to call it once and then raise
  `RuntimeError("synthetic-end-failure")`. Result: the state is `ANCHORED`, and the next output
  chunk does not move the pane. In the raise case, the `hermes_cli.tui.services.transcript`
  logger writes exactly one `ERROR` record, and the worker in group `history-live` ends in state
  `SUCCESS`. That record has `str(record.exc_info[1]) == "RuntimeError"` and a
  `record.exc_info[2]` that is not `None`. Its `record.exc_text` contains the function name of
  the patched `return_to_live_edge` replacement. Neither `record.getMessage()` nor
  `record.exc_text` contains `synthetic-end-failure`.
  Failure: any Result condition does not hold.
  Verification: `scripts/run_tests.sh tests/tui/test_scroll_integration.py::test_failed_live_return_restores_prior_follow_state`, Linux.

Coverage of the "History restoration" row: `authored_scroll` on any state is covered by
SL-1-AC1. `restore_anchor` and `_scroll_navigation` page loads have no test in this spec, in any
state. EAF-1-AC2 and EAF-1-AC3 cover only the drop of a queued direction on a `PINNED` pane.

Rows without a test in this spec: typing, explicit browse jump, scroll-triggered jump, a jump
whose target does not resolve, explicit live return (End) that succeeds, is superseded or ends
otherwise, explicit history page load from `ANCHORED` or `JUMPED`, segment page load,
collapse in any position, content shrink that enters the bottom zone, and a failed Space
resume. End exceptions table raise points without a test: all except a `return_to_live_edge`
`RuntimeError` (SL-1-AC4). They are unverified, and acceptance does not cover them
(Acceptance and scope).

### Tests (9)

- `test_upward_movement_stops_follow_inside_bottom_tolerance` — move upward
  one row from bottom; assert `ANCHORED` and no following on the next chunk.
- `test_downward_movement_resumes_follow_only_in_bottom_zone` — exercise
  distances of three, two, one, and zero rows; assert the specified states.
- `test_all_user_scroll_routes_preserve_reading_position` — parameterize wheel,
  keyboard, and scrollbar input; assert upward movement disables follow.
- `test_scroll_without_movement_does_not_change_follow_intent` — assert an
  ineffective scroll preserves both initial follow and explicit pause. Assert
  idle Space preserves state and streaming Space pauses without movement.
  Assert streaming resume reaches the bottom at the live edge before `PINNED`,
  including return from history; a historical local bottom must never pin.
- `test_nested_scroll_does_not_disable_output_follow` — move a child viewport
  without moving the output pane; assert `PINNED`.
- `test_layout_changes_cannot_resume_paused_follow` — parameterize output
  growth, resize, and content shrink; assert anchored state survives.
- `test_history_local_bottom_cannot_enable_live_follow` — assert restoration
  and historical local-bottom movement cannot pin; a return to the live edge can pin.
- `test_follow_resume_clears_pending_feedback_once` — assert badge dismissal,
  pending-count reset, and deferred collapse occur once on resume.
- `test_failed_live_return_restores_prior_follow_state` — a failed End must not leave
  `PINNED` on a historical page, where the pane never follows (SL-1-AC4).

## SL-2 — Prevent deferred output work from overriding user scroll

### Problem

Before `1a5e9bd4ebb`, `OutputPanel` checked follow before queuing two refresh
callbacks. The final callback called `scroll_end` without another state check.
A user can scroll away between scheduling and execution.

`OutputPanel.on_resize` also scheduled an unconditional callback after an
earlier follow check. `HermesApp.echo_user_message` (`hermes_cli/tui/app.py`) cleared the paused state and
queued an unconditional bottom scroll when the user submitted a message.

### Fix

`OutputPanel.scroll_end_if_pinned` owns automatic follow requests. It keeps the
required layout deferral and checks `PINNED`, the follow generation, and the live
edge immediately before the final scroll.

Automatic output-pane following goes through that owner: stream output, message
echo, resize, and tool output. Intentional browse navigation and history anchor
restoration do not use the guard.

Message echo does not reset follow. If the pane is anchored or jumped,
submission preserves the viewport and state. If pinned, submission follows after
layout through the guarded owner. Typing has no follow effect.

Upward user movement increments `OutputPanel._follow_generation`. A callback
queued before that movement does not move the pane afterward, even if another
action resumes follow before the callback runs.

### Acceptance criteria

- **SL-2-AC1.** Precondition: a mounted `OutputPanel` with controlled refresh callbacks.
  Action: queue automatic follow work, then scroll or submit as each test states. Result: no
  queued callback moves the pane after an upward movement, submission preserves an anchored
  state, and a pinned pane reaches the updated bottom. Failure: any of the 4 SL-2 tests fails,
  is skipped, or is an expected failure. Verification:
  `scripts/run_tests.sh tests/tui/test_scroll_integration.py`, Linux.

### Tests (4)

- `test_queued_follow_cannot_override_later_upward_input` — queue output follow,
  scroll upward, drain callbacks; assert the viewport stays anchored.
- `test_stale_follow_stays_cancelled_after_follow_resumes` — queue follow,
  scroll upward and downward, drain old callbacks; assert no stale scroll runs.
- `test_message_submission_preserves_paused_reading_position` — assert echo
  mounts without forcing follow.
- `test_pinned_output_follows_after_layout_settles` — append enough content to
  increase scroll extent; assert the pane reaches the updated bottom.

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SL-T1 | SL-1-AC1 | None | Implement SL-1 with the existing `ScrollState` and history facts; add the 8 SL-1 tests. | complete | The 8 tests pass. | Code and tests in `1a5e9bd4ebb` (2026-10-11). Earlier run: `test_scroll_integration.py` 61 passed at `b5ab562b7c9` (SRJ-1-AC2 evidence row). SL-T4 records a `scripts/run_tests.sh` run. |
| SL-T2 | SL-2-AC1 | SL-T1 | Route automatic callers through `scroll_end_if_pinned`; add the 4 SL-2 tests. | complete | The 4 tests pass. | Code and tests in `1a5e9bd4ebb`. No run is recorded in this spec; SL-T4 records it. |
| SL-T3 | SL-1-AC2 | SRJ-1-T2, EAF-1-T3 | Amended rows: owned by SRJ-1 and EAF-1. | blocked | The SRJ-1 tests and the EAF-1 tests pass. | SRJ-1 part passed (SRJ-1 evidence table). Blocked on EAF-1-T3 (pending). Next: EAF-1-T3. |
| SL-T4 | SL-1-AC1, SL-2-AC1 | SL-T1, SL-T2 | No code change; run `scripts/run_tests.sh tests/tui/test_scroll_integration.py` on a recorded revision. | pending | The 12 named tests pass with no skip. | Not run. |
| SL-T5 | SL-1-AC4 | None | In `TranscriptService.return_to_live`, keep the state from before End and apply the three End outcome rows (failed, superseded, other end) after `return_to_live_edge` returns or raises, and the failed-row result, without the row conditions, when the `PINNED` write raises; add `test_failed_live_return_restores_prior_follow_state`. | pending | The new test passes and fails on the code before the change. | Not started. |
| SL-T6 | SL-1-AC3 | None | No Hermes code change. Add a script `sl1_ac3.py` to `~/.hermes/tui-e2e-harness/`, based on `e2e2.py`, that follows the SL-1-AC3 precondition, action and retry steps and writes the tree dumps that SL-1-AC3 reads; run it once. | pending | The evidence table records the SL-1-AC3 result and cites the tree dumps. | Not run. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SL-1-AC1 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/tui/test_scroll_integration.py` | The 8 tests exist in that file. | Earlier run: 61 passed at `b5ab562b7c9` (SRJ-1-AC2 evidence row). Run SL-T4. |
| SL-1-AC2 | unverified | See the SRJ-1 and EAF-1 evidence tables | See owners | See owners | SRJ-1-AC1, SRJ-1-AC2 and SRJ-1-AC4 passed; the EAF-1 tests do not exist yet. | EAF-1-T3. |
| SL-1-AC3 | unverified | Not run | Not recorded | tmux resize | Not run. | Run SL-T6. |
| SL-1-AC4 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/tui/test_scroll_integration.py::test_failed_live_return_restores_prior_follow_state` | The test does not exist yet. | Run SL-T5. |
| SL-2-AC1 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/tui/test_scroll_integration.py` | The 4 tests exist in that file. | Earlier run: 61 passed at `b5ab562b7c9` (SRJ-1-AC2 evidence row). Run SL-T4. |

## Rollout and recovery

Not applicable: no durable data or deployment change.

## Open decisions

1. Decided 2026-10-18 by the user: a failed End restores the state from before End, with
   `PINNED` written as `ANCHORED`, so the pane is never `PINNED` on a historical page. A
   superseded End writes no state. The rejected choice was to keep `PINNED` (the code before
   SL-T5), where `scroll_end_if_pinned` never follows. Rows: "Explicit live return (End),
   failed", "superseded" and "other end".

## Change control

If an `APPROVED` or `IMPLEMENTED` spec changes required behavior, set `Status`
back to `DRAFT`. Name the changed issue IDs and mark their evidence unverified.
Reassess `Implementation` and derive `Acceptance` from the criterion results.
Editorial fixes preserve approval and valid evidence.

## Acceptance and scope

Acceptance requires SL-1-AC1 to SL-1-AC4 and SL-2-AC1 to pass with no skips or
expected failures. The rows listed as untested under SL-1 stay unverified and outside
acceptance. The spec covers the Textual output pane. It adds no
new badge, setting, or scroll state.

---

## Test file layout

```python
# tests/tui/test_scroll_integration.py (module-level async tests)
# SL-1: 9 tests
# SL-2: 4 tests
# Total: 13 tests
```
