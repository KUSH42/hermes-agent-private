# TAUD-7 — Composer Alt+Up Routing Decision Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** COMP-3 (also closes TAUD-16 COMP-18 deferral)
**Test file:** `tests/tui/test_composer_alt_up_routing.py`
**Estimated tests:** 4 new (plus deletions in two existing test files — see below)

---

## Summary

Two contradictory semantics share the `action_history_prev_prompt` / `action_history_next_prompt` names in `hermes_cli/tui/input/widget.py`. The BINDINGS entries dispatch to `app.action_jump_turn_prev/next` (output-pane turn jump), while `_history_navigate_skip_cmds` in `_HistoryMixin` implements history-skip navigation that was never wired to any binding.

The function names (`history_prev_prompt`) and the section comment at `widget.py:987` ("History skip-command navigation") both suggest skip semantics, but the bodies call the turn-jump app action. Resolve by picking the semantic the user actually receives today, not by reading function names.

**Note on TAUD-16 / COMP-18.** `taud16-composer-concept-drift.md` (COMP-18) explicitly deferred the routing decision to TAUD-7: "When TAUD-7 resolves — if TAUD-7 deletes `_history_navigate_skip_cmds`: COMP-18 requires no doc change." Option A (below) deletes the function; therefore the TAUD-16 COMP-18 clause is resolved without any further doc change to `composer-concept.md` beyond the new §17 changelog entry this spec adds.

---

## COMP-3 — Pick semantic; delete the dead branch

### Problem

`hermes_cli/tui/input/widget.py:987-995` contains:

```python
# --- History skip-command navigation ---

def action_history_prev_prompt(self) -> None:
    """Alt+Up: jump to the previous turn."""
    self.app.action_jump_turn_prev()

def action_history_next_prompt(self) -> None:
    """Alt+Down: jump to the next turn."""
    self.app.action_jump_turn_next()
```

The BINDINGS at `widget.py:108-109`:

```python
Binding("alt+up",   "history_prev_prompt", "", show=False, priority=True),
Binding("alt+down", "history_next_prompt", "", show=False, priority=True),
```

The action name `history_prev_prompt` (BINDINGS key) maps to method `action_history_prev_prompt` (by Textual convention). The method delegates to `app.action_jump_turn_prev()` — an output-pane turn-jump, not a history navigation.

Meanwhile, `_history_navigate_skip_cmds` in `hermes_cli/tui/input/_history.py:319-343` implements history skip (navigate history, skipping `/` and `!` entries). It has no binding and is not called from any production code path — it is called only from two test files (`tests/tui/test_input_mode_safety.py` lines 543, 551, 560, 568, 571, 578, 586, 595, 603 and `tests/tui/test_audit3_draft_unification.py` lines 59, 157, 161, 218, 220, 232).

### Decision required

**Option A: keep current shipped behaviour (output-pane turn jump).**
- Rename `action_history_prev_prompt` → `action_jump_turn_prev_from_composer` in `widget.py`.
- Rename `action_history_next_prompt` → `action_jump_turn_next_from_composer` in `widget.py`.
- Update the BINDINGS action-name strings to match (same file).
- Remove the misleading section comment `# --- History skip-command navigation ---` at `widget.py:987`.
- Delete `_history_navigate_skip_cmds` from `hermes_cli/tui/input/_history.py:319-343` entirely.
- Delete all test code that calls `_history_navigate_skip_cmds` in `tests/tui/test_input_mode_safety.py` and `tests/tui/test_audit3_draft_unification.py`.
- Update composer-concept drift §17 to document Alt+Up = turn jump.

**Option B: switch to history-skip-cmds semantics.**
- Re-route bindings to call `_history_navigate_skip_cmds(-1)` / `(+1)` from the action bodies.
- Keep `_history_navigate_skip_cmds`.
- Delete the `app.action_jump_turn_*` dispatch from those methods.
- Document Alt+Up = history skip in concept §17.

**Recommendation: Option A.** Shipped behaviour is the source of truth; deleting dead skip-cmd code is safer than changing user-visible behaviour.

### Fix (Option A)

**Step 1 — Rename action methods and update BINDINGS (`hermes_cli/tui/input/widget.py`)**

At `widget.py:101-110`, the BINDINGS list currently has:

```python
Binding("alt+up",   "history_prev_prompt", "", show=False, priority=True),
Binding("alt+down", "history_next_prompt", "", show=False, priority=True),
```

Change to:

```python
Binding("alt+up",   "jump_turn_prev_from_composer", "", show=False, priority=True),
Binding("alt+down", "jump_turn_next_from_composer", "", show=False, priority=True),
```

At `widget.py:987-995`, replace:

```python
# --- History skip-command navigation ---

def action_history_prev_prompt(self) -> None:
    """Alt+Up: jump to the previous turn."""
    self.app.action_jump_turn_prev()

def action_history_next_prompt(self) -> None:
    """Alt+Down: jump to the next turn."""
    self.app.action_jump_turn_next()
```

With:

```python
def action_jump_turn_prev_from_composer(self) -> None:
    """Alt+Up: jump to the previous turn in the output pane."""
    self.app.action_jump_turn_prev()

def action_jump_turn_next_from_composer(self) -> None:
    """Alt+Down: jump to the next turn in the output pane."""
    self.app.action_jump_turn_next()
```

**Implementation amendment (CMO3-12 modal guard, 2026-05-16 reconciliation).**
Shipped code (`hermes_cli/tui/input/widget.py:1101-1111`) adds an early
return when a focus-capturing modal is active — preserving keyboard
ownership for approval/clarify/sudo/secret prompts that overlay the
composer:

```python
def action_jump_turn_prev_from_composer(self) -> None:
    """Alt+Up: jump to the previous turn in the output pane."""
    if self.app.has_focus_capturing_modal():
        return  # CMO3-12: modal owns the keyboard
    self.app.action_jump_turn_prev()
```

Tests must stub `app.has_focus_capturing_modal.return_value = False` for
the jump call to fire (default MagicMock returns a truthy Mock).

**Step 2 — Delete `_history_navigate_skip_cmds` (`hermes_cli/tui/input/_history.py`)**

Delete lines 319-343 (the entire `_history_navigate_skip_cmds` method body) from `_history.py`. No other production code calls this method.

**Step 3 — Delete tests that call `_history_navigate_skip_cmds`**

- In `tests/tui/test_input_mode_safety.py`: delete the test class (or individual tests) that call `_history_navigate_skip_cmds` at lines 543, 551, 560, 568, 571, 578, 586, 595, 603. These are all in a single block testing the skip-nav behaviour that is being removed.

- In `tests/tui/test_audit3_draft_unification.py`: remove the `_history_navigate_skip_cmds` binding from `_bind()` at line 59, and delete all test methods that call it (lines 155-232). Keep any other tests in those files that do not reference `_history_navigate_skip_cmds`.

**Step 4 — Concept changelog (`docs/composer-concept.md`)**

Append a new entry to the `## Changelog` section (at the top of the entry list, before the existing `v1.0` entry) in `docs/composer-concept.md`:

> - **v1.1 (2026-05-12)** — TAUD-7: §17 added (Alt+Up / Alt+Down in composer = output-pane turn jump). `_history_navigate_skip_cmds` (skip `/` and `!` history entries) removed from `_HistoryMixin` — never wired to a binding. `action_history_prev_prompt` / `action_history_next_prompt` renamed to `action_jump_turn_prev_from_composer` / `action_jump_turn_next_from_composer` to match actual behaviour. Closes TAUD-16 COMP-18 deferral.

Also add §17 as a new entry at the end of the `## Known drift / gotchas` section (after §16, before the closing `---`):

> 17. **Alt+Up / Alt+Down in composer = output-pane turn jump.** These bindings delegate to `app.action_jump_turn_prev()` / `app.action_jump_turn_next()`. They are composer-owned bindings that proxy the app-level turn navigation; they do not navigate history entries. `_history_navigate_skip_cmds` (which would have skipped `/` and `!` entries) was removed in TAUD-7 as it had no binding and no production callers.

### Known callers — old method names

Before the rename, the only references to `action_history_prev_prompt` and `action_history_next_prompt` are:

| Location | Reference | Action on rename |
|---|---|---|
| `hermes_cli/tui/input/widget.py:108` | `Binding(... "history_prev_prompt" ...)` | Update to `"jump_turn_prev_from_composer"` |
| `hermes_cli/tui/input/widget.py:109` | `Binding(... "history_next_prompt" ...)` | Update to `"jump_turn_next_from_composer"` |
| `hermes_cli/tui/input/widget.py:989` | method definition | Rename |
| `hermes_cli/tui/input/widget.py:993` | method definition | Rename |

No keybinding config files (`.tcss`, `.yaml`, `.json`) reference the old action names. No test file references the old method names (confirmed by the grep guard test below).

### Tests (4 new)

- `test_alt_up_jumps_turn_in_output_pane` — fire Alt+Up on a `HermesInput` instance (mock `app`); assert `app.action_jump_turn_prev` was called once.
- `test_alt_down_jumps_turn_forward` — fire Alt+Down; assert `app.action_jump_turn_next` was called once.
- `test_history_navigate_skip_cmds_removed` — AST assert: `_history_navigate_skip_cmds` is not present as a method name anywhere in `hermes_cli/tui/input/_history.py`.
- `test_no_unbound_action_history_prev_prompt_references` — grep guard: no line in `hermes_cli/` (all `.py` files) contains the string `action_history_prev_prompt` or `action_history_next_prompt`. (Worktrees excluded.)

### Concept changelog

See Step 4 above. Target file: `docs/composer-concept.md` (relative to project root `hermes_cli/tui/`'s parent). Section: `## Known drift / gotchas` for the new §17 item; `## Changelog` for the version bump entry.

---

## Implementation order

1. **Step 2** — Delete `_history_navigate_skip_cmds` from `_history.py:319-343`.
2. **Step 3** — Delete callers in `test_input_mode_safety.py` and `test_audit3_draft_unification.py`.
3. **Step 1** — Rename methods and BINDINGS in `widget.py`.
4. **Step 4** — Add §17 and v1.1 changelog entry to `docs/composer-concept.md`.
5. **Write** `tests/tui/test_composer_alt_up_routing.py` with the 4 new tests.
6. **Verify** with targeted run: `pytest tests/tui/test_composer_alt_up_routing.py tests/tui/test_input_mode_safety.py tests/tui/test_audit3_draft_unification.py`.

> Use `EnterWorktree` / `ExitWorktree` for this implementation (touches 5 files across 3 modules).
