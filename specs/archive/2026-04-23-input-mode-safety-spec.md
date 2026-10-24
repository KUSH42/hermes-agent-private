# Input Mode Safety & Readline Bindings Spec — 2026-04-23

**Status:** IMPLEMENTED

## Scope

Addresses P0/P1 mode-safety issues from the 2026-04-23 input/history/completion audit:
bash-mode legibility (C-1, C-2), rev-search correctness (A-1, D-1, F-4),
readline parity (F-1), history skip-commands nav (A-3), and the @file-in-bash-mode
decision doc (D-2). Does NOT touch completion overlay accept (→ Spec 2).

Issues addressed: A-1, A-3, C-1, C-2, D-1, D-2, F-1 (+ Ctrl+K bundled), F-4

---

## Phase A — Rev-search correctness (A-1, D-1, F-4)

### A-1: Enter in rev-search accepts the match and submits (bash semantics)

**File:** `hermes_cli/tui/input/widget.py`  
**Current:** Enter always calls `action_submit()` with no `_rev_mode` branch.  
**Fix:** In the `action_submit` pre-check (before `self._save_to_history`):
```python
if getattr(self, "_rev_mode", False):
    self._exit_rev_mode(accept=True)  # loads match into widget, syncs _history_idx
    # fall through to submit what was loaded
```
This mirrors bash Ctrl+R Enter: accept match, run it. The text is now the match text,
so the subsequent submit sends that. No second Enter required.

Note: `_exit_rev_search()` is the public wrapper — it calls `_exit_rev_mode(accept=True)`.
Both are correct but `_exit_rev_mode(accept=True)` is preferred here for clarity since we
need the accept semantics explicitly. `_exit_rev_mode` already syncs `_history_idx` to the
matched entry (see `_history.py` lines 141–146), so no extra fixup is needed.

**Gotcha:** `_exit_rev_mode(accept=True)` does NOT call `load_text` — the match text was
already loaded into the widget by `action_rev_search` during the live search. On accept,
`_exit_rev_mode` only syncs `_history_idx` to the matched entry (see `_history.py:141-146`)
and sets `_rev_mode = False`. No `on_text_area_changed` fires here; the text was already
in place. The subsequent submit in `action_submit` reads the text that rev-search last loaded.
`_history_loading` is irrelevant in the accept path; it is only set in the abort (accept=False) path.

### D-1: Ghost text guard during rev-search

**File:** `hermes_cli/tui/input/_history.py`  
**Current:** `update_suggestion` has no `_rev_mode` guard.  
**Fix:** Add at top of `update_suggestion`:
```python
if getattr(self, "_rev_mode", False):
    return
```
Use `getattr` because `_rev_mode` is lazily initialised in `action_rev_search` (only created
on first Ctrl+R). `update_suggestion` is called from `on_text_area_changed` which fires on
every keystroke — it must not crash if `_rev_mode` was never set.
Also in `action_rev_search` (entry point), after setting `_rev_mode = True`:
```python
self.suggestion = ""
```
Clears any in-flight ghost text before rev-search starts. Note: the attribute is
`self.suggestion` (not `self._suggestion`), set directly — there is no `refresh_suggestion()`
method in the codebase. Setting `suggestion = ""` is the correct pattern (matches
`_history.py` and `_path_completion.py`).

### F-4: Ctrl+G aborts rev-search (restores pre-search value)

**File:** `hermes_cli/tui/input/widget.py` (BINDINGS) and `_history.py`  
**Current:** No Ctrl+G binding; Escape = accept path via `_exit_rev_search(accept=True)`.  
**Fix:**
1. Add `Binding("ctrl+g", "abort_rev_search", show=False, priority=True)` to `HermesInput.BINDINGS`.
2. `action_abort_rev_search`: guard `if not self._rev_mode: return`; call `_exit_rev_mode(accept=False)`.
3. Escape priority chain (widget.py:256–277) must stay as-is — Escape remains the accept path (two behaviors now: Ctrl+G=abort, Esc=accept). This matches bash Ctrl+R semantics: Esc confirms, Ctrl+G bails.

**Rev-search legend:** When `_rev_mode` is active, HintBar shows
`"Ctrl+G abort · Esc accept · ↑↓ cycle"` persistently until mode exits.
Use a large sentinel duration so FeedbackService does not auto-expire it:
```python
self.app.feedback.flash("hint-bar", "Ctrl+G abort · Esc accept · ↑↓ cycle", duration=9999)
```
Call this inside `action_rev_search` after entering rev-mode.
Cancel in `_exit_rev_mode` (both accept and abort paths) via:
```python
try:
    self.app.feedback.cancel("hint-bar")
except Exception:
    pass
```
**Why not `duration=0.0`:** `FeedbackService.flash` always calls `self._scheduler.after(duration, cb)`,
which maps to `app.set_timer(delay, cb)`. With `delay=0.0` Textual fires the callback on the very
next event loop tick, so the hint would disappear immediately. Use `9999` as a "never expires"
sentinel and rely on explicit `cancel()` to clear it.

---

## Phase B — Bash mode persistent indicator (C-1, C-2)

### C-1: Bash mode needs more than one green character

**Current:** Only `$chevron-shell` color signals bash mode after the 30 s flash.

**Three-part fix:**

**B1 — Placeholder:** While `--bash-mode` is active:
```python
# widget.py — new method extracted from on_text_area_changed:
def _sync_bash_mode_ui(self, is_bash: bool) -> None:
    """Sync placeholder and chevron glyph to bash-mode state."""
    if is_bash:
        self.placeholder = "! shell mode  ·  Enter runs  ·  Ctrl+C clear"
    else:
        self.placeholder = self._idle_placeholder  # restore
```
`_sync_bash_mode_ui(is_bash)` is a **new** method in `widget.py`. It is called from
`on_text_area_changed` in the existing bash-detection block — replace the inline
`app._flash_hint(...)` call with `self._sync_bash_mode_ui(is_bash)` so all
bash-mode UI sync is co-located. Note: B2 (glyph) is also implemented inside this method.

**B2 — Glyph:** Change `#input-chevron` label when `--bash-mode`.
This lives inside `_sync_bash_mode_ui(is_bash)`:
```python
try:
    self.query_one("#input-chevron", Label).update("$" if is_bash else self._chevron_label)
except Exception:
    pass
```
`_chevron_label` is the stored normal glyph (currently `"❯"`), set during `__init__` or
`on_mount`. Restore on exit by passing `is_bash=False`. Use `try/except` because this
method may be called before mount.

**B3 — Border accent:** Add to `hermes.tcss`:
```css
HermesInput.--bash-mode { border: tall $chevron-shell 40%; }
HermesInput.--bash-mode:focus { border: tall $chevron-shell 70%; }
```
Replaces the `$primary 30%` focused border while in bash mode.

**D-2 decision (document only, no code change):** `@file` completion works in bash mode
and is intentional — `!cat @README.md` is a useful pattern. Slash-command completion
(`/` prefix) is explicitly suppressed in bash mode. Add a comment to `_autocomplete.py:39`:
```python
# In bash mode: @file completion is intentional (useful for !cat @path)
# Slash-command completion is suppressed (/ is a path separator in shell)
```

### C-2: Ctrl+C in bash mode = clear input / SIGINT child

**Current:** Ctrl+C bubbles to app level as agent-cancel regardless of bash mode.

**Fix in `services/keys.py` `dispatch_key`:**

Insert a bash-mode intercept inside the existing `if key == "ctrl+c":` block,
**after** the selection-copy check and **before** the existing `_svc_bash.is_running` check.
The existing `_svc_bash.kill()` path stays in place but we need per-state routing:

```python
# NEW: bash mode Ctrl+C intercept — replaces the existing _svc_bash block when in bash mode
if event.key == "ctrl+c":
    selected = self.app._get_selected_text()
    if selected:
        self.app._svc_theme.copy_text_with_hint(selected)
        event.prevent_default()
        return

    try:
        inp = self.app.query_one("#input-area")
    except Exception:
        inp = None

    if inp is not None and inp.has_class("--bash-mode"):
        if self.app._svc_bash.is_running:
            # SIGINT running shell command
            self.app._svc_bash.kill()
            self.app._flash_hint("Command interrupted", 1.5)
            event.prevent_default()
            return
        else:
            # Clear input text; on_text_area_changed will auto-remove --bash-mode
            # and call _sync_bash_mode_ui(False) to restore placeholder + chevron.
            inp.clear()
            event.prevent_default()
            return
    # existing overlay-cancel / agent-cancel code follows unchanged
```

**Key point:** Do NOT call `inp.remove_class("--bash-mode")` or `inp._sync_bash_mode_ui()`
manually in keys.py. `inp.clear()` triggers `on_text_area_changed`, which re-evaluates
`_is_bash = self.text.lstrip().startswith("!")` → False after clear → auto-removes
`--bash-mode` class and calls `_sync_bash_mode_ui(False)`. This is the same data-flow
as normal bash-mode exit; keys.py must not duplicate the state transitions.

**State machine (Ctrl+C in bash mode):**
1. `--bash-mode` + command running → SIGINT via `_svc_bash.kill()`, hint shown
2. `--bash-mode` + non-empty input + no command → `inp.clear()` → auto-exits bash mode
3. `--bash-mode` + empty input + no command → `inp.clear()` is a no-op (text already "");
   `on_text_area_changed` fires but `_is_bash = False` so class is already absent — effectively a noop
4. Not `--bash-mode` → existing behavior unchanged

---

## Phase C — History readline bindings (F-1, A-3)

### F-1: Ctrl+U — kill to line start

**File:** `hermes_cli/tui/input/widget.py`

```python
# In BINDINGS:
Binding("ctrl+u", "kill_line_start", show=False, priority=True),

# Method:
def action_kill_line_start(self) -> None:
    """Delete from cursor to start of current line (readline kill-to-start)."""
    cursor_row, cursor_col = self.cursor_location
    if cursor_col == 0:
        return  # already at line start — noop (regardless of row)
    self.delete(start=(cursor_row, 0), end=(cursor_row, cursor_col))
```

`TextArea.delete(start, end)` moves the cursor to `end` unless
`maintain_selection_offset=True` (the default). After deleting `(row, 0)..(row, col)`,
cursor lands at `(row, 0)` which is correct readline behaviour. Do NOT call `move_cursor`
before `delete` — `delete` handles cursor placement internally.

If cursor is mid-multiline, this kills only the current line's content before the cursor
(readline behaviour). Do NOT clear the entire TextArea — that's Ctrl+A+Delete.

Also add `Binding("ctrl+k", "kill_line_end", show=False, priority=True)`:
```python
def action_kill_line_end(self) -> None:
    """Delete from cursor to end of current line."""
    row, col = self.cursor_location
    line = self.get_line(row)
    end_col = len(line.plain)
    if col >= end_col:
        return
    self.delete(start=(row, col), end=(row, end_col))
```

### A-3: Alt+Up / Alt+Down — skip slash/bang commands in history

**Context:** Slash commands (`/model`, `/density`, etc.) and bang commands (`!ls`)
are saved to history for FTS search coverage (deliberate). Up-arrow includes them.
Users doing iterative prompting want prompt-only Up-arrow.

**File:** `hermes_cli/tui/input/widget.py` (BINDINGS + actions)
**File:** `hermes_cli/tui/input/_history.py` (navigation helper)

**Conflict note:** `alt+up` and `alt+down` are bound at app level in `app.py:268-269`
(`action_jump_turn_prev` / `action_jump_turn_next`). They are also handled in the
browse-mode block of `services/keys.py` (lines 427–431) for turn navigation. Adding
`priority=True` in `HermesInput.BINDINGS` ensures the widget-level binding fires first
when the input is focused. This is the correct override — no changes to `keys.py` or
`app.py` are needed.

```python
# BINDINGS in HermesInput:
Binding("alt+up", "history_prev_prompt", show=False, priority=True),
Binding("alt+down", "history_next_prompt", show=False, priority=True),

# widget.py:
def action_history_prev_prompt(self) -> None:
    self._history_navigate_skip_cmds(direction=-1)

def action_history_next_prompt(self) -> None:
    self._history_navigate_skip_cmds(direction=+1)

# _history.py:
def _history_navigate_skip_cmds(self, direction: int) -> None:
    """Navigate history skipping slash and bang commands."""
    if not self._history:
        return
    # Going forward from draft position (idx -1) is a noop
    if self._history_idx == -1 and direction == +1:
        return
    # Save draft before first backward nav (mirrors action_history_prev pattern)
    if self._history_idx == -1 and direction == -1:
        self._history_draft = self.value  # use .value, consistent with action_history_prev
    start = self._history_idx if self._history_idx != -1 else len(self._history)
    idx = start + direction
    # Going forward past the most-recent entry restores draft
    if direction == +1 and idx >= len(self._history):
        self._history_idx = -1
        self._history_load(self._history_draft)
        return
    while 0 <= idx < len(self._history):
        entry = self._history[idx]
        if not entry.startswith("/") and not entry.startswith("!"):
            self._history_idx = idx
            self._history_load(entry)
            return
        idx += direction
    # No matching prompt found — stay put
```

**Draft save ordering:** Draft is saved **before** the loop, exactly once on the first
backward navigation from `_history_idx == -1`. Use `self.value` (not `self.text`) to
match `action_history_prev` (see `widget.py:464`).

**Alt+Down boundary:** When Alt+Down is pressed past the most-recent history entry,
`_history_idx` resets to -1 and the draft is restored — mirroring `action_history_next`
(see `widget.py:483-486`). This is the `test_alt_down_restores_draft` case.

---

## Implementation order

1. Phase A (rev-search): A-1 + D-1 + F-4 — single PR, ~50 LOC
2. Phase B (bash mode): C-1 (placeholder+glyph+border) + C-2 (Ctrl+C routing) — single PR
3. Phase C (readline): F-1 (Ctrl+U/K) + A-3 (Alt+Up/Down) — single PR

---

## Test targets

```
tests/tui/test_input_mode_safety.py          # NEW — all tests in this spec
tests/tui/test_input_completion_ux.py        # existing — update A-1, F-4 cases
```

### New test cases (test_input_mode_safety.py)

**Rev-search group:**
- `test_enter_in_rev_mode_accepts_and_submits` — Submitted message fires with match text; `_rev_mode` is False after
- `test_enter_normal_mode_unaffected` — submit still works outside rev-search; no `_rev_mode` attr → no crash
- `test_ghost_text_cleared_on_rev_search_entry` — `widget.suggestion == ""` after Ctrl+R entry
- `test_ghost_text_suppressed_during_rev_mode` — `update_suggestion` returns early; `suggestion` remains ""
- `test_ctrl_g_aborts_rev_search` — value restored to pre-search text; `_rev_mode` is False
- `test_ctrl_g_noop_outside_rev_mode` — no crash when `_rev_mode` is False or attr absent
- `test_esc_accepts_rev_match` — existing contract preserved; value is match text; `_rev_mode` False
- `test_rev_search_hint_shown` — `feedback.flash` called with `duration=9999` and hint string on Ctrl+R
- `test_rev_search_hint_cleared_on_exit` — `feedback.cancel("hint-bar")` called on both accept and abort exit paths
- `test_history_idx_synced_after_rev_accept` — after Enter-in-rev-mode, `_history_idx` == matched entry index

**Bash mode group:**
- `test_bash_mode_placeholder_set` — placeholder contains "shell mode" when `--bash-mode` class is present
- `test_bash_mode_placeholder_cleared_on_exit` — `_idle_placeholder` restored when class removed
- `test_bash_mode_chevron_is_dollar_sign` — `#input-chevron` label is `"$"` in bash mode
- `test_bash_mode_chevron_restored_on_exit` — chevron restored to `_chevron_label` on exit
- `test_ctrl_c_clears_input_in_bash_mode` — `inp.clear()` called; `--bash-mode` class absent after change event
- `test_ctrl_c_exits_bash_mode` — `--bash-mode` removed by `on_text_area_changed` after clear
- `test_ctrl_c_kills_running_bash_cmd` — `_svc_bash.kill()` called; hint shown; `--bash-mode` class stays (process may restart)
- `test_ctrl_c_normal_mode_unaffected` — no bash-mode logic runs when input lacks `--bash-mode` class
- `test_ctrl_c_empty_bash_mode_noop` — clear on already-empty input; no crash; class absent as expected

**Readline group:**
- `test_ctrl_u_kills_to_line_start` — content before cursor on current line deleted; content after cursor preserved
- `test_ctrl_u_at_line_start_noop` — no change when cursor is at column 0 and row 0
- `test_ctrl_u_multiline_kills_current_line_prefix` — only current line's prefix deleted, not entire TextArea
- `test_ctrl_k_kills_to_line_end` — content after cursor on current line deleted
- `test_ctrl_k_at_line_end_noop` — no change when cursor is at end of line
- `test_ctrl_k_multiline_kills_current_line_suffix` — only current line's suffix deleted, other lines intact
- `test_alt_up_skips_slash_commands` — lands on first non-slash entry going backward
- `test_alt_up_skips_bang_commands` — skips `!cmd` entries
- `test_alt_up_saves_draft` — `_history_draft == original_text` after first nav from `_history_idx == -1`
- `test_alt_up_draft_saved_once` — draft not overwritten on subsequent Alt+Up presses
- `test_alt_up_no_prompts_stays_put` — `_history_idx` unchanged if all entries are slash/bang
- `test_alt_down_skips_commands` — forward navigation also skips slash/bang entries
- `test_alt_down_restores_draft` — when `_history_idx` returns to -1, draft is restored via `_history_load(_history_draft)`

---

## Key gotchas

- `TextArea.delete(start, end)` — confirmed present in Textual 8.2.3 with signature
  `delete(self, start: Location, end: Location, *, maintain_selection_offset: bool = True) -> EditResult`.
  Do not fall back to `replace` — `delete` is the correct API.
- `Binding(priority=True)` required for Ctrl+U/K/G and Alt+Up/Down — TextArea and App
  have their own key handlers that swallow these before widget-level BINDINGS fire.
- `feedback.flash("hint-bar", msg, duration=9999)` for persistent hint — do NOT use
  `duration=0.0`. `FeedbackService` always schedules `app.set_timer(delay, cb)`; with
  `delay=0.0` Textual fires the expire callback on the very next event loop tick, making
  the hint disappear immediately. Use `9999` as a "never expires" sentinel and rely on
  explicit `app.feedback.cancel("hint-bar")` to clear it on rev-search exit.
- `_sync_bash_mode_ui(is_bash: bool)` is a **new** method in `widget.py`. It is called
  from `on_text_area_changed` and does NOT exist yet. Do not call it from `keys.py`
  (that would bypass the data flow). Keys.py clears text via `inp.clear()` and lets
  `on_text_area_changed` → `_sync_bash_mode_ui(False)` handle UI restoration.
- Border-color CSS for `--bash-mode` must also handle the `density-compact` case:
  `HermesApp.density-compact HermesInput.--bash-mode:focus { border: none; }` —
  compact mode removes focus border to preserve content height.
- `inp.text` vs `inp.value`: in `widget.py`, draft is saved as `self.value` (see
  `action_history_prev` line 464). In `_history.py` mixins, `self.text` works identically
  (`TextArea.text`). Use `self.value` in navigation methods that mirror `action_history_prev`.
- Alt+Up/Down conflict: these keys are bound at **two** levels — `app.py:268-269`
  (app-level bindings) and `services/keys.py:427-431` (browse-mode block in `dispatch_key`).
  The `_app_key_handler.py` file no longer exists — it was merged into `services/keys.py`
  during R4. Adding `priority=True` in `HermesInput.BINDINGS` correctly intercepts before
  both levels when input has focus.
- `action_rev_search` lazily initialises rev-search attributes (`_rev_mode`, `_rev_query`,
  etc.) with `if not hasattr(self, "_rev_mode")`. Any new rev-search code must guard with
  `getattr(self, "_rev_mode", False)` rather than `self._rev_mode` to avoid AttributeError
  if the user presses Enter before ever triggering Ctrl+R.
- `_exit_rev_mode(accept=True)` does NOT call `load_text` — the match text was loaded by
  `action_rev_search` during live search. Accept only syncs `_history_idx` and clears
  `_rev_mode`. No `_history_loading` guard is needed in the A-1 path. The `_history_loading`
  guard is only used in the abort (accept=False) path to suppress the `_history_idx` reset
  when restoring the pre-search value.
- `inp.clear()` in `keys.py` (C-2) triggers `on_text_area_changed` which re-evaluates
  bash mode. Do not manually call `inp.remove_class("--bash-mode")` — that would race
  with the change handler and produce double-flash of the hint bar.
- `_exit_rev_mode` already restores `self.placeholder = self._idle_placeholder` at its
  end (see `_history.py`). `_sync_bash_mode_ui(False)` also restores `_idle_placeholder`.
  These don't conflict — `_exit_rev_mode` is rev-search exit only; `_sync_bash_mode_ui`
  is bash-mode exit only. If a user somehow enters rev-search while in bash mode (edge case),
  `_exit_rev_mode`'s placeholder restore will override the bash-mode placeholder, which is
  the desired fallback to idle state. The `--bash-mode` class would also be removed by the
  subsequent `on_text_area_changed` (text is now the rev-match, not starting with `!`).
  No special interaction handling is needed.
