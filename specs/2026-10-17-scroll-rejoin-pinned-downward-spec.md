# Output Pane — Downward Scroll From `PINNED` Keeps Follow Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `5443ce90c23`
**Concept owners:** `docs/project_output_pane_spec.md` (OutputPanel anchor contract); follow-state rules in [output-pane scroll-lock spec](2026-10-10-output-pane-scroll-lock-spec.md) SL-1 (IMPLEMENTED). This spec amends SL-1; see "Scope and owners".
**Addresses:** STE-T8 finding 7 ([live-terminal.md](stream-effects-verification/live-terminal.md), "Diagnostic run diag1")
**Test file:** `tests/tui/test_scroll_rejoin_pinned.py`
**Estimated tests:** 4

---

## Summary

A user who scrolls down to rejoin the live edge can end in `ANCHORED` instead of `PINNED`. The first
wheel ticks of a group reach the bottom zone and set `PINNED`. A later tick of the same group moves
down while the stream has already added more rows, so more than two rows remain, and
`OutputPanel.watch_scroll_y` sets `ANCHORED`. The pane then stops following. This spec makes a
downward user scroll from `PINNED` keep `PINNED`. It also records the unexplained Space-resume
failure as a diagnosis task, without a product change.

## Scope and owners

In scope: the downward branch of `OutputPanel.watch_scroll_y`
(`hermes_cli/tui/widgets/output_panel.py:250-260`).

Out of scope: upward movement, browse mode and `JUMPED` entry, history restoration, and the
Esc-abort writer (owned by [EAF-1](2026-10-17-esc-abort-live-follow-spec.md)).

SL-1 amendment (not yet applied): SL-1 requires `ANCHORED` for "User scroll downward | More than
two rows remain" (behavior table) and "Other downward movement sets `ANCHORED`" (Fix section).
This spec narrows both to "from `ANCHORED` or `JUMPED`". Per
[spec change control](../docs/spec-template.md#change-control), SL-1 returns to `DRAFT` with its
evidence marked unverified when this spec is approved, not before. The user accepts the amendment
by choosing to draft this spec on 2026-10-17. The handover cites "row 60" of the SL-1 table; the
table has 11 data rows, so this spec cites the row text instead.

---

## SRJ-1 — A downward user scroll from `PINNED` must keep `PINNED`

### Problem

`output_panel.py:250-260` at `5443ce90c23`:

```python
            if new_y < old_y:
                self._follow_generation += 1
                self.scroll_state = ScrollState.ANCHORED
            elif self._at_live_edge() and self._in_bottom_zone():
                self.scroll_state = ScrollState.PINNED
            else:
                self.scroll_state = ScrollState.ANCHORED
```

Evidence (diag1, `~/.hermes/ste-t8-verification/diag1`, `samples.scroll`): after one wheel tick pins
the pane, later ticks of the same group move down 3 rows while the stream has already added
more. Example: `scroll_y` 379 with `max_scroll_y` 385. Six rows remain, so the `else` branch writes
`ANCHORED`. Every diag1 run shows `pinned` → `anchored` → `pinned` within about 0.2 s of the
rejoin. In invalid run 3 the pane stays scrolled up from 17 s to 58 s; the cause there is not
proven to be the same.

A `PINNED` pane follows the bottom by itself. A downward movement cannot show intent to stop
following, so the `else` branch is wrong when the state is already `PINNED`.

### Fix

Replace the `elif`/`else` pair with:

```python
            elif self._at_live_edge() and (
                    self.scroll_state == ScrollState.PINNED or self._in_bottom_zone()):
                self.scroll_state = ScrollState.PINNED
            else:
                self.scroll_state = ScrollState.ANCHORED
```

`_at_live_edge()` stays required, so a `PINNED` flag cannot survive a downward move on a historical
page. The upward branch is unchanged. No new field, constant, or tolerance is added.

### Behavior table

| State before | Downward movement, rows remaining | At live edge | State after |
|---|---|---|---|
| `PINNED` | 6 (stream grew) | yes | `PINNED` |
| `PINNED` | 0-2 | yes | `PINNED` |
| `PINNED` | 6 | no | `ANCHORED` |
| `ANCHORED` | 3 or more | yes | `ANCHORED` (SL-1, unchanged) |
| `ANCHORED` | 0-2 | yes | `PINNED` (SL-1, unchanged) |
| `JUMPED` | 3 or more | yes | `ANCHORED` (SL-1, unchanged) |
| `JUMPED` | 0-2 | yes | `PINNED` (SL-1, unchanged) |

### Acceptance criteria

- **SRJ-1-AC1.** Precondition: a mounted `OutputPanel`, state `PINNED`, at the live edge, and a
  user scroll token set. Action: grow the content by 6 rows, then scroll down 3 rows through
  `_scroll_by_user`. Result: `scroll_state` is `PINNED`. The test fails on `5443ce90c23`.
  Verification: Pilot test in the test file.
- **SRJ-1-AC2.** Precondition: state `ANCHORED` or `JUMPED`, more than two rows remain. Action:
  scroll down 1 row. Result: `ANCHORED`. Verification: Pilot test; guards the SL-1 rows that stay.
- **SRJ-1-AC3.** Precondition: real `hermes` in tmux (`TERM=tmux-256color`, 80×24, Linux), STE-T8
  fake server, wheel rejoin at 14 s. Action: the harness wheel groups, 10 repetitions. Result:
  `scroll_state` is `pinned` at the end of every group, and no `anchored` sample follows the
  first `pinned`. Fails on any `anchored` sample. Verification: STE-T8 harness
  `scroll_rejoined_live_edge` plus the `samples.scroll` trace; record the run directory here.

### Tests (4)

- `test_regression_srj_1_downward_tick_from_pinned_stays_pinned` — a pane that follows the stream
  must not leave follow when a late wheel tick lands after growth.
- `test_srj1_downward_from_anchored_beyond_zone_stays_anchored` — a reader who scrolled up must
  not be pinned by a partial downward move.
- `test_srj1_downward_from_jumped_beyond_zone_stays_anchored` — browse jumps keep the SL-1 rule.
- `test_srj1_pinned_off_live_edge_downward_becomes_anchored` — a historical page must never hold
  live follow.

The SL-1 test `test_downward_movement_resumes_follow_only_in_bottom_zone` must still pass. If it
starts from `PINNED`, the implementation task changes its start state to `ANCHORED` and records
that change as an SL-1 amendment.

---

## SRJ-2 — Space resume fails for 15 s in a forced run (diagnosis only)

### Problem

In one forced run, the probe's Space resume (`OutputPanel.action_pause_scroll`,
`output_panel.py:145-161`) did not pin the pane within 15 s. Cause not established. One candidate,
not proven: `action_pause_scroll` pauses when the state is `PINNED`. If the pane is `PINNED` for
a moment when the signal arrives, Space pauses instead of resuming. SRJ-1 shortens that
window but does not remove it.

### Fix

Step 1 (diagnosis, no product change): the STE-T8 probe records `kind: "resume"` samples through
`_resume_follow_at_bottom`. Run forced repetitions until one failed resume is captured. Record the
state before the signal, `_at_live_edge()`, `_in_bottom_zone()`, and the `history_window` facts.

Step 2 (fix): the change is an open decision until Step 1 runs. The spec returns to review with
the change written out before approval.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SRJ-1-T1 | SRJ-1-AC1, SRJ-1-AC2 | None | Spec review to zero issues; approval; SL-1 returns to `DRAFT` with the amendment text. | pending | Review log shows zero issues. | Not started. Needs a user request for review. |
| SRJ-1-T2 | SRJ-1-AC1, SRJ-1-AC2 | SRJ-1-T1 | Apply the Fix; add four tests. | pending | Regression test fails on `5443ce90c23`, then passes; `test_scroll_integration.py` passes. | Not started. Needs an explicit implementation request. |
| SRJ-1-T3 | SRJ-1-AC3 | SRJ-1-T2 | 10 tmux repetitions. | pending | No `anchored` sample after the first `pinned`. | Blocked: the user defers live trials (2026-10-17). |
| SRJ-2-T1 | SRJ-2 | None | Capture a failed Space-resume trace. | pending | One failed `resume` trace with the recorded state. | Blocked: live trials deferred; eight Hermes processes prevent log isolation. |
| SRJ-2-T2 | SRJ-2 | SRJ-2-T1 | Write the Step 2 change; review. | pending | Review reaches zero issues. | Not started. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SRJ-1-AC1 | unverified | Not run | Not recorded | Pilot test | None. Cause read from diag1 samples and source only. | Run SRJ-1-T2. |
| SRJ-1-AC2 | unverified | Not run | Not recorded | Pilot test | None. | Run SRJ-1-T2. |
| SRJ-1-AC3 | unverified | Not run | Not recorded | STE-T8 harness | Defect seen in diag1 samples on `186331488fd`. | Run SRJ-1-T3 when live trials resume. |

## Rollout and recovery

Not applicable: no durable data or deployment change. Recovery is a revert of the one changed
condition.

## Open decisions

1. The Step 2 change for SRJ-2 is unknown until SRJ-2-T1.
2. Whether `test_downward_movement_resumes_follow_only_in_bottom_zone` starts from `PINNED` is
   unchecked; SRJ-1-T2 reads it first.

---

## Test file layout

```python
# tests/tui/test_scroll_rejoin_pinned.py

class TestSRJ1PinnedDownward: ...   # 4 tests
# Total: 4 tests
```
