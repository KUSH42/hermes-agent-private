# Audit 3 Input — Draft Unification Spec

**Status:** IMPLEMENTED

**Date:** 2026-04-24  
**Branch base:** `feat/textual-migration`  
**Addresses:** I5 (two draft mechanisms with divergent semantics)  
**Estimated effort:** 1 day  
**Test file:** `tests/tui/test_audit3_draft_unification.py`  
**Estimated tests:** 14  

---

## Problem

Two overlapping fields maintain the "user's live draft before history navigation":

1. `_history_draft: str` (`widget.py:103`) — set in `action_history_prev` (line 577) when `_draft_stash is None`; restored in `action_history_next` (line 603) when `_draft_stash is None`.
2. `_draft_stash: str | None` (`widget.py:128`) — set explicitly via `save_draft_stash()` (line 213) when `_history_idx == -1`; invalidated in `on_text_area_changed` when text diverges (line 507); restored in `action_history_next` (line 599) when present; cleared on restore (line 601).

### Divergence scenario (from audit I5)

1. User types `"foo"` → `_history_idx == -1`, `_draft_stash = None`, `_history_draft = ""`
2. User presses ↑ (`action_history_prev`): `_draft_stash is None` → `_history_draft = "foo"` is set; `_history_idx = N-1`
3. User edits the recalled entry (e.g. changes it to `"bar"`) → `on_text_area_changed` resets `_history_idx = -1`, clears `_draft_stash = None` (already None), does NOT touch `_history_draft`
4. User presses ↑ again: `_history_idx == -1`, `_draft_stash is None` → `_history_draft = "bar"` is **overwritten** with current text "bar". `_history_idx = N-1`. OK so far.
5. User presses ↓ to get back: `action_history_next` → `_draft_stash is None` → restores `_history_draft`. But `_history_draft` was overwritten in step 4. User gets back `"bar"` (the edited entry text), not their original `"foo"`.

The real issue: `_history_draft` has no invalidation watcher. It only gets overwritten on the next `action_history_prev` when `_draft_stash is None`. Until then, it silently holds stale data.

---

## Solution

Delete `_history_draft`. Keep only `_draft_stash` as the single draft field with its existing invalidation in `on_text_area_changed`. Update `action_history_prev/next` to use only `_draft_stash`.

### Why `_draft_stash` is the right survivor

- Has an invalidation watcher in `on_text_area_changed` (line 506-508)
- Supports the `save_draft_stash()` call pattern (used by `HistorySearchOverlay._accept_result`)
- Is `None` by default (distinguishes "no draft" from `""` draft), preventing false restores
- Already handles the forward-past-end restore correctly

---

## Changes

### `hermes_cli/tui/input/widget.py`

**`__init__`** — delete `_history_draft`:
```python
# DELETE: self._history_draft: str = ""
```

**`action_history_prev`** (lines 575-577):
```python
# Replace:
if self._history_idx == -1:
    if self._draft_stash is None:
        self._history_draft = self.value
    self._history_idx = len(self._history) - 1

# With:
if self._history_idx == -1:
    if self._draft_stash is None:
        self.save_draft_stash()  # stores self.text when idx == -1
    self._history_idx = len(self._history) - 1
```

The `_draft_stash is None` guard is preserved. If `HistorySearchOverlay._accept_result` already called `save_draft_stash()` to stash the user's real draft before loading a search result, pressing ↑ must NOT overwrite that stash with the search-result text. `save_draft_stash()` itself also checks `_history_idx == -1` before storing — calling it here is safe because `_history_idx` hasn't been updated yet.

**`action_history_next`** (lines 597-603):
```python
# Replace:
self._history_idx = -1
if self._draft_stash is not None:
    self._history_load(self._draft_stash)
    self._draft_stash = None
else:
    self._history_load(self._history_draft)

# With:
self._history_idx = -1
if self._draft_stash is not None:
    self._history_load(self._draft_stash)
    self._draft_stash = None
else:
    self._history_load("")   # no draft → restore to empty
```

The `else` branch restoring `_history_draft` is the bug vector. When `_draft_stash is None` and no draft was saved (e.g. user never had text before navigating), restoring to `""` is the correct neutral state. Users who started with text will always have `_draft_stash` set via `save_draft_stash()`.

### `hermes_cli/tui/input/_history.py`

**`_history_navigate_skip_cmds`** — replace the entire method (updates both draft save and restore paths):
```python
def _history_navigate_skip_cmds(self, direction: int) -> None:
    """Navigate history skipping slash and bang commands."""
    if not self._history:
        return
    if self._history_idx == -1 and direction == +1:
        return
    if self._history_idx == -1 and direction == -1:
        if getattr(self, "_draft_stash", None) is None:
            self.save_draft_stash()  # type: ignore[attr-defined]
    start = self._history_idx if self._history_idx != -1 else len(self._history)
    idx = start + direction
    if direction == +1 and idx >= len(self._history):
        self._history_idx = -1  # type: ignore[attr-defined]
        # Restore from draft_stash; clear it after use
        stash = getattr(self, "_draft_stash", None)
        self._history_load(stash if stash is not None else "")  # type: ignore[attr-defined]
        if stash is not None:
            self._draft_stash = None  # type: ignore[attr-defined]
        return
    while 0 <= idx < len(self._history):
        entry = self._history[idx]
        if not entry.startswith("/") and not entry.startswith("!"):
            self._history_idx = idx  # type: ignore[attr-defined]
            self._history_load(entry)  # type: ignore[attr-defined]
            return
        idx += direction
```

### Grep for any remaining `_history_draft` references

After the changes, run:
```bash
grep -rn "_history_draft" hermes_cli/tui/ tests/tui/
```
Expected: zero results. **Known hit**: `tests/tui/test_hermes_input.py:841` sets `inp._history_draft = "draft"` — change that line to `inp._draft_stash = "draft"` (the test navigates from idx 0 → 1, not past end, so the restore logic isn't exercised, but the cleanup is correct).

---

## Edge cases

### No draft saved (empty input before navigating)

- User is at empty input → `_draft_stash = None`
- Presses ↑ → `_draft_stash is None` → `save_draft_stash()` stores `self.text = ""` → `_draft_stash = ""` (non-None, empty string).
- User presses ↓ past end → `_draft_stash = ""` (not None) → `_history_load("")` → input cleared. Correct.

### Draft invalidated mid-navigation (user edits recalled entry)

- User at idx 3 (showing history entry), edits it
- `on_text_area_changed` fires. Lines 502-503: since the widget text no longer matches `history[3]`, `_history_idx` is reset to -1.
- Lines 506-508 then fire: `_history_idx == -1` is now true, and the edited text differs from `_draft_stash` → `_draft_stash = None`.
- So editing a recalled entry DOES invalidate `_draft_stash` (via the `_history_idx` reset path).
- Consequence: if the user presses ↑ again after editing, `_draft_stash is None` → `save_draft_stash()` stores the edited text as the new draft. The original pre-navigation text ("foo") is lost. This is the same outcome as the old code. The new invariant is simply: `_draft_stash` always reflects the text at the most recent backward navigation from idx -1.

### `HistorySearchOverlay._accept_result` still calls `save_draft_stash()`

No change needed there. It stores the current text before loading the search result. Still works correctly.

---

## Tests

```python
class TestDraftUnification:
    def test_history_prev_saves_draft_stash(self): ...
        # Type "foo", press ↑, assert _draft_stash == "foo"
    
    def test_history_next_restores_from_draft_stash(self): ...
        # Type "foo", press ↑, press ↓, assert text == "foo"
    
    def test_history_draft_field_removed(self): ...
        # Assert HermesInput instance has no _history_draft attribute
    
    def test_overlay_stash_not_overwritten_by_history_prev(self): ...
        # Simulate overlay: set _draft_stash = "foo" directly (idx still -1),
        # load "cmd1" into widget, press ↑ (action_history_prev),
        # assert _draft_stash is still "foo" (guard preserved it)
    
    def test_empty_input_draft_is_empty_string_restores_empty(self): ...
        # Empty input, press ↑, assert _draft_stash == "" (non-None), press ↓, assert text == ""
    
    def test_save_draft_stash_no_effect_during_history_nav(self): ...
        # Navigate to idx 2, call save_draft_stash(), assert _draft_stash unchanged
    
    def test_history_search_overlay_accept_still_works(self): ...
        # Type "foo", call save_draft_stash(), set value to "/search", 
        # navigate forward, assert "foo" restored
    
    def test_skip_cmds_saves_and_restores_draft(self): ...
        # _history_navigate_skip_cmds backward saves draft,
        # forward restores it
    
    def test_draft_invalidated_on_text_change_at_idx_minus_one(self): ...
        # Draft stored, then text changes at _history_idx==-1, assert _draft_stash = None
    
    def test_draft_not_invalidated_during_history_nav(self): ...
        # Draft stored ("foo"), navigate to idx 2 (text = history[2] exactly),
        # call on_text_area_changed logic directly with _history_idx=2 and text==history[2]
        # (idx stays non-(-1) since text matches), assert _draft_stash still "foo"
    
    def test_forward_past_end_clears_draft_after_restore(self): ...
        # Draft = "foo", navigate forward past end, assert _draft_stash = None
    
    def test_overlay_stash_restored_after_history_prev_and_next(self): ...
        # Simulate overlay: set _draft_stash = "foo", load "cmd1", press ↑, press ↓,
        # assert text == "foo" (stash survives ↑ and is restored on ↓)
    
    def test_multiple_navigate_cycles_consistent(self): ...
        # Stress: type "original", ↑ 5 times, ↓ 5 times, assert text == "original"
```

Total: 14 tests.

---

## Test pattern

Use `_FakeInput` since all draft/history fields are plain attributes (not reactives):

```python
class _FakeInput:
    def __init__(self):
        self._history = ["cmd1", "cmd2", "cmd3"]
        self._history_idx = -1
        self._draft_stash: str | None = None
        self.text = ""
        self.value = ""
        self._history_loading = False
        self.suggestion = ""
        self.placeholder = ""
        self._idle_placeholder = ""
        self.disabled = False

    def load_text(self, t):
        self.text = t
        self.value = t

    def move_cursor(self, pos):
        pass

    def save_draft_stash(self):
        from hermes_cli.tui.input.widget import HermesInput
        HermesInput.save_draft_stash(self)

# Bind widget.py methods:
_FakeInput.action_history_prev = HermesInput.action_history_prev
_FakeInput.action_history_next = HermesInput.action_history_next
# Bind mixin methods called internally:
_FakeInput._history_load = HermesInput._history_load
_FakeInput._history_navigate_skip_cmds = HermesInput._history_navigate_skip_cmds
```

Assert `not hasattr(instance, "_history_draft")` to confirm the field was removed.
