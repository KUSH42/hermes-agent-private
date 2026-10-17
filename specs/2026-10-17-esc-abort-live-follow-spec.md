# Output Pane — Esc Abort Keeps Live Follow Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `45d31f20fc9`
**Concept owners:** `docs/project_output_pane_spec.md` (OutputPanel anchor contract); follow-state rules in [output-pane scroll-lock spec](2026-10-10-output-pane-scroll-lock-spec.md) SL-1 behavior table (DRAFT since 2026-10-17; amended by SRJ-1).
**Addresses:** STE-T8 finding 5 ([live-terminal.md](stream-effects-verification/live-terminal.md#findings-outside-the-effect-pipeline))
**Test file:** `tests/tui/test_esc_abort_live_follow.py`
**Estimated tests:** 3 (final names depend on EAF-1-T1)

---

## Summary

In 1 of 7 STE-T8 smoke runs, the Esc abort changed `OutputPanel.scroll_state` from `pinned` to
`anchored`. The next turn then streamed below the viewport ("↓ 678 new" at 44 s). The SL-1
behavior table allows `ANCHORED` only after upward user movement or downward movement that
leaves more than two rows. An Esc abort is neither, so the state must stay `PINNED`. The writer
is not yet known; this spec first finds it, then fixes it.

## Scope and owners

In scope: the Esc interrupt path (`hermes_cli/tui/services/keys.py:335-358`, which calls
`agent.interrupt()`, `OutputPanel.flush_live()`, and writes "⚡ Interrupting..."), and every
writer of `ScrollState.ANCHORED`.

Out of scope: browse mode, `JUMPED` transitions, and the Space pause command, except as
candidate writers to rule out.

The SL-1 table already owns the required behavior. This spec adds no follow-state rule and needs
no concept change.

---

## EAF-1 — Esc abort at the live edge must keep `PINNED`

### Problem

Observed: 80×24, `hermes` skin, normal motion, control run of the `nier` pair. `scroll_state` was
`pinned` immediately before Esc and `anchored` 1.5 s after it, 24 s after the wheel rejoin. Cause
not established.

Writers of `ANCHORED` at `45d31f20fc9` (source search; no other writer found):

| Writer | Location | Condition |
|---|---|---|
| `_user_scrolled_up = True` | `widgets/output_panel.py:127-142` | No caller in `hermes_cli/tui` or `cli.py` writes `True` |
| `action_pause_scroll` | `widgets/output_panel.py:146-157` | Space while streaming and `PINNED` |
| `watch_scroll_y` | `widgets/output_panel.py:252-260` | `_user_scroll_token` set, not a layout clamp, `scroll_y` changed |
| `HistoryWindow.load_page` | `transcript/window.py:1322-1326` | Any page load while `PINNED` |
| `HistoryWindow.scroll_to_locator` | `transcript/window.py:1412-1421` | Scrollbar range navigation |

Ruled out by reading: a stale `_user_scroll_token`. A non-animated `_scroll_by_user` clears the
token after the next refresh (`textual/widget.py:2820-2821` calls `on_complete` through
`call_after_refresh`).

### Fix

Step 1 (diagnosis, no product change): use the STE-T8 probe
(`specs/stream-effects-verification/live_terminal/probe/sitecustomize.py`), whose wrapper on
`OutputPanel.watch_scroll_state` records, for each `PINNED` → `ANCHORED` transition, the
monotonic time and the Python stack (`traceback.format_stack()`) into the run's sample dump.
Run Esc-abort repetitions until one transition is captured.

Step 2 (fix): change the writer that the stack names so that it does not leave `PINNED` for a
change that is not user movement. The exact change is an open decision until Step 1 names the
writer. This spec returns to review with the change written out before approval.

### Behavior table

| Event | State before | Expected state after |
|---|---|---|
| Esc abort during streaming | `PINNED` | `PINNED` |
| Esc abort during streaming | `ANCHORED` | `ANCHORED` |
| Content shrink after abort (live tail removed) | `PINNED` | `PINNED`, viewport at the new bottom |
| Second prompt after abort | `PINNED` | `PINNED`; the new turn is visible |

### Acceptance criteria

- **EAF-1-AC1.** Precondition: real `hermes` in tmux (`TERM=tmux-256color`, 80×24 and 160×48,
  Linux), STE-T8 fake server, wheel rejoin at 14 s, pane `pinned`. Action: Esc at 38 s, second
  prompt at 40 s, repeated 30 times per size. Result: `scroll_state` is `pinned` 1.5 s after
  every Esc, and the second turn's last segment is on screen. Fails on any `anchored` result.
  Verification: STE-T8 harness `abort_kept_live_follow` assertion; record the run directory here.
- **EAF-1-AC2.** Precondition: the call path that Step 1 identifies, reproduced in a mounted app.
  Action: run that path through the real entry point (the Esc key). Result: state stays `PINNED`.
  Fails if the regression test passes on `45d31f20fc9`. Verification: Pilot test in the test file.

### Tests (3)

- `test_regression_eaf_1_esc_abort_keeps_pinned` — the Step 1 path keeps `PINNED`; a user who
  is following the stream must see the next turn.
- `test_eaf1_esc_abort_keeps_anchored` — an anchored pane stays anchored; the abort must not
  move a user who scrolled up.
- `test_eaf1_shrink_after_abort_follows_bottom` — the live tail removal keeps the viewport at
  the new bottom while `PINNED`.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| EAF-1-T1 | EAF-1-AC2 | None | Repeat Esc-abort runs with the existing probe wrapper on `watch_scroll_state` (harness only; already in `sitecustomize.py:140-144`, stack depth 14). | pending | At least one `PINNED` → `ANCHORED` stack captured. | Blocked: the user defers live trials (2026-10-17); eight Hermes processes prevent log isolation. |
| EAF-1-T2 | EAF-1-AC2 | EAF-1-T1 | Write the Step 2 change into this spec; review. | pending | Spec review reaches zero issues. | Not started. |
| EAF-1-T3 | EAF-1-AC1, EAF-1-AC2 | EAF-1-T2 and approval | Implement and add the three tests. | pending | Tests pass; regression test fails on `45d31f20fc9`. | Not started. |
| EAF-1-T4 | EAF-1-AC1 | EAF-1-T3 | 30 tmux runs per size. | pending | 60 of 60 runs keep `pinned`. | Not started. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| EAF-1-AC1 | unverified | Not run | Not recorded | STE-T8 harness repetitions. | Defect observed in 1 of 7 smoke runs on `ce5e94a5540` (live-terminal.md finding 5). | Run EAF-1-T4. |
| EAF-1-AC2 | unverified | Not run | Not recorded | Pilot regression test. | No evidence yet. | Run EAF-1-T1 first. |

## Rollout and recovery

Not applicable: no durable data or deployment change.

## Open decisions

1. The writer and the exact Step 2 change are unknown until EAF-1-T1. The spec cannot be
   approved before EAF-1-T2.

---

## Test file layout

```python
# tests/tui/test_esc_abort_live_follow.py

class TestEAF1EscAbortFollow: ...   # 3 tests
# Total: 3 tests
```
