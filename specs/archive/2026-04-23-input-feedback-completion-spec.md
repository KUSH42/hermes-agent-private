# Input Feedback, Completion UX & State Indicators Spec — 2026-04-23

**Status:** IMPLEMENTED

## Scope

Addresses completion overlay UX, input state indicators, and error/write feedback from
the 2026-04-23 input/history/completion audit. Pairs with the Mode Safety spec;
implement after that PR merges.

Issues addressed: A-2, B-1, B-2, B-3+F-3 (combined), E-1, E-2, E-3

---

## Phase A — Draft stash for programmatic setters (A-2)

### Problem

`HistorySearchOverlay` accept sets `inp.value` directly. If the user pressed Up
expecting their pre-overlay draft, they get the history match instead. The existing
`_history_draft` is only saved on the first keyboard Up-arrow nav — not on overlay
accept or other programmatic `.value` writes.

### Fix

**File:** `hermes_cli/tui/input/widget.py`

Add `_draft_stash: str | None = None` in `__init__`.

Two write points:
1. `HistorySearchOverlay` accept callback (or wherever it calls `inp.value =`):
   before overwriting, call `inp.save_draft_stash()`.
2. Any other programmatic setter that replaces the whole input (retry-inject,
   edit_cmd paste-back, etc.) — same call.

```python
def save_draft_stash(self) -> None:
    """Explicitly stash current text before a programmatic value replacement."""
    if self._history_idx == -1:   # only stash if not already in history nav
        self._draft_stash = self.text
```

**Patch `action_history_prev`** — in the `_history_idx == -1` branch, guard
`_history_draft` assignment so the accepted-match text doesn't replace the real draft:

```python
# In action_history_prev, inside the "if self._history_idx == -1:" block:
if self._history_idx == -1:
    # Guard: only save _history_draft if _draft_stash is not holding the real draft
    if self._draft_stash is None:
        self._history_draft = self.text
    # else: _draft_stash already holds the real pre-overlay draft; keep _history_draft
    self._history_idx = len(self._history) - 1
# ...rest of existing function unchanged...
```

**Patch `action_history_next`** — in the "past end" (`else`) branch, check
`_draft_stash` first so overlay-accepted text is restored correctly:

```python
# In action_history_next, replace the "past end" else branch with:
else:
    self._history_idx = -1
    if self._draft_stash is not None:
        # Restore the pre-overlay draft (stashed by save_draft_stash)
        self._history_load(self._draft_stash)
        self._draft_stash = None
    else:
        self._history_load(self._history_draft)
```

**`on_text_area_changed` stash invalidation:** If the user *edits* after the overlay
accept (typing into the loaded match), the stash becomes irrelevant:
```python
# In on_text_area_changed, inside the divergence-reset block (alongside the
# existing _history_idx reset logic):
if self._draft_stash is not None and self._history_idx == -1:
    # Not in history nav: clear stash when user edits away from the accepted text.
    # Allows Up-arrow immediately after overlay accept (stash still set);
    # clears stash only when the user has typed something new.
    if self.text != self._draft_stash:
        self._draft_stash = None
```

The rule: stash clears when `_history_idx == -1` AND the text has diverged from the
stash. While navigating history (`_history_idx != -1`), the stash is preserved — it
will be restored when the user returns past the top of history (the
`action_history_next` "past end" branch).

**Where `save_draft_stash` is called:**
- `HistorySearchOverlay._accept_result()` — before `inp.value = result.text`
- `input/widget.py`'s own rev-search accept (`_exit_rev_search(accept=True)`) does NOT
  call it — that's a different flow (rev-search, not overlay replace).

---

## Phase B — Completion overlay UX (B-1, B-2, B-3 + F-3)

### B-1: Empty reason strings

**File:** `hermes_cli/tui/widgets/completion_list.py` (or wherever `_EMPTY_REASON_TEXT` dict lives)

```python
_EMPTY_REASON_TEXT = {
    "too_short":      "  type 2+ chars to match",
    "no_results":     "  no results",
    "no_slash_match": "  no match — /help for list",
    "path_not_found": "  no such path — try @ alone",
    "loading":        "  loading…",
}
```

No logic change — purely string updates. Must verify the dict key names match
`VirtualCompletionList.empty_reason` reactive assignments in `_autocomplete.py`.

### B-2: Enter accepts highlighted completion (don't submit)

**Current:** Enter always submits the full input. Tab accepts the highlighted item.

**Fix — `widget.py` `_on_key` Enter branch** — intercept before the `action_submit()`
call (after the file-drop check, before `self.action_submit()`):

```python
# In _on_key, key == "enter" branch, AFTER the file-drop check, BEFORE action_submit():
if self._completion_overlay_visible():
    try:
        from hermes_cli.tui.completion_list import VirtualCompletionList
        clist = self.screen.query_one(VirtualCompletionList)
        if clist.highlighted >= 0:
            # Accept highlighted item instead of submitting
            self.action_accept_autocomplete()
            return  # do NOT submit; second Enter will submit
    except Exception:
        pass
# fall through to self.action_submit()
```

`VirtualCompletionList.highlighted` is an `int` reactive (value `< 0` means no item
highlighted). `action_accept_autocomplete()` is defined on `_AutocompleteMixin` and is
the same method called by Tab — it accepts the highlighted item, rewrites the input
text, and hides the overlay. After it returns, the user can continue typing or press
Enter again to submit. This is the IntelliJ / fish pattern: Enter-in-overlay = accept,
second Enter = send.

**Gotcha:** The existing code uses `self.screen.query_one(CompletionOverlay)` (not
`self.app.query_one`). The `CompletionOverlay` is pre-mounted on the screen. Always
use `self.screen.query_one()` for consistency with the rest of the codebase.

**Gotcha:** Do NOT call `overlay.action_accept_highlighted()` — that method does not
exist on `CompletionOverlay`. The accept logic lives on `_AutocompleteMixin` as
`action_accept_autocomplete()`, which is already accessible as `self.action_accept_autocomplete()`.

**Gotcha:** Do NOT use `self._overlay` to reference the overlay — `_AutocompleteMixin`
does not hold a `_overlay` attribute. All overlay access goes through
`self.screen.query_one(CompletionOverlay)` or `self.screen.query_one(VirtualCompletionList)`.

**Gotcha:** The intercept must go in `_on_key` (inside the `key == "enter"` branch),
not at the top of `action_submit()`. `action_submit()` is also called programmatically
and should not be gated on overlay state.

### B-3 + F-3: Mode legend strip (combined)

A persistent 1-row strip above the input showing active mode affordances. Hidden when
no special mode is active.

**New widget: `InputLegendBar`**  
**File:** `hermes_cli/tui/widgets/input_legend_bar.py`

```python
class InputLegendBar(Static):
    """Single-row legend above HermesInput showing active input mode affordances."""
    DEFAULT_CSS = """
    InputLegendBar {
        display: none;
        height: 1;
        padding: 0 2;
        color: $text-muted 70%;
        background: $surface;
    }
    InputLegendBar.--visible { display: block; }
    """

    LEGENDS: ClassVar[dict[str, str]] = {
        "bash":       "shell mode  ·  Tab=path  ·  Enter=run  ·  Ctrl+C=clear",
        "rev_search": "rev-search  ·  ↑↓=cycle  ·  Esc=accept  ·  Ctrl+G=abort",
        "completion": "@file  ·  Tab=accept  ·  Enter=accept  ·  Esc=cancel",
        "ghost":      "suggestion  ·  Tab=accept  ·  →=accept",
    }

    def show_legend(self, mode: str) -> None:
        text = self.LEGENDS.get(mode, "")
        self.update(text)
        self.add_class("--visible")

    def hide_legend(self) -> None:
        self.remove_class("--visible")
```

**Mounting:** In `app.compose()` (v1 path and v2 pane center):
```python
yield InputLegendBar(id="input-legend-bar")
# yield HermesInput(...)  ← existing
```
The bar sits between `OutputPanel` and `HermesInput`.

**Show/hide call sites:**
- `_sync_bash_mode_ui(is_bash: bool)` in `widget.py` → `app.query_one(InputLegendBar).show_legend("bash")` / `.hide_legend()`
- `action_rev_search()` entry → `show_legend("rev_search")`; `_exit_rev_mode()` → `hide_legend()`
- `CompletionOverlay.show_overlay()` → `show_legend("completion")`; `hide_overlay()` → `hide_legend()`
- `update_suggestion()` when suggestion is non-empty → `show_legend("ghost")`; when empty → `hide_legend()`

**Priority/override:** Only one legend is visible at a time. Higher-priority modes
replace lower-priority: bash > rev_search > completion > ghost. The caller is responsible
for correct ordering — it's natural because each mode's enter/exit hooks fire in the
right sequence.

**Compact mode:** `HermesApp.density-compact InputLegendBar { display: none !important; }`
— legend strip is hidden in compact mode to preserve vertical space.

---

## Phase C — Input state indicators (E-1, E-2, E-3)

### E-1: Error-aware placeholder

**File:** `hermes_cli/tui/input/widget.py`

Add `error_state: reactive[str | None] = reactive(None)` to `HermesInput`.

**`_refresh_placeholder()` helper** — single source of truth for placeholder text,
respecting the priority chain: locked > error > idle:

```python
def _refresh_placeholder(self) -> None:
    """Recompute and apply placeholder text based on current state priority.
    
    Priority (highest first):
      1. Locked (disabled): "running…  Ctrl+C to cancel"
      2. Error state set: "⚠ <snippet>  ·  Esc to clear"
      3. Idle: self._idle_placeholder
    """
    if self.disabled:
        self.placeholder = "running…  Ctrl+C to cancel"
    elif self.error_state:
        snippet = self.error_state[:40] + ("…" if len(self.error_state) > 40 else "")
        self.placeholder = f"⚠ {snippet}  ·  Esc to clear"
    else:
        self.placeholder = self._idle_placeholder
```

`watch_error_state` delegates to this helper:

```python
def watch_error_state(self, value: str | None) -> None:  # noqa: ARG002
    self._refresh_placeholder()
```

`_set_input_locked()` also calls `_refresh_placeholder()` — see E-3.

**Esc-to-clear:** In the Escape priority chain (`widget.py` escape handler), add a branch
BEFORE the HistorySearch/Completion/app chain:

```python
# Priority 0: error state clear
if self.error_state is not None and not self.text.strip():
    self.error_state = None   # triggers watch_error_state → _refresh_placeholder
    return
```

"No text" guard prevents Esc from eating typing-with-active-error. If the user has
typed something, Esc closes overlays as normal; error placeholder still shows because
the draft text is visible anyway.

**Wiring to `status_error` reactive:**  
In `services/watchers.py` `on_status_error(value: str)`, add to the existing method
(which already handles `TitledRule.set_error` and `_set_hint_phase`):
```python
try:
    from hermes_cli.tui.input.widget import HermesInput
    inp = self.app.query_one("#input-area", HermesInput)
    inp.error_state = value if value else None
except (NoMatches, Exception):
    pass
```
This is additive — the existing FeedbackService flash still fires. `error_state` is
a separate reactive that persists until the user explicitly clears it (Esc); the flash
decays on its own timer. Both coexist without conflict.

**FeedbackService coordination:** `_refresh_placeholder()` is the single resolver. The
placeholder priority (locked > error > idle) is always computed from current state, so
any watcher or external setter calls `_refresh_placeholder()` and gets a consistent
result regardless of call order.

### E-2: History write failure toast

**File:** `hermes_cli/tui/input/_history.py`

In `_save_to_history`, the `safe_write_file` call currently has `on_error=None`.
Add a debounced error handler:

```python
# Class-level:
_write_fail_warned: bool = False  # instance attr on HermesInput via mixin

def _on_history_write_error(self, exc: Exception) -> None:
    if getattr(self, "_write_fail_warned", False):
        return
    self._write_fail_warned = True
    log.error("history write failed", exc_info=True)
    try:
        self.app.feedback.flash(
            "hint-bar",
            "history write failed — recent entries won't persist",
            duration=6.0,
            priority=WARN,
        )
    except Exception:
        pass
```

Pass to `safe_write_file`:
```python
safe_write_file(
    self,
    _HISTORY_FILE,
    entry_text,
    mode="a",
    mkdir_parents=True,
    on_error=self._on_history_write_error,
    on_done=lambda _n: setattr(self, "_write_fail_warned", False),
)
```

`_write_fail_warned` resets to `False` on successful write via `on_done`. The
`on_done` callback receives `bytes_written: int` as its only argument (hence `_n`).
`_safe_callback` schedules it on the event loop via `app.call_from_thread()`, so
the `setattr` runs on the event loop — this is safe.

**Gotcha:** The parameter is `data` (not `content`) and `on_done` (not `on_success`).
The existing `_save_to_history` call already uses the correct positional form:
`safe_write_file(self, _HISTORY_FILE, entry_text, mode="a", mkdir_parents=True)`.
Add `on_error` and `on_done` as keyword args to that existing call.

### E-3: Locked-input indicator while agent runs

**File:** `hermes_cli/tui/input/widget.py`  
**Current:** Keys blocked silently; no visual indication.

**Fix — two parts:**

**E3a: Placeholder swap while locked:**

`HermesInput` already uses Textual's standard `disabled` reactive — `watchers.py`
sets `inp.disabled = True/False` directly (the undo watcher at line 450 and the
agent-running transition paths). Key blocking at `widget.py:225` checks `self.disabled`.
Do NOT introduce a separate `_input_locked` bool; instead add a `_set_input_locked()`
helper that updates the placeholder/class affordances alongside the existing `disabled`
state — without setting `disabled` itself (callers set it separately).

```python
def _set_input_locked(self, locked: bool) -> None:
    """Update placeholder and CSS class to reflect locked/unlocked state.
    
    Callers (WatchersService) are responsible for setting self.disabled.
    This method ONLY manages the visual affordances.
    Guard: if app is not yet running, skip DOM operations.
    """
    if not getattr(self, "is_mounted", False):
        return
    self._refresh_placeholder()
    if locked:
        self.add_class("--locked")
    else:
        self.remove_class("--locked")
```

Call site: in `services/watchers.py`, in the section that already sets
`inp.disabled = True/False` (around line 448–452 in the `on_undo_state` watcher and
wherever agent-running toggling occurs), add a call to `_set_input_locked()` alongside:

```python
inp = self.app.query_one("#input-area")
inp.disabled = locked_value
inp._set_input_locked(locked_value)
```

Since `watchers.py` has no dedicated `on_agent_running` watcher method currently, the
`_set_input_locked()` call should be added wherever `inp.disabled` is already being
mutated in `watchers.py` — specifically in `on_undo_state` and wherever agent/command
running state drives `disabled` toggling.

**E3b: CSS class `.--locked`:** Handled inside `_set_input_locked()` above.

In `hermes.tcss`:
```css
HermesInput.--locked {
    border: tall $panel-lighten-1 30%;
    color: $text-muted 60%;
}
HermesInput.--locked:focus {
    border: tall $panel-lighten-1 40%;
}
```

**Gotcha: `opacity` not supported in Textual 8.2.3 TCSS.** Do not use `opacity: 0.7`.
Use `color: $text-muted 60%` for the dimming effect instead (color-level opacity on
the text token is supported via the `<color> <alpha%>` syntax in Textual TCSS).

**Gotcha:** `HermesInput` uses Textual's standard `disabled` reactive (not a custom
`_input_locked` bool). Key blocking at `widget.py:225` checks `self.disabled`, and
`watchers.py` already sets `inp.disabled = True/False` directly. `_set_input_locked()`
is a visual-affordance helper ONLY — it must NOT set `self.disabled`; that remains the
caller's responsibility. This keeps Ctrl+C reachable even in locked state.

---

## Test targets

```
tests/tui/test_input_feedback_completion.py   # NEW
tests/tui/test_input_completion_ux.py         # update B-2 and legend strip cases
```

### New test cases

**Draft stash group (A-2):**
- `test_draft_stash_saved_by_overlay_accept`
- `test_up_after_overlay_accept_restores_draft`
- `test_draft_stash_cleared_after_typing`
- `test_draft_stash_not_clobbered_by_up_arrow`

**Empty reason group (B-1):**
- `test_empty_reason_too_short_message`
- `test_empty_reason_no_slash_match_message`
- `test_empty_reason_path_not_found_message`

**Enter accepts completion (B-2):**
- `test_enter_accepts_highlighted_completion`
- `test_enter_with_no_overlay_submits_normally`
- `test_enter_with_overlay_visible_no_highlight_submits`
- `test_second_enter_after_accept_submits`

**Legend strip (B-3 + F-3):**
- `test_legend_shows_on_bash_mode_entry`
- `test_legend_hides_on_bash_mode_exit`
- `test_legend_shows_on_rev_search_entry`
- `test_legend_shows_on_completion_overlay_open`
- `test_legend_hidden_in_compact_mode`
- `test_legend_show_hide_is_idempotent`

**Error placeholder (E-1):**
- `test_error_state_sets_placeholder`
- `test_esc_clears_error_state_when_no_text`
- `test_esc_does_not_clear_error_when_text_present`
- `test_error_placeholder_cleared_on_reset`
- `test_status_error_wires_to_error_state`
- `test_error_state_priority_over_idle_placeholder`
- `test_error_state_priority_under_locked_placeholder`

**History write failure (E-2):**
- `test_write_failure_triggers_toast`
- `test_write_failure_toast_fires_once`
- `test_write_failure_warn_resets_on_success`

**Locked input (E-3):**
- `test_locked_placeholder_set_when_disabled`
- `test_locked_placeholder_restored_when_enabled`
- `test_locked_class_added_when_locked`
- `test_locked_class_removed_when_unlocked`
- `test_locked_respects_error_state_on_unlock`
- `test_refresh_placeholder_priority_locked_beats_error`
- `test_refresh_placeholder_priority_error_beats_idle`

---

## Key gotchas

- **Completion accept method:** The accept method lives on `_AutocompleteMixin` as
  `action_accept_autocomplete()` — callable as `self.action_accept_autocomplete()` from
  `HermesInput`. There is NO `action_accept_highlighted()` on `CompletionOverlay`.
- **`VirtualCompletionList.highlighted`** is an `int` reactive (`-1` = no item highlighted,
  `>= 0` = item index). It is NOT named `highlighted_item`. Access via
  `self.screen.query_one(VirtualCompletionList).highlighted`.
- **Overlay query scope:** All existing code uses `self.screen.query_one(CompletionOverlay)`
  not `self.app.query_one(...)`. `CompletionOverlay` is mounted on the screen, not on the
  app root. Use `self.screen.query_one()` consistently.
- **No `_overlay` attribute on `_AutocompleteMixin`:** The mixin does not hold a `self._overlay`
  reference. All overlay access goes through `self.screen.query_one()`.
- `InputLegendBar` must be mounted BEFORE `HermesInput` in compose order so it visually
  sits above the input. Dock-bottom stacking applies bottom-to-top in compose order for
  bottom-docked widgets — legend bar should NOT be dock-bottom; let it sit in flow.
- **Placeholder priority:** `_refresh_placeholder()` is the single helper that resolves
  locked > error > idle. Every watcher that changes any of these three states must call it,
  never set `self.placeholder` directly. This ensures consistent state regardless of call order.
- `_write_fail_warned` as a mixin instance attribute — must be declared in `_HistoryMixin.__init__`
  (or `HermesInput.__init__` if it's wired there). If `__init__` is not called (e.g.
  `__new__`-based tests), wrap access in `getattr(self, "_write_fail_warned", False)`.
- **`safe_write_file` parameter names:** `data` (not `content`), `on_done` (not `on_success`).
  `on_done` receives `bytes_written: int` as its only arg. Use `lambda _n: ...` pattern.
- **`opacity` not supported in Textual 8.2.3 TCSS.** Use `color: $text-muted 60%` for the
  locked dimming affordance instead. Do not use `opacity:` in any new TCSS rules.
- **`HermesInput` uses `self.disabled`** (standard Textual reactive), not a custom
  `_input_locked` bool. `_set_input_locked()` is a visual-affordance helper only. The
  `disabled` bool is set by `watchers.py` callers and must not be re-set inside
  `_set_input_locked()`.
- **No dedicated `on_agent_running` watcher exists** in `watchers.py`. The `_set_input_locked()`
  call should be added alongside existing `inp.disabled` mutation sites in `watchers.py`.
  Guard inside `_set_input_locked`: `if not getattr(self, "is_mounted", False): return`.
- Legend bar: if the bar gets `display: none` via compact mode, `hide_legend()` must still
  remove `--visible` so that turning off compact mode doesn't reveal a stale legend.
- **`on_status_error` watcher in `watchers.py`** already exists — the E-1 fix is additive,
  appending the `inp.error_state` assignment. Do not replace the existing watcher body.
- **E-2 `_write_fail_warned` reset:** `on_done` lambda runs on the event loop (via
  `call_from_thread`), so `setattr(self, "_write_fail_warned", False)` is event-loop safe.
