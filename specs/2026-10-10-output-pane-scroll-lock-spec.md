# Output pane — Follow-bottom scroll lock spec

**Status:** DRAFT
**Implementation:** partial <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-10
**Branch base:** `dev`
**Source revision:** `7640b513ad2` (code citations are symbols; the Problem sections describe the code before `1a5e9bd4ebb`, the commit that implemented SL-1 and SL-2)
**Concept owners:** `docs/project_output_pane_spec.md` (OutputPanel mount and anchor contract). That document has no follow-state clauses; see "Scope and owners".
**Addresses:** User-controlled output-pane follow mode
**Test file:** `tests/tui/test_scroll_integration.py`
**Estimated tests:** 12 (SL-1 8, SL-2 4), plus 1 for SL-T5
**Amended by:** [SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md), 2026-10-17. Changed rules: the downward-scroll rows from `PINNED`. Evidence: the SRJ-1 "Verification evidence" table.
**Amended by:** [EAF-1](2026-10-17-esc-abort-live-follow-spec.md), 2026-10-18 (user decision on EAF-1 behavior-table row 4). Added rule: the "Explicit history page load" rows. Evidence: SL-1-AC2 and SL-1-AC3 below.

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
and EAF-1 amended the "Explicit history page load" rows; both cite this spec. EAF-1 Step 2
owns the drop of a queued scroll direction on a `PINNED` pane.

Out of scope: `TranscriptWindowController.scroll_to_locator` (no caller; EAF-1 writer table)
and the failed-reveal restore in `TranscriptService`, which writes back the saved state.

Concept recommendation (not a blocker): the follow-state vocabulary (`PINNED`, `ANCHORED`,
`JUMPED`, bottom zone, live edge) is shared by `widgets/output_panel.py`,
`transcript/window.py`, SRJ-1 and EAF-1. Recommend adding it to
`docs/project_output_pane_spec.md` under that document's approval rules. This spec does not
change the concept.

---

## SL-1 — Make follow state depend on user scroll movement

### Problem

Before `1a5e9bd4ebb`, `OutputPanel.watch_scroll_y` enabled `PINNED` from position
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
- **History restoration:** `TranscriptWindowController.restore_anchor`, and `load_page` when
  `_scroll_navigation` calls it for a string direction that `scroll_changed` or
  `_refill_near_edge` queued.
- **Scroll-triggered jump:** `_scroll_navigation` takes a `("sequence", n)` tuple from
  `_spacer_target` and calls `seek_sequence`, which calls `seek`.
- **Explicit history page load:** `load_page`, or `load_locator_page` with no locator, called
  from a `RangeSpacer` click, the `PageControl` button, or `ManualHistoryReader.load_earlier`
  ("Load earlier output"). When the pane has no history controller, `load_earlier` prepends
  content itself; that path is also an explicit history page load.
- **Explicit browse jump:** `seek` from browse navigation, `load_locator_page` with a
  locator, and `OutputPanel.action_jump_to_abandoned`.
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
| Scroll-triggered jump | `ANCHORED` or `JUMPED` (`scroll_changed` queues nothing while the pane follows) | `JUMPED` |
| Explicit history page load | From `PINNED`, with or without a history controller | `ANCHORED` (EAF-1 amendment) |
| Explicit history page load | From `ANCHORED` or `JUMPED` | Preserve state |
| Resize or content shrink | Anchored pane enters bottom zone | Remain `ANCHORED` |
| Explicit browse jump | Any destination | `JUMPED` |
| Explicit live return (End) | Any state | `PINNED` is written first, then `return_to_live_edge` loads the live window. Automatic follow waits for the live edge, because `scroll_end_if_pinned` checks `_at_live_edge()` |
| Space | Not streaming | Preserve state |
| Space | Streaming; `PINNED` | `ANCHORED`; the pane does not move |
| Space | Streaming; `ANCHORED` or `JUMPED`; the window is not at the live edge | `return_to_live_edge`, then the resume below |
| Space | Streaming; `ANCHORED` or `JUMPED`; no window or the window is at the live edge | Resume: if at the live edge, scroll to the bottom, then `PINNED` when in the bottom zone. Otherwise, or when a newer follow generation exists after the live load, preserve state |
| Typing or message submission | Any follow state | Preserve state |

Space resume never enables follow on a historical page. Scroll input without
movement does not cancel an explicit pause.

### Acceptance criteria

- **SL-1-AC1.** Precondition: a mounted `OutputPanel` in a Pilot app. Action: the inputs
  of the 8 SL-1 tests. Result: these rows hold: new output, user scroll upward, user scroll
  downward from `ANCHORED`, no movement, nested scroll, history restoration through
  `authored_scroll`, resize or content shrink, explicit live return, and the Space rows except
  a failed resume. Failure: any of the 8 tests fails, is skipped, or is an expected failure.
  Verification: `scripts/run_tests.sh tests/tui/test_scroll_integration.py`, Linux. Pilot
  sends Textual resize events only; no real PTY check is named, so the resize row stays
  unverified in a real terminal.
- **SL-1-AC2** (amended rows and the EAF-1 dependency). Result: the SRJ-1 rows pass under
  SRJ-1-AC1, SRJ-1-AC2 and SRJ-1-AC4 (`tests/tui/test_scroll_rejoin_pinned.py`). The
  "Explicit history page load" row from `PINNED` with a controller passes under EAF-1-AC2's
  test file (`test_eaf_1_explicit_page_load_anchors`). The `PINNED` case of the "History
  restoration" row passes under EAF-1-AC2 and EAF-1-AC3, because `load_page` writes `ANCHORED`
  on a `PINNED` pane until EAF-1 Step 2 lands. Those criteria define precondition, action and
  verification.
- **SL-1-AC3** (fallback page load, SL-T5). Precondition: a mounted app with a
  `ManualHistoryReader` and no history controller, pane `PINNED`. Action: press "Load earlier
  output". Result: the state is `ANCHORED` and the loaded content stays in view. Failure: the
  state stays `PINNED`. Verification: Pilot test
  `test_manual_load_earlier_without_controller_anchors` in the test file.

Rows without a test in this spec: typing, explicit browse jump, scroll-triggered jump, history
restoration through `restore_anchor` and `_scroll_navigation` from `ANCHORED`, explicit history
page load from `ANCHORED` or `JUMPED`, and a failed Space resume. They are unverified.

### Tests (8, plus 1 for SL-T5)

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
- `test_manual_load_earlier_without_controller_anchors` (SL-1-AC3) — a user who asks for
  earlier output must stay on it; new output must not pull the pane back to the live tail.

## SL-2 — Prevent deferred output work from overriding user scroll

### Problem

Before `1a5e9bd4ebb`, `OutputPanel` checked follow before queuing two refresh
callbacks. The final callback called `scroll_end` without another state check.
A user can scroll away between scheduling and execution.

`OutputPanel.on_resize` also scheduled an unconditional callback after an
earlier follow check. `HermesApp.echo_user_message` cleared the paused state and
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
| SL-T1 | SL-1-AC1 | None | Implement SL-1 with the existing `ScrollState` and history facts; add the 8 SL-1 tests. | complete | The 8 tests pass. | Code and tests in `1a5e9bd4ebb` (2026-10-11). No run is recorded in this spec; see SL-T4. |
| SL-T2 | SL-2-AC1 | SL-T1 | Route automatic callers through `scroll_end_if_pinned`; add the 4 SL-2 tests. | complete | The 4 tests pass. | Code and tests in `1a5e9bd4ebb`. No run is recorded in this spec. |
| SL-T3 | SL-1-AC2 | SRJ-1-T2, EAF-1-T3 | Amended rows: owned by SRJ-1 and EAF-1. | blocked | The SRJ-1 tests and the EAF-1 tests pass. | SRJ-1 part passed (SRJ-1 evidence table). Blocked on EAF-1-T3 (pending). Next: EAF-1-T3. |
| SL-T4 | SL-1-AC1, SL-2-AC1 | SL-T1, SL-T2 | No code change; run `scripts/run_tests.sh tests/tui/test_scroll_integration.py` on a recorded revision. | pending | The 12 named tests pass with no skip. | Not run. |
| SL-T5 | SL-1-AC3 | This spec APPROVED | In `ManualHistoryReader.load_earlier`, the path without a history controller writes `ANCHORED` when the pane is `PINNED`; add the SL-T5 test. | pending | The test fails before the change and passes after. | Not started. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SL-1-AC1 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/tui/test_scroll_integration.py` | The 8 tests exist in that file. | Run SL-T4. No real PTY check for the resize row. |
| SL-1-AC2 | unverified | See the SRJ-1 and EAF-1 evidence tables | See owners | See owners | SRJ-1-AC1, SRJ-1-AC2 and SRJ-1-AC4 passed; the EAF-1 tests do not exist yet. | EAF-1-T3. |
| SL-1-AC3 | unverified | Not run | Not recorded | Pilot test | No evidence yet. | Run SL-T5. |
| SL-2-AC1 | unverified | Not run | Not recorded | `scripts/run_tests.sh tests/tui/test_scroll_integration.py` | The 4 tests exist in that file. | Run SL-T4. |

## Rollout and recovery

Not applicable: no durable data or deployment change.

## Open decisions

None.

## Change control

If an `APPROVED` or `IMPLEMENTED` spec changes required behavior, set `Status`
back to `DRAFT`. Name the changed issue IDs and mark their evidence unverified.
Reassess `Implementation` and derive `Acceptance` from the criterion results.
Editorial fixes preserve approval and valid evidence.

## Acceptance and scope

Acceptance requires SL-1-AC1, SL-1-AC2, SL-1-AC3 and SL-2-AC1 to pass with no
skips or expected failures. The spec covers the Textual output pane. It adds no
new badge, setting, or scroll state.

---

## Test file layout

```python
# tests/tui/test_scroll_integration.py (module-level async tests)
# SL-1: 8 tests, plus test_manual_load_earlier_without_controller_anchors (SL-T5)
# SL-2: 4 tests
# Total: 13 tests
```
