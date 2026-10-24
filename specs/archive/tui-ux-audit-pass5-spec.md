# TUI UX Audit — Pass 5

**Date:** 2026-04-21  
**Branch:** `feat/tool-panel-v4`  
**Scope:** `tool_panel.py`, `tool_blocks.py`, `tool_group.py`, `streaming_microcopy.py`,
`tool_result_parse.py`, `body_renderer.py`, `write_file_block.py`,
`execute_code_block.py`, `tools_overlay.py`

---

## Summary

15 issues found across 3 severity tiers. 2 P0 broken behaviors (click bubble +
non-interactive filter pills), 8 P1 UX defects visible to users, 5 P2 polish items.

---

## P0 — Broken behavior

### P0-1 · Click bubble: ToolHeader toggles both panel AND ToolGroup

**File:** `tool_blocks.py:857-858`, `tool_group.py:260-265`

When a `ToolHeader` inside a `GroupBody` is left-clicked, it calls
`panel.action_toggle_collapse()` + `event.prevent_default()` + `return`. But
`prevent_default()` only stops the DOM default — it does NOT stop event bubbling.
The click then bubbles up to `ToolGroup.on_click`, which checks `event.button != 1`
and proceeds to toggle the group collapsed state. Result: every panel header click
inside a group fires BOTH the panel toggle AND the group toggle — expanding/collapsing
the entire group unexpectedly.

**Fix:** Add `event.stop()` in EVERY left-click handling branch of `ToolHeader.on_click`
— not just the panel toggle path. All three left-click paths have the same bubbling problem:

```python
# path-clickable path:
if self._path_clickable and self._full_path:
    event.prevent_default()
    event.stop()                                  # <-- add
    self.app._open_path_action(...)
    return

# double-click copy path:
if event.chain == 2 and ...:
    ...
    event.prevent_default()
    event.stop()                                  # <-- add
    return

# panel toggle path:
if panel is not None:
    event.prevent_default()
    event.stop()                                  # <-- add
    panel.action_toggle_collapse()
    return

# legacy toggle path:
event.prevent_default()
event.stop()                                      # <-- add
parent.toggle()
```

**Test:** `test_tool_group_click_no_bubble` — click a `ToolHeader` inside a
`GroupBody`; assert `ToolGroup.collapsed` does not change.

---

### P0-2 · ToolsScreen category pills are non-interactive

**File:** `tools_overlay.py:386-407`

`_update_pills()` renders clickable-looking pill buttons (`[file]`, `[shell]`, etc.)
into a `Static` widget at `#filter-pills`. But `Static` does not handle mouse events
and there is no `on_click` handler for the filter row. Clicking a pill does nothing —
`_active_categories` is never modified and the filter never activates. Users who try to
filter by category get no feedback.

**Fix:** Replace `#filter-pills Static` with a `Horizontal` of `Button` widgets, one per
category present in snapshot. `on_button_pressed` in `ToolsScreen` toggles the
corresponding entry in `_active_categories` and calls `await self._apply_filter()`. 

Alternatively: keep the Static but wire an `on_click` handler that computes which pill
was clicked based on `event.offset.x` vs the rendered pill widths. The Button approach
is simpler and correct.

**Test:** `test_tools_screen_pill_click_filters` — mount ToolsScreen with mixed-category
snapshot; click a category button; assert only that category's entries are visible.

---

## P1 — UX defects

### P1-1 · `action_copy_html` writes to /tmp only — no clipboard

**File:** `tool_panel.py` (action_copy_html ~line 796-828)

`action_copy_html` renders HTML to a temp file in `/tmp/hermes_tool_*.html` and
flashes the temp path. It never attempts to put anything in the clipboard, unlike
`action_copy_ansi` which tries OSC-52 / xclip / xsel. Users pressing the `copy html`
key expect clipboard behavior; instead they get a file path they then have to open
manually.

**Fix:** After writing the temp file, call `self.app._copy_text_with_hint(path)` to
put the path in the clipboard, OR convert the HTML to plain text and call
`_copy_text_with_hint` with the plain result. The temp file path is still useful as
a "reveal" artifact, but the primary action should populate clipboard.

**Test:** `test_action_copy_html_copies_to_clipboard` — assert `_copy_text_with_hint`
is called with the rendered content or path.

---

### P1-2 · `action_copy_ansi` duplicates clipboard logic

**File:** `tool_panel.py` (action_copy_ansi ~line 749-794)

`action_copy_ansi` contains a local duplicate of the OSC-52 / xclip / xsel
clipboard detection and dispatch that also lives in `app._copy_text_with_hint`.
This is maintenance debt: any bug fixed in `_copy_text_with_hint` must be
manually mirrored here. The flash hint messages are also inconsistent (different
wording).

**Fix:** Replace the body of `action_copy_ansi` with a call to
`self.app._copy_text_with_hint(ansi_text)` after obtaining the ANSI text. Keep
any ANSI-specific rendering logic (the text assembly), but delegate clipboard
dispatch entirely to `_copy_text_with_hint`.

**Test:** `test_action_copy_ansi_delegates_to_copy_with_hint` — assert
`_copy_text_with_hint` is called (not raw subprocess/OSC52).

---

### P1-3 · Page scroll: O(N) loop of `scroll_down()` calls

**File:** `tool_panel.py` (`action_scroll_body_page_down` / `action_scroll_body_page_up`)

Both methods call `log.scroll_down()` (or `scroll_up()`) in a loop `N` times (where
N = page size, typically 10–20). This issues N individual scroll commands, each
triggering a layout pass. A single `log.scroll_to(y=..., animate=False)` call (or
equivalent) would be O(1).

**Fix:** Replace the loop with a single `log.scroll_relative(y=±page_size, animate=False)`
or compute the new `scroll_y` and call `log.scroll_to(y=target, animate=False)`.
Check Textual 8.x API for the exact call name.

**Test:** `test_page_scroll_single_call` — spy on `CopyableRichLog` scroll methods;
assert exactly one call is made per page-scroll action (not N calls).

---

### P1-4 · `action_toggle_tail_follow` uses `self.notify()` popup

**File:** `tool_panel.py` (action_toggle_tail_follow ~line 1032)

When tail-follow mode is toggled, `self.notify("tail follow: on/off")` pops up a
toast notification. All other ToolPanel state changes use `_flash_header(msg)` for
an inline flash in the header row. The toast is visually inconsistent and intrusive.

**Fix:** Replace `self.notify(...)` with `self._flash_header("tail: on")` /
`self._flash_header("tail: off")` — the same inline flash used by copy/open actions.

**Test:** `test_toggle_tail_follow_uses_flash_header` — assert `_flash_header` called;
assert `notify` not called.

---

### P1-5 · `FooterPane._remediation_row` occupies space when empty

**File:** `tool_panel.py:118-149` (FooterPane.DEFAULT_CSS), `tool_panel.py:160-168` (compose)

`FooterPane.DEFAULT_CSS` defines `display: none` for `.footer-stderr` (toggled via
`has-stderr` class) but has **no CSS rule** for `.footer-remediation`. When no
remediation hint is present, `self._remediation_row.update("")` clears the text but
the widget remains in the layout and occupies ~1 cell height (Textual `Static` with
`height: auto` defaults to minimum 1 line in layout flow).

**Fix:** Add to `DEFAULT_CSS`:
```tcss
FooterPane > .footer-remediation { display: none; }
FooterPane.has-remediation > .footer-remediation { display: block; }
```
In `_render_footer`: call `self.add_class("has-remediation")` / `self.remove_class("has-remediation")` when remediation hints are present/absent.

**Test:** `test_footer_remediation_hidden_when_empty` — mount a `FooterPane` with a
`ResultSummaryV4` that has no remediation chips; assert `.footer-remediation` is not
visible (CSS display none).

---

### P1-6 · `_show_context_menu` uses deprecated `asyncio.get_event_loop()`

**File:** `tool_blocks.py:922-928`

```python
asyncio.get_event_loop().create_task(menu.show(items, x, y))
```

`asyncio.get_event_loop()` in non-async context emits `DeprecationWarning` in Python
3.10+ (if no running loop is set as current, a new one may be created). Inside a
Textual event handler there IS a running loop, but the pattern is still deprecated API.

**Fix:** Replace with `asyncio.ensure_future(menu.show(...))` which uses the already-
running loop without the deprecated `get_event_loop()` call:

```python
import asyncio
asyncio.ensure_future(menu.show(items, event.screen_x, event.screen_y))
```

Do NOT use `self.run_worker()` — that spawns a thread, and `ContextMenu.show()` is an
async coroutine that must run on the Textual event loop (DOM mutations are not
thread-safe).

**Test:** `test_context_menu_no_deprecated_event_loop` — assert no `DeprecationWarning`
emitted during right-click on a ToolHeader (use `pytest.warns` or `warnings.catch_warnings`).

---

### P1-7 · ToolsScreen Gantt spinner is static — never cycles

**File:** `tools_overlay.py:155-162` (render_tool_row), `tools_overlay.py:299-303` (on_mount)

In-progress tool rows render `"━⠋"` as the Gantt bar end. The `⠋` is always the same
braille frame — it never advances. The 1s staleness timer (`_update_staleness_pip`)
only updates the header row, not the list rows. The `_auto_refresh` runs every 2s but
only rebuilds the list; it doesn't cycle the spinner frame.

**Fix:** Add a `_spinner_frame: int = 0` counter to `ToolsScreen`. In
`_update_staleness_pip` (fires every 1s), increment `_spinner_frame` and trigger a
list rebuild only when there are in-progress entries. In `render_tool_row`, accept a
`spinner_frame: int = 0` parameter and index into a locally-defined `_GANTT_SPINNER`
tuple (e.g. `("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")`). Do NOT import
`_SPINNER_FRAMES` from `tool_blocks` to avoid coupling the overlay to internal toolblock
constants.

**Test:** `test_tools_screen_spinner_advances` — create ToolsScreen with an in-progress
entry; advance staleness timer 3× ; assert the rendered row text changes (different
braille frame).

---

### P1-8 · ToolGroup focused state invisible

**File:** `tool_group.py:186-197` (ToolGroup.DEFAULT_CSS)

`ToolGroup.can_focus = True` and the group receives keyboard focus (e.g. via tab or
peek action), but `DEFAULT_CSS` has no `:focus` rule — there is no visual highlight
when the group itself is focused. The `GroupHeader:focus` rule exists but never fires
(since `GroupHeader.can_focus = False`).

**Fix:** Add a `:focus` rule to `ToolGroup.DEFAULT_CSS`:
```tcss
ToolGroup:focus > GroupHeader {
    background: $boost;
}
```
This highlights the header row (single line) when the group receives keyboard focus,
giving users a clear anchor for `shift+enter` (peek action) and arrow navigation.

**Test:** `test_tool_group_focus_highlights_header` — focus a ToolGroup; assert
`GroupHeader` has the `$boost` background (or check CSS class applied).

---

## P2 — Polish

### P2-1 · `_build_hint_text` priority tuple field is dead code

**File:** `tool_panel.py` (`_build_hint_text`)

Hints are stored as `(priority, key_str, description)` tuples but the priority field
is never used for sorting — hints are rendered in insertion order. Either sort by
priority or remove the field to reduce confusion.

**Fix:** Remove the dead fourth field from the hint tuples. Change to
`(key_str, sep, label)` and update all `hints.append(...)` call sites and the
`for key, sep, label, _ in ...` loop to `for key, sep, label in ...`. The priority
strings ("error", "help", "copy", "normal") have no defined sort order, so sorting
by them would be arbitrary — the field is dead code and should be removed.

---

### P2-2 · Hint text doesn't re-render on terminal resize while focused

**File:** `tool_panel.py` (`_build_hint_text`, `on_resize`)

`_build_hint_text` adapts to terminal width (showing fewer hints when narrow). But
`on_resize` triggers a rebuild only when the panel's `_last_resize_w` crosses the
narrow threshold. If the panel is focused and the user resizes within the "normal"
band, the hint text stays stale. Wide → narrow → slightly wider: the normal
key-binding hints may be absent or clipped at the wrong width.

**Fix:** In `on_resize`, always call `self._refresh_hint_text()` (or equivalent) when
focused, not only on threshold crossings.

---

### P2-3 · ToolsScreen full `_rebuild()` on every arrow keypress

**File:** `tools_overlay.py:409-429` (on_key), `tools_overlay.py:361-383` (_rebuild)

Arrow key navigation calls `await self._rebuild()` which does `await listview.clear()`
+ N `await listview.append()` for each row. For 50+ tool calls this is 50+ DOM
mutations per keypress, making navigation noticeably sluggish.

**Fix:** Remove the custom `cursor` bold highlight from `render_tool_row` and let
ListView's built-in selection handle visual focus. Add `ListItem:focus { background: $boost; }`
to `ToolsScreen.DEFAULT_CSS`. Then arrow key handlers only need to update `lv.index` —
no `_rebuild()` call at all. `_rebuild()` continues to be called only when the snapshot or
filter changes (which is correct). This eliminates N DOM mutations per arrow keypress.

---

### P2-4 · WriteFileBlock `complete()` bypasses `_format_duration_v4`

**File:** `write_file_block.py:196-200`

`WriteFileBlock.complete()` sets `self._header._duration = duration` where `duration`
is the caller's raw formatted string (e.g. `"0.0s"`). `StreamingToolBlock.complete()`
instead computes `_format_duration_v4(elapsed_ms)` which suppresses the display for
sub-50ms operations. Short file writes (< 50ms) will show `"0.0s"` in the header
instead of being omitted.

**Fix:** In `WriteFileBlock.complete()`, compute elapsed from `_stream_started_at` and
call `_format_duration_v4(elapsed_ms)` instead of using the passed `duration` string.
Mirror the same `if started is not None: ...` pattern from `StreamingToolBlock.complete`.

**Test:** `test_write_file_block_short_duration_suppressed` — complete a
WriteFileBlock with <50ms elapsed; assert `_header._duration == ""`.

---

### P2-5 · ToolsScreen text filter matches only `startswith` for primary arg

**File:** `tools_overlay.py:555-563` (`_apply_filter`)

The filter predicate is:
```python
_primary_arg_str(e).lower().startswith(text)
```
Substring matching for tool names but `startswith` (prefix-only) for primary args.
Searching for a filename like `foo.py` won't match if the arg is `src/foo.py`.

**Fix:** Change to `text in _primary_arg_str(e).lower()` (substring match, consistent
with tool name filter).

**Test:** `test_tools_screen_filter_substring` — filter by `"foo.py"` against an entry
whose primary arg is `"src/foo.py"`; assert the entry appears in filtered results.

---

## Test count target

| Tier | Issues | Tests |
|------|--------|-------|
| P0   | 2      | 2     |
| P1   | 8      | 8     |
| P2   | 5      | 3     |
| **Total** | **15** | **~13** |

Expected total after implementation: ~2823 TUI tests passing (current ~2810 + 13 new).

---

## Files that change

| File | Changes |
|------|---------|
| `tool_blocks.py` | P0-1: add `event.stop()` in `on_click` |
| `tool_blocks.py` | P1-6: replace deprecated `asyncio.get_event_loop()` |
| `tool_panel.py` | P1-1: `action_copy_html` clipboard; P1-2: `action_copy_ansi` delegate; P1-3: page scroll; P1-4: tail follow notify; P1-5: remediation CSS; P2-1: priority dead code; P2-2: resize hint refresh |
| `tool_group.py` | P0-1 test helper; P1-8: focused state CSS |
| `tools_overlay.py` | P0-2: interactive pills; P1-7: spinner cycling; P2-3: row-level cursor update; P2-5: substring filter |
| `write_file_block.py` | P2-4: duration v4 rule |
| `tests/tui/test_tool_panel.py` | P1-1 through P1-5, P2-1 through P2-4 tests |
| `tests/tui/test_tool_blocks.py` | P0-1, P1-6 tests |
| `tests/tui/test_tool_group.py` | P0-1, P1-8 tests |
| `tests/tui/test_tools_overlay.py` | P0-2, P1-7, P2-3, P2-5 tests |
