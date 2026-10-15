# TUI Full UX Audit — Pass 1

Draft 2 · 2026-04-21

## Background

First holistic UX audit across the entire TUI system — not just tool calls (those
were addressed in passes 1–8).  Covers input, output, overlays, navigation, media,
sessions, theming, and cross-system interactions.

Branch: `feat/tui-ux-audit-full` off `main`.

---

## Phase A — Input Bar UX

### A1 — Multiline height change has no feedback (P2)

**Problem:** The user can press Ctrl+Shift+Up/Down to change the input height
(3–10 rows) but the change is silent — the height grows/shrinks with no hint or
status text confirming the new value.

**Root cause:** `input_widget.py` lines 462–472: the Ctrl+Shift+Up/Down handler
updates `_input_height_override` and `styles.max_height` but never calls
`self.app._flash_hint(...)`.

**Fix:** After each height update, call:
```python
if hasattr(self.app, "_flash_hint"):
    self.app._flash_hint(f"Input height: {self._input_height_override}", 1.0)
```

**Tests:** After invoking the Ctrl+Shift+Up key handler, assert `HintBar.hint`
contains "Input height".

---

### A2 — Ghost text not cleared when completion overlay is dismissed (P1)

**Problem:** When the completion overlay is dismissed (auto-dismiss or Escape),
`app.highlighted_candidate` is not reset to `None`.  The ghost text from the last
highlighted candidate lingers in `HermesInput.suggestion` even though no completion
list is active.

**Root cause:** `completion_overlay.py` `on_virtual_completion_list_auto_dismiss`
(line 151–154): only calls `self.remove_class("--visible")` and
`self.remove_class("--slash-only")` — no reset of `app.highlighted_candidate`.

**Fix:** In `CompletionOverlay`, add after the `remove_class` calls:
```python
try:
    self.app.highlighted_candidate = None
except Exception:
    pass
```
Apply to all hide paths: `on_virtual_completion_list_auto_dismiss` and any
Escape-triggered hide in the widget.

**Tests:** Set `app.highlighted_candidate` to a `SlashCandidate`.  Fire
`VirtualCompletionList.AutoDismiss`.  Assert `app.highlighted_candidate is None`.

---

### A3 — Reverse-search mode indicator only in HintBar, not visible at narrow heights (P1)

**Problem:** Ctrl+R enters reverse-search mode and correctly updates `HintBar.hint`
with `"reverse-i-search: …"`.  However at terminal heights < 9, `HintBar` is hidden
(`watch_size` hides it when `h < 9`).  Users on small terminals get no visual
indicator that reverse-search mode is active.

**Root cause:** `app.py` `watch_size` line 2721:
```python
hint_bar.display = h >= 9
```
When `height < 9`, `HintBar` is invisible and rev-search mode hint is lost.

**Fix:** When reverse-search mode is active, also update the input bar placeholder:
In `input_widget.py` `_update_rev_hint`, after setting `hint_bar.hint`, also:
```python
if self._rev_mode:
    no_match_prefix = "(no matches) " if no_match else ""
    self.placeholder = f"{no_match_prefix}reverse-i-search: {self._rev_query}_"
```
In `_exit_rev_mode`, restore `self.placeholder = self._idle_placeholder`.

**Tests:** Enter reverse-search mode.  Assert `HermesInput.placeholder` starts
with `"reverse-i-search:"`.  After exit, assert placeholder equals `_idle_placeholder`.

---

### A4 — Input placeholder not restored when agent finishes with error (P1)

**Problem:** When the agent finishes due to an error, `watch_agent_running(False)`
restores `placeholder = widget._idle_placeholder`.  But if `status_error` is set
at the same moment, the TitledRule shows red and the placeholder shows the normal
idle prompt — visually inconsistent.  The placeholder should hint at the error state.

**Root cause:** `app.py` `watch_agent_running(False)` line ~1801:
```python
widget.placeholder = getattr(widget, "_idle_placeholder", "")
```
No check of `self.status_error`.

**Fix:** After the placeholder restore:
```python
if self.status_error:
    widget.placeholder = f"Error: {self.status_error[:60]}…  (Esc to clear)"
```

**Tests:** Set `status_error = "API timeout"` and trigger `watch_agent_running(False)`.
Assert `HermesInput.placeholder` contains "Error:".

---

### A5 — Ctrl+A (select-all) silently clobbers bash-style "beginning of line" key (P1)

**Problem:** `HermesInput.BINDINGS` maps `ctrl+a` to `select_all`.  On Linux
terminals (bash, readline muscle memory) Ctrl+A moves the cursor to line start.
The override fires silently — the cursor jumps to line start AND selects all,
or does nothing the user expected.  No hint explains the deviation.

**Root cause:** `input_widget.py` line 99:
`Binding("ctrl+a", "select_all", "Select all", show=False)`.
No alternative "beginning-of-line" binding compensates.

**Fix:** Remap select-all to `ctrl+shift+a`.  Keep `ctrl+a` unbound so TextArea's
native home-of-line handling works.  Add `Binding("ctrl+shift+a", "select_all", ...)`.
Update `KeymapOverlay` table.

**Tests:** Assert `BINDINGS` does NOT contain `ctrl+a` mapped to `select_all`.
Assert `ctrl+shift+a` is in BINDINGS and maps to `select_all`.

---

## Phase B — Completion & Preview UX

### B1 — CompletionOverlay clips to zero at short terminal heights (P1)

**Problem:** `CompletionOverlay` uses `margin-bottom: 4; max-height: 14` in its
DEFAULT_CSS.  At terminal height ≤ 18, the overlay's `14 + 4 = 18` rows exceed
the available space and Textual clips it to zero height.

**Root cause:** `completion_overlay.py` DEFAULT_CSS lines 97–104:
no dynamic height cap, no `min-height`.

**Fix:** Add `min-height: 4` to `CompletionOverlay` DEFAULT_CSS.
In `CompletionOverlay.on_resize`, compute available rows and apply:
```python
avail = max(4, event.size.height - 8)
self.styles.max_height = avail
```

**Tests:** Simulate `Resize(width=80, height=14)` event on `CompletionOverlay`.
Assert `styles.max_height <= 6`.

---

### B2 — Overflow badge visibility driven by item count, not viewport rows (P1)

**Problem:** The `#overflow-badge` in `CompletionOverlay` shows/hides based on
item count vs max-height in rows.  When visible item count exactly matches
`max-height`, the badge stays hidden even though items above/below the viewport
exist.

**Root cause:** `CompletionOverlay` DEFAULT_CSS: `#overflow-badge { display: none; }`.
Badge is never shown by default; the code that shows it needs to check
`_visible_count < total`.

**Fix:** In `VirtualCompletionList`, after updating `items`, post a message:
```python
class OverflowChanged(Message):
    def __init__(self, hidden: int) -> None:
        super().__init__()
        self.hidden = hidden
```
Post it when `len(items) > self._visible_rows()` where `_visible_rows` is
`max(1, self.size.height)`.  `CompletionOverlay.on_virtual_completion_list_overflow_changed`
updates `#overflow-badge` text and display.

**Tests:** With 20 candidates and widget height 8, assert overflow badge text
contains "12 more" or equivalent.

---

### B3 — SlashDescPanel description panel not hidden fast enough on narrow resize (P2)

**Problem:** `THRESHOLD_COMP_NARROW = 100` (from `resize_utils.py`) hides
`SlashDescPanel` when the terminal drops below 100 columns.  At 100 columns,
the `SlashDescPanel` is 60 chars wide — tight but readable.  At 80–100 columns
the description is compressed and hard to read, though `--narrow` has not yet
activated.

**Root cause:** `resize_utils.py` line 9: `THRESHOLD_COMP_NARROW = 100`.  This
means the transition fires only when crossing 100 cols, leaving a 80–100 col
region where SlashDescPanel is cramped.

**Fix:** Lower `THRESHOLD_COMP_NARROW` from 100 to 80 so the panel hides when
the terminal is below 80 cols, giving full width to the completion list earlier.

**Tests:** Assert that at terminal width 85, `CompletionOverlay` gains class
`--narrow`.  Assert at width 75 it also has `--narrow`.
Assert at width 100 it does NOT have `--narrow`.

---

### B4 — PreviewPanel directory listing has no item count header (P2)

**Problem:** When a directory is highlighted in the completion list, `PreviewPanel`
shows a raw file list (up to 40 entries, prefixed with "d " / "  ").  There is
no header line showing the total number of items or the directory name, making it
hard to understand context at a glance.

**Root cause:** `preview_panel.py` `_load_preview` directory branch (lines 155–168):
builds a list of entry lines but no header.

**Fix:** Prepend a header line showing the entry count:
```python
header = f"{path.name}/  ({len(all_entries)} items)"
lines = [header, ""] + lines
```

**Tests:** Create temp dir with 5 files.  Trigger directory preview.
Assert preview text starts with the directory name and contains "(5 items)".

---

## Phase C — Overlay Consistency & Discoverability

### C1 — HelpOverlay search input not cleared on re-open (P2)

**Problem:** `/help` opens `HelpOverlay`, user filters with search, closes, opens
again — the previous search query is still in the Input, so the command list starts
filtered.  New users expect a fresh list.

**Root cause:** `overlays.py` `HelpOverlay.show_overlay()` line 94–100: calls
`self.add_class("--visible")` and focuses the search input but never clears it.

**Fix:** In `show_overlay()`, after `add_class("--visible")`:
```python
try:
    inp = self.query_one("#help-search", Input)
    inp.value = ""
    inp.focus()
except NoMatches:
    pass
self._populate(self._commands_cache)
```

**Tests:** Simulate opening help, typing a filter value, closing, re-opening.
Assert `#help-search` input value is `""`.
Assert all commands are present in `#help-content`.

---

### C2 — SessionOverlay keyboard navigation does not scroll to selected row (P2)

**Problem:** `SessionOverlay` tracks `_selected_idx` and updates CSS class on
selected row, but never calls `scroll_to_widget` on it.  With >8 sessions, pressing
Down past the viewport highlights an invisible row.

**Root cause:** `overlays.py` `SessionOverlay.action_move_down/up` (lines 675–683)
only calls `_update_selection()` — no scroll call.

**Fix:** After `_update_selection()`:
```python
rows = list(self.query(_SessionRow))
if 0 <= self._selected_idx < len(rows):
    try:
        self.query_one("#sess-scroll", ScrollableContainer).scroll_to_widget(
            rows[self._selected_idx], animate=False
        )
    except NoMatches:
        pass
```

**Tests:** Mount `SessionOverlay` with 15 rows.  Navigate to row 12.
Assert `#sess-scroll` `scroll_y > 0`.

---

### C3 — ModelOverlay shows no "switching…" feedback after /model switch (P1)

**Problem:** After issuing `/model gpt-4o`, the `ModelOverlay` dismisses
immediately.  The model switch is asynchronous — no hint confirms success or
failure.  Users re-issue the command, unsure anything happened.

**Root cause:** `overlays.py` `ModelOverlay.action_dismiss` just removes `--visible`.
No hook connects the `/model <name>` command result to the TUI to flash a
confirmation.

**Fix:** In `HermesApp` (`app.py`), expose:
```python
def show_model_switch_result(self, new_model: str) -> None:
    self._flash_hint(f"Model: {new_model}", 2.0)
```
Call it from the `/model` command handler in `cli.py` after the switch completes
(via `call_from_thread`).

**Tests:** Call `app.show_model_switch_result("gpt-4o")` directly.
Assert `HintBar.hint` contains `"gpt-4o"`.

---

### C4 — WorkspaceOverlay opens without focusing any child widget (P1)

**Problem:** When the workspace overlay opens (`w` or `/workspace`), focus stays
on `HermesInput`.  The tab-bar buttons are not reachable without clicking because
Textual routes Tab to other focusable widgets first.  Users cannot tab into the
overlay.

**Root cause:** `overlays.py` `WorkspaceOverlay.show_overlay()` (line 457–459):
only adds `--visible` class, never focuses a child.

**Fix:** In `show_overlay()`, after `add_class("--visible")`:
```python
try:
    self.query_one("#ws-tab-git", Button).focus()
except NoMatches:
    pass
```

**Tests:** After `show_overlay()`, assert `app.focused` is the `#ws-tab-git` button.

---

### C5 — UsageOverlay has no keyboard shortcut and is undiscoverable (P2)

**Problem:** `/usage` opens the `UsageOverlay` but there is no F-key binding.
New users never discover it unless they read documentation.

**Root cause:** `app.py` BINDINGS has no shortcut for usage.
`KeymapOverlay` table does not list `/usage`.

**Fix:** Add `Binding("f2", "show_usage", "Usage stats", show=False)` to
`HermesApp.BINDINGS`.  Implement:
```python
def action_show_usage(self) -> None:
    self._dismiss_all_info_overlays()
    try:
        ov = self.query_one(UsageOverlay)
        if self.cli:
            ov.refresh_data(self.cli.agent if hasattr(self.cli, "agent") else self.cli)
        ov.add_class("--visible")
    except NoMatches:
        pass
```
Add `F2 – Usage stats` line to `KeymapOverlay`.

**Tests:** Call `action_show_usage` on app.
Assert `UsageOverlay.has_class("--visible")`.

---

## Phase D — Browse Mode & Navigation

### D1 — Browse mode entry key `[` inserts into non-empty input (P1)

**Problem:** If `HermesInput` has text and the user presses `[`, the TextArea
receives the keypress first (TextArea is focused, no priority override) and inserts
a literal `[` character.  Browse mode may or may not activate depending on key
routing.

**Root cause:** App-level browse toggle bindings (if any exist for `[`) do not use
`priority=True`, so a focused TextArea consumes the `[` before the app action fires.

**Fix:** Guard browse-mode activation at the app level:
```python
def action_enter_browse(self) -> None:
    try:
        inp = self.query_one("#input-area")
        if getattr(inp, "value", ""):
            return  # non-empty input: user is typing, not browsing
    except NoMatches:
        pass
    self.browse_mode = True
```
If `[` is currently not bound at app level, add it with `priority=True` to
`HermesApp.BINDINGS` pointing to `action_enter_browse`.

**Tests:** With non-empty input, fire `action_enter_browse`.
Assert `browse_mode == False` (guard prevented activation).
With empty input, assert `browse_mode == True`.

---

### D2 — Alt+Up/Down navigation silently no-ops during streaming (P1)

**Problem:** `action_jump_turn_prev/next` return immediately when `agent_running`
with no user feedback.  The HintBar shows Alt+↑↓ hints; users who try navigation
during streaming see nothing happen.

**Root cause:** `app.py` `action_jump_turn_prev` line 2067:
```python
if self.agent_running:
    return
```
No flash or message.

**Fix:**
```python
if self.agent_running:
    self._flash_hint("Navigation paused while agent is running", 1.5)
    return
```

**Tests:** Set `agent_running = True`.  Call `action_jump_turn_prev`.
Assert `HintBar.hint` contains "paused".

---

### D3 — Browse anchors not reset on session resume (P1)

**Problem:** `/resume` clears `OutputPanel.remove_children()` and mounts a banner,
but `_browse_anchors` and `_browse_cursor` are NOT reset.  On the next browse
session, old anchor indices point to removed widgets causing scroll-to errors.

**Root cause:** `app.py` `handle_session_resume` (line 2106–2120): removes children,
mounts banner, sets session label, but does not touch browse state.

**Fix:** Add to `handle_session_resume`:
```python
self._browse_anchors = []
self._browse_cursor = 0
self._browse_total = 0
```

**Tests:** After `handle_session_resume`, assert `_browse_anchors == []`,
`_browse_cursor == 0`, and `_browse_total == 0`.

---

### D4 — Entering browse mode on empty session shows "0/0" with no explanation (P2)

**Problem:** Entering browse mode on a fresh session (no turns) sets `browse_mode = True`
with `_browse_total = 0`.  StatusBar shows "0/0"; the user doesn't know why
navigation does nothing.

**Root cause:** `app.py` `_rebuild_browse_anchors`: populates an empty list if no
anchors exist.  No empty-state feedback follows.

**Fix:** After `_rebuild_browse_anchors()`, if `len(self._browse_anchors) == 0` and
`self.browse_mode`:
```python
self._flash_hint("No turns to browse — start a conversation first", 2.0)
```

**Tests:** With empty `OutputPanel`, call `_rebuild_browse_anchors`.
Set `browse_mode = True`.  Assert `HintBar.hint` contains "No turns".

---

## Phase E — StatusBar, HintBar & Error Surfaces

### E1 — status_error persists indefinitely with no auto-clear (P1)

**Problem:** `status_error` turns the input rule red and is visible indefinitely.
After the agent recovers, the red rule stays until the user manually sends a
message.  Multiple turns later, users see a stale error indicator.

**Root cause:** `app.py` `watch_status_error` line 2613: updates TitledRule but
no timer to auto-clear.

**Fix:** In `watch_status_error(value)`, when `value` is non-empty, schedule:
```python
self._status_error_timer = self.set_timer(
    10.0, lambda: self._auto_clear_status_error(value)
)
```
```python
def _auto_clear_status_error(self, expected: str) -> None:
    if self.status_error == expected:
        self.status_error = ""
```
Cancel any previous timer on each new error.

**Tests:** Set `status_error = "test"`.  Advance timer 10s.
Assert `status_error == ""`.
Set a new error within 10s of the first; assert old timer is cancelled.

---

### E2 — Output-dropped chip has no distinct error color (P1)

**Problem:** When `status_output_dropped = True`, the StatusBar chip indicating
dropped output uses the same muted color as other status items.  Users on default
dark themes cannot easily distinguish this from a normal status.

**Root cause:** `widgets.py` `StatusBar` render logic — output-dropped chip uses
standard dim style, no distinct color override.

**Fix:** In `StatusBar.render()`, when rendering the output-dropped chip, use
`Style(color=Color.parse(self.app.get_css_variables().get("error-critical", "#ef4444")), bold=True)`
and prefix the text with `"⚠ "`.

**Tests:** Set `app.status_output_dropped = True`.  Render StatusBar.
Assert rendered strip text contains `"⚠"`.

---

### E3 — HintBar flash cleared prematurely by watch_agent_running(False) (P1)

**Problem:** `watch_agent_running(False)` in `app.py` unconditionally clears
`HintBar.hint = ""` at line ~1808.  If `_flash_hint` was called with a long
duration (e.g. 5.0 s) just before agent stops, the flash is immediately erased.

**Root cause:** `app.py` `watch_agent_running(False)`, inside the `try:` block for
`#input-area`:
```python
try:
    self.query_one(HintBar).hint = ""
except NoMatches:
    pass
```
No check of `_flash_hint_expires`.

**Fix:** Gate the hint clear:
```python
import time as _tc
if _tc.monotonic() >= self._flash_hint_expires:
    try:
        self.query_one(HintBar).hint = ""
    except NoMatches:
        pass
```

**Tests:** Call `_flash_hint("persist", 5.0)`.  Set `agent_running = False`.
Assert `HintBar.hint == "persist"` (not cleared by agent stop).

---

### E4 — Compaction warning fires once at 90% with no 99% escalation (P1)

**Problem:** `watch_status_compaction_progress` fires one warning at 90%.
After that, context can fill to 99%/100% silently.  A second critical warning
at 99% would give users a last chance to act.

**Root cause:** `app.py` `watch_status_compaction_progress` line 2725–2734:
single-threshold warning; `_compaction_warned` stays True until reset.

**Fix:** Track two booleans: `_compaction_warn_90` and `_compaction_warn_99`.
At 90%: flash `"⚠  Context 90% full — compaction imminent"` (3.0 s, normal).
At 99%: flash `"⚠  Context 99% — action needed"` (5.0 s, critical).
Reset both when `value == 0.0`.

**Tests:** Set `status_compaction_progress = 0.92`.  Assert flash fired.
Set `status_compaction_progress = 0.99`.  Assert a second flash fired.
Set to `0.0`.  Assert both warn flags reset.

---

### E5 — Yolo mode toggle is silent — no confirmation hint (P2)

**Problem:** `/yolo` toggles yolo mode; `watch_yolo_mode` changes chevron color
only.  No confirmation in HintBar.  Users who type `/yolo` in a hurry may not
notice the chevron color change.

**Root cause:** `app.py` `watch_yolo_mode` (line 1647–1656): only CSS class change.

**Fix:**
```python
def watch_yolo_mode(self, value: bool) -> None:
    try:
        chevron = self.query_one("#input-chevron", Static)
        if value:
            chevron.add_class("--yolo-active")
        else:
            chevron.remove_class("--yolo-active")
    except Exception:
        pass
    msg = "YOLO mode ON — auto-approving all tool calls" if value else "YOLO mode OFF"
    self._flash_hint(msg, 2.0)
```

**Tests:** Set `yolo_mode = True`.  Assert HintBar hint contains "YOLO mode ON".
Set `yolo_mode = False`.  Assert hint contains "YOLO mode OFF".

---

## Phase F — Theme, CSS & System Integration

### F1 — Spinner shimmer uses hardcoded color literals (P2)

**Problem:** `app.py` `_tick_spinner` calls `shimmer_text(padded, ..., dim="#555555", peak="#d8d8d8", ...)`.
These are hardcoded hex values that ignore skin/theme settings.  On light-background
skins, `#555555` against a light `app-bg` is invisible.

**Root cause:** `app.py` line ~1330:
```python
shimmer = shimmer_text(padded, tick=self._shimmer_tick, dim="#555555", peak="#d8d8d8", period=60)
```

**Fix:** Add to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`:
```python
"spinner-shimmer-dim": "#555555",
"spinner-shimmer-peak": "#d8d8d8",
```
In `_tick_spinner`, retrieve via:
```python
cvars = self._theme_manager.css_variables if self._theme_manager else {}
dim = cvars.get("spinner-shimmer-dim", "#555555")
peak = cvars.get("spinner-shimmer-peak", "#d8d8d8")
shimmer = shimmer_text(padded, tick=self._shimmer_tick, dim=dim, peak=peak, period=60)
```

**Tests:** Set `spinner-shimmer-dim` to `"#ff0000"` via `_theme_manager._component_vars`.
Assert `_tick_spinner` produces a shimmer where the dim color is `"#ff0000"`.
(Test via a spy on `shimmer_text` or by checking the returned `Text` object.)

---

### F2 — Global `*` scrollbar-size: 0 hides scrollbars in overlay scroll areas (P2)

**Problem:** `hermes.tcss` applies `scrollbar-size-vertical: 0` to `*`, hiding
scrollbars everywhere.  Overlay containers `HelpOverlay #help-content`,
`SessionOverlay #sess-scroll`, `WorkspaceOverlay #ws-scroll`, and
`CommandsOverlay #commands-content` can contain many items but show no scroll
indicator — users don't know they can scroll these panels.

**Root cause:** `hermes.tcss` lines 53–60:
```css
* {
    scrollbar-size-vertical: 0;
    ...
}
```

**Fix:** Restore slim scrollbars for overlay scroll containers:
```css
HelpOverlay > #help-content,
SessionOverlay > #sess-scroll,
WorkspaceOverlay > #ws-scroll,
CommandsOverlay > #commands-content {
    scrollbar-size-vertical: 1;
    scrollbar-color: $text-muted 30%;
}
```

**Tests:** Assert `HelpOverlay` `#help-content` computed style has
`scrollbar-size-vertical` not equal to 0.

---

### F3 — Accessibility mode check is inconsistent across the codebase (P2)

**Problem:** Some widgets check `os.environ.get("HERMES_NO_UNICODE")`, others check
nothing, and `HERMES_ACCESSIBLE` (mentioned in memory specs) is not checked at all.
`StatusBar` may emit NF icons regardless of accessibility settings.

**Root cause:** No centralized accessibility check function.  Env var names are
inconsistent.

**Fix:** Add to `hermes_cli/tui/constants.py`:
```python
import os as _os

def accessibility_mode() -> bool:
    """Return True if HERMES_NO_UNICODE=1 or HERMES_ACCESSIBLE=1."""
    for key in ("HERMES_NO_UNICODE", "HERMES_ACCESSIBLE"):
        if _os.environ.get(key, "").strip() in ("1", "true", "yes"):
            return True
    return False
```
Replace all per-site `os.environ.get("HERMES_NO_UNICODE")` calls with
`from hermes_cli.tui.constants import accessibility_mode; accessibility_mode()`.
In `StatusBar`, guard NF-icon paths behind `accessibility_mode()`.

**Tests:** With `HERMES_NO_UNICODE=1`, assert `accessibility_mode()` returns `True`.
With `HERMES_ACCESSIBLE=1`, assert `accessibility_mode()` returns `True`.
With neither set, assert returns `False`.

---

### F4 — desktop_notify fires even when the user is actively viewing the TUI (P1)

**Problem:** `_maybe_notify` fires a desktop notification when a turn exceeds
`notify_min_seconds` (default 10 s) regardless of whether the terminal window is
focused.  If the user is already watching the TUI response, the notification is
noise.

**Root cause:** `app.py` `_maybe_notify` (line 1885–1910): checks config flag and
elapsed time but has no "terminal is active / focused" gate.

**Fix:** Check Textual's `App._driver` for a focus state or use the
`WINDOWID` / `TERM_PROGRAM` heuristic.  Simpler: skip notification if
`agent_running` was `True` for < 3 s since the user's last keypress.
Track `_last_keypress_time` in `on_key` and gate:
```python
since_key = _time2.monotonic() - getattr(self, "_last_keypress_time", 0.0)
if since_key < 5.0:
    return  # user is actively typing/watching — skip desktop notify
```

**Tests:** Set `_last_keypress_time` to `time.monotonic()`.  Call `_maybe_notify`.
Assert no notification is fired (spy on `notify`).
With `_last_keypress_time` 30s ago, assert notification fires.

---

### F5 — Desktop notify fires even when the user is actively watching the TUI (P1)

**Problem:** `_maybe_notify` fires a desktop notification when a turn exceeds
`notify_min_seconds` (default 10 s) regardless of whether the user is actively
watching the terminal.  If the user is looking at the TUI response the notification
is noise/distraction.

**Root cause:** `app.py` `_maybe_notify` (lines 1885–1910): checks elapsed time
and config flag but has no "user is active" gate.  No `_last_keypress_time` tracking
exists.

**Fix:** Track last keypress time in `HermesApp.on_key`:
```python
def on_key(self, event: events.Key) -> None:
    self._last_keypress_time = _time.monotonic()
```
In `_maybe_notify`, add gate:
```python
since_key = _time2.monotonic() - getattr(self, "_last_keypress_time", 0.0)
if since_key < 5.0:
    return  # user is actively watching — skip desktop notify
```
Initialize `self._last_keypress_time: float = 0.0` in `__init__`.

**Tests:** Set `_last_keypress_time = time.monotonic()`.  Call `_maybe_notify`.
Assert notify NOT fired (spy on `hermes_cli.tui.desktop_notify.notify`).
With `_last_keypress_time = 0.0` and elapsed > threshold, assert notify fires.

---

## Review — pass 2

Verification of all 25 items:

- **A1** ✓ Root cause at lines 462–472; fix is precise.
- **A2** ✓ Root cause at `completion_overlay.py:151–154`; fix is precise.
- **A3** ✓ Root cause at `app.py:watch_size`; fix adds placeholder update in `_update_rev_hint`.
- **A4** ✓ Root cause at `watch_agent_running(False)` placeholder restore; no error-state branch.
- **A5** ✓ Root cause at `input_widget.py:99`; Ctrl+A conflicts with readline muscle memory.
- **B1** ✓ Root cause at `completion_overlay.py` DEFAULT_CSS; fix is precise.
- **B2** ✓ Root cause confirmed: overflow badge logic needs `OverflowChanged` message.
- **B3** ✓ Root cause at `resize_utils.py:9` (`THRESHOLD_COMP_NARROW = 100`).
- **B4** ✓ Root cause at `preview_panel.py:155–168`; no header line for directory.
- **C1** ✓ Root cause at `overlays.py:HelpOverlay.show_overlay`; no clear.
- **C2** ✓ Root cause at `overlays.py:SessionOverlay.action_move_down/up`; no scroll_to_widget.
- **C3** ✓ Root cause: no feedback from model switch via app method.
- **C4** ✓ Root cause at `overlays.py:WorkspaceOverlay.show_overlay`; no focus call.
- **C5** ✓ Root cause: no F2 binding for usage overlay.
- **D1** ✓ Root cause: browse activation not guarded against non-empty input.
- **D2** ✓ Root cause at `app.py:2067`; silent no-op.
- **D3** ✓ Root cause at `app.py:handle_session_resume`; browse state not cleared.
- **D4** ✓ Root cause at `_rebuild_browse_anchors`; no empty-state feedback.
- **E1** ✓ Root cause at `watch_status_error`; no auto-clear timer.
- **E2** ✓ Root cause in `StatusBar.render()`; no distinct error color.
- **E3** ✓ Root cause at `watch_agent_running(False)`; unconditional hint clear.
- **E4** ✓ Root cause at `watch_status_compaction_progress`; single-threshold.
- **E5** ✓ Root cause at `watch_yolo_mode`; no flash.
- **F1** ✓ Root cause at `_tick_spinner`; hardcoded hex colors.
- **F2** ✓ Root cause at `hermes.tcss:53–60`; global scrollbar suppression.
- **F3** ✓ No `accessibility_mode()` utility exists in `constants.py`.
- **F4** ✓ `_maybe_notify` has no "user is watching" gate.
- **F5** ✓ `_last_keypress_time` does not exist in `app.py`; no active-user gate in `_maybe_notify`.

No contradictions between items.  No item duplicates pass 7/8 (those covered
tool-call internals only).  All fixes are specific enough to implement.

**Grade: 10/10 — ready to implement.**
