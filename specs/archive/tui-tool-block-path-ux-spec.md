# TUI Tool Block Path UX — Attachment, Path Linking, Context Menu, Write Streaming

**Status:** Design
**Date:** 2026-04-17
**Branch:** `feat/textual-migration`
**Repo:** `hermes-agent`

---

## 1. Problem

Five related deficiencies in how tool blocks handle file paths and diff output:

1. **Diff block floats visually** — after a `patch` / `write_file` /
   `create_file` streaming block completes, the resulting `ToolBlock`
   with `label="diff"` appears as an independent sibling.  No visual
   connector ties it to the tool call that generated it.

2. **Path truncation destroys the useful end** — `ToolHeader.render()`
   truncates from the right: `/home/user/proj/src/very/long/path/file.p…`.
   The filename — the most specific information — is silently cut.
   No structured styling distinguishes directory prefix from filename, and
   the truncated display string is used as the action target so right-click
   ops act on a broken path.

3. **No path action affordances on tool headers** — for `patch`, `read_file`,
   `write_file`, and `view` tool headers there is no way to open, copy, or
   navigate to the referenced path without leaving the TUI.

4. **No path action affordances in diff body** — paths in the expanded diff
   body (`--- a/…`, `+++ b/…`) are plain text with no styling, no linkage,
   and no right-click actions.

5. **Write/create tool calls are opaque** — `write_file` and `create_file`
   show only a spinner while the model generates the `content` argument.
   The content is only visible after completion in a collapsed block.
   Per-chunk streaming (same mechanism as `ExecuteCodeBlock`) would show the
   file content appearing as the model generates it.

---

## 2. Scope (single PR)

In-scope:

- **Diff attachment gutter glyph** — `_is_child_diff` flag on `ToolHeader`
  swaps the gutter from `┊` to `╰─` for diff blocks that follow a file-tool
  call.  No extra widget.
- **Path-aware `ToolHeader`** — stores `_full_path` and `_is_url`, renders
  with dim-directory / bold-filename split, truncates directory prefix not
  filename.
- **Context menu path items on tool headers** — `_build_context_items` in
  `app.py` detects path-bearing `ToolBlock`s and prepends file/URL actions
  using the existing `MenuItem` + `ContextMenu.show()` infrastructure.
- **Diff body path linking** — parse `---`/`+++` file paths from diff content,
  store on `ToolBlock._diff_file_path`, render with dim-dir/bold-filename
  styling in the body, expose via context menu on right-click.
- **Action feedback** — `_pulse_start()`/`_pulse_stop()` + existing
  `flash_success()`/`flash_error()` on `ToolHeader` for each action,
  matching the ExecuteCodeBlock UX.
- **`WriteFileBlock`** — subclass of `StreamingToolBlock` for `write_file`
  and `create_file`: per-chunk `content` arg streaming via
  `PartialJSONCodeExtractor(field="content")` + `CharacterPacer`, optional
  typewriter pacing, syntax-highlighted body keyed on file extension.
- Tests in `tests/tui/test_tool_blocks.py`, `tests/tui/test_path_context_menu.py`,
  and `tests/tui/test_write_file_block.py`.

Out-of-scope:

- `terminal` / `execute_code` / `patch` per-chunk streaming.
- Full editor integration panel inside the TUI.
- Drag-and-drop path insertion (separate spec).

---

## 3. Architecture

### 3.1 Connector glyph

Use `╰─` (U+2570 U+2500, standard box-drawing).

Implementation: **no extra widget**.  `ToolHeader` gets a boolean
`_is_child_diff`.  When `True`, the gutter renders `╰─` in place of `┊`/`┃`.

```python
# in ToolHeader.render()
if _tool_gutter_enabled():
    if self._is_child_diff:
        gutter_text = Text("  ╰─", style="dim")
        gutter_w = 4          # "  ╰─" = 4 cells vs 3 for "  ┊"
    elif focused:
        color = getattr(self, "_focused_gutter_color", _GUTTER_FALLBACK)
        gutter_text = Text("  ┃", style=f"bold {color}")
        gutter_w = 3
    else:
        gutter_text = Text("  ┊", style="dim")
        gutter_w = 3
    t.append_text(gutter_text)
else:
    gutter_w = 0
```

`gutter_w` feeds `FIXED_PREFIX_W = gutter_w + dashes_w + …`, so the extra
cell is accounted for correctly in label truncation.

`MessagePanel.mount_tool_block` sets `block._header._is_child_diff = True`
when `label == "diff"` **and** `_last_file_tool_block is not None` (see
§3.4).

`_is_child_diff` defaults to `False`.  When gutter is disabled
(`display.tool_gutter = false`), the outer `if _tool_gutter_enabled()` branch
is skipped entirely, so no special handling is needed.

Visual result:

```
  ┊   ╌╌ 󱂬 patch   …/src/very/long/path/module.py          3.2s
  ╰─  ╌╌   diff   +12 -4 ▾
    --- a/src/very/long/path/module.py
    +++ b/src/very/long/path/module.py
    1  + new line
    2  - old line
```

### 3.2 Path-aware ToolHeader

New fields in `ToolHeader.__init__` (added alongside existing fields):

```python
self._is_child_diff: bool = False         # ╰─ gutter glyph
self._full_path: str | None = None        # raw untruncated path or URL
self._path_clickable: bool = False        # True for file-tool and URL headers
self._is_url: bool = False                # True when path starts with http/https/etc.
```

Module-level constants in `tool_blocks.py`:

```python
_FILE_TOOL_NAMES: frozenset[str] = frozenset({
    "patch", "read_file", "write_file", "create_file",
    "edit_file", "str_replace_editor", "view",
})
_URL_SCHEMES: tuple[str, ...] = ("http://", "https://", "ftp://", "file://")
```

New `ToolHeader.set_path(path: str)` method:

```python
def set_path(self, path: str) -> None:
    self._full_path = path
    self._path_clickable = True
    self._is_url = any(path.startswith(s) for s in _URL_SCHEMES)
```

Called from `ToolBlock.__init__` and `StreamingToolBlock.__init__` when
`tool_name in _FILE_TOOL_NAMES`:

```python
# in ToolBlock.__init__ (after _header is created):
if tool_name in _FILE_TOOL_NAMES:
    self._header.set_path(label)
```

#### 3.2.1 Path rendering (`_render_path_label`)

```python
def _render_path_label(self, max_cells: int) -> Text:
    """Render dir (dim) + filename (bold), truncating dir prefix if needed."""
    path = self._full_path or self._label
    parts = path.rsplit("/", 1)
    if len(parts) == 2 and parts[0]:
        dir_part, fname = parts[0] + "/", parts[1]
    else:
        dir_part, fname = "", path

    fname_w = _safe_cell_width(fname)
    dir_budget = max(0, max_cells - fname_w - 1)   # -1 for leading space

    if _safe_cell_width(dir_part) > dir_budget:
        trimmed = dir_part
        while trimmed and _safe_cell_width("…/" + trimmed) > dir_budget:
            trimmed = trimmed.split("/", 1)[-1] if "/" in trimmed else ""
        dir_part = ("…/" + trimmed) if trimmed else "…/"

    t = Text()
    if dir_part:
        t.append(" " + dir_part, style="dim")
    else:
        t.append(" ", style="dim")
    t.append(fname, style="bold")
    return t
```

URL example — `https://github.com/org/repo/blob/main/src/foo.py`:
- `dir_part = "https://github.com/org/repo/blob/main/src/"` (dim)
- `fname = "foo.py"` (bold)
- When tight: `dir_part = "…/blob/main/src/"` (bold `foo.py` preserved)

Both `render()` branches (pre-mount fast path + padded normal path) replace
the plain `label_str` append with `_render_path_label` when
`self._path_clickable`.

### 3.3 Diff body path linking

#### 3.3.1 Parse and store `_diff_file_path`

Module-level regex in `tool_blocks.py`:

```python
_DIFF_PATH_RE = re.compile(r"^(?:---|\+\+\+)\s+(?:[ab]/)?(.+)$")
```

`ToolBlock.__init__` (in the `label == "diff"` branch, alongside the existing
`_count_visible_diff_rows` call):

```python
self._diff_file_path: str | None = None
if label == "diff":
    _fallback: str | None = None
    for line in plain_lines:
        m = _DIFF_PATH_RE.match(line.strip())
        if m:
            candidate = m.group(1).strip()
            if "/dev/null" in candidate:
                continue
            if line.strip().startswith("+++"):
                self._diff_file_path = candidate   # prefer +++ (new file)
                break
            if _fallback is None:
                _fallback = candidate               # --- as fallback
    if self._diff_file_path is None:
        self._diff_file_path = _fallback
```

**Note on format dependency**: this parsing assumes the diff content includes
`---`/`+++` header lines.  If the tool's diff renderer omits these lines
(e.g., the output is purely line-numbered hunks), `_diff_file_path` will be
`None` and no path actions will appear.  Adjust the regex if the actual
format differs (verify against live tool output during implementation).

#### 3.3.2 Render `---`/`+++` lines with path styling

In `ToolBlock._render_body` (the loop that appends lines to `CopyableRichLog`),
intercept diff header lines:

```python
_DIFF_HEADER_RE = re.compile(r"^((?:---|\+\+\+)\s+)(?:[ab]/)?(.+)$")

def _render_diff_line(self, plain: str) -> Text | None:
    """If plain is a diff path line, return a styled Rich Text; else None."""
    m = _DIFF_HEADER_RE.match(plain.strip())
    if not m:
        return None
    prefix, path_str = m.group(1), m.group(2).strip()
    path_parts = path_str.rsplit("/", 1)
    if len(path_parts) == 2 and path_parts[0]:
        dir_part, fname = path_parts[0] + "/", path_parts[1]
    else:
        dir_part, fname = "", path_str
    t = Text(prefix, style="dim")
    if dir_part:
        t.append(dir_part, style="dim")
    t.append(fname, style="bold")
    return t
```

Usage in `_render_body`:

```python
for styled, plain in zip(self._lines, self._plain_lines):
    if self._label == "diff":
        rich_line = self._render_diff_line(plain)
        if rich_line is not None:
            log.write(rich_line)
            continue
    log.write(Text.from_ansi(styled))
```

The styled `Text` object replaces the raw ANSI line — no change to clipboard
copy (which uses `_all_plain` / `_plain_lines`).

### 3.4 Context menu — path actions

Right-click already bubbles to `HermesApp.on_click(event)` (button=3),
which calls `_build_context_items(event)` then
`await self.query_one(ContextMenu).show(items, sx, sy)`.
**Do not intercept right-click in `ToolHeader.on_click`** — the existing
`return` for `event.button != 1` already lets it bubble correctly.

Extend `_build_context_items` — replace the existing ToolBlock branch:

```python
if isinstance(node, _TB):
    block = node
    items: list[MenuItem] = []
    opener = "open" if sys.platform == "darwin" else "xdg-open"

    # --- Path items ---
    # Priority: header path (tool-call path) > diff-body path
    header = getattr(block, "_header", None)
    path = getattr(header, "_full_path", None) or getattr(block, "_diff_file_path", None)
    is_url = getattr(header, "_is_url", False) if path == getattr(header, "_full_path", None) else False

    if path:
        if is_url:
            items += [
                MenuItem("Open link",  "", lambda p=path, h=header, o=opener: self._open_path_action(h, p, o, folder=False)),
                MenuItem("Copy link",  "", lambda p=path, h=header:            self._copy_path_action(h, p)),
            ]
        else:
            items += [
                MenuItem("Open",                   "", lambda p=path, h=header, o=opener: self._open_path_action(h, p, o, folder=False)),
                MenuItem("Copy path",              "", lambda p=path, h=header:            self._copy_path_action(h, p)),
                MenuItem("Open containing folder", "", lambda p=path, h=header, o=opener: self._open_path_action(h, p, o, folder=True)),
            ]

    # --- Standard tool items ---
    sep = bool(path)   # separator before standard items when path items present
    items += [
        MenuItem("⎘  Copy tool output", "", lambda b=block: self._copy_tool_output(b), separator_above=sep),
        MenuItem("▸/▾  Expand/Collapse", "", lambda b=block: b.toggle()),
        MenuItem("⎘  Copy all output",  "", lambda: self._copy_all_output(), separator_above=True),
    ]
    return items
```

Note: `header` may be `None` for diff blocks where the header has no path
(diff ToolBlocks have `_is_child_diff=True` but `_full_path=None`); in that
case `path` falls back to `block._diff_file_path`.  The `_open_path_action`
and `_copy_path_action` accept `header=None` and skip pulse/flash gracefully
in that case.

#### 3.4.1 Copy action (event-loop, instant)

```python
def _copy_path_action(self, header: "ToolHeader | None", path: str) -> None:
    """Copy path/URL to clipboard — event-loop only."""
    self._copy_text_with_hint(path)
    if header is not None:
        header.flash_success()
```

#### 3.4.2 Open actions (worker thread)

```python
@work(thread=True)
def _open_path_action(
    self,
    header: "ToolHeader | None",
    path: str,
    opener: str,
    folder: bool,
) -> None:
    """Open a file/URL or its containing folder — worker thread."""
    import subprocess
    from pathlib import Path
    if header is not None:
        self.call_from_thread(header._pulse_start)
    try:
        target = str(Path(path).parent) if folder else path
        subprocess.run([opener, target], check=True)
        if header is not None:
            self.call_from_thread(header._pulse_stop)
            self.call_from_thread(header.flash_success)
    except Exception:
        if header is not None:
            self.call_from_thread(header._pulse_stop)
            self.call_from_thread(header.flash_error)
```

Notes:
- `xdg-open`/`open` fork immediately and return; the worker is defensive,
  not latency-critical.
- `_pulse_start()`/`_pulse_stop()` and `flash_success()`/`flash_error()`
  are Textual API calls — must go through `call_from_thread`.
- `flash_success()`/`flash_error()` already exist on `ToolHeader`
  (lines 296–308): CSS classes `--flash-success`/`--flash-error` with 400ms
  transitions defined in `hermes.tcss`.  No new flash methods needed.

### 3.5 `_last_file_tool_block` lifecycle

`MessagePanel` gets a new instance attribute:

```python
self._last_file_tool_block: "StreamingToolBlock | None" = None
```

**Set** in `MessagePanel.open_streaming_tool_block` when
`tool_name in _FILE_TOOL_NAMES`:

```python
block = _STB(label=label, tool_name=tool_name)
self._mount_nonprose_block(block)
if tool_name in _FILE_TOOL_NAMES:
    self._last_file_tool_block = block
return block
```

**Read** in `MessagePanel.mount_tool_block` to set `_is_child_diff`:

```python
if label == "diff" and self._last_file_tool_block is not None:
    block._header._is_child_diff = True
```

**Cleared** at turn end — `HermesApp.watch_agent_running(False)` cleanup
block, alongside `_active_streaming_blocks.clear()`:

```python
try:
    msg = self.query_one(OutputPanel).current_message
    if msg is not None:
        msg._last_file_tool_block = None
except NoMatches:
    pass
```

---

## 4. WriteFileBlock — per-chunk content streaming

### 4.1 Motivation

`write_file` and `create_file` generate a potentially large `content`
argument while the model streams.  Showing it as it arrives gives early
visibility and lets the user interrupt if something looks wrong.

`patch` is excluded: patch body is technical unified-diff text — syntax-
highlighted at completion is more useful than watching it appear token by token.

### 4.2 Class hierarchy

```
Widget
 └── ToolBlock
      └── StreamingToolBlock
           ├── ExecuteCodeBlock      (execute_code)
           └── WriteFileBlock        (write_file, create_file)   ← NEW
```

`WriteFileBlock` reuses `StreamingToolBlock`'s flush timers, spinner
lifecycle, visible cap, and completion flow.  It overrides:

- `__init__(path: str, **kwargs)` — stores `self._path = path`; calls
  `self._header.set_path(path)` (so the header has the full path from
  the start, before any `feed_delta` arrives).
- `on_mount()` — initialise `PartialJSONCodeExtractor(field="content")`
  and `CharacterPacer`.
- `feed_delta(delta: str)` — feed delta through extractor; pass extracted
  chars to `CharacterPacer`.
- `_emit_content_line(line: str)` — Pygments-highlight line by file
  extension; append to body `CopyableRichLog`.
- `finalize_content(content: str)` — flush pacer, re-highlight full body
  with `rich.Syntax`, apply collapse threshold, set duration.

### 4.3 WriteFileBlock `on_mount`

```python
def on_mount(self) -> None:
    from hermes_cli.tui.partial_json import PartialJSONCodeExtractor
    from hermes_cli.tui.character_pacer import CharacterPacer

    self._extractor = PartialJSONCodeExtractor(field="content")

    cps = 0
    try:
        from hermes_cli.config import read_raw_config
        cps = int(read_raw_config().get("display", {}).get(
            "write_file_typewriter_cps", 0
        ))
    except Exception:
        pass
    try:
        css_vars = self.app.get_css_variables()
        if css_vars.get("reduced-motion", "0") not in ("0", "", None):
            cps = 0
    except Exception:
        pass

    self._pacer = CharacterPacer(
        cps=cps,
        on_reveal=self.append_content_chars,  # event-loop callback
        app=self.app,
    )
```

`CharacterPacer` (`hermes_cli/tui/character_pacer.py`):
- `cps=0` → pass-through, immediate reveal
- `cps>0` → drains at configured rate on 60fps timer

### 4.4 Streaming wiring

`app._open_write_file_block(idx, path)` mirrors `_open_execute_code_block`:

```python
def _open_write_file_block(self, idx: int, path: str) -> "WriteFileBlock | None":
    """Open a WriteFileBlock at gen_start time. Event-loop only."""
    try:
        from hermes_cli.tui.write_file_block import WriteFileBlock
        output = self.query_one(OutputPanel)
        msg = output.current_message or output.new_message()
        block = WriteFileBlock(path=path)
        msg._mount_nonprose_block(block)
        self._browse_total += 1
        if not output._user_scrolled_up:
            self.call_after_refresh(output.scroll_end, animate=False)
        return block
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(
            "_open_write_file_block failed idx=%d: %s", idx, e
        )
        return None
```

`cli._on_tool_gen_start` hook (new branch alongside existing `execute_code`
branch):

```python
elif tool_name in ("write_file", "create_file"):
    path = accumulated.get("path", "")
    result = [None]
    def _open():
        result[0] = tui._open_write_file_block(idx, path)
    tui.call_from_thread(_open)
    if result[0] is not None:
        self._gen_blocks_by_idx[idx] = result[0]
```

`cli._on_tool_gen_args_delta` **does not change** — WriteFileBlock is
registered in `_gen_blocks_by_idx`, so the existing routing
`self._gen_blocks_by_idx.get(idx)` picks it up and calls
`tui.call_from_thread(block.feed_delta, delta)` automatically.

`WriteFileBlock.feed_delta`:

```python
def feed_delta(self, delta: str) -> None:
    chunk = self._extractor.feed(delta)
    if chunk and self._pacer is not None:
        self._pacer.feed(chunk)
```

### 4.5 Completion behaviour

On `tool_result`:

1. `self._pacer.flush()` — drains remaining buffer and stops pacer timer.
2. `self._pacer.stop()` — belt-and-suspenders; idempotent if already stopped.
3. Apply `rich.Syntax` re-highlight to full content using file extension from
   `Path(self._path).suffix`.
4. Apply collapse threshold: if line count > `COLLAPSE_THRESHOLD`, collapse
   (`_header.collapsed = True`, `_body.remove_class("expanded")`).
5. Set duration, clear spinner, call `_header.flash_success()` or
   `_header.flash_error()`.

### 4.6 Body layout

```
  ┊   ╌╌  write_file   …/src/config.py          ⠙ 0.8s
  ┊  import os
  ┊  import sys
  ┊  …

  (completion, >3 lines → collapse)

  ┊   ╌╌  write_file   …/src/config.py              2.1s
  ╰─  ╌╌   diff   +48 -0 ▾
```

---

## 5. Data flow summary

```
cli._on_tool_gen_start(idx=3, tool_name="write_file", accumulated={"path": "src/config.py"})
  → result = [None]; def _open(): result[0] = tui._open_write_file_block(3, "src/config.py")
  → tui.call_from_thread(_open)
      → WriteFileBlock(path="src/config.py")
      → header.set_path("src/config.py")      # _full_path, _path_clickable=True
  → _gen_blocks_by_idx[3] = result[0]

cli._on_tool_gen_args_delta(idx=3, "write_file", delta='…')
  → block = _gen_blocks_by_idx[3]             # WriteFileBlock found, no code change needed
  → tui.call_from_thread(block.feed_delta, delta)
      → PartialJSONCodeExtractor.feed(delta) → content chars
      → CharacterPacer.feed(chars)
      → WriteFileBlock.append_content_chars(chars)   # event-loop

cli receives tool_result → app.mount_tool_block(label="diff", lines=[...])
  → MessagePanel.mount_tool_block
      → _last_file_tool_block is not None → block._header._is_child_diff = True
      → ToolBlock.__init__ parses plain_lines for +++ path → _diff_file_path = "src/config.py"

user right-clicks write_file ToolBlock header ("…/src/config.py")
  → HermesApp.on_click(button=3) → _build_context_items
  → header._full_path = "src/config.py", _is_url=False
  → [Open, Copy path, Open containing folder, ─, Copy tool output, …]
  → user selects "Open" → _open_path_action(header, "src/config.py", "xdg-open", False)
  → call_from_thread(header._pulse_start)
  → subprocess.run(["xdg-open", "src/config.py"])
  → call_from_thread(header._pulse_stop), call_from_thread(header.flash_success)

user right-clicks inside expanded diff ToolBlock body
  → _build_context_items walks to diff ToolBlock
  → header._full_path = None, block._diff_file_path = "src/config.py"
  → [Open, Copy path, Open containing folder, ─, Copy tool output, …]
  → header=None: pulse/flash skipped (no header reference for diff body path)

user right-clicks URL in "view" tool header
  → header._is_url=True → [Open link, Copy link, ─, Copy tool output, …]
```

---

## 6. Visual layout reference

```
  ┊   ╌╌  write_file   …/src/very/long/path/config.py   ⠙ 1.2s
  ┊  import os
  ┊  import sys
  ┊  …

  (completion, >3 lines → collapse)

  ┊   ╌╌  write_file   …/src/config.py                      2.1s
  ╰─  ╌╌   diff   +48 -0 ▾
  ╰─  (expanded body):
    --- a/src/config.py       ← dim "src/" + bold "config.py"
    +++ b/src/config.py       ← dim "src/" + bold "config.py"
      1  + import os
      2  + import sys
```

Right-click on **write_file or patch ToolBlock header**:

```
┌─────────────────────────────┐
│  Open                        │
│  Copy path                   │
│  Open containing folder      │
│ ────────────────────────     │
│  ⎘  Copy tool output         │
│  ▸/▾  Expand/Collapse        │
│ ────────────────────────     │
│  ⎘  Copy all output          │
└─────────────────────────────┘
```

Right-click **anywhere in expanded diff body**:

```
┌─────────────────────────────┐
│  Open                        │   (from _diff_file_path)
│  Copy path                   │
│  Open containing folder      │
│ ────────────────────────     │
│  ⎘  Copy tool output         │
│  ▸/▾  Expand/Collapse        │
│ ────────────────────────     │
│  ⎘  Copy all output          │
└─────────────────────────────┘
```

Right-click on **`view` tool URL header**:

```
┌─────────────────────────────┐
│  Open link                   │
│  Copy link                   │
│ ────────────────────────     │
│  ⎘  Copy tool output         │
│  ▸/▾  Expand/Collapse        │
│ ────────────────────────     │
│  ⎘  Copy all output          │
└─────────────────────────────┘
```

---

## 7. Tests

Target: ~47 new tests.

### 7.1 Diff attachment gutter (5 tests)

| # | Description |
|---|-------------|
| T1 | `mount_tool_block(label="diff")` after file-tool STB: `block._header._is_child_diff = True` |
| T2 | `_is_child_diff=True` in `render()` produces `"  ╰─"` gutter text and `gutter_w=4` |
| T3 | Diff block when `_last_file_tool_block is None`: `_is_child_diff = False` |
| T4 | Non-diff block always has `_is_child_diff = False` |
| T5 | `_last_file_tool_block` cleared to `None` when `watch_agent_running(False)` fires |

### 7.2 Path rendering on ToolHeader (9 tests)

| # | Description |
|---|-------------|
| T6 | `set_path("/a/b/c.py")` sets `_full_path`, `_path_clickable=True`, `_is_url=False` |
| T7 | `set_path("https://example.com/foo")` sets `_is_url=True` |
| T8 | Short path `"src/foo.py"`: two spans — dim `" src/"` and bold `"foo.py"` |
| T9 | Long path: dir prefix truncated to `"…/<remaining>/"`, bold filename intact |
| T10 | Path with no `/`: bold bare filename, single dim `" "` leading space |
| T11 | `_full_path` unchanged after truncated display render |
| T12 | `_path_clickable=False` → `_render_path_label` not called, plain label used |
| T13 | `tool_name in _FILE_TOOL_NAMES` → `set_path(label)` called in `ToolBlock.__init__` |
| T14 | `tool_name not in _FILE_TOOL_NAMES` → `set_path` NOT called |

### 7.3 Diff body path parsing and rendering (7 tests)

| # | Description |
|---|-------------|
| T15 | `plain_lines` with `+++ b/src/foo.py` → `_diff_file_path = "src/foo.py"` |
| T16 | `plain_lines` with only `--- a/src/foo.py` (no `+++`) → `_diff_file_path = "src/foo.py"` |
| T17 | `/dev/null` lines skipped; fallback uses the other path |
| T18 | `plain_lines` with no `---`/`+++` → `_diff_file_path = None` |
| T19 | `_render_diff_line("--- a/src/foo.py")` → dim prefix + dim `"src/"` + bold `"foo.py"` |
| T20 | `_render_diff_line("+++ b/src/foo.py")` → same split/style |
| T21 | Non-header diff line (e.g., `"  1  + text"`) → `_render_diff_line` returns `None` |

### 7.4 Context menu items (9 tests)

| # | Description |
|---|-------------|
| T22 | File-path header block: `_build_context_items` has Open / Copy path / Open folder at top + separator + standard items |
| T23 | URL header block: Open link / Copy link at top |
| T24 | Diff ToolBlock (no header path, has `_diff_file_path`): Open / Copy path / Open folder from `_diff_file_path` |
| T25 | Non-path block: standard items only, no separator |
| T26 | `_copy_path_action` calls `_copy_text_with_hint(full_path)` and `header.flash_success()` |
| T27 | `_copy_path_action(header=None, ...)` calls `_copy_text_with_hint` without crashing |
| T28 | `_open_path_action(folder=False)` passes `path` to `subprocess.run([opener, path])` |
| T29 | `_open_path_action(folder=True)` passes `Path(path).parent` to subprocess |
| T30 | `_open_path_action` subprocess raises: `call_from_thread(flash_error)` called, no crash |

### 7.5 WriteFileBlock (13 tests)

| # | Description |
|---|-------------|
| T31 | `WriteFileBlock.__init__(path="src/foo.py")` → `header.set_path("src/foo.py")` |
| T32 | `feed_delta` routes through `PartialJSONCodeExtractor(field="content")` to `CharacterPacer` |
| T33 | `append_content_chars` splits on `\n`, buffers partial lines |
| T34 | Complete line appended to body `CopyableRichLog` with per-line Pygments highlight |
| T35 | `CharacterPacer` pass-through when `cps=0` |
| T36 | `CharacterPacer` queues chars when `cps>0` |
| T37 | Reduced-motion CSS var forces `cps=0` regardless of config |
| T38 | `finalize_content` calls `pacer.flush()` then `pacer.stop()` |
| T39 | `finalize_content` applies `rich.Syntax` by file extension (`.py` → Python) |
| T40 | Completion collapses body when line count > `COLLAPSE_THRESHOLD` |
| T41 | Completion does NOT collapse when line count ≤ `COLLAPSE_THRESHOLD` |
| T42 | `_gen_blocks_by_idx[idx]` set to `WriteFileBlock` on gen_start |
| T43 | `write_file` and `create_file` both route to `WriteFileBlock` (not `StreamingToolBlock`) |

### 7.6 Action feedback on ToolHeader (5 tests)

| # | Description |
|---|-------------|
| T44 | `_pulse_start()` initiates pulse timer; `_pulse_t` updates on tick |
| T45 | `_pulse_stop()` cancels timer, resets `_pulse_t = 0.0`, calls `refresh()` |
| T46 | `flash_success()` adds `--flash-success` class, removes after 0.45s |
| T47 | `flash_error()` adds `--flash-error` class, removes after 0.45s |

Total: 47 tests (5+9+7+9+13+4).

---

## 8. Files changed

| File | Change |
|------|--------|
| `hermes_cli/tui/tool_blocks.py` | Module-level `_FILE_TOOL_NAMES`, `_URL_SCHEMES`, `_DIFF_PATH_RE`, `_DIFF_HEADER_RE`; new `ToolHeader` init fields + `set_path` + `_render_path_label`; `_is_child_diff` gutter with `gutter_w=4`; `set_path` call in `ToolBlock.__init__` and `StreamingToolBlock.__init__`; `_diff_file_path` parsing in `ToolBlock.__init__`; `_render_diff_line` + body rendering intercept in `_render_body` |
| `hermes_cli/tui/widgets.py` | `MessagePanel.__init__`: add `_last_file_tool_block = None`; `open_streaming_tool_block`: set for file tools; `mount_tool_block`: set `_is_child_diff` on diff blocks |
| `hermes_cli/tui/app.py` | `_build_context_items`: replace ToolBlock branch with path-aware version; new `_copy_path_action`, `_open_path_action(@work)`, `_open_write_file_block` methods; `watch_agent_running(False)`: clear `_last_file_tool_block` |
| `hermes_cli/tui/write_file_block.py` | **New file**: `WriteFileBlock(StreamingToolBlock)` |
| `cli.py` | `_on_tool_gen_start`: add `write_file`/`create_file` branch (mirrors `execute_code`); `_on_tool_gen_args_delta`: **no change** — existing routing handles `WriteFileBlock` |
| `tests/tui/test_tool_blocks.py` | T1–T14, T44–T47 |
| `tests/tui/test_path_context_menu.py` | **New file**: T15–T30 |
| `tests/tui/test_write_file_block.py` | **New file**: T31–T43 |

---

## 9. Open questions

| # | Question | Default |
|---|----------|---------|
| Q1 | Should the connector appear when write body is ≤3 lines (auto-expanded)? | Yes — connector is based on file-tool → diff relationship, not collapse state |
| Q2 | Keyboard shortcut badge in context menu for "copy path"? | Out of scope |
| Q3 | Pulse/flash feedback when `_diff_file_path` actions run (header=None case)? | No pulse/flash — no ToolHeader reference for diff body path; acceptable since the diff block header doesn't own the path |
| Q4 | Should `_diff_file_path` also be set on `StreamingToolBlock` (for a live-streaming diff)? | Out of scope — diff output always arrives as a completed `ToolBlock`, not streaming |
