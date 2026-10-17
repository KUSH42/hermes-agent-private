# Composer — Key Arrival Order Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `5f6af5036f0` (Textual 8.2.8 in `venv/`)
**Concept owners:** `docs/composer-concept.md` "Keys by state", "Ctrl+C and interrupt", and "Cross-surface couplings" (TextArea inheritance). No clause states key order; see Scope.
**Addresses:** STE-T8 finding 1 ([live-terminal.md](stream-effects-verification/live-terminal.md#findings-outside-the-effect-pipeline))
**Test file:** `tests/tui/test_composer_key_order.py`
**Estimated tests:** 6 (one parametrized over the 7 behavior-table rows)

---

## Summary

When the app is busy, an editing key followed quickly by a printable key can apply in the wrong
order. BSpace then a character leaves the input unchanged, because the character is inserted
first and BSpace then deletes it. This spec makes the composer apply a named set of editing keys
in arrival order.

## Scope and owners

In scope: `HermesInput._on_key` (`hermes_cli/tui/input/widget.py`) and the keys in
`_ARRIVAL_ORDER_KEYS` (KO-1 Fix).

Out of scope: every other non-priority binding, including the keys that `KeysService.dispatch_key`
(`hermes_cli/tui/services/keys.py:82`) handles (`ctrl+c` per the concept's "Ctrl+C and
interrupt", `ctrl+shift+arrows`, `up`, `down`, `tab`, `escape`), selection keys, undo, paste, and
priority bindings (Textual resolves them before it forwards the key).

Concept: `docs/composer-concept.md` states which action each key runs, not the order of actions.
Recommended amendment, for the concept owner to approve: "The composer applies editing keys in
arrival order." This spec does not change the concept.

---

## KO-1 — Resolve the composer's editing keys in arrival order

### Problem

Textual forwards a key from the App to the focused widget (`textual/app.py:4135-4137`). The
focused `TextArea` inserts a printable key in its own `_on_key`. A non-priority binding, such as
`TextArea`'s `backspace` → `delete_left` (`textual/widgets/_text_area.py:351`), runs only after
the event has bubbled back from the composer to the App: first `HermesApp.on_key`
(`hermes_cli/tui/app.py:2741`, which calls `KeysService.dispatch_key`), then `App._on_key`
(`textual/app.py:4341-4343`):

```python
# textual/app.py:4341
async def _on_key(self, event: events.Key) -> None:
    if not (await self._check_bindings(event.key)):
        await dispatch_key(self, event)
```

If the next key reaches the composer queue before the bubbled BSpace reaches the App, the
composer inserts the character first. Evidence: a key trace in STE-T8 shows
`TextArea._on_key('Ł')` before `action_delete_left`; reproduced 2 of 3 times in a pane scrolled
up during streaming.

### Fix

Add `import time` (the module has none), a module constant, and, in `HermesInput._on_key`, immediately before
`await super()._on_key(event)` (`widget.py:928`), a block that resolves these keys at once:

```python
# KO-1: editing keys that KeysService.dispatch_key never handles; resolved on arrival.
_ARRIVAL_ORDER_KEYS = frozenset({
    "backspace", "delete", "left", "right", "home", "end", "ctrl+left", "ctrl+right",
    "ctrl+w", "ctrl+backspace", "alt+backspace", "alt+delete",
})
```

```python
        # KO-1: App._on_key resolves non-priority bindings only after the key bubbles back
        # (textual/app.py:4341), so a later printable key could be inserted first.
        if key in _ARRIVAL_ORDER_KEYS and self.has_focus:
            self._restart_blink()
            if await self.app._check_bindings(key):
                # The stopped event does not reach dispatch_key; keep its F4 timestamp
                # (owner: services/keys.py:96).
                self.app._last_keypress_time = time.monotonic()
                event.stop()
                event.prevent_default()
                return

        await super()._on_key(event)
```

`App._check_bindings(key)` walks `screen._modal_binding_chain` from the focused widget, which the
`has_focus` guard makes the composer, and honors `check_action` through `run_action`, as
`App._on_key` does. `dispatch_key` names none of the keys in `_ARRIVAL_ORDER_KEYS` (grep of
`services/keys.py`), so stopping the event changes no `dispatch_key` behavior except the F4
timestamp, which the block sets. `_restart_blink()` preserves the inherited
`TextArea._on_key` cursor reset before local binding execution; when the
binding consumes the key, the superclass handler no longer runs. The earlier branches of `_on_key` (Enter, Esc, completion
navigation, history ↑/↓, bash-mode BSpace, the `c` copy key) keep running first and are
unchanged. `_check_bindings` is private; `test_ko1_app_check_bindings_signature` pins its
signature. The alternative, copying its loop into `HermesInput`, would duplicate Textual's
binding-chain rule (engineering rule 15). Decision (2026-10-17): use the private API.

### Behavior table

| Keys sent | Composer text and cursor before | Expected text after |
|---|---|---|
| `backspace`, `x` | `ab`, cursor at end | `ax` |
| `left`, `x` | `ab`, cursor at end | `axb` |
| `ctrl+w`, `x` | `ab cd`, cursor at end | `ab x` |
| `delete`, `x` | `ab`, cursor at column 1 | `ax` |
| `x`, `backspace` | `ab`, cursor at end | `ab` |
| `backspace` (bash-mode branch) | `!ls`, bash mode, cursor at column 1 | `ls`, bash mode off (unchanged behavior) |
| `backspace`, `x`, composer not focused (output panel focused) | `ab` | `ab`; the keys take their non-composer path |

### Acceptance criteria

- **KO-1-AC1.** Precondition: mounted app (`run_test`), each row's composer state set, focus as
  the row states. Action: for each key in the row, call
  `app.post_message(events.Key(key, character))` with no await between the calls, then
  `await pilot.pause()`. Result: the composer text equals the row's "after" column. Fails if any
  row differs. Verification: the parametrized Pilot test.
- **KO-1-AC2.** Precondition: real `hermes` in tmux (`TERM=tmux-256color`, 80×24, Linux), the
  STE-T8 fake server streaming, pane scrolled up. Action, 40 times: clear the composer with
  Ctrl+U, send `Ł`, wait 200 ms, then send `BSpace` and `Ø` in one `tmux send-keys` call; capture
  the pane. Result: the composer text is `Ø` in 40 of 40 attempts. Fails on any other text,
  including `Ł`. Verification: tmux procedure recorded in this spec's evidence table.

### Tests (6)

- `test_ko1_burst_order_matches_table` — parametrized over the 7 table rows; fast corrections must
  not lose typed characters, and unfocused or branch-handled keys keep their path.
- `test_ko1_editing_key_updates_last_keypress_time` — call the focused
  composer's `_on_key` directly with `backspace`, without posting through
  the app. Patch `KeysService.dispatch_key` with a recorder that must stay
  uncalled. Assert the event is stopped and default-prevented, and
  `app._last_keypress_time` advances. A locally consumed key must not
  silence F4 notifications.
- `test_ko1_ctrl_c_still_reaches_dispatch_key` — with a composer selection, `ctrl+c` still runs
  the `dispatch_key` branch (`services/keys.py:198`); the concept's interrupt rows must not change.
- `test_ko1_editing_key_restores_hidden_cursor` — with `cursor_blink=True`
  and `_cursor_visible=False`, a locally handled editing key makes the
  cursor visible and resets its blink timer; editing must show the cursor.
- `test_ko1_delete_precedes_following_printable_key` — post `delete`, then
  `x` without an intervening await. Record calls to `action_delete_right`
  and the printable insertion; assert deletion occurs first. Row 4's text
  result alone is identical when those two actions are reversed.
- `test_ko1_app_check_bindings_signature` — `App._check_bindings` exists and takes
  `(key, priority=False)`; a Textual upgrade that changes the private signature must fail loudly.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| KO-1-T1 | KO-1-AC1 | None | Baseline run, then add the six tests. | complete | Baseline: `scripts/run_tests.sh tests/tui/test_hermes_input.py tests/tui/test_composer_defects.py tests/tui/test_aud2_in_input_composer.py tests/tui/test_focus_nav_invariants.py` on the tree before the KO-1 block; record counts. New file before the block: rows 1–3 fail; the direct-handler timestamp test fails because the composer does not consume the key or update the timestamp itself. | Baseline: 98 passed, 11 failed; `composer-key-order-verification/baseline.log`. Before-fix: 5 failed / 7 passed; delete trace observed wrong insertion API and is corrected. |
| KO-1-T2 | KO-1-AC1 | KO-1-T1 | Add `_ARRIVAL_ORDER_KEYS` and the KO-1 block. | complete | New file, including the delete action trace and cursor visibility checks, passes; the baseline command shows no new failures. | Six individual test commands pass (12 cases). Final bounded run: 110 passed / same 11 baseline failures, no skips. Mutation without local handling fails the corrected delete trace. |
| KO-1-T3 | KO-1-AC2 | KO-1-T2 | Run the tmux procedure. | complete | 40 of 40 attempts leave `Ø`. | 40/40 pass in Linux tmux, 80×24; exact composer state and pane captures agree while anchored and streaming. See `composer-key-order-verification/terminal-result.json`. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| KO-1-AC1 | passed | `c48b8da41a5` plus KO source/test diff | Linux, Python 3.11.13, Textual 8.2.8 | Six individually selected tests, final bounded run, and delete-order mutation. | `composer-key-order-verification/`: 12 new cases pass; final 110 passed / same 11 failures, zero skips. | Full TUI suite excluded by project rule; KO-1-AC2 remains open. |
| KO-1-AC2 | passed | `c48b8da41a5` plus KO source/test diff | Linux, tmux-256color, 80×24, Python 3.11.13, Textual 8.2.8 | `composer-key-order-verification/live_probe.py` | 40/40 pass; `composer-key-order-verification/terminal-result.json`. | Real provider and latency target remain outside this criterion. |

## Rollout and recovery

Not applicable: no durable data or deployment change. Revert the KO-1 block to restore the
previous order.

## Open decisions

None.

## Change control

If an `APPROVED` or `IMPLEMENTED` spec changes required behavior, set `Status` back to `DRAFT`
and follow the "Change control" section of `docs/spec-template.md`.

---

## Test file layout

```python
# tests/tui/test_composer_key_order.py

class TestKO1ArrivalOrder: ...   # 6 tests (1 parametrized x 7)
# Total: 6 tests
```

## Review record

Pass 1 fixed nine findings in the preceding session. Pass 2 reports
0 HIGH, 1 MEDIUM, and 0 LOW findings. The MEDIUM is applied: the timestamp
test now calls the composer handler directly and proves that no app
dispatch supplies the timestamp. Normal app dispatch already updates it,
so an app-posted key alone cannot verify the new local handling. No
finding is rejected. Pass 3 reports 0 HIGH, 2 MEDIUM, and 0 LOW findings;
both are applied. Local handling restores the inherited cursor blink
reset. Delete order gets an action-trace test; row 4 remains behavior
coverage without a required baseline failure. No finding is rejected.
Pass 4 reports 0 HIGH, 0 MEDIUM, and 1 LOW finding. The LOW is
applied: KO-1-T1 now names six tests, matching the Tests section. No
finding is rejected.

Pass 4's total equals pass 2's total (one). Under the review trend rule
in AGENTS.md, the loop stops at no HIGH or MEDIUM and fixes LOW without
another pass. The review is closed with zero remaining findings; Status
is APPROVED. Initial passes used: 4 of 10. Implementation has not started;
runtime acceptance remains unverified.

Implementation checkpoint: KO-1-T1 and KO-1-T2 are complete. Existing silent
catches in `input/widget.py` retain their exception-rationale comments; no
exception handling changes. The private binding API remains pinned by its
signature test. Ruff F821/F841/F811 passes for the changed KO paths.
