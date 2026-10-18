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
**Estimated tests:** 12 (SL-1 8, SL-2 4)
**Amended by:** [SRJ-1](2026-10-17-scroll-rejoin-pinned-downward-spec.md), 2026-10-17. Changed rules: the downward-scroll rows below. Evidence: the SRJ-1 "Verification evidence" table.
**Amended by:** [EAF-1](2026-10-17-esc-abort-live-follow-spec.md), 2026-10-18 (user decision on EAF-1 behavior-table row 4). Added rule: the "Explicit history page load" rows below. Evidence: the EAF-1 "Verification evidence" table.

---

## Summary

The output pane follows new output while follow mode is active. A user scroll
that moves the pane upward disables follow immediately. A downward user scroll
into the bottom zone at the live edge enables follow again. New output cannot
enable follow. Typing and message submission preserve the current follow state.
An explicit history page load from `PINNED` disables follow.

“Scroll lock” means following the bottom, not preventing user navigation.
“Input” means a user action that changes the output pane's vertical position.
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

Amendments: SRJ-1 owns the downward rows from `PINNED`; EAF-1 owns the "Explicit history
page load" rows and drops queued scroll directions on a `PINNED` pane (EAF-1 Step 2).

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

History restoration means these `TranscriptWindowController` moves:
`restore_anchor`, and `load_page` when `_scroll_navigation` calls it for a direction
that `scroll_changed` or `_refill_near_edge` queued. Restoration preserves state and
never enables follow. An explicit history page load means `load_page`, or
`load_locator_page` with no locator, called from a `RangeSpacer` click, the
`PageControl` button, or `ManualHistoryReader.load_earlier` ("Load earlier output").
`seek`, and `load_locator_page` with a locator, are explicit browse jumps.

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
| History restoration | Any position, including local bottom | Preserve state |
| Explicit history page load | From `PINNED` | `ANCHORED` (EAF-1) |
| Explicit history page load | From `ANCHORED` or `JUMPED` | Preserve state (EAF-1) |
| Resize or content shrink | Anchored pane enters bottom zone | Remain `ANCHORED` |
| Explicit browse jump | Any destination | `JUMPED` |
| Typing or message submission | Any follow state | Preserve state |

The existing Space pause command remains a streaming-only follow-state
override. Idle Space preserves state. While streaming, Space pauses without
movement. Space resume must explicitly move to the bottom at the live edge
before follow starts; it must not enable follow on a historical page. Scroll
input without movement does not cancel an explicit pause.

### Acceptance criteria

- **SL-1-AC1.** Precondition: a mounted `OutputPanel` in a Pilot app. Action: user scroll
  input and layout changes through the wheel, keyboard and scrollbar routes. Result: the
  follow state matches every row of the behavior table except the SRJ-1 and EAF-1 rows.
  Verification: the 8 SL-1 tests pass with no skip or expected failure.
- **SL-1-AC2** (amended rows). Result: the SRJ-1 rows pass under SRJ-1-AC1, SRJ-1-AC2 and
  SRJ-1-AC4 (`tests/tui/test_scroll_rejoin_pinned.py`), and the "Explicit history page
  load" rows pass under `test_eaf_1_explicit_page_load_anchors`
  (`tests/tui/test_esc_abort_live_follow.py`, owned by EAF-1-T3).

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

## SL-2 — Prevent deferred output work from overriding user scroll

### Problem

Before `1a5e9bd4ebb`, `OutputPanel` checked follow before queuing two refresh
callbacks. The final callback called `scroll_end` without another state check.
A user can scroll away between scheduling and execution.

`OutputPanel.on_resize` also scheduled an unconditional callback after an
earlier follow check. `HermesApp.echo_user_message` cleared the paused state and
queued an unconditional bottom scroll when the user submitted a message.

### Fix

Make `OutputPanel.scroll_end_if_pinned` the owner of automatic follow requests.
Keep required layout deferral. Check `PINNED` and the live edge immediately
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

### Acceptance criteria

- **SL-2-AC1.** Precondition: a mounted `OutputPanel` with controlled refresh callbacks.
  Action: queue automatic follow work, then scroll, resize or submit as each test states.
  Result: no queued callback moves the pane after an upward movement, submission preserves an
  anchored state, and a pinned pane reaches the updated bottom. Verification: the 4 SL-2
  tests pass with no skip or expected failure.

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

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SL-T1 | SL-1-AC1 | None | Implement SL-1 with the existing `ScrollState` and history facts; add the 8 SL-1 tests. | complete | The 8 tests pass. | Code and tests in `1a5e9bd4ebb` (2026-10-11). No run is recorded in this spec; see the evidence table. |
| SL-T2 | SL-2-AC1 | SL-T1 | Route automatic callers through `scroll_end_if_pinned`; add the 4 SL-2 tests. | complete | The 4 tests pass. | Code and tests in `1a5e9bd4ebb`. No run is recorded in this spec. |
| SL-T3 | SL-1-AC2 | SRJ-1-T2, EAF-1-T3 | Amended rows: owned by SRJ-1 and EAF-1. | in-progress | The SRJ-1 tests and `test_eaf_1_explicit_page_load_anchors` pass. | SRJ-1 part passed (SRJ-1 evidence table). EAF-1 part waits on EAF-1-T3. |
| SL-T4 | SL-1-AC1, SL-2-AC1 | SL-T1, SL-T2 | Run `pytest -o "addopts=" tests/tui/test_scroll_integration.py` on a recorded revision and record it below. | pending | The 12 named tests pass with no skip. | Not run. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SL-1-AC1 | unverified | Not run | Not recorded | `pytest -o "addopts=" tests/tui/test_scroll_integration.py` | The 8 tests exist in that file. | Run SL-T4. |
| SL-1-AC2 | partial | See the SRJ-1 and EAF-1 evidence tables | See owners | See owners | SRJ-1-AC1, SRJ-1-AC2 and SRJ-1-AC4 passed; the EAF-1 test does not exist yet. | EAF-1-T3. |
| SL-2-AC1 | unverified | Not run | Not recorded | `pytest -o "addopts=" tests/tui/test_scroll_integration.py` | The 4 tests exist in that file. | Run SL-T4. |

## Rollout and recovery

Not applicable: no durable data or deployment change.

## Open decisions

None.

## Acceptance and scope

Acceptance requires SL-1-AC1, SL-1-AC2 and SL-2-AC1 to pass with no skips or
expected failures. All unaffected targeted scroll-state tests must also pass.
`1a5e9bd4ebb` replaced the obsolete test expectations that ineffective upward
input disables follow and that unauthored watcher calls enable follow.

The spec covers the Textual output pane. It adds no new badge, setting, or
scroll state.
