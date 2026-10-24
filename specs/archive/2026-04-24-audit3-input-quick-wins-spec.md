# Audit 3 Input & Completion — Quick Wins Spec

**Status:** IMPLEMENTED

**Date:** 2026-04-24  
**Branch base:** `feat/textual-migration`  
**Addresses:** I1, I2, I3, I7, I8, I11, I12, I13, I15, I16  
**Skipped (already done / won't fix):**  
- I6: ghost legend wired in A12 with one-per-session gate (by design); `→=accept` works via TextArea `action_cursor_right` internal. No change needed.  
- I14: single-frame race is theoretical; Textual serializes events. Won't fix.  

**Test file:** `tests/tui/test_audit3_input_quick_wins.py`  
**Estimated tests:** 20  

---

## I1 — Rev-search ↑↓ routes to `_rev_search_find` instead of generic history

### Problem
`LEGENDS["rev_search"]` advertises `↑↓=cycle`. In `_on_key`, pressing `up`/`down` while `_rev_mode` is True routes to `action_history_prev/next`, which walks `_history_idx` (generic history nav), not the rev-search match set. `_rev_search_find` (which uses `_rev_match_idx`) already implements the correct cycling but has no caller.

### Fix

**`hermes_cli/tui/input/_history.py` — `action_rev_search`** (line 160):  
Change `startswith` to `in` (bundled with I8) AND sync `_rev_match_idx` after finding the first match:
```python
while idx >= 0:
    if query in self._history[idx]:  # was: .startswith(query)
        self._rev_idx = idx
        self._rev_match_idx = idx  # NEW: sync so ↑↓ continues from here
        ...
```

**`hermes_cli/tui/input/widget.py` — `_on_key`, `up` branch** (as the first condition inside the existing `if key == "up":` block at line 393):
```python
if key == "up":
    # I1: route ↑ to rev-search cycle when in rev-search mode
    if getattr(self, "_rev_mode", False):
        event.prevent_default()
        self._rev_search_find(direction=-1)
        return
    # ... existing code unchanged ...
```

**`hermes_cli/tui/input/widget.py` — `_on_key`, `down` branch** (as the first condition inside the existing `if key == "down":` block at line 431):
```python
if key == "down":
    # I1: route ↓ to rev-search cycle when in rev-search mode
    if getattr(self, "_rev_mode", False):
        event.prevent_default()
        self._rev_search_find(direction=+1)
        return
    # ... existing code unchanged ...
```

### Tests (3)
- `test_rev_search_up_calls_rev_search_find_backward` — enter rev-mode, match at idx 3, press ↑, assert `_rev_search_find(-1)` called and `_rev_match_idx` walked backward
- `test_rev_search_down_calls_rev_search_find_forward` — same for ↓ / direction=+1
- `test_rev_search_up_does_not_call_history_prev` — confirm `action_history_prev` is not called when `_rev_mode` is True

---

## I2 — Esc unconditionally clears `error_state`

### Problem
`_on_key` at widget.py:358: `if self.error_state is not None and not self.text.strip()`. If user has typed text while an error is active, Esc does not clear the error. The placeholder says `Esc to clear` unconditionally.

### Fix

**`hermes_cli/tui/input/widget.py` — `_on_key`, `escape` branch** (line 358):
```python
# Remove the `not self.text.strip()` guard
if self.error_state is not None:
    self.error_state = None
    return
```

If `error_state is not None`, clears it and returns — the rest of the Esc chain does not run. If `error_state is None`, the existing chain (rev-mode → history-search-overlay → completion overlay → app-level) proceeds unchanged. Clearing `error_state` fires `watch_error_state` → `_refresh_placeholder()` which restores idle placeholder.

### Tests (2)
- `test_esc_clears_error_state_when_text_present` — set `error_state`, type text, press Esc, assert `error_state` is None and rev-mode check is NOT triggered
- `test_esc_clears_error_state_when_empty` — existing behavior preserved

---

## I3 — Delete 30 s `_flash_hint` from `_sync_bash_mode_ui`

### Problem
`_sync_bash_mode_ui(True)` at widget.py:638 calls `self.app._flash_hint("bash  ·  Enter: run  ·  Ctrl+C clear", 30.0)`. This overwrites whatever was in HintBar (e.g. streaming-phase hints) for 30 s, and duplicates the InputLegendBar "bash" legend strip already shown by the same method.

### Fix

**`hermes_cli/tui/input/widget.py` — `_sync_bash_mode_ui`** (lines 636-641):
```python
# DELETE the entire try block:
#   try:
#       if is_bash:
#           self.app._flash_hint("bash  ·  Enter: run  ·  Ctrl+C clear", 30.0)
#       else:
#           self.app.feedback.cancel("hint-bar")
#   except Exception:
#       pass

# KEEP only the cancel path (safety belt for any leftover hints):
try:
    if not is_bash:
        self.app.feedback.cancel("hint-bar")
except Exception:
    pass
```

### Tests (2)
- `test_sync_bash_mode_does_not_call_flash_hint` — mock `app._flash_hint`, enter bash mode, assert `_flash_hint` is NOT called
- `test_sync_bash_mode_exit_cancels_hint_bar` — mock `app.feedback.cancel`, exit bash mode, assert `cancel("hint-bar")` IS called

---

## I7 — Ghost text 1-char noise guard

### Problem
`update_suggestion` in `_history.py` fires on every change with no minimum length. Typing a single char (e.g. `/`) renders the last matching history entry as ghost text, competing with the completion overlay and cluttering the cursor.

### Fix

**`hermes_cli/tui/input/_history.py` — `update_suggestion`** (after line 316 `current = self.text`):
```python
current = self.text  # type: ignore[attr-defined]
row, col = self.cursor_location  # type: ignore[attr-defined]

# I7: suppress ghost text for single-char input (too noisy)
if len(current) < 2:
    self.suggestion = ""  # type: ignore[attr-defined]
    _hide_ghost_legend(self)
    return
```

Applies to both single-line and multi-line paths. The `if not current:` block below this handles the empty case; the guard merges with it conceptually.

### Tests (2)
- `test_update_suggestion_suppressed_for_one_char` — type single char, assert `suggestion == ""`
- `test_update_suggestion_fires_for_two_plus_chars` — type 2 chars with matching history, assert suggestion is populated

---

## I8 — Rev-search uses `in` (substring) not `startswith`

### Problem
`action_rev_search` at `_history.py:160` uses `self._history[idx].startswith(query)`. Bash `Ctrl+R` is substring search. `_rev_search_find` already uses `query in self._history[idx]`. The two implementations are inconsistent.

### Fix

**`hermes_cli/tui/input/_history.py` — `action_rev_search`** (line 160):
```python
# Change:
if self._history[idx].startswith(query):
# To:
if query in self._history[idx]:
```

This is bundled with I1 — the same loop also needs to set `self._rev_match_idx = idx` after matching.

### Tests (2)
- `test_rev_search_matches_substring_not_only_prefix` — history has `"git commit -m 'foo'"`, query `"commit"`, assert it matches
- `test_rev_search_find_and_action_rev_search_same_algorithm` — call both with same history/query, assert same result index

---

## I11 — Default placeholder advertises `!shell`

### Problem
`widget.py:87`: placeholder is `"Type a message  @file  /  commands"`. The bash trigger `!` is not discoverable from the UI.

### Fix

**`hermes_cli/tui/input/widget.py`** (line 87):
```python
_default_placeholder = "Type a message  @file  /cmd  !shell"
```

### Tests (1)
- `test_default_placeholder_contains_bash_trigger` — assert `"!shell" in inp._idle_placeholder`

---

## I12 — Ctrl+Shift+Up/Down resize ±1 (not both set to 3)

### Problem
Both `ctrl+shift+up` and `ctrl+shift+down` in `_on_key` set `_input_height_override = 3`. They are identical — two dead bindings.

### Fix

**`hermes_cli/tui/input/widget.py` — `_on_key`** (lines 409-429):
```python
if key == "ctrl+shift+up":
    event.prevent_default()
    self._input_height_override = min(6, self._input_height_override + 1)
    self.styles.max_height = self._input_height_override
    self._sync_height_to_content()
    try:
        self.app._flash_hint(f"Input height: {self._input_height_override}", 1.5)
    except Exception:
        pass
    return

if key == "ctrl+shift+down":
    event.prevent_default()
    self._input_height_override = max(1, self._input_height_override - 1)
    self.styles.max_height = self._input_height_override
    self._sync_height_to_content()
    try:
        self.app._flash_hint(f"Input height: {self._input_height_override}", 1.5)
    except Exception:
        pass
    return
```

Bounds: min 1, max 6. Starting value is 3.

### Tests (3)
- `test_ctrl_shift_up_increments_height` — from 3, press up, assert height == 4
- `test_ctrl_shift_down_decrements_height` — from 3, press down, assert height == 2
- `test_ctrl_shift_height_bounded` — press up 10 times from 3, assert height == 6; press down 10 times from 3, assert height == 1

---

## I13 — Delete dead `not has_app` compat branch in `on_click`

### Problem
`on_click` at widget.py:151-168 has a `not has_app` branch that calls `compat.subprocess.run(["xclip", ...])` synchronously. This branch is for middle-click on an unmounted widget — not a real user scenario. The happy path uses `safe_run`.

### Fix

**`hermes_cli/tui/input/widget.py` — `on_click`** (lines 151-168):
Delete lines 151-168 (the `try: self.app; has_app = True; except: has_app = False; if not has_app: ...` block). The method becomes:
```python
def on_click(self, event: Any) -> None:
    """Middle-click (button=2) pastes primary selection on Linux/X11."""
    import sys
    if getattr(event, "button", 1) != 2:
        return
    event.stop()
    if sys.platform != "linux":
        return
    safe_run(
        self,
        ["xclip", "-selection", "primary", "-o"],
        timeout=1,
        on_success=lambda out, err, rc: (
            self.insert(out) if (self.is_mounted and out) else None
        ),
    )
```

### Tests (1)
- `test_middle_click_uses_safe_run_only` — patch `safe_run`, simulate middle-click, assert `safe_run` called, no `subprocess.run` called

---

## I15 — Auto-close timer: 3 s for readable empty states

### Problem
`VirtualCompletionList._maybe_schedule_auto_close` at `completion_list.py:254` always uses 1.5 s. When `empty_reason` is `"too_short"` or `"no_slash_match"`, the widget shows a readable message that vanishes before the user can read it.

### Fix

**`hermes_cli/tui/completion_list.py` — `_maybe_schedule_auto_close`** (line 254):
```python
def _maybe_schedule_auto_close(self) -> None:
    """Schedule auto-dismiss if walk done and no items."""
    self._cancel_auto_close()
    if self.items or self.searching:
        return
    # Give readable empty states more time
    delay = 3.0 if self.empty_reason in {"too_short", "no_slash_match"} else 1.5
    self._auto_close_timer = self.set_timer(delay, self._fire_auto_dismiss)
```

### Tests (2)
- `test_auto_close_delay_is_3s_for_too_short` — set `empty_reason = "too_short"`, call `_maybe_schedule_auto_close`, assert timer delay == 3.0
- `test_auto_close_delay_is_1p5s_for_no_results` — set `empty_reason = "path_not_found"`, assert delay == 1.5

---

## I16 — Gate paste flash on `len(event.text) > 80`

### Problem
`_on_paste` at widget.py:480 calls `_flash_hint(f"... {len(event.text)} chars pasted", 1.2)` on every paste. A 3-char paste doesn't need a confirmation banner.

### Fix

**`hermes_cli/tui/input/widget.py` — `_on_paste`** (around line 479-481):
```python
if len(event.text) > 80:
    try:
        self.app._flash_hint(f"{ICON_COPY}  {len(event.text)} chars pasted", 1.2)
    except Exception:
        pass
```

### Tests (2)
- `test_paste_flash_suppressed_for_small_pastes` — paste 80 chars, assert `_flash_hint` NOT called
- `test_paste_flash_fires_for_large_pastes` — paste 81 chars, assert `_flash_hint` called

---

## Implementation order

1. I8 + I1 together (same loop in `action_rev_search`)
2. I2 (1-line Esc guard)
3. I3 (delete flash call)
4. I7 (1-line ghost guard)
5. I11 (1-line placeholder)
6. I12 (height bounds)
7. I13 (delete compat branch)
8. I15 (delay tweak)
9. I16 (paste gate)

## Test file layout

```python
# tests/tui/test_audit3_input_quick_wins.py

class TestI1RevSearchUpDown: ...   # 3 tests
class TestI2EscErrorState: ...     # 2 tests
class TestI3BashHintFlash: ...     # 2 tests
class TestI7GhostOneChar: ...      # 2 tests
class TestI8RevSearchSubstring: ...# 2 tests
class TestI11Placeholder: ...      # 1 test
class TestI12HeightResize: ...     # 3 tests
class TestI13CompatPath: ...       # 1 test
class TestI15AutoCloseDelay: ...   # 2 tests
class TestI16PasteFlash: ...       # 2 tests
# Total: 20 tests
```

Use `_FakeInput` / `types.SimpleNamespace` pattern where possible to avoid mounting a full app. Use `HermesApp(cli=MagicMock())` for tests that require the legend or feedback subsystem.
