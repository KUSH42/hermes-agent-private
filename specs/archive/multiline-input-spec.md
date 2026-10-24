# Spec: Multiline Input Bar

**Status:** Ready for implementation  
**Date:** 2026-04-17  
**Target:** `hermes_cli/tui/input_widget.py` + `hermes.tcss` + `hermes_cli/tui/app.py` (§7, §10)

---

## 1. Goal

Change the input bar from fixed 1-line to a growing 1–3 line multiline field.

- Grows from 1 → 3 rows as user types or inserts newlines (soft-wrap counts)
- `Shift+Enter` inserts newline; `Enter` alone submits
- When text > 3 rows: vertical scrollbar appears, height stays capped at 3
- Ghost text (history-based, Fish-style) preserved via TextArea's `suggestion` reactive
- Spinner placeholder shimmers left-to-right while agent runs (crest = bright highlight over dark text)
- Input stays enabled while agent runs (no disable during agent turns)
- All existing features preserved: history nav, autocomplete overlay, file drop, Ctrl+V paste, terminal paste, text selection, right-click context menu

---

## 2. Root cause of complexity

`HermesInput` extends Textual `Input`. `Input` is single-line by design — its renderer outputs one line regardless of CSS height. Multiline requires replacing the base class with `TextArea`.

---

## 3. Approach: Rebase `HermesInput` onto `TextArea`

Replace `class HermesInput(Input, can_focus=True)` with `class HermesInput(TextArea, can_focus=True)`.

Constructor call:
```python
super().__init__(
    text="",
    soft_wrap=True,          # text wraps → grows height naturally
    compact=True,             # no border (matches current border: none)
    tab_behavior="focus",     # we intercept Tab in _on_key ourselves
    show_line_numbers=False,
    highlight_cursor_line=False,
    id=id,
    classes=classes,
)
```

Key API differences bridged:

| Old (`Input`)             | New (`TextArea`)                                        |
|---------------------------|---------------------------------------------------------|
| `.value: str`             | `.text: str` — bridge via `value` property              |
| `.cursor_position: int`   | `.cursor_location: (row, col)` — bridge flat int        |
| `watch_value()`           | `on_text_area_changed()`                                |
| `Input.Suggester` ghost   | `TextArea.suggestion` reactive + `update_suggestion()`  |
| `placeholder` spinner     | `TextArea.placeholder` reactive — set directly          |
| custom undo stack         | TextArea built-in undo (`ctrl+z` / `ctrl+y`)            |
| `action_submit()` binding | `_on_key` intercept — BINDINGS fire too late (see §4.5) |

---

## 4. Behavioral spec

### 4.1 Height and scrolling

```tcss
/* hermes.tcss */
#input-row {
    height: auto;           /* was: height: 1 */
    padding: 0 1;
    background: $app-bg;
}

HermesInput {
    height: auto;           /* was: height: 1 */
    max-height: 3;          /* cap at 3 rows */
    width: 1fr;
    background: $app-bg;
    border: none;
    padding: 0;
    scrollbar-size: 1 1;
}

#input-chevron {
    height: auto;
    min-height: 1;
    content-align: left top;   /* pin ❯ to top-left as input grows */
}
```

`TextArea` with `height: auto` uses `get_content_height()` to report actual line count to the layout engine. Combined with `max-height: 3`, the widget grows 1 → 3 rows and then clips with a scrollbar. `soft_wrap=True` (default) means a long single line wraps into multiple rows, contributing to the height count.

### 4.2 Key bindings

**Do NOT use `BINDINGS` for `enter`.** TextArea's `_on_key` intercepts `enter` first, calls `event.prevent_default()`, and inserts `\n` before any BINDINGS binding can fire. All special keys for submit, newline, history, completion, and Tab must be handled in `_on_key` before calling `super()._on_key(event)`.

Keys handled in `_on_key` before `super()`:

| Key           | Action                                              |
|---------------|-----------------------------------------------------|
| `enter`       | Submit (prevent default, call `action_submit()`)    |
| `shift+enter` | Insert `\n` at cursor (prevent default)             |
| `tab`         | Accept completion or accept ghost text (prevent default) |
| `up`          | Completion nav or history prev if on row 0          |
| `down`        | Completion nav or history next if on last row       |
| `pageup`      | Completion page up if overlay visible; else pass through |
| `pagedown`    | Completion page down if overlay visible; else pass through |
| `escape`      | Dismiss overlay if visible; else bubble             |

Keys handled via `BINDINGS` (no `_on_key` conflict for these):

| Key            | Binding / action              |
|----------------|-------------------------------|
| `ctrl+a`       | `select_all` (overrides TextArea's `home,ctrl+a` → `cursor_line_start`) |
| `ctrl+shift+z` | `redo` (TextArea has `ctrl+y` built-in but not `ctrl+shift+z`) |

TextArea already has in BINDINGS: `ctrl+z` → `undo`, `ctrl+y` → `redo`, `ctrl+x` → `cut`, `ctrl+c` → `copy`, `ctrl+v` → `paste`, all shift+arrow selections, home/end, delete, backspace.

Remove from `HermesInput.BINDINGS`: `up`, `down`, `pageup`, `pagedown`, `escape`, `tab`, `ctrl+z`, `ctrl+shift+z`, `ctrl+y` — all handled in `_on_key` or inherited from TextArea.

Keep in `HermesInput.BINDINGS`:
```python
BINDINGS = [
    Binding("ctrl+a",       "select_all",  "Select all",  show=False),
    Binding("ctrl+shift+z", "redo",        "Redo",        show=False),
]
```

### 4.3 `_on_key` override skeleton

```python
async def _on_key(self, event: events.Key) -> None:
    if self.disabled and event.is_printable:
        event.prevent_default()
        return

    key = event.key

    # --- Submit ---
    if key == "enter":
        event.prevent_default()
        self.action_submit()
        return

    # --- Newline ---
    if key == "shift+enter":
        event.prevent_default()
        self.insert("\n")
        return

    # --- Tab: accept completion or ghost text ---
    if key == "tab":
        event.prevent_default()
        self.action_accept_autocomplete()
        return

    # --- Completion overlay navigation ---
    if key == "escape":
        if self._completion_overlay_visible():
            event.prevent_default()
            self._hide_completion_overlay()
            return
        # No overlay: let escape bubble for app-level interrupt/browse

    if key == "pageup":
        if self._completion_overlay_visible():
            event.prevent_default()
            self.action_completion_page_up()
            return
        # else pass through to TextArea cursor_page_up

    if key == "pagedown":
        if self._completion_overlay_visible():
            event.prevent_default()
            self.action_completion_page_down()
            return

    # --- Smart Up/Down: history nav vs cursor movement ---
    if key == "up":
        if self._completion_overlay_slash_only():
            event.prevent_default()
            self._hide_completion_overlay()
            self._suppress_autocomplete_once = True
            self.action_history_prev()
            return
        elif self._completion_overlay_visible():
            event.prevent_default()
            self._move_highlight(-1)
            return
        elif self.cursor_location[0] == 0:
            event.prevent_default()
            self.action_history_prev()
            return
        # else let TextArea move cursor up

    if key == "down":
        if self._completion_overlay_slash_only():
            event.prevent_default()
            self._hide_completion_overlay()
            self._suppress_autocomplete_once = True
            self.action_history_next()
            return
        elif self._completion_overlay_visible():
            event.prevent_default()
            self._move_highlight(+1)
            return
        else:
            last_row = self.text.count("\n")
            if self.cursor_location[0] >= last_row:
                event.prevent_default()
                self.action_history_next()
                return
        # else let TextArea move cursor down

    await super()._on_key(event)
```

### 4.4 `action_submit`

```python
def action_submit(self) -> None:
    text = self.text.strip()
    if self.disabled or not text:
        return
    self._save_to_history(text)
    self._hide_completion_overlay()
    self.post_message(self.Submitted(text))
    # load_text("") resets undo history — correct post-submit state.
    # Do NOT use clear() here; it adds to undo history.
    self.load_text("")
    self._history_idx = -1
    self._suppress_autocomplete_once = False
```

### 4.5 Why BINDINGS can't handle `enter`

TextArea's `_on_key` runs before the BINDINGS dispatch layer. For `enter`, it calls `event.stop()` and `event.prevent_default()` and inserts `\n` directly via `_replace_via_keyboard`. BINDINGS bound to `enter` are never reached. Handle all keys that TextArea intercepts in `_on_key` override.

---

## 5. Ghost text (history-based)

TextArea 8.2.3 has a `suggestion: reactive[str]` that renders after the cursor in the `text-area--suggestion` style. `action_cursor_right()` inserts the suggestion when it is non-empty and cursor is at end. This replaces `HistorySuggester` entirely.

Override `update_suggestion()` which TextArea calls after every edit:

```python
def update_suggestion(self) -> None:
    """Set ghost text from history (Fish-style)."""
    current = self.text
    # Ghost text only when: single-line, non-empty, cursor at end of text.
    # Mid-text cursor → clear so ghost text never appears mid-line.
    if not current or "\n" in current:
        self.suggestion = ""
        return
    row, col = self.cursor_location
    if row != 0 or col != len(current):
        self.suggestion = ""
        return
    for entry in reversed(self._history):
        if entry.startswith(current) and entry != current:
            self.suggestion = entry[len(current):]
            return
    self.suggestion = ""
```

The cursor-at-end guard is critical: `action_cursor_right()` inserts `self.suggestion` at the current cursor position. If `suggestion` were set while cursor was mid-text, accepting it would corrupt the text. The guard ensures `suggestion` is always `""` when cursor is not at end, making `action_cursor_right` safe to call unconditionally.

`Tab` (§4.3) calls `action_accept_autocomplete()`. When no overlay is visible, `action_accept_autocomplete` delegates to `self.action_cursor_right()` — TextArea's built-in cursor-right, which inserts `self.suggestion` if non-empty.

No separate `HistorySuggester` class. Delete `hermes_cli/tui/history_suggester.py`.

Style override in `hermes.tcss` (COMPONENT_CLASSES inherit from TextArea):
```tcss
HermesInput > .text-area--suggestion {
    color: $text-muted;
}
```

---

## 6. Sanitization changes

`_sanitize_input_text` currently converts `\n` and `\r` to spaces. Change:
- `\r` → strip (bare CR is not useful)
- `\n` → **keep** (multiline is the point)
- `\t` → space (tabs are awkward in terminal input)
- Other control chars (category C, excluding `\n`) → strip

```python
def _sanitize_input_text(text: str) -> str:
    sanitized: list[str] = []
    for ch in text:
        if ch == "\r":
            continue
        if ch == "\t":
            sanitized.append(" ")
            continue
        if unicodedata.category(ch).startswith("C") and ch != "\n":
            continue
        sanitized.append(ch)
    return "".join(sanitized)
```

`on_text_area_changed` replaces `watch_value` + `watch_cursor_position`. The `_sanitizing` guard prevents infinite loop (`load_text` fires `Changed`):

```python
def on_text_area_changed(self, event: TextArea.Changed) -> None:
    if self._sanitizing:
        return
    raw = self.text
    sanitized = _sanitize_input_text(raw)
    if sanitized != raw:
        self._sanitizing = True
        try:
            cursor = self.cursor_location
            self.load_text(sanitized)
            # Cursor is clamped to valid range by TextArea if sanitization
            # shortened the text. This is benign and expected.
            self.move_cursor(cursor, select=False)
        finally:
            self._sanitizing = False
        return
    self._update_autocomplete()
```

`_sanitizing: bool = False` added in `__init__`.

No `watch_cursor_position` equivalent needed: TextArea's `on_text_area_changed` fires after both text and cursor are settled, so the race condition that existed in `Input` (cursor lags one char behind) does not occur.

---

## 7. Spinner text + shimmer

### 7.1 Spinner system (confirmed unchanged)

`_tick_spinner` runs at 0.1s intervals. It assembles:
- `frame` = braille spinner character (e.g. `⠋`) via `_next_spinner_frame()`
- `hint_suffix` = tool label + optional overlay wait state via `_build_hint_text()`
- `elapsed` = `monotonic() - _tool_start_time` when a tool is running, appended as `· 2.3s`
- Combined: `" ⠋ read_file · 2.3s"` (leading space so cursor doesn't obscure first char)

`_tick_duration` runs at 1s and refreshes live response metrics. Unchanged.

TextArea 8.2.3 has `placeholder: reactive[str | Content]` that renders when `.text == ""`. Deliver spinner text via `inp.placeholder` — already in the existing `_tick_spinner` code (`hasattr(inp, "placeholder")` guard). No changes to delivery logic needed.

Remove `spinner_text: reactive[str]` from `HermesInput` and `watch_spinner_text`. The `#spinner-overlay` Static stays in DOM at `display: none` — its display-toggle logic in `_tick_spinner` already sets it to `False` unconditionally; no further changes.

Input is **never hidden or disabled** while agent runs. Input stays focusable for interrupt typing.

### 7.2 Shimmer effect

While the agent is running, the placeholder text (`" ⠋ read_file · 2.3s"`) shimmers with a traveling highlight crest that sweeps left-to-right. The crest is a bright near-white; the trough is a muted dark grey — the net effect is a moving "window of light" over dark placeholder text.

**Implementation uses `shimmer_text()` from `hermes_cli/tui/animation.py`** — already exists, already used for completion list and thinking shimmer.

**Colors** (match existing dark-theme shimmer palette):
- `dim` = `"#555555"` — dark muted (base trough color)
- `peak` = `"#d8d8d8"` — near-white (crest highlight)
- `period` = `30` ticks × 0.1s = 3.0 s per sweep (subtle, not distracting)

**Delivery**: `Content.from_rich_text(rich_text)` — `Content.from_rich_text` exists in Textual 8.2.3; `placeholder` reactive accepts `str | Content`.

**In `_tick_spinner`**, replace:
```python
if hasattr(inp, "placeholder"):
    inp.placeholder = padded
```
with:
```python
if hasattr(inp, "placeholder"):
    if padded and getattr(self, "_animations_enabled", True):
        from hermes_cli.tui.animation import shimmer_text
        from textual.content import Content
        shimmer = shimmer_text(
            padded,
            tick=self._spinner_idx,
            dim="#555555",
            peak="#d8d8d8",
            period=30,
        )
        inp.placeholder = Content.from_rich_text(shimmer)
    else:
        inp.placeholder = padded
```

`_spinner_idx` is already incremented each tick in `_next_spinner_frame` — no extra counter needed.

**Reduced-motion**: when `_animations_enabled` is False (existing app flag), fall back to plain string placeholder (no shimmer).

**Spinner stops**: when `watch_agent_running(False)` fires, `inp.placeholder = ""` already runs (existing code at line ~933). Shimmer stops automatically.

Style placeholder base color in TCSS (shimmer overrides per-character but the base CSS still applies when animations are off):
```tcss
HermesInput > .text-area--placeholder {
    color: $text-muted;
}
```

---

## 8. Selection/replace bridge — app.py compatibility (HIGH)

`app.py` at lines 1381–1394 handles file-drop path insertion into the input. It reads `inp.selection.start` and `inp.selection.end` and uses them as **flat integer offsets** into `inp.value`:

```python
# OLD (works with Input — start/end are ints):
start, end = selection.start, selection.end
before = inp.value[:start]   # int slice ✓
after  = inp.value[end:]     # int slice ✓
inp.replace(payload, start, end)
```

With TextArea, `selection.start` and `selection.end` are `(row, col)` tuples. Slicing `inp.value[:tuple]` raises `TypeError`.

**Fix**: add two bridge methods to `HermesInput`:

```python
def _location_to_flat(self, loc: tuple[int, int]) -> int:
    """Convert (row, col) TextArea location to flat string offset."""
    row, col = loc
    lines = self.text.split("\n")
    return sum(len(lines[i]) + 1 for i in range(row)) + col

def replace_flat(self, text: str, start: int, end: int) -> None:
    """Replace flat-offset range with text. Bridge for app.py file-drop code."""
    lines = self.text.split("\n")
    s_row, s_col = 0, start
    for i, line in enumerate(lines):
        if s_col <= len(line):
            s_row = i; break
        s_col -= len(line) + 1
    e_row, e_col = 0, end
    for i, line in enumerate(lines):
        if e_col <= len(line):
            e_row = i; break
        e_col -= len(line) + 1
    self.replace(text, (s_row, s_col), (e_row, e_col))
```

**Update app.py** (lines 1381–1394) to use bridges:

```python
selection = getattr(inp, "selection", None)
if hasattr(inp, "_location_to_flat") and selection is not None:
    # TextArea: convert (row,col) to flat ints for string slicing
    start = end = inp.cursor_pos
    if not selection.is_empty:
        start = inp._location_to_flat(selection.start)
        end   = inp._location_to_flat(selection.end)
else:
    start = end = getattr(inp, "cursor_position", 0)
    if selection is not None and not selection.is_empty:
        start, end = selection.start, selection.end

before = inp.value[:start]
after  = inp.value[end:]
prefix = "" if not before or before[-1].isspace() else " "
suffix = "" if not after  or after[0].isspace()  else " "
payload = prefix + " ".join(tokens) + suffix

if selection is not None and not selection.is_empty:
    if hasattr(inp, "replace_flat"):
        inp.replace_flat(payload, start, end)
    elif hasattr(inp, "replace"):
        inp.replace(payload, start, end)
else:
    inp.insert_text(payload)
```

## 9. API compatibility bridges

`app.py` uses `.value`, `.content`, `.cursor_pos`, and `.cursor_position`. Bridge all four:

```python
@property
def value(self) -> str:
    return self.text

@value.setter
def value(self, v: str) -> None:
    # load_text resets undo history and does not trigger our _sanitizing guard.
    # Caller is responsible for pre-sanitizing if needed.
    self.load_text(v)

@property
def content(self) -> str:
    return self.text

@content.setter
def content(self, v: str) -> None:
    self.load_text(_sanitize_input_text(v))

@property
def cursor_pos(self) -> int:
    """Flat cursor offset compatible with old single-line API."""
    row, col = self.cursor_location
    lines = self.text.split("\n")
    return sum(len(lines[i]) + 1 for i in range(row)) + col

@cursor_pos.setter
def cursor_pos(self, pos: int) -> None:
    lines = self.text.split("\n")
    row = 0
    for line in lines:
        if pos <= len(line):
            self.move_cursor((row, pos))
            return
        pos -= len(line) + 1
        row += 1
    self.move_cursor((len(lines) - 1, len(lines[-1])))

@property
def cursor_position(self) -> int:
    """Alias for cursor_pos (app.py uses both names)."""
    return self.cursor_pos

@cursor_position.setter
def cursor_position(self, pos: int) -> None:
    self.cursor_pos = pos
```

`value.setter` uses `load_text(v)` directly (no sanitize call). Sanitization runs via `on_text_area_changed` after the change fires. This preserves existing behaviour where setting `.value` with sanitizable content gets cleaned up reactively. **Exception**: `content.setter` pre-sanitizes because callers set content from external sources.

`insert_text(text)` → `self.insert(_sanitize_input_text(text))` (TextArea `insert()` inserts at cursor).

`clear()` → `self.load_text("")` (resets undo history; override the inherited `clear()` method).

---

## 10. Autocomplete cursor position

`_update_autocomplete` calls `detect_context(self.value, self.cursor_position)`.

- `self.value` → bridges to `.text` ✓  
- `self.cursor_position` → bridges to flat int ✓

Slash command guard: multiline input starting with `/` is not a slash command. Add `\n not in self.value` guard:

```python
if (
    "\n" not in self.value
    and self.value.startswith("/")
    and _SLASH_FULL_RE.match(self.value)
):
    ...
```

---

## 11. Paste, drag-and-drop, text selection, context menu

### 11.1 Terminal paste (bracketed paste / `events.Paste`)

TextArea has `_on_paste(event: events.Paste)` which calls `_replace_via_keyboard(event.text, *self.selection)`. Our override keeps the same structure:

```python
def _on_paste(self, event: events.Paste) -> None:
    dropped_paths = parse_dragged_file_paste(event.text)
    if dropped_paths:
        self.post_message(self.FilesDropped(dropped_paths))
        event._no_default_action = True
        event.stop()
        return
    try:
        self.app._flash_hint(f"{ICON_COPY}  {len(event.text)} chars pasted", 1.2)
    except Exception:
        pass
    # No _push_undo_snapshot() — TextArea manages its own undo history.
    super()._on_paste(event)  # calls TextArea._on_paste → _replace_via_keyboard
```

### 11.2 Clipboard paste (Ctrl+V)

TextArea has `Binding("ctrl+v", "paste")` → `action_paste()` which reads `self.app.clipboard` and inserts. This works unchanged. `_paste_into_input()` in app.py calls `inp.insert_text(text)` → our bridge calls `self.insert(text)`. Both paths work. ✓

### 11.3 Drag and drop

`_on_paste` calls `parse_dragged_file_paste(event.text)` first — if the pasted text looks like dragged file paths, it posts `FilesDropped` and stops the event. TextArea never sees the paste. Unchanged. ✓

### 11.4 Text selection

TextArea provides native text selection:
- Shift+Arrow: extends selection character/line at a time
- Shift+Home/End: extends to line start/end
- Click + drag: drag selection (TextArea handles `_on_mouse_down/move/up`)
- `action_select_all()` / `Ctrl+A`: selects all text

`TextArea.selection` has `.is_empty`, `.start: (row,col)`, `.end: (row,col)` — existing code in app.py that reads `inp.selection` still works for boolean checks (`selection.is_empty`). The flat-int conversion is only needed where values are used as string indices (§8). ✓

### 11.5 Right-click context menu

`app.py` `on_click` handles `event.button == 3`. TextArea handles `MouseDown/MouseMove/MouseUp` events but does **not** handle `Click` events (confirmed: no `_on_click` in TextArea source). `Click` is synthesized after `MouseUp` and bubbles to the app's `on_click`. Right-click context menu continues to work. ✓

`_build_context_items` walks the parent chain with `isinstance(node, _HI)`. Since `HermesInput` still inherits `TextArea`, the `isinstance` check matches. ✓

**Enhancement**: the HermesInput context menu currently only shows "Paste" and "Clear input". With TextArea, the user can select text in the input. Add "Copy selected" when selection is non-empty:

```python
# In _build_context_items, HermesInput branch:
if isinstance(node, _HI):
    items = []
    sel = getattr(node, "selection", None)
    if sel is not None and not sel.is_empty:
        sel_text = node.get_text_range(sel.start, sel.end)
        items.append(MenuItem("⎘  Copy selected", "ctrl+c", lambda t=sel_text: self._copy_text(t)))
    items += [
        MenuItem(f"{ICON_COPY}  Paste", "ctrl+v", lambda: self._paste_into_input()),
        MenuItem("✕  Clear input", "", lambda: self._clear_input()),
    ]
    return items
```

`TextArea.get_text_range(start, end)` is available in 8.2.3 (returns the text between two `Location` tuples).

---

## 12. History — multiline format confirmation

The existing `_save_to_history` and `_load_history` already handle multiline entries:
- Save: each line of `text.split("\n")` written as `+{line}\n`, then blank separator
- Load: `"\n".join(current_entry)` reconstructs multiline text

No changes needed. Multiline history entries survive round-trip correctly. ✓

`action_history_prev/next` restore entries via `self.value = self._history[idx]` which calls `load_text()` — the full multiline text renders correctly in TextArea.

---

## 13. `#input-chevron` alignment

`Horizontal` layout with `height: auto` grows with the tallest child. The chevron must not center-align vertically as input grows:

```tcss
#input-chevron {
    height: auto;
    min-height: 1;
    content-align: left top;
}
```

`Static` renders text at top-left by default in Textual; explicit `content-align: left top` guards against skin overrides.

---

## 14. Undo/redo

Remove entirely: `_undo_stack`, `_redo_stack`, `_undo_timer`, `_pre_undo_value`, `_schedule_undo_snapshot`, `_push_undo_snapshot`, `_flush_undo`, `action_undo_edit`, `action_redo_edit`, `_UNDO_DEBOUNCE_S`, `_MAX_UNDO`, `_UndoEntry`.

TextArea provides undo/redo natively via `action_undo` / `action_redo`. `max_checkpoints=50` (constructor param) replaces `_MAX_UNDO`. `ctrl+z` and `ctrl+y` are already in TextArea BINDINGS; add `ctrl+shift+z` → `redo` in `HermesInput.BINDINGS`.

`load_text()` clears undo history (confirmed in source: `self.history.clear()`). Use `load_text("")` not `clear()` in `action_submit` and `value.setter` to ensure clean undo state.

---

## 15. Removed imports / classes

- `from textual.widgets import Input` → replaced by `TextArea`
- `from .history_suggester import HistorySuggester` → delete
- `_UndoEntry` dataclass → delete
- `_MAX_UNDO`, `_UNDO_DEBOUNCE_S` constants → delete
- `hermes_cli/tui/history_suggester.py` → delete file

Keep: `_sanitize_input_text`, `_PathSearchRequest`, all autocomplete/path/completion imports.

---

## 16. Tests to change

### Delete (feature removed — TextArea replaces custom impl)
`test_undo_basic`, `test_undo_multi_step`, `test_redo_roundtrip`, `test_redo_ctrl_y`, `test_submit_clears_stacks`, `test_history_nav_clears_stacks`, `test_stack_cap`, `test_dedup_skips_identical_top`, `test_debounce_cancelled_by_push`, `test_undo_cursor_preserved`, `test_full_undo_redo_chain`, `test_completion_undo`, `test_undo_disabled_noop`, `test_undo_empty_stack_noop`, `test_redo_empty_stack_noop`, `test_undo_empty_state`, `test_edit_after_undo_clears_redo` — **17 tests**

`test_suggester_wired` — HistorySuggester removed; replace with `test_update_suggestion_wired` (see Add section).

### Update (API change)
- `test_input_value_strips_unicode_control_chars` — `\n` no longer stripped; `"a\u200bb\tc\n\x00d"` → `"ab c\nd"` (was `"ab c d"`)
- `test_insert_text_strips_unicode_control_chars` — `"\u200b\t\x00 world"` → `"  world"` (was `"  world"`; unchanged — no newlines in this test)
- `test_submit_uses_sanitized_input_value` — `"hi\u200b\tthere"` → `"hi there"` (unchanged — no newlines)
- `test_ctrl_a_selects_all` — calls `inp.action_select_all()` (TextArea built-in); assert `inp.selection.start != inp.selection.end` — TextArea `Selection` type has `.start` and `.end`. ✓ No change needed.
- `test_shift_arrow_selection` — TextArea has shift+right built in. ✓ No change needed.
- `test_ctrl_x_cuts_selected_input` — TextArea has ctrl+x built in. ✓ No change needed.
- `test_ctrl_v_pastes` — TextArea has ctrl+v built in. ✓ No change needed.

### Add (new behavior — 17 new tests)

**Multiline / key behavior**
- `test_height_grows_with_content` — after 3 `\n`-separated lines loaded, `inp.size.height == 3`
- `test_height_capped_at_3` — after 4 lines, height stays 3
- `test_shift_enter_inserts_newline` — `shift+enter` keypress → `"\n"` in value
- `test_enter_submits_multiline` — multiline value → `Submitted.value` is stripped multiline text
- `test_up_on_first_row_goes_to_history` — cursor at row 0, Up → history prev triggered
- `test_up_on_second_row_moves_cursor` — cursor at row 1 (multiline), Up → cursor moves up, history NOT triggered
- `test_down_on_last_row_goes_to_history` — cursor on last row, Down → history next
- `test_cursor_pos_bridge_multiline` — `cursor_pos` flat int correct across `\n`
- `test_value_bridge_set` — `.value = "hello\nworld"` → `inp.text == "hello\nworld"`
- `test_sanitize_allows_newlines` — `\n` passes through; `\r` stripped; `\t` → space

**Ghost text**
- `test_update_suggestion_wired` — history `["foo bar"]`, value `"foo"`, cursor at end → `inp.suggestion == " bar"`
- `test_ghost_text_clears_mid_cursor` — history `["foo bar"]`, value `"foo"`, cursor at pos 1 → `inp.suggestion == ""`
- `test_ghost_text_accepted_by_cursor_right` — suggestion set, `action_cursor_right()` → suggestion inserted

**Redo / binding**
- `test_ctrl_shift_z_redoes` — type, undo, ctrl+shift+z → redone

**Paste, drop, selection bridge**
- `test_paste_file_drop_still_works` — `_on_paste` with drag-drop text → `FilesDropped` posted, text NOT inserted
- `test_replace_flat_bridge` — `replace_flat("X", 0, 3)` on `"hello"` → `"Xlo"`
- `test_location_to_flat_multiline` — `_location_to_flat((1, 2))` on `"hello\nworld"` → flat offset 8

---

## 17. Implementation sequence

1. **`_sanitize_input_text`** — allow `\n`, strip `\r`
2. **`HermesInput` rebase** — `TextArea` as base; `compact=True`, `tab_behavior="focus"`; remove undo imports; remove `spinner_text` reactive
3. **`_on_key` override** — enter/shift+enter/tab/up/down/pageup/pagedown/escape as per §4.3
4. **`BINDINGS`** — only `ctrl+a` → `select_all`, `ctrl+shift+z` → `redo`
5. **`on_text_area_changed`** — sanitize with `_sanitizing` guard; call `_update_autocomplete()`
6. **`update_suggestion`** — history-based ghost text (§5)
7. **API bridges** — `value`, `content`, `cursor_pos`, `cursor_position`, `insert_text`, override `clear()`; add `_location_to_flat`, `replace_flat` (§8)
8. **`action_submit`** — use `load_text("")`
9. **`action_accept_autocomplete`** — when no overlay: call `self.action_cursor_right()` (inserts suggestion)
10. **Slash command guard** — add `"\n" not in self.value` check (§10)
11. **`_on_paste`** — remove `_push_undo_snapshot()`, call `super()._on_paste(event)` (§11.1)
12. **Delete** — `history_suggester.py`, undo machinery, `_UndoEntry`, `spinner_text` reactive
13. **CSS** — `height: auto`, `max-height: 3`, `#input-row height: auto`, chevron top-align, suggestion + placeholder muted style
14. **Spinner shimmer in app.py** — `shimmer_text()` + `Content.from_rich_text()` in `_tick_spinner` (§7.2)
15. **Selection bridge in app.py** — update lines 1381–1394 to use `_location_to_flat` + `replace_flat` (§8)
16. **Context menu enhancement in app.py** — add "Copy selected" to HermesInput branch (§11.5)
17. **Tests** — delete 18 undo/suggester tests, update 3 sanitize tests, add 17 new tests
18. **Skill update** — update `tui-development` references with TextArea input patterns

---

## 18. Risk register

| Risk | Mitigation |
|------|-----------|
| `load_text()` fires `Changed` → infinite loop in sanitizer | `_sanitizing` bool guard in `on_text_area_changed` (§6) |
| `height: auto` doesn't shrink after delete | TextArea's `get_content_height()` is called on repaint; force via `call_after_refresh(self.refresh(layout=True))` in `on_text_area_changed` if needed |
| `compact=True` removes inner border style but may shift layout | Test with `pilot.resize` to confirm no gap artifacts |
| `ctrl+a` BINDINGS conflict with TextArea's `home,ctrl+a` → `cursor_line_start` | Subclass BINDINGS are checked first in Textual MRO; `HermesInput.BINDINGS` entry for `ctrl+a` takes precedence |
| `load_text("")` in `value.setter` clears undo history on every programmatic set | Expected — programmatic sets (history nav, completion accept) are not undo points |
| Multiline value set via `.value =` triggers `on_text_area_changed` sanitize pass | Fine — sanitizer is idempotent for already-clean text; skips to `_update_autocomplete()` |
| `shift+up` / `shift+down` (TextArea selection) still works | Not intercepted in `_on_key` — passes to `super()` → TextArea handles. ✓ |
| History nav at row 0 with multiline content | Up at row 0 always goes to history regardless of rows below. Accepted. |
| `shimmer_text` + `Content.from_rich_text` called at 10 Hz | ~0.1ms per call; well within 16ms frame budget. Monitor via TEXTUAL_LOG + [PERF] filter. |
| `Content.from_rich_text` API change in future Textual minor | Pin to `>=8.2.3,<9`; wrap in try/except falling back to plain string placeholder. |
| `get_text_range` not available in TextArea 8.2.3 | Verify at implementation time; fallback: `inp.selected_text` if the attribute exists, else omit "Copy selected" from context menu. |

---

## 19. Acceptance criteria

- [ ] Input grows 1→2→3 rows as text wraps or `Shift+Enter` is pressed
- [ ] Scrollbar visible when text > 3 rows; input height stays at 3
- [ ] `Enter` submits; `Shift+Enter` inserts newline
- [ ] `Up` at row 0 triggers history prev; `Down` at last row triggers history next
- [ ] `Up`/`Down` within multiline text moves cursor (not history)
- [ ] Ghost text shows last-matching history entry; `Tab` or right-arrow accepts it
- [ ] Ghost text does not appear when cursor is mid-text
- [ ] Spinner placeholder shimmers (left-to-right highlight sweep) while agent runs
- [ ] Reduced-motion flag disables shimmer; falls back to plain placeholder
- [ ] Autocomplete overlay: slash commands, path refs still work
- [ ] Drag-and-drop file paths → `FilesDropped` message; text NOT inserted into TextArea
- [ ] Terminal paste (`Paste` event) → text inserted; flash hint shown
- [ ] Ctrl+V paste → clipboard text inserted (TextArea built-in)
- [ ] Click+drag and Shift+Arrow text selection works natively in TextArea
- [ ] Right-click on input bar → context menu with "Paste", "Clear", and "Copy selected" (when selection active)
- [ ] `❯` chevron stays top-left as input grows to 3 rows
- [ ] Input stays enabled and focusable while agent runs
- [ ] `Ctrl+A` selects all; `Ctrl+Z` undoes; `Ctrl+Y`/`Ctrl+Shift+Z` redoes
- [ ] All surviving tests green; 17 new tests pass
