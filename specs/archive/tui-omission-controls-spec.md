# TUI Omission Controls Spec

**Date:** 2026-04-17  
**Branch base:** `feat/textual-migration`  
**Status:** Draft v2

---

## 1. Problem

The 200-line visible cap in `StreamingToolBlock` and `ExecuteCodeBlock` silently
hides content. The cap marker is static text with no way to load more lines.
Users cannot expand to see hidden output without copy-pasting.

The per-line 2 kB byte cap also truncates silently — no affordance to load the
full line.

---

## 2. Scope audit

### 2A. Gaps that need omission controls (currently none)

| Site | File | Trigger | Current text | Interactive? |
|------|------|---------|-------------|-------------|
| `StreamingToolBlock` line cap | `tool_blocks.py` `_flush_pending()` | `_visible_count == _VISIBLE_CAP` | `… (showing first 200 of N lines)` | NO |
| `ExecuteCodeBlock` output cap | `execute_code_block.py` `_flush_pending()` | `_visible_count == _VISIBLE_CAP` | `… (showing first 200 of N lines)` | NO |
| Per-line byte cap | `tool_blocks.py` `append_line()` | `len(raw) > _LINE_BYTE_CAP` | `… (+N chars)` appended inline | NO |

### 2B. Already interactive (no change needed)

| Site | Interactivity |
|------|--------------|
| `ToolBlock` collapse/expand | ▸/▾ chevron in `ToolHeader.on_click()` |
| `StreamingCodeBlock` | `expand` / `collapse` footer actions |
| `ReasoningPanel` | `click to expand` stub |

### 2C. New truncation coverage (proposed — §6)

Static `ToolBlock` bodies and `StreamingCodeBlock` currently have no line cap.
Very large tool argument blobs or code blocks can flood the widget. See §6.

---

## 3. OmissionBar widget

A new `Widget`-based class that replaces the current plain-text cap marker.
Lives in `tool_blocks.py` alongside `StreamingToolBlock`.

### 3A. Visual format

```
  … 347 lines omitted  [--] [-] [+] [++]
```

- Leading `  …` — dim, consistent with existing cap marker style
- `N lines omitted` — dim, updates live on every flush tick while streaming
- Four buttons `[--] [-] [+] [++]` — right-aligned, always rendered

### 3B. Button semantics

| Button | Action | Quantity |
|--------|--------|---------|
| `[--]` | Collapse to cap | set `_visible_end = _VISIBLE_CAP` |
| `[-]`  | Hide one page | `_visible_end = max(_VISIBLE_CAP, _visible_end - _PAGE_SIZE)` |
| `[+]`  | Show one page | `_visible_end = min(_total, _visible_end + _PAGE_SIZE)` |
| `[++]` | Show all remaining | `_visible_end = _total` |

`_PAGE_SIZE = 50` — new constant defined in `tool_blocks.py` alongside `_VISIBLE_CAP`.

### 3C. State model

`OmissionBar` owns:
- `_visible_end: int` — how many lines from `_all_plain` are currently shown  
  (init = `_VISIBLE_CAP`; grows on `[+]`/`[++]`, shrinks on `[-]`/`[--]`)
- `_total: int` — total lines received; updated via `update()` on every flush tick
- `_parent_block: StreamingToolBlock` — reference passed at construction

**Relationship between `_visible_end` and `StreamingToolBlock._visible_count`:**
- `_visible_count` (on `StreamingToolBlock`) tracks how many lines have been
  written to the `CopyableRichLog`. It caps at `_VISIBLE_CAP` and never goes
  higher during streaming.
- `_visible_end` (on `OmissionBar`) tracks the user's current view window. It
  starts at `_VISIBLE_CAP` and can grow/shrink via button actions.
- After user presses `[+]`: `_visible_end` grows; new lines are appended to the
  log; `_visible_count` is NOT updated (it remains the authoritative count of
  lines actually written by the streaming path).
- `reveal_lines()` and `collapse_to()` on `StreamingToolBlock` write/rewrite
  the log independently of `_visible_count`.

**Flag rename:** `_cap_marker_written: bool` on `StreamingToolBlock` is renamed
to `_omission_bar_mounted: bool`. Semantics shift from "plain text written to
log" to "OmissionBar has been mounted and is visible". All existing usages of
`_cap_marker_written` are updated at the same time.

**Button disable logic:**
- `[--]` and `[-]` disabled when `_visible_end == _VISIBLE_CAP`
- `[+]` and `[++]` disabled when `_visible_end >= _total`

Disabled state is set via `button.set_class(add: bool, "-disabled")` on each
`Static` button child — `add=True` adds the class, `add=False` removes it.
Disabled buttons still receive clicks but the handler returns early if
`self.has_class("-disabled")` is True.

### 3D. Widget composition

`OmissionBar` composes four `Static` children, each with CSS class
`.omission-btn`:

```python
class _OmissionBtn(Static):
    """Single clickable button inside OmissionBar."""
    # on_click dispatches up to OmissionBar via message

class OmissionBar(Widget):
    def compose(self) -> ComposeResult:
        yield Static("", classes="omission-label")
        yield _OmissionBtn("[--]", id="btn-collapse-all", classes="omission-btn")
        yield _OmissionBtn("[-]",  id="btn-collapse-one", classes="omission-btn")
        yield _OmissionBtn("[+]",  id="btn-expand-one",   classes="omission-btn")
        yield _OmissionBtn("[++]", id="btn-expand-all",   classes="omission-btn")
```

Each `_OmissionBtn.on_click(event: Click)` posts a small message to its parent
`OmissionBar`:

```python
class _OmissionBtn(Static):
    class Pressed(Message):
        def __init__(self, btn_id: str) -> None:
            super().__init__()
            self.btn_id = btn_id

    def on_click(self, event: Click) -> None:
        if self.has_class("-disabled"):
            return
        event.stop()
        self.post_message(self.Pressed(self.id or ""))
```

`OmissionBar.on__omission_btn_pressed(msg)` receives the message and dispatches
to the correct action. This keeps event routing clean: buttons → OmissionBar →
`_parent_block`. No sibling or grandparent traversal needed.

### 3E. Re-render contract

**Expand path (`[+]` / `[++]`):**
1. Calculate `new_end = min(_total, _visible_end + delta)`.
2. Call `self._parent_block.reveal_lines(self._visible_end, new_end)`.
   - `reveal_lines()` reads `_all_plain[start:end]` and appends each line to the
     `CopyableRichLog` via `log.write_with_source(...)`.
3. Update `self._visible_end = new_end`.
4. Call `self.update(self._total, self._visible_end)` to refresh label and
   button states.

**Collapse path (`[-]` / `[--]`):**
1. Calculate `new_end = max(_VISIBLE_CAP, _visible_end - delta)`.
2. Call `self._parent_block.collapse_to(new_end)`.
   - `collapse_to()`: clear the `CopyableRichLog`, re-write `_all_plain[0:new_end]`
     line by line via `log.write_with_source(...)`.
   - RichLog has no delete-last-N API, so full-clear + rewrite is required.
3. Update `self._visible_end = new_end`.
4. Call `self.update(self._total, self._visible_end)`.

> **Note:** Full-clear + rewrite is acceptable here because the byte-cap case
> is rare and lines are plain text (no Pygments re-highlight needed). For very
> large blocks the rewrite may take one or two frames. This is acceptable UX.

**`update(total: int, visible_end: int) -> None`:**
- Updates `_total` and `_visible_end` (called from `_flush_pending` and after
  every button action).
- Recomputes label: `f"  … {total - visible_end} lines omitted  "`
- Calls `_refresh_buttons()` to update `-disabled` class on each button.
- Calls `self.refresh()`.

**Label while streaming:** `_flush_pending()` calls
`self._omission_bar.update(self._total_received, self._omission_bar._visible_end)`
at the end of each 60fps tick (only if `_omission_bar_mounted` is True). This
ensures the "N lines omitted" count grows in real time. 60fps throttle is
acceptable — no need for a separate update path.

### 3F. Positioning and mounting

`OmissionBar` is mounted **dynamically** (not via `compose()`) into:
- `StreamingToolBlock._body` (a `ToolBodyContainer`) — for the generic streaming
  block.
- `OutputSection` — for `ExecuteCodeBlock`.

Both `ToolBodyContainer` and `OutputSection` currently have single-child
`compose()` methods that yield only a `CopyableRichLog`. Textual's `mount()`
API supports dynamic child addition to any container regardless of what
`compose()` yields. `mount(OmissionBar(...))` appends after the `CopyableRichLog`
with no changes to `compose()`.

**Mount timing:** The bar is mounted the first time `_visible_count` reaches
`_VISIBLE_CAP` inside `_flush_pending()`. It is mounted **visible** (`display`
defaults to block). No pre-mount with `display: none` needed — mounting happens
exactly once.

```python
# inside _flush_pending(), after the cap is hit:
if not self._omission_bar_mounted:
    bar = OmissionBar(parent_block=self)
    self._omission_bar = bar
    self._omission_bar_mounted = True
    self._body.mount(bar)  # appends after CopyableRichLog
```

For `ExecuteCodeBlock`:
```python
# inside ExecuteCodeBlock._flush_pending():
output_section = self.query_one(OutputSection)
output_section.mount(bar)  # appends after its CopyableRichLog
```

`OutputSection` starts with `display: none` and is revealed in `finalize_code()`
(execute_code_block.py). `OmissionBar` can be safely mounted inside a hidden
parent — it simply won't be visible until `OutputSection` is shown. No special
timing guard needed.

---

## 4. Per-line byte cap expansion — DEFERRED

When a line is truncated by `_LINE_BYTE_CAP`, the inline text currently reads
`… (+N chars)`. An inline `[show full]` button is desirable but requires:

- A second buffer `_all_raw: list[str]` storing the untruncated raw strings
  (currently `_all_plain` stores the truncated form).
- A full-clear + rewrite on click (same mechanism as collapse path).

This is deferred to a follow-on task. `_all_plain` remains unchanged for now —
it stores truncated lines. Note: this means that when the user uses `[+]` to
reveal hidden lines, any lines that were byte-capped will appear in their
truncated form. This is documented behavior until §4 is shipped.

---

## 5. Implementation plan

### Phase 1 — OmissionBar + StreamingToolBlock

**File:** `hermes_cli/tui/tool_blocks.py`

**Step 1 — constants:**
```python
_PAGE_SIZE = 50   # lines per [+]/[-] step
```
Add alongside `_VISIBLE_CAP = 200` and `_LINE_BYTE_CAP = 2000`.

**Step 2 — `_OmissionBtn(Static)` class:**
- `Pressed(Message)` inner class with `btn_id: str`
- `on_click(event: Click)`: return if `-disabled` class, else `event.stop()` +
  `self.post_message(Pressed(self.id))`

**Step 3 — `OmissionBar(Widget)` class:**
- `__init__(self, parent_block: StreamingToolBlock)`
- Instance vars: `_parent_block`, `_visible_end: int = _VISIBLE_CAP`,
  `_total: int = 0`
- `compose()`: label `Static` + four `_OmissionBtn` children (ids: `btn-collapse-all`,
  `btn-collapse-one`, `btn-expand-one`, `btn-expand-all`)
- `update(total: int, visible_end: int)`: update `_total`, `_visible_end`,
  refresh label text, call `_refresh_buttons()`, `self.refresh()`
- `_refresh_buttons()`: call `set_class(condition, "-disabled")` on each button:
  - collapse buttons disabled when `_visible_end == _VISIBLE_CAP`
  - expand buttons disabled when `_visible_end >= _total`
- `on__omission_btn_pressed(msg: _OmissionBtn.Pressed)`: dispatch to one of four
  methods: `_do_collapse_all()`, `_do_collapse_one()`, `_do_expand_one()`,
  `_do_expand_all()`, each of which computes new `_visible_end`, calls
  `_parent_block.reveal_lines()` or `_parent_block.collapse_to()`, then calls
  `update()`.

**Step 4 — `StreamingToolBlock.__init__()` additions:**
```python
self._omission_bar: OmissionBar | None = None
self._omission_bar_mounted: bool = False   # replaces _cap_marker_written
```
Remove: `self._cap_marker_written: bool = False`

**Step 5 — `StreamingToolBlock._flush_pending()` changes:**
- Remove the existing `elif not self._cap_marker_written:` block that writes
  plain-text cap marker.
- Replace with:
  ```python
  elif not self._omission_bar_mounted:
      bar = OmissionBar(parent_block=self)
      self._omission_bar = bar
      self._omission_bar_mounted = True
      self._body.mount(bar)
  ```
- At end of flush tick, if `_omission_bar_mounted`:
  ```python
  if self._omission_bar is not None:
      self._omission_bar.update(self._total_received,
                                self._omission_bar._visible_end)
  ```

**Step 6 — `StreamingToolBlock.reveal_lines(start: int, end: int) -> None`:**
```python
def reveal_lines(self, start: int, end: int) -> None:
    try:
        log = self._body.query_one(CopyableRichLog)
    except NoMatches:
        return
    for plain in self._all_plain[start:end]:
        log.write_with_source(Text(plain), plain)
```

`_all_plain` stores ANSI-stripped plain text (stripped in `append_line()`), so
`Text(plain)` is correct. `write_with_source()` signature is
`(styled: Text, plain: str, **kwargs)` — the `**kwargs` path may inject OSC8
hyperlinks if that feature is enabled, but plain-text lines contain no URLs so
this is a no-op in practice.

**Step 7 — `StreamingToolBlock.collapse_to(new_end: int) -> None`:**
```python
def collapse_to(self, new_end: int) -> None:
    try:
        log = self._body.query_one(CopyableRichLog)
    except NoMatches:
        return
    log.clear()
    for plain in self._all_plain[:new_end]:
        log.write_with_source(Text(plain), plain)
```

### Phase 2 — ExecuteCodeBlock wiring

**File:** `hermes_cli/tui/execute_code_block.py`

`ExecuteCodeBlock._flush_pending()` has its own copy of the cap-marker logic
(it queries `OutputSection`'s `CopyableRichLog`). Apply the same replacement:
- Remove plain-text marker block.
- Mount `OmissionBar` into `OutputSection` on cap hit.
- Keep `_omission_bar` / `_omission_bar_mounted` refs on `ExecuteCodeBlock`
  (inherited from `StreamingToolBlock` — no new fields needed).

Override `reveal_lines()` and `collapse_to()` in `ExecuteCodeBlock` to query
`OutputSection`'s `CopyableRichLog` rather than `_body`'s:

```python
def _get_output_log(self) -> CopyableRichLog:
    return self.query_one(OutputSection).query_one(CopyableRichLog)

def reveal_lines(self, start: int, end: int) -> None:
    log = self._get_output_log()
    for plain in self._all_plain[start:end]:
        log.write_with_source(Text(plain), plain)

def collapse_to(self, new_end: int) -> None:
    log = self._get_output_log()
    log.clear()
    for plain in self._all_plain[:new_end]:
        log.write_with_source(Text(plain), plain)
```

### Phase 3 — TCSS

Add to `hermes_cli/tui/hermes.tcss` (or wherever `ToolBlock` CSS lives):

```tcss
OmissionBar {
    layout: horizontal;
    height: 1;
    padding: 0 1;
    color: $text-muted;
}

OmissionBar .omission-label {
    width: 1fr;
    color: $text-muted;
}

OmissionBar .omission-btn {
    width: auto;
    padding: 0 1;
    color: $primary;
    background: transparent;
}

OmissionBar .omission-btn:hover {
    background: $primary 20%;
}

OmissionBar .omission-btn.-disabled {
    color: $text-disabled;
}
```

**CSS note:** `-disabled` is a regular Textual CSS class name (the leading hyphen
is a convention, not special syntax). `set_class(True, "-disabled")` adds the
class to the widget; `widget.has_class("-disabled")` checks it. The selector
`OmissionBar .omission-btn.-disabled` is a descendant combinator — it matches
`.omission-btn` children of `OmissionBar` that also have the `-disabled` class.
This is correct Textual CSS.

---

## 6. Additional truncation coverage (new, not yet present)

### 6A. Static `ToolBlock` — long argument display

**Current:** `ToolBlock._render_body()` renders all lines at once. No line cap.
Very large tool args (base64 images, file contents) can flood the widget.

**Proposed:** Add `_VISIBLE_CAP` guard to `_render_body()`. Cap the initial
render at `_VISIBLE_CAP` lines and mount `OmissionBar` at the end.

**Architecture note:** `ToolBlock` is the parent of `StreamingToolBlock`. The
methods `reveal_lines()` and `collapse_to()` must live on the base `ToolBlock`
class, reading from `self._plain_lines` (not `_all_plain` which is
`StreamingToolBlock`-only). `StreamingToolBlock` overrides both methods to read
from `self._all_plain`.

```python
# On ToolBlock base:
def reveal_lines(self, start: int, end: int) -> None: ...  # reads _plain_lines
def collapse_to(self, new_end: int) -> None: ...           # reads _plain_lines

# On StreamingToolBlock (override):
def reveal_lines(self, start: int, end: int) -> None: ...  # reads _all_plain
def collapse_to(self, new_end: int) -> None: ...           # reads _all_plain
```

### 6B. `StreamingCodeBlock` — code block line cap

**Current:** No line cap. A 5000-line code block renders in full.

**Proposed:** Apply `_VISIBLE_CAP` to `StreamingCodeBlock`. After finalization,
if `len(self._plain_lines) > _VISIBLE_CAP`, mount `OmissionBar` below the
rendered block. The bar uses the same `reveal_lines()` / `collapse_to()` API.

`StreamingCodeBlock` is not in the `ToolBlock` hierarchy — it extends `Widget`
directly. Add minimal `reveal_lines()` and `collapse_to()` implementations that
query its own `CopyableRichLog`.

---

## 7. Out of scope / deferred

### 7.1 Horizontal scroll for wide lines

Long lines clipped by `no_wrap`. Separate concern.

### 7.2 Per-line byte cap inline expand

As described in §4. Ship in follow-on.

### 7.3 Persistent omission state across ToolBlock collapse/expand

When the user toggles ToolBlock collapse via `ToolHeader` while `OmissionBar` is
visible with expanded lines, behavior is: the bar survives (it lives inside
`_body`). When ToolBlock expands again, the bar is shown at its last
`_visible_end`. Re-render is NOT triggered on expand — the log already contains
the correct lines from the last user action. This is correct by construction.

---

## 8. Tests (target ~25 new)

**New file:** `tests/tui/test_omission_bar.py`

| # | Test | Assertion |
|---|------|-----------|
| T1 | Bar not present before cap | no `OmissionBar` child in `_body` when `_visible_count < _VISIBLE_CAP` |
| T2 | Bar mounted at cap | `OmissionBar` is mounted after exactly 200 lines |
| T3 | `_omission_bar_mounted` flag set | flag is `True` after bar mounts |
| T4 | Label text format | `"  … 50 lines omitted  "` when 250 total, 200 visible |
| T5 | `[+]` increments `_visible_end` by `_PAGE_SIZE` | `_visible_end == 250` after one `[+]` press |
| T6 | `[++]` sets `_visible_end` to `_total` | `_visible_end == total` |
| T7 | `[-]` decrements by `_PAGE_SIZE` floor at cap | `_visible_end == _VISIBLE_CAP` after undershoot |
| T8 | `[--]` resets to `_VISIBLE_CAP` | `_visible_end == _VISIBLE_CAP` |
| T9 | Collapse buttons disabled at cap | `-disabled` class present on `btn-collapse-all`, `btn-collapse-one` |
| T10 | Expand buttons disabled when all shown | `-disabled` on `btn-expand-one`, `btn-expand-all` |
| T11 | `copy_content` returns all lines | unchanged — reads `_all_plain`, not `_visible_end` |
| T12 | Multiple `[+]` presses accumulate | `_visible_end` grows correctly |
| T13 | `[++]` then `[--]` round-trip | `_visible_end == _VISIBLE_CAP`, log correct |
| T14 | Label updates after each button | text re-renders with new omission count |
| T15 | `ExecuteCodeBlock` bar mounts in `OutputSection` | not in `CodeSection` or `_body` |
| T16 | `ExecuteCodeBlock` bar uses output lines | `reveal_lines` returns lines from output `_all_plain` |
| T17 | Bar survives `complete()` | `OmissionBar` still mounted and visible after completion |
| T18 | Bar label updates during streaming | label count grows after more lines appended past cap |
| T19 | Disabled button click is no-op | pressing `-disabled` button does not change `_visible_end` |
| T20 | `_PAGE_SIZE = 50` used in `[+]` | expansion delta equals constant |
| T21 | Total = cap + 1 | `"  … 1 lines omitted  "` |
| T22 | Rapid `[+]` stops at total | `_visible_end` clamps to `_total` |
| T23 | `_omission_bar` ref is None before cap | `StreamingToolBlock._omission_bar is None` |
| T24 | `collapse_to` clears and rewrites log | log.lines count equals `new_end` |
| T25 | `reveal_lines` appends without clearing | existing lines preserved |

**Updates to `tests/tui/test_streaming_tool_block.py`:**
- `test_visible_cap`: Remove assertion `assert len(log.lines) == _VISIBLE_CAP + 1`
  (the plain-text marker line no longer exists). Add assertion:
  `assert block._omission_bar_mounted is True`.  
  Remove `assert block._cap_marker_written is True` — field renamed.
- `test_copy_content_returns_all_plain_lines`: No change (still correct).

---

## 9. UX improvements (beyond the ask)

### 9A. Live count update during streaming

Covered in §3E — `_flush_pending()` calls `OmissionBar.update()` at end of each
60fps tick. No separate update path needed. 60fps throttle is acceptable for
a counter label.

### 9B. Keyboard navigation

`OmissionBar` accepts focus (`can_focus = True`). When focused:
- `+` → `[+]`, `=` / `Shift+=` → `[++]`
- `-` → `[-]`, `_` / `Shift+-` → `[--]`

Implemented via `on_key(event: Key)` on `OmissionBar`.

### 9C. Config hook

`HERMES_LINE_CAP=N` env var overrides `_VISIBLE_CAP` at startup. Read in
`HermesApp.__init__()` and passed to `StreamingToolBlock` / `ExecuteCodeBlock`
at construction via a kwarg or class-level override.

### 9D. Omission badge in ToolHeader

When block is collapsed AND `_omission_bar_mounted` is True AND
`_visible_end < _total_received`, show a small dim `+N` badge in `ToolHeader`
tail (next to line count). Color: `$warning` dim. Clears when expanded and
`_visible_end >= _total`.

---

## 10. Estimated effort

| Phase | Scope | Est. sessions |
|-------|-------|--------------|
| Phase 1 | `OmissionBar` + `StreamingToolBlock` | 1 |
| Phase 2 | `ExecuteCodeBlock` wiring | 0.5 |
| Phase 3 | TCSS | 0.25 |
| §6A: static `ToolBlock` cap | 0.5 |
| §6C: `StreamingCodeBlock` cap | 0.5 |
| §9A–D: UX extras | 0.5 |
| Tests | 0.5 |
| **Total** | | **~3.75 sessions** |
