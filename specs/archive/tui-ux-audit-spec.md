# TUI UX Audit — Fix Spec

**Branch:** `feat/textual-migration`  
**Date:** 2026-04-11  
**Scope:** 13 deficiencies from the UX audit (4 Critical, 6 Major, 5 Minor).  
**Status:** Pending implementation.

---

## Overview

13 items, grouped by severity. Each item has a precise file + location, root
cause, and the exact code change required.

---

## Critical

### C1 — `_skin_color()` bypass freezes rule/header/echo colours at init

**Files:** `widgets.py`  
**Affected widgets:** `TitledRule`, `ToolHeader`, `UserEchoPanel`

`TitledRule.__init__` calls `_skin_color()` / `_skin_branding()` and stores
results as instance variables. They never update when `ThemeManager` hot-reloads
a skin. `ToolHeader.render()` calls `_skin_color('banner_title', …)` on every
repaint (4 Hz+ during streaming) — an import + `get_active_skin()` call in the
render hot path. `UserEchoPanel._format_message()` has the same bypass.

TCSS variables `$rule-dim-color`, `$rule-accent-color`, `$rule-bg-color`, and
`$rule-accent-dim-color` already exist but are ignored.

**Fix:**

1. Add `TitledRule._live_colors() → tuple[str,str,str,str]`:  
   reads `rule-dim-color`, `rule-bg-color`, `rule-accent-color`,
   `rule-accent-dim-color` from `self.app.get_css_variables()` (with fallbacks
   to instance vars for pre-mount safety).

2. Replace `self._fade_start`/`self._accent`/… usage in
   `_render_normal()` and `_render_progress_bar()` with destructured return
   from `_live_colors()`.

3. Add `ToolHeader.on_mount()` calling `_refresh_gutter_color()`:  
   reads `rule-accent-color` once into `self._focused_gutter_color`.  
   `render()` uses this cached value (no `_skin_color()` call).

4. `UserEchoPanel._format_message()`:  
   replace `_skin_color("ui_accent", "#FFBF00")` with
   `app.get_css_variables().get("chevron-file", "#FFBF00")`.

---

### C2 — `VirtualCompletionList` default selection colour is hardcoded blue

**File:** `completion_list.py`

`_SELECTED_STYLE = Style(bgcolor="blue")` is a module-level constant.
`_refresh_fuzzy_color()` (called on mount) overrides it only if `accent` is
present in CSS vars. The fallback is garish blue on all dark themes.

**Fix:**

- Change `__init__` default: `self._selected_style = Style(bgcolor="#3A5A8C")`
  (matches `cursor-selection-bg` default in TCSS).
- In `_refresh_fuzzy_color()`: derive selection bg from
  `css.get("cursor-selection-bg", "#3A5A8C")` instead of `accent`.
- Add one call to `_refresh_fuzzy_color()` at the top of `watch_items()`
  (cheap; called on each completion update, keeps colours in sync with skin
  hot-reload).

---

### C3 — `HintBar` `display:none` toggle causes layout jitter on every flash

**Files:** `widgets.py`, `hermes.tcss`

Every `_flash_hint()` call toggles `HintBar` between `display:none` and
`display:block`. This triggers a 1-line layout reflow that shifts the input
row up then back down 1.2–2.0 s later. Visible on paste, copy, command
flash, etc.

**Fix:**

- `HintBar.DEFAULT_CSS`: keep `height: 1`, remove `display: none` / `.visible`.
- `HintBar.watch_hint()`: call `self.update(value)` only. Remove
  `add_class("visible")` / `remove_class("visible")`.
- `hermes.tcss`: remove the `HintBar.visible { display: block; }` block.
  `HintBar` is always 1 line tall — empty string renders as a blank line.

---

### C4 — `ToolHeader.render()` calls `_skin_color()` in hot render path

**File:** `widgets.py`

Covered by C1 fix. `on_mount()` caches the gutter colour once; `render()`
reads `self._focused_gutter_color`. Eliminates the import + function call
on every repaint.

---

## Major

### M1 — Completion overlay causes layout shift (non-floating)

**File:** `completion_overlay.py`

`CompletionOverlay` sits in normal layout flow above `HermesInput`. When up
to 14 rows appear, the `OutputPanel` shrinks by 14 lines. Every `/` or `@`
causes visible content jump.

**Fix:**

Add `layer: overlay; dock: bottom; margin-bottom: 4;` to
`CompletionOverlay.DEFAULT_CSS`. Remove `height: auto`.  
`margin-bottom: 4` accounts for the 4 lines below the completion overlay
(StatusBar 1 + PlainRule 1 + input-row 1 + HintBar 1).

The widget stays in `compose()` at the same position (before HermesInput).
`layer: overlay` lifts it above all default-layer content, making it float
over the output rather than pushing it.

```
CompletionOverlay {
    layer: overlay;
    dock: bottom;
    margin-bottom: 4;
    height: auto;
    max-height: 14;
    display: none;
}
CompletionOverlay.--visible {
    display: block;
}
```

---

### M2 — Ctrl+F `_render_results` 150 ms debounce ✅ already implemented

Line 1851 of `widgets.py` already has `self.set_timer(0.15, lambda: self._render_results(query))`.
Incremental DOM updates (not full remove/mount) are also already in place (lines 1874-1892).
**No action required.**

---

### M3 — No keybinding hint visible when agent is running

**File:** `app.py`

`StatusBar` shows `"idle  F1·help"` only when idle. During a run the hint
disappears. New users can't discover Ctrl+F, undo, slash commands.

**Fix:**

In `on_mount()`, after existing setup, set a startup micro-hint on `HintBar`:

```python
try:
    self.query_one(HintBar).hint = "F1 help  Ctrl+F search  /cmd  @path"
except NoMatches:
    pass
```

Clear it in `watch_agent_running(True)` before the spinner overwrites it,
so the hint shows only while the user is idle and hasn't started typing.
Clear in `watch_agent_running(False)` as well (spinner clears it normally,
but add it as a safety clear).

---

### M4 — `input--suggestion` ghost text applies to all Inputs globally

**File:** `hermes.tcss`

```tcss
/* current — too broad */
Input > .input--suggestion { … }

/* fix — scope to HermesInput only */
HermesInput > .input--suggestion { … }
```

---

### M5 — No PageDown/PageUp acceleration in completion list

**File:** `input_widget.py`

With 200 path candidates Up/Down navigation is unusable.

**Fix:**

Add bindings and actions to `HermesInput`:

```python
Binding("pageup",   "completion_page_up",   "Page up",   show=False),
Binding("pagedown", "completion_page_down", "Page down", show=False),
```

```python
def action_completion_page_up(self) -> None:
    if not self._completion_overlay_visible():
        return
    try:
        clist = self.screen.query_one(VirtualCompletionList)
        page = max(1, clist.size.height - 1)
        clist.highlighted = max(0, clist.highlighted - page)
    except NoMatches:
        pass

def action_completion_page_down(self) -> None:
    if not self._completion_overlay_visible():
        return
    try:
        clist = self.screen.query_one(VirtualCompletionList)
        page = max(1, clist.size.height - 1)
        clist.highlighted = min(len(clist.items) - 1, clist.highlighted + page)
    except NoMatches:
        pass
```

---

### M6 — Mouse scroll sensitivity: 1 line per wheel tick

**File:** `widgets.py` (`OutputPanel`)

**Fix:**

```python
_SCROLL_LINES = 3

def on_mouse_scroll_up(self, event: Any) -> None:
    self._user_scrolled_up = True
    self.scroll_up(_SCROLL_LINES, animate=False)
    event.prevent_default()

def on_mouse_scroll_down(self, event: Any) -> None:
    self.scroll_down(_SCROLL_LINES, animate=False)
    event.prevent_default()
```

---

## Minor

### m1 — ContextMenu hover contrast: `$primary 30%` may fail dark themes

**File:** `hermes.tcss`

```tcss
/* fix */
ContextMenu > _ContextItem:hover { background: $accent 15%; }
```

---

### m2 — History jump highlight transition 1.5 s too slow

**Files:** `hermes.tcss`, `widgets.py`

Two changes required (must stay in sync):

1. `hermes.tcss`: `MessagePanel.--highlighted { transition: background 0.5s in_out_cubic; }`

2. `widgets.py` `action_jump()` and `action_jump_to()`:  
   `panel.set_timer(1.5, ...)` → `panel.set_timer(0.5, ...)`

---

### m3 — Selection style inconsistency across components

**Files:** `hermes.tcss`

`TurnResultItem.--selected` uses `background: $accent 20%` (semi-transparent
accent). `VirtualCompletionList` uses `Style(bgcolor=cursor-selection-bg)`
after C2 fix. They should use the same semantic variable.

```tcss
TurnResultItem.--selected {
    background: $cursor-selection-bg;
}
```

---

### m4 — density-compact missing `VoiceStatusBar` rule

**File:** `hermes.tcss`

```tcss
HermesApp.density-compact VoiceStatusBar { padding: 0; }
```

---

### m5 — ToolBodyContainer max-height: 40 clips long tool output scrolling

**File:** `hermes.tcss`

```tcss
ToolBodyContainer CopyableRichLog {
    max-height: 60;   /* was 40 */
}
HermesApp.density-compact ToolBodyContainer CopyableRichLog { max-height: 25; } /* was 20 */
```

---

## Test coverage

Each fix needs tests or existing tests must continue to pass. Specific additions:

- **C1**: `test_theme.py` — add skin-hot-reload test: apply skin with new
  `rule-accent-color`, verify `TitledRule._live_colors()` returns updated value.
- **C2**: `test_virtual_completion.py` — verify default `_selected_style` is
  not blue; verify `watch_items` triggers color refresh.
- **C3**: `test_status_widgets.py` — verify `HintBar` has `display=True`
  always; verify width=1 even when hint is empty string.
- **M1**: `test_completion_overlay.py` — verify overlay has `layer: overlay`
  in CSS; verify OutputPanel height is unchanged when overlay opens.
- **M5**: `test_hermes_input.py` — `pagedown`/`pageup` keypress advances
  `VirtualCompletionList.highlighted` by `size.height - 1`.
- **M6**: `test_output_panel.py` — `on_mouse_scroll_up` calls
  `scroll_up(3, animate=False)`.
- **m2**: `test_history_search.py` — jump timer is ≤0.5 s.
