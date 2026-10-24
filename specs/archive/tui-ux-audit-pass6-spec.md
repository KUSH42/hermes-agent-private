# TUI UX Audit — Pass 6

Date: 2026-04-21
Branch: worktree-tui-ux-audit-3 → feat/tool-panel-v4
Files audited: tool_blocks.py, tool_panel.py, tool_group.py, tools_overlay.py,
               write_file_block.py, execute_code_block.py, streaming_microcopy.py

---

## P0 — Silent correctness failures

### P0-1 `render_tool_row` dur_col: both branches show `(NNNms)` for all durations

**File:** `hermes_cli/tui/tools_overlay.py:178-187`

```python
# CURRENT (bug):
if d >= 1000:
    dur_str = f"({d}ms)"    # ← produces "(1234ms)"
else:
    dur_str = f"({d}ms)"    # ← same
```

Both branches are identical. Durations ≥ 1000 ms should display as seconds.

**Fix:**
```python
if d >= 1000:
    dur_str = f"({d / 1000:.1f}s)"   # e.g. "(1.2s)"
else:
    dur_str = f"({d}ms)"              # e.g. "(234ms)"
```

**Test:** `test_render_tool_row_long_duration_shows_seconds` — entry with `dur_ms=1234` →
row contains `"(1.2s)"` not `"(1234ms)"`.

---

### P0-2 `ExecuteCodeBlock.complete(is_error=True)` — header collapsed while body forced visible

**File:** `hermes_cli/tui/execute_code_block.py:421-426`

`ExecuteCodeBlock.complete()` sets:
```python
if is_error:
    self._header.collapsed = True          # ← collapses header
    self._body.remove_class("expanded")    # ← hides body
```

Then `ToolPanel.set_result_summary_v4()` runs (the outer wrapper) and forces:
```python
if summary.is_error:
    self.collapsed = False   # ToolPanel.collapsed
```

`ToolPanel.watch_collapsed(False)` fires → sets `body_container.styles.display = "block"` (reveals
body). Result: body is **visible** but header still has `collapsed=True` → shows `▸` (collapsed
chevron). The body is open but the header indicates closed.

**Root cause:** ECB.complete() collapses the header for errors; ToolPanel subsequently
forces expansion (correct UX) but doesn't update the inner header state.

**Fix:** Remove the `is_error` auto-collapse from `ExecuteCodeBlock.complete()`. Let
ToolPanel own the expansion decision entirely:
```python
# execute_code_block.py complete():
if not self._user_toggled:
    # REMOVE the is_error branch — ToolPanel.set_result_summary_v4 handles errors
    if total > _EXECUTE_COLLAPSE_THRESHOLD:
        self._header._has_affordances = True
        self._header.collapsed = True
        self._body.remove_class("expanded")
    elif total == 0:
        self._body.styles.display = "none"
        self._header.collapsed = False
    else:
        self._header._has_affordances = total > 0
        self._header.collapsed = False
```

**Test:** `test_execute_code_block_error_header_not_collapsed` — ECB.complete(is_error=True) →
`_header.collapsed` is False (ToolPanel will handle expansion).

---

## P1 — Significant UX degradation

### P1-1 `ToolsScreen` arrow keys still trigger full O(N) rebuild

**File:** `hermes_cli/tui/tools_overlay.py:506-514`

```python
async def action_cursor_up(self) -> None:
    if self._filtered:
        self._cursor = max(0, self._cursor - 1)
        await self._rebuild()       # ← full rebuild on every arrow key

async def action_cursor_down(self) -> None:
    if self._filtered:
        self._cursor = min(len(self._filtered) - 1, self._cursor + 1)
        await self._rebuild()       # ← full rebuild on every arrow key
```

In Textual, `_on_key` (binding dispatch) fires **before** `on_key` (user handler). So
`action_cursor_up/down` runs and calls `_rebuild()` before `on_key` gets to call
`event.prevent_default()`. The `prevent_default()` in `on_key` is too late — the
full rebuild has already fired.

**Fix:** Change actions to use `lv.index` (same pattern as `on_key` already uses):
```python
async def action_cursor_up(self) -> None:
    if self._filtered:
        self._cursor = max(0, self._cursor - 1)
        lv = self.query_one("#tools-list", ListView)
        lv.index = self._cursor

async def action_cursor_down(self) -> None:
    if self._filtered:
        self._cursor = min(len(self._filtered) - 1, self._cursor + 1)
        lv = self.query_one("#tools-list", ListView)
        lv.index = self._cursor
```

Remove the duplicate `up`/`down` handling from `on_key` (now handled solely by the
binding actions). Keep `event.prevent_default()` in `on_key` for the escape/filter path only.

**Test:** `test_tools_screen_cursor_up_no_rebuild` — mock `_rebuild` → press up → `_rebuild`
not called; `lv.index` updated.

---

### P1-2 `ToolsScreen._update_pills()` DuplicateId panic on 2nd+ rebuild

**File:** `hermes_cli/tui/tools_overlay.py:422-445`

```python
def _update_pills(self) -> None:
    # ...
    for btn in list(pills_row.children):
        btn.remove()                         # deferred removal (async)
    # ...
    if buttons_to_mount:
        pills_row.mount(*buttons_to_mount)   # old buttons still in DOM → DuplicateId
```

`Widget.remove()` posts a `RemoveWidget` message — the widget is NOT immediately
removed from `_nodes`. On the next call (e.g. after pill click → `_apply_filter` →
`_rebuild` → `_update_pills`), new buttons with `id="pill-errors"` are mounted while
the old ones are still pending removal → Textual raises `DuplicateIds`.

**Fix:** Defer mounting until after removals process:
```python
def _update_pills(self) -> None:
    try:
        pills_row = self.query_one("#filter-pills-row", Horizontal)
    except Exception:
        return
    for btn in list(pills_row.children):
        btn.remove()
    # build buttons_to_mount list...
    cats = sorted({e.get("category", "unknown") for e in self._snapshot})
    buttons_to_mount: list[Button] = []
    err_btn = Button("[errors]", id="pill-errors",
                     classes="--active" if self._errors_only else "")
    buttons_to_mount.append(err_btn)
    ordered_cats = ["file", "shell", "search", "web", "code", "agent", "mcp"]
    for cat in ordered_cats + [c for c in cats if c not in ordered_cats]:
        if cat not in cats:
            continue
        active = cat in self._active_categories
        btn = Button(f"[{cat}]", id=f"pill-{cat}",
                     classes="--active" if active else "")
        buttons_to_mount.append(btn)
    if buttons_to_mount:
        self.call_after_refresh(lambda btns=buttons_to_mount: pills_row.mount(*btns))
```

**Test:** `test_tools_screen_pill_rebuild_no_duplicate_ids` — click pill → filter fires →
pills rebuilt twice → no DuplicateId exception; pill count correct.

---

### P1-3 MCP streaming microcopy shows method name instead of server name

**File:** `hermes_cli/tui/streaming_microcopy.py:108-113`

```python
if cat == ToolCategory.MCP:
    prov = spec.provenance or ""
    server = prov[4:] if prov.startswith("mcp:") else ""
    if not server and "__" in spec.name:
        server = spec.name.split("__")[-1]   # ← last segment = method name!
    if not server:
        server = spec.name or "?"
    return f"▸ mcp · {server} server" + _elapsed_suffix()
```

For `mcp__github__search_repos`, `spec.name.split("__")[-1]` → `"search_repos"` (method), not
`"github"` (server). Shows `"▸ mcp · search_repos server"` instead of `"▸ mcp · github server"`.

**Fix:** Use index 1 (server segment) not -1 (method segment):
```python
if not server and "__" in spec.name:
    parts = spec.name.split("__")
    server = parts[1] if len(parts) >= 3 else parts[-1]
```

**Test:** `test_microcopy_mcp_server_name` — spec.name `"mcp__github__search_repos"` →
microcopy contains `"github"` not `"search_repos"`.

---

### P1-4 `action_copy_html` copies temp file path, not HTML content

**File:** `hermes_cli/tui/tool_panel.py:788-821`

```python
tmp_path = f"/tmp/hermes_copy_{int(_time.time())}.html"
with open(tmp_path, "w") as f:
    f.write(html)
self.app._copy_text_with_hint(tmp_path)           # ← copies PATH not HTML
self._flash_header(f"html → {tmp_path}")           # ← ambiguous flash
```

Users pressing `H` expect HTML on the clipboard for pasting into a document. Instead they
get a file path like `/tmp/hermes_copy_1745200000.html`. The flash message suggests a file
was written but doesn't clarify clipboard contents.

**Fix:** Copy the HTML content directly; flash with truncated path for reference:
```python
self.app._copy_text_with_hint(html)
# Write file as bonus artifact, not primary delivery
try:
    with open(tmp_path, "w") as f:
        f.write(html)
    self._flash_header(f"html copied  (saved {tmp_path})")
except Exception:
    self._flash_header("html copied")
```

**Test:** `test_action_copy_html_copies_content_not_path` — mock `_copy_text_with_hint` →
`action_copy_html` → captured arg starts with `"<!DOCTYPE"` or `"<html"`, not `"/tmp/"`.

---

## P2 — Polish / minor

### P2-1 `ToolGroup.on_click` missing `event.stop()`

**File:** `hermes_cli/tui/tool_group.py:263-268`

```python
def on_click(self, event: object) -> None:
    if getattr(event, "button", 1) != 1:
        return
    self._user_collapsed = not self.collapsed
    self.collapsed = self._user_collapsed
    # ← event.stop() missing
```

`ToolHeader.on_click` was fixed in pass 5 to call `event.stop()` in all branches.
`ToolGroup.on_click` was not updated. While no parent currently handles the click,
omitting `event.stop()` is inconsistent and risks future regressions.

**Fix:** Add `event.stop()` (if event has a `stop` method, for type safety):
```python
def on_click(self, event: object) -> None:
    if getattr(event, "button", 1) != 1:
        return
    self._user_collapsed = not self.collapsed
    self.collapsed = self._user_collapsed
    if hasattr(event, "stop"):
        event.stop()
```

**Test:** `test_tool_group_on_click_stops_event` — mock Click event with `button=1` →
`on_click` → `event.stop()` called.

---

### P2-2 `action_retry` silent no-op — no feedback

**File:** `hermes_cli/tui/tool_panel.py:713-720`

```python
def action_retry(self) -> None:
    rs = self._result_summary_v4
    if rs is None or not rs.is_error:
        return                  # ← silent, no feedback
    try:
        self.app._initiate_retry()
    except Exception:
        self._flash_header("retry failed")
```

The `r` binding is always registered (show=False). If pressed on a non-error panel, nothing
happens. Even though hints only show `r` for errors, keyboard bindings fire regardless.

**Fix:** Flash a brief "no error" message in the early-return path:
```python
def action_retry(self) -> None:
    rs = self._result_summary_v4
    if rs is None or not rs.is_error:
        self._flash_header("no error")
        return
    ...
```

**Test:** `test_action_retry_non_error_flashes_no_error` — panel with non-error summary →
`action_retry()` → header flashed with "no error".

---

### P2-3 `ToolHeader.flash_complete()` deprecated dead wrapper

**File:** `hermes_cli/tui/tool_blocks.py:777-779`

```python
def flash_complete(self) -> None:
    """Deprecated: delegates to flash_success."""
    self.flash_success()
```

There is one remaining caller at `tool_blocks.py:1649`: `self._header.flash_complete()` in
`StreamingToolBlock.complete()`. All other flash call sites already use `flash_success()`.
The docstring explicitly calls this method deprecated.

**Fix:** Update the caller at line 1649 to `self._header.flash_success()`, then remove
`flash_complete()` entirely.

```python
# tool_blocks.py:1649 — change from:
self._header.flash_complete()
# to:
self._header.flash_success()
```

**Test:** `test_tool_header_no_flash_complete_method` — `hasattr(ToolHeader, "flash_complete")` is
False after removal; confirm `StreamingToolBlock.complete()` calls `flash_success()` directly.

---

### P2-4 `ExecuteCodeBlock._emit_code_line` truncates before syntax-highlighting

**File:** `hermes_cli/tui/execute_code_block.py:247-249`

```python
self._header._label_rich = Text.from_ansi(
    self._highlight_line(line.strip()[:60])   # ← truncate then highlight
)
```

Truncating to 60 chars before `_highlight_line()` breaks the syntax context (e.g. a string
literal that spans past char 60 will be unhighlighted in the header). The correct order is:
highlight the full line, then truncate the resulting `Text`.

**Fix:**
```python
full_rich = Text.from_ansi(self._highlight_line(line.strip()))
self._header._label_rich = full_rich[:60] if full_rich.cell_len > 60 else full_rich
```

Also apply same fix to `finalize_code()` at lines 302-305. `first_line` is already
pre-truncated at line 302 (`[:60]`), so the fix must pull the full untruncated line:
```python
# BEFORE (lines 302-305):
first_line = self._code_lines[0].strip()[:60] if self._code_lines else ""
if first_line:
    self._header._label = first_line
    self._header._label_rich = Text.from_ansi(self._highlight_line(first_line))

# AFTER — highlight full, truncate Text:
first_line_full = self._code_lines[0].strip() if self._code_lines else ""
if first_line_full:
    self._header._label = first_line_full[:60]
    full_rich = Text.from_ansi(self._highlight_line(first_line_full))
    self._header._label_rich = full_rich[:60] if full_rich.cell_len > 60 else full_rich
```

**Test:** `test_execute_code_block_label_rich_truncated_after_highlight` — code line with a
string literal spanning 80 chars → `_label_rich` cell_len ≤ 60 but retains ANSI style spans.

---

## Implementation plan

**Phase 1 — P0 fixes (2 issues):**
- `tools_overlay.py`: Fix dur_col `>=1000ms` branch → `f"({d/1000:.1f}s)"`
- `execute_code_block.py`: Remove `is_error` auto-collapse branch from `complete()`

**Phase 2 — P1 fixes (4 issues):**
- `tools_overlay.py`: `action_cursor_up/down` → `lv.index` (remove `_rebuild()`);
  `_update_pills()` → `call_after_refresh` for deferred mount
- `streaming_microcopy.py`: MCP server segment → `parts[1]`
- `tool_panel.py`: `action_copy_html` → copy HTML content not path

**Phase 3 — P2 fixes (4 issues):**
- `tool_group.py`: Add `event.stop()` to `on_click`
- `tool_panel.py`: `action_retry` → flash "no error"
- `tool_blocks.py`: Update caller at line 1649 → `flash_success()`; remove `flash_complete()`
- `execute_code_block.py`: Highlight before truncate in `_emit_code_line` + `finalize_code`

**Tests (~12 new):**
- `tests/tui/test_tools_overlay.py`: P0-1, P1-1 (no rebuild), P1-2 (no DuplicateId)
- `tests/tui/test_execute_code_block.py`: P0-2, P2-4
- `tests/tui/test_streaming_microcopy.py`: P1-3
- `tests/tui/test_tool_panel.py`: P1-4 (html content), P2-2 (retry)
- `tests/tui/test_tool_group.py`: P2-1 (event.stop)
- `tests/tui/test_tool_blocks.py`: P2-3 (no flash_complete)
