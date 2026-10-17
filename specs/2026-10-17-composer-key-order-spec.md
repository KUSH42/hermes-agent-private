# Composer — Key Arrival Order Spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-17
**Branch base:** `dev`
**Source revision:** `45d31f20fc9` (Textual 8.2.8 in `venv/`)
**Concept owners:** `docs/composer-concept.md` "Keys by state" and "Cross-surface couplings" (TextArea inheritance). Neither clause states key order; see Scope.
**Addresses:** STE-T8 finding 1 ([live-terminal.md](stream-effects-verification/live-terminal.md#findings-outside-the-effect-pipeline))
**Test file:** `tests/tui/test_composer_key_order.py`
**Estimated tests:** 4

---

## Summary

When the app is busy, an editing key followed quickly by a printable key can apply in the wrong
order. BSpace then a character leaves the input unchanged, because the character is inserted
first and BSpace then deletes it. This spec makes the composer apply its own editing bindings in
key arrival order.

## Scope and owners

In scope: `HermesInput._on_key` (`hermes_cli/tui/input/widget.py`) and the non-priority bindings
that `HermesInput` inherits from Textual's `TextArea`.

Out of scope: App-level and Screen-level non-priority bindings that insert no text, priority
bindings (Textual already resolves them before it forwards the key), and paste.

Concept: `docs/composer-concept.md` states which action each key runs, not the order of actions.
Recommended amendment, for the concept owner to approve: "The composer applies keys in arrival
order, including inherited TextArea bindings." This spec does not change the concept.

---

## KO-1 — Resolve the composer's own bindings in arrival order

### Problem

Textual forwards a key from the App to the focused widget (`textual/app.py:4136-4138`). The
focused `TextArea` inserts a printable key in its own `_on_key`. A non-priority binding, such as
`TextArea`'s `backspace` → `delete_left` (`textual/widgets/_text_area.py:351`), runs only in
`App._on_key` (`textual/app.py:4341-4343`), after the event has bubbled back from the composer
to the App through each parent's message queue.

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

The same order applies to every inherited non-priority `TextArea` binding: `left`, `right`, `up`,
`down`, `home`/`ctrl+a`, `end`/`ctrl+e`, `ctrl+left`, `ctrl+right`, `pageup`, `pagedown`,
`backspace`, `ctrl+w`/`ctrl+backspace`/`alt+backspace`, `delete`/`ctrl+d`, `alt+delete`,
`ctrl+x`. `HermesInput.BINDINGS` with `priority=True` (`widget.py:106-117`) are not affected.

### Fix

In `HermesInput._on_key`, immediately before `await super()._on_key(event)` (`widget.py:928`),
resolve a non-printable key that has a binding on this widget through the same chain that
`App._on_key` uses, and stop the event if a binding ran:

```python
        # KO-1: App._on_key resolves non-priority bindings only after the key bubbles back
        # (textual/app.py:4341), so a later printable key could be inserted first.
        if not event.is_printable and self._bindings.key_to_bindings.get(key):
            if await self.app._check_bindings(key):
                event.stop()
                event.prevent_default()
                return

        await super()._on_key(event)
```

`App._check_bindings(key)` walks `screen._modal_binding_chain` from the focused widget upward and
honors `check_action` through `run_action`, which matches `App._on_key`. The earlier branches of
`_on_key` (Enter, Esc, completion navigation, history ↑/↓, bash-mode BSpace, the `c` copy key)
keep running first and are unchanged. `_check_bindings` is a private Textual API; the test
`test_ko1_app_check_bindings_signature` pins its use to Textual 8.2.8.

### Behavior table

| Keys sent in one burst | Composer text before | Expected text after |
|---|---|---|
| `BSpace`, `x` | `ab` | `ax` |
| `left`, `x` | `ab` (cursor at end) | `axb` |
| `ctrl+w`, `x` | `ab cd` | `ab x` |
| `x`, `BSpace` | `ab` | `ab` |
| `BSpace` when an earlier branch handles it (bash mode, col 1) | `!ls` | `ls` (unchanged behavior) |

### Acceptance criteria

- **KO-1-AC1.** Precondition: mounted app, composer focused and holding `ab`, cursor at end.
  Action: post the Key events of each burst row in the table to the App in one call, with no
  pause between them. Result: the composer text equals the "after" column. Fails if any row
  differs. Verification: Pilot (`run_test`) test, `tests/tui/test_composer_key_order.py`.
- **KO-1-AC2.** Precondition: real `hermes` in tmux (`TERM=tmux-256color`, 80×24, Linux), the
  STE-T8 fake server streaming, pane scrolled up. Action: send `Ł`, then `BSpace` and `Ø` with no
  delay through `tmux send-keys`, 40 times. Result: every attempt leaves `Ø` as the composer text.
  Fails on any attempt that leaves the input empty. Verification: tmux procedure recorded in this
  spec's evidence table, with the pane capture of each attempt.

### Tests (4)

- `test_ko1_backspace_then_char_keeps_char` — BSpace then `x` in one burst gives `ax`; fast
  corrections must not lose typed characters.
- `test_ko1_cursor_key_then_char_inserts_at_moved_cursor` — `left` then `x` gives `axb`; cursor
  keys must apply before the next insertion.
- `test_ko1_branch_keys_keep_existing_handling` — bash-mode BSpace at col 1 still exits bash
  mode, and ↑ at the first row still loads history; the fix must not bypass earlier branches.
- `test_ko1_app_check_bindings_signature` — `App._check_bindings` exists and takes
  `(key, priority=False)`; a Textual upgrade that changes the private API must fail loudly.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| KO-1-T1 | KO-1-AC1 | None | Add the four tests; confirm the first two fail on `45d31f20fc9`. | pending | `scripts/run_tests.sh tests/tui/test_composer_key_order.py`; 2 fail before the fix. | Not run; spec is DRAFT. |
| KO-1-T2 | KO-1-AC1 | KO-1-T1 | Add the KO-1 block to `HermesInput._on_key`. | pending | Same command; 4 pass. Targeted composer files show no new failures against baseline. | Not run. |
| KO-1-T3 | KO-1-AC2 | KO-1-T2 | Run the tmux procedure. | pending | 40 of 40 attempts keep `Ø`. | Not run; must not overlap a running STE-T8 matrix. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| KO-1-AC1 | unverified | Not run | Not recorded | Pilot test file above. | No evidence yet. | Run KO-1-T1 and KO-1-T2. |
| KO-1-AC2 | unverified | Not run | Not recorded | tmux procedure in KO-1-AC2. | No evidence yet. | Run KO-1-T3. |

## Rollout and recovery

Not applicable: no durable data or deployment change. Revert the KO-1 block to restore the
previous order.

## Open decisions

1. Approve the use of the private `App._check_bindings`. The alternative is to copy its loop into
   `HermesInput`, which duplicates Textual's binding-chain rule (engineering rule 15).

---

## Test file layout

```python
# tests/tui/test_composer_key_order.py

class TestKO1ArrivalOrder: ...   # 4 tests
# Total: 4 tests
```
