# Output pane — Follow-bottom scroll lock spec

**Status:** DRAFT
**Date:** 2026-10-10
**Branch base:** `feat/textual-migration`
**Addresses:** User-controlled output-pane follow mode
**Test file:** `tests/tui/test_scroll_integration.py`
**Estimated tests:** 12
**Amended by:** [SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md), 2026-10-17. Changed rules: the downward-scroll rows below. Evidence for them is unverified.
**Amended by:** [EAF-1](2026-10-17-esc-abort-live-follow-spec.md), 2026-10-18 (user decision on EAF-1 behavior-table row 4). Added rule: the "Explicit history page load" row below. Evidence for it is unverified.

## Summary

The output pane follows new output while follow mode is active. A user scroll
that moves the pane upward disables follow immediately. A downward user scroll
into the last two rows enables follow again. New output cannot enable follow.
Typing and message submission preserve the current follow state.

“Scroll lock” means following the bottom, not preventing user navigation.
“Input” means a user action that changes the output pane's vertical position.
Scrolling a nested output widget does not count unless the output pane moves.

## SL-1 — Make follow state depend on user scroll movement

### Problem

`hermes_cli/tui/widgets/output_panel.py:202–229` enables `PINNED` from position
changes without requiring downward user movement. The two-row tolerance already
exists at line 218. Upward movement inside that tolerance can enable follow.

Wheel and keyboard handlers at lines 258–279 change state from input events
before confirming movement. Scrollbar movement lacks the same explicit state
transition. Content growth and history restoration also change scroll geometry.
Those changes must not count as user scroll input.

### Fix

Keep `ScrollState` as the owner of follow state. Keep `_user_scrolled_up` as its
compatibility view. Do not add a second follow boolean.

Define the two-row tolerance once in `OutputPanel`. Use one named predicate for
the bottom zone: `max_scroll_y - scroll_y <= tolerance`, using the pane's
clamped scroll position after layout. Replace the existing literal tolerance
with that definition.

Apply these rules to wheel, trackpad, keyboard, scrollbar drag, and scrollbar
track input. Judge actual output-pane movement, not the requested scroll delta.
Track user scroll origin through the completed movement, including animation.
Cancel pending automatic follow animation when upward user movement occurs.

An upward movement sets `ANCHORED`, even within the bottom zone. A downward
movement sets `PINNED` inside the bottom zone and at the true live edge, and
keeps `PINNED` at the true live edge when the state was already `PINNED`.
Other downward movement from `ANCHORED` or `JUMPED` sets `ANCHORED`. User movement clears a browse-jump
origin. Input without movement preserves state.

Initial state remains `PINNED`, including empty and non-overflowing content.
Content growth, resize, collapse, and anchor restoration preserve follow state.
While pinned, layout changes move the pane to the current bottom after layout.
While anchored, retain the existing viewport-anchor behavior.

Preserve history safeguards from
`hermes_cli/tui/transcript/window.py:210–255`: authored restoration does not
enable follow. A historical page's local bottom is not the live edge. Use the
existing controller's `at_live_edge` and `authored_scroll` facts.

Preserve `JUMPED` for explicit browse navigation. A browse jump must not enable
follow merely because its destination falls inside the bottom zone. A later
downward user movement into the true live bottom zone enables follow.

When follow resumes, retain existing badge dismissal, pending-count reset, and
deferred auto-collapse behavior. Perform those effects once per transition.

### Behavior table

The table applies after the pane has completed the relevant movement.

| Input or change | Condition | Result |
|---|---|---|
| New output | `PINNED` | Follow the updated bottom |
| New output | `ANCHORED` or `JUMPED` | Preserve viewport and follow state |
| User scroll upward | Pane moves by any positive distance upward | `ANCHORED` |
| User scroll downward | From `ANCHORED` or `JUMPED`; more than two rows remain | `ANCHORED` |
| User scroll downward | From `PINNED`; at true live edge | `PINNED` (SRJ-1) |
| User scroll downward | Zero through two rows remain at true live edge | `PINNED` |
| User scroll | Pane position does not change | Preserve state |
| Nested widget scroll | Output pane does not move | Preserve state |
| History restoration (not an explicit page load) | Any position, including local bottom | Preserve state |
| Explicit history page load: a `RangeSpacer` click, the `PageControl` button, or the `ManualHistoryReader` "Load earlier output" button | Any follow state | `ANCHORED` (EAF-1). Reason: the loaded page is not the live tail, and `PINNED` would return the user to the live tail |
| Resize or content shrink | Anchored pane enters bottom zone | Remain `ANCHORED` |
| Explicit browse jump | Any destination | `JUMPED` |
| Typing or message submission | Any follow state | Preserve state |

The existing Space pause command remains a streaming-only follow-state
override. Idle Space preserves state. While streaming, Space pauses without
movement. Space resume must explicitly move to the true live bottom before
follow starts; it must not enable follow on a historical page. Scroll input
without movement does not cancel an explicit pause.

### Tests (8)

Add mounted Textual tests where actual movement or layout matters.

- `test_upward_movement_stops_follow_inside_bottom_tolerance` — move upward
  one row from bottom; assert `ANCHORED` and no following on the next chunk.
- `test_downward_movement_resumes_follow_only_in_bottom_zone` — exercise
  distances of three, two, one, and zero rows; assert the specified states.
- `test_all_user_scroll_routes_preserve_reading_position` — parameterize wheel,
  keyboard, and scrollbar input; assert upward movement disables follow.
- `test_scroll_without_movement_does_not_change_follow_intent` — assert an
  ineffective scroll preserves both initial follow and explicit pause. Assert
  idle Space preserves state and streaming Space pauses without movement.
  Assert streaming resume reaches the true live bottom before `PINNED`,
  including return from history; a historical local bottom must never pin.
- `test_nested_scroll_does_not_disable_output_follow` — move a child viewport
  without moving the output pane; assert `PINNED`.
- `test_layout_changes_cannot_resume_paused_follow` — parameterize output
  growth, resize, and content shrink; assert anchored state survives.
- `test_history_local_bottom_cannot_enable_live_follow` — assert restoration
  and historical local-bottom movement cannot pin; true live return can pin.
- `test_follow_resume_clears_pending_feedback_once` — assert badge dismissal,
  pending-count reset, and deferred collapse occur once on resume.

## SL-2 — Prevent deferred output work from overriding user scroll

### Problem

`hermes_cli/tui/widgets/output_panel.py:334–343` checks follow before queuing
two refresh callbacks. The final callback calls `scroll_end` without another
state check. A user can scroll away between scheduling and execution.

The resize path at line 724 also schedules an unconditional callback after an
earlier follow check. `hermes_cli/tui/app.py:1652–1656` clears the paused state
and queues an unconditional bottom scroll when the user submits a message.

### Fix

Make `OutputPanel.scroll_end_if_pinned` the owner of automatic follow requests.
Keep required layout deferral. Check `PINNED` and the true live edge immediately
before the final scroll, rather than only before scheduling.

Route automatic output-pane following through that owner. Search all callers
before implementation, including stream output, message echo, resize, and tool
output. Preserve intentional browse navigation and history anchor restoration.
Do not gate deliberate user navigation with the automatic-follow guard.

Remove the forced follow reset from message echo. If the pane is anchored or
jumped, submission preserves the viewport and state. If pinned, submission
follows after layout through the guarded owner. Typing has no follow effect.

Cancel stale automatic follow work on upward user movement. A callback queued
before an upward movement must not move the pane afterward, even if another
action resumes follow before that callback runs. Use a pane-owned invalidation
generation for queued work if cancellation is unavailable.

Audit automatic call sites without changing unrelated tool-rendering behavior.
If implementation requires edits to tool-rendering owners, read
`docs/concept.md` first and follow the project's targeted test mapping.

### Tests (4)

Use controlled refresh callbacks to verify ordering without timed sleeps.

- `test_queued_follow_cannot_override_later_upward_input` — queue output follow,
  scroll upward, drain callbacks; assert the viewport stays anchored.
- `test_stale_follow_stays_cancelled_after_follow_resumes` — queue follow,
  scroll upward and downward, drain old callbacks; assert no stale scroll runs.
- `test_message_submission_preserves_paused_reading_position` — replace the
  existing always-scroll expectation; assert echo mounts without forcing follow.
- `test_pinned_output_follows_after_layout_settles` — append enough content to
  increase scroll extent; assert the pane reaches the updated bottom.

## Implementation order

The follow-state rules must exist before automatic callers use their guard.

1. Implement SL-1 with the existing `ScrollState` and history facts.
2. Implement SL-2 and route automatic callers through the guarded owner.
3. Run targeted tests for scroll integration, scroll badges, and `JUMPED` state.
4. Run targeted history-window tests when history behavior changes.
5. Update TUI skill references after implementation and mark this spec
   `IMPLEMENTED` only after verification.

## Acceptance and scope

Acceptance requires all 12 named tests to pass with no skips or expected
failures. Replace obsolete expectations in
`tests/tui/test_scroll_integration.py:298–318` that ineffective upward input
disables follow, and at lines 338–362 that unauthored watcher calls enable
follow. Use actual user movement under SL-1. Update watcher-based resume
fixtures at lines 418–419, 501–502, and 562–563 to use downward user movement.
All unaffected targeted scroll-state tests must also pass.

The spec covers the Textual output pane. It adds no new badge, setting, or
scroll state. The review loop approves this spec for implementation. Implementation requires
an explicit user instruction.
