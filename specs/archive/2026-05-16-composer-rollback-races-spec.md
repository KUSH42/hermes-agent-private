# Composer §15 drift + suppression-flag leak + rollback races Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Composer audit M1–M5 + concept §15
**Test file:** `tests/tui/test_composer_rollback_races.py`
**Estimated tests:** 14

---

## Summary

Five MED defects in `hermes_cli/tui/input/`: a suppression flag set on an early-return path silently swallows the next keystroke; `_draft_stash` clearance in rev-search is documented-but-not-implemented (concept §15); save-to-history rollback misses the mkdir-failure path; the PICKER→NONE rollback skips `_path_overlay_pending` cleanup; and the deferred-OVERLAY-promotion window has no specified Up/Down behavior.

---

## CO-1 — Don't poison `_suppress_autocomplete_once` on early-return

### Problem
`hermes_cli/tui/input/widget.py:898-915` `action_history_prev`. The slash-only branch (lines 899-901) sets `self._suppress_autocomplete_once = True` but does NOT return — execution falls through to the guard `if self.disabled or not self._history: return` (line 905). When history is empty the method returns there without calling `_history_load`, leaving suppression set. On the next keystroke `_update_autocomplete` (called from `on_text_area_changed`) consumes the flag and skips opening the completion overlay, silently swallowing it.

### Fix
Move the `self._suppress_autocomplete_once = True` assignment (currently line 901) to AFTER the `if self.disabled or not self._history: return` guard (line 905), so it is only set when a `_history_load` call will actually execute.

### Tests
- `test_history_prev_empty_history_does_not_set_suppression` — set up widget with empty `_history`; ensure `_completion_overlay_slash_only()` returns True; call `action_history_prev()`; assert `_suppress_autocomplete_once is False`.
- `test_history_prev_loads_entry_sets_suppression_until_next_change` — set up widget with one history entry; ensure `_completion_overlay_slash_only()` returns True; call `action_history_prev()`; assert `_suppress_autocomplete_once is True` (flag set); then call `_update_autocomplete()` directly (the consumer); assert `_suppress_autocomplete_once is False` (flag cleared on next change).

---

## CO-2 — Clear `_draft_stash` at `action_rev_search` entry (concept §15 closure)

### Problem
`hermes_cli/tui/input/_history.py:215-245`. `docs/composer-concept.md` §15 v1.4 explicitly names this as PARTIALLY CLOSED, deferred to v1.5. Entering rev-search via Ctrl+R with an existing stash, then aborting via no-match (so `_exit_rev_mode` is never called), leaves a stale `_draft_stash`. `_exit_rev_mode` (line 271) does clear `_draft_stash` (line 282), but the no-match path returns from `action_rev_search` before reaching `_exit_rev_mode`.

### Fix
Add `self._draft_stash = None` immediately inside the `if not self._rev_mode:` branch at the top of `action_rev_search` (line 218, before the mode-entry assignments), mirroring the clear already present in `_exit_rev_mode` line 282.

### Tests
- `test_rev_search_entry_clears_stash` — set `_draft_stash = "some text"`, set `_rev_mode = False`; call `action_rev_search()`; assert `_draft_stash is None`.
- `test_rev_search_no_match_then_exit_no_stale_draft` — set `_draft_stash = "some text"`, `_history = []` (no matches), `_rev_mode = False`; call `action_rev_search()` (no match found, returns without calling `_exit_rev_mode`); assert `_draft_stash is None`.

---

## CO-3 — `_save_to_history` rollback covers mkdir failure

### Problem
`hermes_cli/tui/input/_history.py:114-159`. `_HISTORY_FILE.parent.mkdir` (line 131) is OUTSIDE the try/except block that starts at line 133. A permission-denied `OSError` from `mkdir` unwinds with no rollback: `_history` is already mutated (element appended at line 129, prior occurrence removed at lines 124-125) but the rollback at lines 153-158 is unreachable.

### Fix
Move the `_HISTORY_FILE.parent.mkdir(...)` call (currently line 131) to the first statement inside the `try:` block (before the `NamedTemporaryFile` context manager at line 134). The existing rollback logic (lines 153-158) uses the local `_removed_idx` variable — this is already set at lines 122-125 (before the mutation), so no new state tracking is needed. On mkdir `OSError`, the existing `except OSError as exc:` handler at line 144 catches it and runs the rollback automatically.

### Tests
- `test_save_to_history_mkdir_failure_rolls_back` — patch `_HISTORY_FILE.parent.mkdir` to raise `OSError`; call `_save_to_history("cmd")`; assert `_history` is unchanged (neither the append nor the removal is retained).

---

## CO-4 — PICKER→NONE rollback clears `_path_overlay_pending`

### Problem
`hermes_cli/tui/input/widget.py:462-478`. When `_open_skill_picker` returns False, the rollback path calls `_resolve_assist_to_none()` (line 471), which routes to `_resolve_assist(AssistKind.NONE)`. The NONE branch (lines 427-433) does NOT clear `_path_overlay_pending`. Only the OVERLAY branch (lines 448-453) clears `_path_overlay_pending`. A slow path walk arriving after rollback can therefore re-promote `assist` to OVERLAY via the pending-window mechanism (the `_path_overlay_pending=True` guard passes because it was never cleared).

### Fix
After the `_resolve_assist_to_none()` call at line 471 (inside the `if not opened:` block), add:
```python
if getattr(self, "_path_overlay_pending", False):
    self._path_overlay_pending = False
    if hasattr(self, "_path_search_token"):
        self._path_search_token += 1
```
This mirrors the existing OVERLAY-branch guard at lines 449-453, ensuring stale in-flight path batches are also invalidated via the token bump.

### Tests
- `test_skill_picker_rollback_clears_path_overlay_pending` — trigger PICKER rollback (mock `_open_skill_picker` to return False with `_path_overlay_pending=True`); assert `_path_overlay_pending is False` and `_path_search_token` incremented after call.
- `test_late_path_batch_after_rollback_does_not_reopen_overlay` — same setup; record `_path_search_token` before rollback; after rollback, invoke `on_path_search_provider_batch` with a `PathSearchProvider.Batch` whose `query` encodes the old token (pre-rollback value, matching stale `_current_batch_key`); assert `assist` remains `AssistKind.NONE` (stale batch token mismatch or cleared `_path_overlay_pending` prevents OVERLAY promotion).

---

## CO-5 — Specify Up/Down behavior during deferred-OVERLAY-promotion window

### Problem
`hermes_cli/tui/input/_path_completion.py:117-119` `_completion_overlay_visible()` returns `self.assist == AssistKind.OVERLAY` but the `_path_overlay_pending=True` window (described at `docs/composer-concept.md` line 183, CMO3-10) is when the overlay DOM may be mounted but `self.assist` is still `AssistKind.NONE`. Up/Down therefore route to history navigation during this window (likely intended) but `docs/composer-concept.md` does not explicitly pin this behavior, leaving it unspecified.

### Fix

**Step 1 — Concept doc clause.** In `docs/composer-concept.md`, immediately after line 183 (the CMO3-10 sentence ending "…the path resolves instantly. CMO3-10."), insert the following new sentence as the CMO3-10 successor:

> CMO3-10a. During the `_path_overlay_pending=True` window `_completion_overlay_active_for_navigation()` returns False (because `assist` is still NONE), so Up/Down key handlers route to history navigation, not overlay navigation. This is correct: the overlay has no items yet. The pending window ends when the first completion batch promotes `assist` to OVERLAY.

**Step 2 — Rename.** Rename `_completion_overlay_visible` → `_completion_overlay_active_for_navigation` everywhere. Call sites to update (all files under `hermes_cli/tui/input/`):

| File | Lines |
|---|---|
| `_path_completion.py` | 117 (definition), 125 (self-call in `_completion_overlay_slash_only`) |
| `_autocomplete.py` | 90, 224, 237, 256 |
| `widget.py` | 618, 657, 682, 688, 707, 750, 902, 921 |

**Step 3 — Invariant gate.** Add to `tests/tui/test_invariants.py`: assert that no source file under `hermes_cli/tui/input/` contains the string `_completion_overlay_visible` (enforces CO-5 rename is complete). Use a `grep`/`pathlib.Path.read_text` scan, not `ast.walk`, since the check is string-presence not AST structure.

### Tests
- `test_up_during_pending_window_navigates_history` — set `_path_overlay_pending=True`, `assist=AssistKind.NONE`; call `action_history_prev()`; assert `_history_idx` moved (history nav ran), not `_move_highlight`.
- `test_up_after_pending_resolves_navigates_overlay` — set `_path_overlay_pending=False`, `assist=AssistKind.OVERLAY`; call `action_history_prev()`; assert `_move_highlight(-1)` was called (overlay nav ran).

---

## CO-6 — Audit `_compute_mode` precedence for simultaneous lock+rev+bash

### Problem
`hermes_cli/tui/input/widget.py:952-963`. No targeted test exercises `disabled=True` + `_rev_mode=True` + bash-mode simultaneously. Precedence (`LOCKED > REV_SEARCH > BASH > COMPLETION > NORMAL`) is documented in the method docstring at line 953 but not pinned by any test.

### Fix

**Step 1 — Concept doc.** In `docs/composer-concept.md`, add the following behavior table after the existing MODE table (currently ending at line 149, the LOCKED row), before the "**Subscribers to MODE:**" heading (currently line 151):

> **`_compute_mode` priority table** (higher rows win):
>
> | `disabled` | `_rev_mode` | `--bash-mode` class | `assist` | Resolved `InputMode` |
> |---|---|---|---|---|
> | True | any | any | any | LOCKED |
> | False | True | any | any | REV_SEARCH |
> | False | False | True | any | BASH |
> | False | False | False | OVERLAY | COMPLETION |
> | False | False | False | other | NORMAL |

**Step 2 — Tests.** Tests call `widget._compute_mode()` directly (it is a plain method, not a property; no app pilot needed) after setting the relevant source flags on a bare widget instance:

- `test_compute_mode_precedence_locked_wins` — set `disabled=True`, `_rev_mode=True`, add class `--bash-mode`, set `assist=AssistKind.OVERLAY`; assert `_compute_mode() == InputMode.LOCKED`.
- `test_compute_mode_precedence_rev_over_bash` — set `disabled=False`, `_rev_mode=True`, add class `--bash-mode`; assert `_compute_mode() == InputMode.REV_SEARCH`.
- `test_compute_mode_precedence_bash_when_no_overrides` — set `disabled=False`, `_rev_mode=False`, add class `--bash-mode`; assert `_compute_mode() == InputMode.BASH`.

---

## CO-7 — `_set_input_locked` reentrant guard test

### Problem
`hermes_cli/tui/input/widget.py:364-367`. Guards against double-enter/double-exit exist: `if locked and getattr(self, "_locked", False): return` (line 364) and `if not locked and not getattr(self, "_locked", False): return` (line 366). These prevent `_pre_lock_disabled` from being overwritten on a second `_set_input_locked(True)` call while already locked. No test asserts this guard holds.

The guard code is:
```python
if locked and getattr(self, "_locked", False):
    return
if not locked and not getattr(self, "_locked", False):
    return
```

### Fix
Add reentrancy test only — production code already handles it via the early-return guards above.

### Tests
- `test_set_input_locked_reentrant_does_not_corrupt_pre_lock_disabled` — call `_set_input_locked(True)` once (stores `_pre_lock_disabled = False`); mutate `self.disabled = True`; call `_set_input_locked(True)` again; assert `_pre_lock_disabled` is still `False` (not overwritten to `True`).

---

## Implementation order
1. CO-2 (concept §15 closure — documented, easy)
2. CO-3 (rollback fix — isolated)
3. CO-1 (suppression flag fix)
4. CO-4 (overlay-pending leak)
5. CO-5 (concept CMO3-10 successor clause + rename + tests)
6. CO-6, CO-7 (test-only)

## Test file layout
```python
# tests/tui/test_composer_rollback_races.py
class TestCO1Suppression: ... # 2 tests
class TestCO2DraftStash: ... # 2 tests
class TestCO3SaveRollback: ... # 1 test
class TestCO4PickerRollback: ... # 2 tests
class TestCO5PendingWindow: ... # 2 tests
class TestCO6ModePrecedence: ... # 3 tests
class TestCO7Reentrant: ... # 1 test
# Subtotal: 13
# Plus 1 invariant gate in tests/tui/test_invariants.py:
#   assert no file under hermes_cli/tui/input/ contains the string
#   "_completion_overlay_visible" (enforces CO-5 rename is complete)
# Total: 14
```

## Concept doc edits

All edits are to `docs/composer-concept.md`.

1. **§15 closure.** In the existing §15 entry (currently ending "…deferred to v1.5. *Owner: composer.*"), append: `**CLOSED v1.5 (2026-05-16 composer-rollback-races spec CO-2).** Fixed by adding \`self._draft_stash = None\` at the start of \`action_rev_search\` entry (the \`if not self._rev_mode:\` branch).`

2. **CMO3-10 successor clause.** In the path-completion deferred-OVERLAY section (currently line 183, the CMO3-10 sentence), insert after "…the path resolves instantly. CMO3-10." the new sentence: `CMO3-10a. During the \`_path_overlay_pending=True\` window \`_completion_overlay_active_for_navigation()\` returns False (because \`assist\` is still NONE), so Up/Down key handlers route to history navigation, not overlay navigation. This is correct: the overlay has no items yet. The pending window ends when the first completion batch promotes \`assist\` to OVERLAY.`

3. **`_compute_mode` priority table.** Add the behavior table specified in CO-6 Step 1 to the MODE section of the concept doc, after the existing mode-table rows.
