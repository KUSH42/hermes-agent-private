# TUI Tool Call Display — UX Pass 2 Spec

**Date:** 2026-04-20  
**Branch base:** `feat/textual-migration` (current HEAD)  
**Test target:** ~1969 + ~35 new tests

---

## Overview

10 UX issues identified in post-graduation audit. Organized into 5 implementation
phases by coupling. All proper-fix paths; no quick-strip fallbacks.

---

## Phase A — Footer actions (P0 ghost bindings)

### Problem

`ResultSummaryV4.actions` produces tuples like `Action(label="copy body", hotkey="c",
kind="copy_body", payload=…)`. `FooterPane.update_summary_v4()` renders these as
`[c] copy body` in dim text, visually suggesting active keybindings. `ToolPanel.BINDINGS`
has only `enter / + / - / *`. Pressing `c`, `o`, `e` while a panel is focused does nothing.

### Implementation

**`tool_panel.py` — new actions + bindings:**

```python
BINDINGS = [
    Binding("enter", "toggle_collapse", "Toggle",       show=False),
    Binding("c",     "copy_body",       "Copy output",  show=False),
    Binding("o",     "open_first",      "Open file",    show=False),
    Binding("e",     "copy_err",        "Copy stderr",  show=False),
    Binding("p",     "copy_paths",      "Copy paths",   show=False),
    Binding("+",     "expand_lines",    "Expand lines", show=False),
    Binding("-",     "collapse_lines",  "Collapse lines", show=False),
    Binding("*",     "expand_all_lines","Expand all",   show=False),
]
```

**`action_copy_body()`:**
```python
def action_copy_body(self) -> None:
    text = self.copy_content()   # uses _block.copy_content() → handles both ToolBlock and STB
    if not text:
        return
    self.app._copy_text_with_hint(text)
    self._flash_header("copied")
```

`_get_body_log()` is NOT needed here — `self.copy_content()` (already on ToolPanel, line 355)
handles both cases: ToolBlock returns `"\n".join(_plain_lines)` and StreamingToolBlock
returns `"\n".join(_all_plain)` (all lines including omitted). Do NOT use
`log._plain_lines` directly — CopyableRichLog only holds visible lines (≤ 200).

**`action_open_first()`:**
```python
def action_open_first(self) -> None:
    paths = self._result_paths_for_action()
    if not paths:
        return
    import subprocess, os, shlex
    editor = os.environ.get("EDITOR") or os.environ.get("VISUAL")
    if editor:
        subprocess.Popen([*shlex.split(editor), paths[0]])
    else:
        import sys
        open_cmd = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([open_cmd, paths[0]])
    self._flash_header("opening…")
```

`_result_paths_for_action()`: returns `list[str]` from:
1. `summary.artifacts` where `kind == "file"` → `artifact.path_or_url`
2. `self._result_paths` (existing block paths list) as fallback

**`action_copy_err()`:**
```python
def action_copy_err(self) -> None:
    rs = self._result_summary_v4
    if rs is None or not rs.stderr_tail:
        return
    self.app._copy_text_with_hint(rs.stderr_tail)
    self._flash_header("copied stderr")
```

**`action_copy_paths()`:**
```python
def action_copy_paths(self) -> None:
    paths = self._result_paths_for_action()
    if not paths:
        return
    self.app._copy_text_with_hint("\n".join(paths))
    self._flash_header(f"copied {len(paths)} path(s)")
```

All actions use `self.app._copy_text_with_hint()` — NOT `self.app.copy_to_clipboard()`.
The latter is Textual's internal clipboard only (no system clipboard, no OSC52).
`_copy_text_with_hint` is the hermes wrapper that uses OSC52 → xclip/xsel fallback.

**`_flash_header(msg: str)`** — brief status flash in header label area:
```python
def _flash_header(self, msg: str) -> None:
    header = getattr(self._block, "_header", None)
    if header is None:
        return
    header._flash_msg = msg
    header._flash_expires = time.monotonic() + 1.2
    header.refresh()
    self.set_timer(1.3, lambda: setattr(header, "_flash_msg", None) or header.refresh())
```

`ToolHeader._render_v4()` checks `_flash_msg` and appends `"  ✓ {msg}"` in dim green if set
and not expired.

**`ToolHeader.__init__` must initialize flash attrs** — add these two lines to
`ToolHeader.__init__` (near `self._copy_flash = False`):
```python
self._flash_msg: str | None = None
self._flash_expires: float = 0.0
```
Without initialization, `_render_v4()` on any ToolHeader that never received a flash
will AttributeError.

**`FooterPane.update_summary_v4()`** — only render action hints for implemented kinds.

Add `_IMPLEMENTED_ACTIONS` as a **module-level constant** at the top of `tool_panel.py`
(not inside `update_summary_v4` — class-body placement would re-create it every call):

```python
_IMPLEMENTED_ACTIONS: frozenset[str] = frozenset({
    "copy_body", "open_first", "copy_err", "copy_paths"
})
```

Then in `update_summary_v4`:
```python
for action in summary.actions:
    if action.kind not in _IMPLEMENTED_ACTIONS:
        continue
    parts.append(f"[{action.hotkey}]", style="dim bold")
    parts.append(f" {action.label}  ", style="dim")
```

Deferred `ActionKind`s (`retry`, `edit_cmd`, `copy_json`, `open_url`, `reconnect`) are
silently skipped from footer display until wired. The parser continues emitting them —
data model is not changed.

**`tool_result_parse.py` — fix `copy_err` hotkey**: `_make_copy_err` currently produces
`Action(..., hotkey="c", kind="copy_err")` which collides with `copy_body` (also `"c"`).
Update `_make_copy_err` to use hotkey `"e"`:
```python
def _make_copy_err(stderr_tail: str, raw_result=None) -> Action:
    payload = stderr_tail or _last_line_v4(_raw_str(raw_result or ""))
    payload, truncated = _truncate_payload(payload)
    return Action("copy err", "e", "copy_err", payload, truncated)
```
The footer will now render `[e] copy err` matching the `Binding("e", "copy_err", ...)` in
ToolPanel. Without this fix, the binding is a phantom — key `e` works but footer shows `c`.

**`_build_hint_text()` — update to include new bindings (return type changes to `Text`):**
```python
def _build_hint_text(self) -> "Text":  # was -> str; now returns rich.text.Text
    from rich.text import Text
    t = Text()
    t.append("  Enter", style="bold"); t.append(" toggle  ", style="dim")
    bar = self._get_omission_bar()
    if bar is not None:
        t.append("+/-", style="bold"); t.append(" lines  ", style="dim")
        t.append("*", style="bold"); t.append(" all  ", style="dim")
    t.append("c", style="bold"); t.append(" copy  ", style="dim")
    rs = self._result_summary_v4
    if rs is not None:
        if rs.stderr_tail:
            t.append("e", style="bold"); t.append(" stderr  ", style="dim")
        if self._result_paths_for_action():
            t.append("o", style="bold"); t.append(" open  ", style="dim")
            t.append("p", style="bold"); t.append(" paths", style="dim")
    return t
```

**Tests:** `tests/tui/test_tool_panel_actions.py` (new, ~12 tests)
- copy_body copies all plain lines (including omitted) via copy_content()
- open_first launches subprocess with EDITOR env var
- open_first uses "open" on darwin, "xdg-open" otherwise
- copy_err when stderr_tail present/absent
- copy_paths from artifacts and _result_paths
- footer only renders implemented action kinds
- flash header appears and clears after 1.3s
- _build_hint_text includes e/o/p when result has relevant content

---

## Phase B — Visual collapse affordance + threshold fixes

### B1 — Chevron always visible

**Problem:** `ToolHeader._render_v4()` line 458 suppresses chevron when `_panel is not None`.
Collapsed blocks show no visual marker that content is hidden.

**Fix in `tool_blocks.py` `_render_v4()`:**

```python
# Before:
if self._has_affordances and self._panel is None:
    tail.append("  ▾" if not self.collapsed else "  ▸", style="dim")

# After:
if self._has_affordances:
    # Read collapse state from panel when inside one (ToolHeader.collapsed
    # is not updated for in-panel blocks — panel.collapsed is authoritative)
    is_collapsed = self._panel.collapsed if self._panel is not None else self.collapsed
    tail.append("  ▸" if is_collapsed else "  ▾", style="dim")
```

Collapsed state in header is now always visible regardless of panel presence. The
existing `ToolBlock.toggle()` delegation already handles the click correctly.

### B2 — Auto-collapse thresholds

**Fix in `tool_category.py` `_CATEGORY_DEFAULTS`:**

| Category | Old threshold | New threshold | Rationale |
|----------|--------------|---------------|-----------|
| FILE     | 3            | 10            | File reads of 4–10 lines are common and useful |
| SHELL    | 3            | 8             | Short command output should be visible |
| CODE     | 3            | 5             | Code output is often short; 5 is reasonable |
| UNKNOWN  | 3            | 6             | Conservative improvement |
| AGENT    | 1            | 15            | Agent reasoning is the most important output to read |
| SEARCH   | 6            | 6             | Unchanged — search results are often verbose |
| WEB      | 6            | 6             | Unchanged |
| MCP      | 6            | 6             | Unchanged |

Diff special-case (`primary_result == "diff"` → threshold 20) unchanged.

**Tests:** update `tests/tui/test_tool_panel.py` threshold assertions; add
parametrized test covering each category boundary.

---

## Phase C — Microcopy, stderr, chips

### C1 — AGENT microcopy: shimmer + elapsed

**Problem:** `"▸ thinking…"` is static. No progress signal. No elapsed time.

**New behavior:** `"▸ Thinking…  Ns"` where:
- "Thinking…" has a shimmer effect (color cycles through accent gradient)
- Elapsed time appears right-aligned in dim

**Implementation in `streaming_microcopy.py`:**

Add function `_thinking_shimmer(elapsed_s: float) -> Text`:
```python
def _thinking_shimmer(elapsed_s: float) -> Text:
    from hermes_cli.tui.animation import lerp_color
    label = "Thinking…"
    # phase advances at ~0.5 cycles/sec; mirror-fold at edges
    phase = (elapsed_s * 0.5) % 2.0
    t = phase if phase <= 1.0 else 2.0 - phase  # 0→1→0 sawtooth
    ACCENT = "#00ff99"
    DIM    = "#446644"
    result = Text("▸ ", style="dim")
    for i, ch in enumerate(label):
        char_t = (t + i / len(label)) % 1.0
        color = lerp_color(DIM, ACCENT, char_t)
        result.append(ch, style=f"bold {color}")
    elapsed_str = f"  {int(elapsed_s)}s" if elapsed_s >= 1.0 else ""
    result.append(elapsed_str, style="dim")
    return result
```

`microcopy_line(spec, state)` returns `Text` (not `str`) for AGENT category:
```python
if spec.category == ToolCategory.AGENT:
    return _thinking_shimmer(state.elapsed_s)
```

`microcopy_line()` return type annotation changes from `-> str` to `-> str | Text`.
`StreamingToolBlock._update_microcopy()` requires no change — `Static.update()`
already accepts both `str` and Rich `Text` directly.

The 60Hz adaptive flush already drives the update; no new timer needed.

**Tests:** `tests/tui/test_streaming_microcopy.py`
- AGENT microcopy returns Text object (not str)
- Text contains "Thinking…" characters
- elapsed_s < 1.0 → no elapsed suffix; >= 1.0 → "Ns" suffix
- shimmer color changes between elapsed_s=0.0 and elapsed_s=1.0

### C2 — Stderr tail: last 300 chars, auto-scroll

**Problem:** Current `stderr_tail` is set via `_last_line_v4(raw)` — a single line,
80-char cap. There is no multi-line stderr extraction. Errors are at the END of output.

**Parser change (`tool_result_parse.py`):**

Add helper:
```python
_STDERR_CAP = 300

def _last_n_chars_v4(text: str, n: int = _STDERR_CAP) -> str:
    """Return last N chars of stripped text, preserving internal newlines."""
    stripped = str(text).strip()
    return stripped[-n:] if len(stripped) > n else stripped
```

Replace all `stderr_tail = _last_line_v4(raw)` assignments in `shell_result_v4`,
`code_result_v4`, `search_result_v4`, `agent_result_v4`, `generic_result_v4` and any
other v4 parsers with:
```python
stderr_tail = _last_n_chars_v4(raw)
```

The tail is the END of the result (where actual error lines live). Preserving newlines
allows the multi-line footer rendering in C2.

**Footer rendering (`tool_panel.py` `FooterPane`):**

Change `.footer-stderr` from `Static` + `height: 1` to `Static` + `height: auto;
max-height: 4`. Update content as Rich Text with dim red per-line styling:

```python
def _render_stderr(self, tail: str) -> Text:
    lines = tail.strip().splitlines()
    result = Text()
    for i, line in enumerate(lines):
        if i > 0:
            result.append("\n")
        result.append(f"  {line}", style="dim red")
    return result
```

In `update_summary_v4`, replace the existing inline `stderr_tail[:120]` snippet with:
```python
if summary.stderr_tail:
    self._stderr_row.update(self._render_stderr(summary.stderr_tail))
    self.add_class("has-stderr")
else:
    self._stderr_row.update("")
    self.remove_class("has-stderr")
```

"Scrolled to bottom" is implicit since we show the LAST 300 chars — the most
recent content is at the bottom of the rendered block by construction. No explicit
scroll needed.

**CSS change — update in `FooterPane.DEFAULT_CSS`** (NOT `hermes.tcss` — this rule
already lives in `FooterPane.DEFAULT_CSS` at the class level in `tool_panel.py`):
```python
DEFAULT_CSS = """
FooterPane {
    ...
}
FooterPane > .footer-stderr {
    height: auto;
    max-height: 4;
    display: none;
    color: $error 80%;
    padding: 0;
}
FooterPane.has-stderr > .footer-stderr { display: block; }
FooterPane.compact > .footer-stderr { display: none; }
"""
```
Change from `height: 1` → `height: auto; max-height: 4` in the existing `.footer-stderr`
block inside `FooterPane.DEFAULT_CSS`. Do NOT add a new rule to `hermes.tcss`.

### C3 — Chips deduplication (header + footer)

**Problem:** Chips promoted to `_header_chips` still render in FooterPane.

**Fix in `tool_panel.py` `set_result_summary_v4()`:**

```python
promoted_texts: frozenset[str] = frozenset()
header = getattr(self._block, "_header", None)
if header is not None:
    # ... existing primary + chips code (unchanged) ...
    promoted_texts = frozenset(text for text, _ in (header._header_chips or []))

# (footer render that follows)
if self._footer_pane is not None:
    self._footer_pane.update_summary_v4(summary, promoted_chip_texts=promoted_texts)
```
`promoted_texts` is always defined (even when header is None) to avoid NameError below.

**Fix in `tool_panel.py` `FooterPane.update_summary_v4()`:**

```python
def update_summary_v4(
    self,
    summary: ResultSummaryV4,
    promoted_chip_texts: frozenset[str] = frozenset(),
) -> None:
    chips = [c for c in summary.chips if c.text not in promoted_chip_texts]
    # render chips as before using filtered list
```

---

## Phase D — OmissionBar redesign (dual bar)

### Problem

OmissionBar exists only at the BOTTOM of ToolBodyContainer. When output is long,
users see the FIRST 200 lines with a "N lines omitted" bar below. There is no way to:
- Know there's content before the visible window (when `visible_start > 0`)
- Navigate to recently-streamed content without expanding all

### Architecture

Rename existing `OmissionBar` constructor: add `position: Literal["top", "bottom"] = "bottom"`.

`StreamingToolBlock` mounts **two** OmissionBars:
```
ToolBodyContainer
├── TopOmissionBar   (.--omission-bar-top,   hidden until visible_start > 0)
├── .--microcopy     Static
├── CopyableRichLog  (shows lines[visible_start:visible_end])
└── BottomOmissionBar (.--omission-bar-bottom, hidden until visible_end < total)
```

Both bars are always in the DOM from mount — never dynamically mounted (avoids
`before=` anchor resolution gotcha).

### OmissionBar widget changes

```python
class OmissionBar(Widget):
    def __init__(
        self,
        parent_block: "StreamingToolBlock",   # keep existing required arg
        position: Literal["top", "bottom"] = "bottom",
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._parent_block = parent_block
        self.position = position
        # cached counts — set by set_counts(), read by button callbacks
        self._visible_start: int = 0
        self._visible_end: int = 0
        self._total: int = 0

    def compose(self) -> ComposeResult:
        self._label = Static("", classes="--ob-label")
        yield self._label  # label always left
        if self.position == "top":
            yield Button("[↑all]", classes="--ob-up-all")
            yield Button("[↑+50]", classes="--ob-up-page")
        else:
            yield Button("[↑cap]", classes="--ob-cap")
            yield Button("[↑]",    classes="--ob-up")
            yield Button("[↓]",    classes="--ob-down")
            yield Button("[↓all]", classes="--ob-down-all")

    def set_counts(
        self,
        visible_start: int,
        visible_end: int,
        total: int,
        above: int | None = None,
        below: int | None = None,
    ) -> None:
        """Cache counts and update label + disabled states."""
        self._visible_start = visible_start
        self._visible_end = visible_end
        self._total = total
        if self.position == "top":
            self._label.update(f"  ▲ {above} lines above  ")
            at_top = visible_start == 0
            self.query_one(".--ob-up-all").disabled = at_top
            self.query_one(".--ob-up-page").disabled = at_top
        else:
            self._label.update(f"  ▼ {below} lines below  ")
            at_default = visible_start == 0 and (visible_end - visible_start) <= _VISIBLE_CAP
            at_end = visible_end >= total
            self.query_one(".--ob-cap").disabled = at_default
            self.query_one(".--ob-up").disabled = at_default
            self.query_one(".--ob-down").disabled = at_end
            self.query_one(".--ob-down-all").disabled = at_end
```

Button event handlers read cached counts and call `rerender_window` on `_parent_block`.
Old `_do_expand_one` / `_do_collapse_one` / `_do_expand_all` methods are **deleted** —
replaced by `on_button_pressed`:
```python
def on_button_pressed(self, event: Button.Pressed) -> None:
    pb = self._parent_block
    vs, ve, tot = self._visible_start, self._visible_end, self._total
    css = event.button.classes
    if "--ob-up-all" in css:    pb.rerender_window(0, ve)
    elif "--ob-up-page" in css: pb.rerender_window(max(0, vs - PAGE_SIZE), ve)
    elif "--ob-cap" in css:     pb.rerender_window(0, _VISIBLE_CAP)
    elif "--ob-up" in css:      pb.rerender_window(max(0, vs - PAGE_SIZE), max(_VISIBLE_CAP, ve - PAGE_SIZE))
    elif "--ob-down" in css:    pb.rerender_window(vs, min(tot, ve + PAGE_SIZE))
    elif "--ob-down-all" in css: pb.rerender_window(vs, tot)
    event.stop()
```

**`StreamingToolBlock.__init__`** — add `self._visible_start: int = 0` (new field).
Existing `_visible_count` is kept. `rerender_window` is the new unified resize/scroll
primitive; `reveal_lines` and `collapse_to` are kept for existing callers but
the OmissionBar buttons now call `rerender_window` exclusively.

Add `STB.rerender_window(start: int, end: int)` — canonical clear+rewrite:
```python
def rerender_window(self, start: int, end: int) -> None:
    """Clear log and re-render _all_plain[start:end]."""
    try:
        log = self._body.query_one(CopyableRichLog)
    except NoMatches:
        return
    log.clear()
    for plain in self._all_plain[start:end]:
        log.write_with_source(Text(plain), plain)
    self._visible_start = start
    self._visible_count = end - start
    self._refresh_omission_bars()
```

Update `reveal_lines` and `collapse_to` to also track `_visible_start` (so
`_refresh_omission_bars` stays consistent if any legacy caller uses them):
```python
def reveal_lines(self, start: int, end: int) -> None:
    # existing append logic …
    self._visible_count += end - start
    self._refresh_omission_bars()

def collapse_to(self, new_end: int) -> None:
    # existing clear+rewrite logic …
    self._visible_start = 0
    self._visible_count = new_end
    self._refresh_omission_bars()
```

**Top bar label + buttons:**
```
  ▲ N lines above    [↑all] [↑+50]
```
- `[↑all]`: `self._parent_block.rerender_window(0, visible_end)` — show from beginning
- `[↑+50]`: `self._parent_block.rerender_window(max(0, visible_start - PAGE_SIZE), visible_end)`

**Bottom bar label + buttons (renamed from `[--][-][+][++]`):**
```
  ▼ N lines below    [↑cap] [↑] [↓] [↓all]
```

All four use `rerender_window(new_start, new_end)` — consistent clear+rewrite semantics.
Let `vs = _visible_start`, `vc = _visible_count`, `ve = vs + vc`.

- `[↑cap]` (was `[--]`): **reset** — `rerender_window(0, _VISIBLE_CAP)`  
  → resets to default first-cap-lines view
- `[↑]` (was `[-]`): **scroll up** — `rerender_window(max(0, vs - PAGE_SIZE), max(_VISIBLE_CAP, ve - PAGE_SIZE))`  
  → shifts window earlier; if `vs > 0`, top bar becomes visible  
  → disabled when `vs == 0` AND `vc <= _VISIBLE_CAP`
- `[↓]` (was `[+]`): **scroll down / expand** — `rerender_window(vs, min(total, ve + PAGE_SIZE))`  
  → expands window downward (grow visible_end by PAGE_SIZE)  
  → disabled when `ve >= total`
- `[↓all]` (was `[++]`): **expand all** — `rerender_window(vs, total)`  
  → shows everything from current start to total  
  → disabled when `ve >= total`

Using `rerender_window` for ALL buttons (not a mix of `collapse_to`/`reveal_lines`)
ensures consistent behavior and makes `_visible_start` a first-class STB attribute.
`collapse_to` and `reveal_lines` are now internal helpers or retired.

**This also makes the top bar useful**: pressing `[↑]` shifts the window up so
`_visible_start > 0` → top bar appears showing how many lines are above.

**Disabled states:**
- `[↑cap]` disabled when `vs == 0 AND vc <= _VISIBLE_CAP` (already at default)
- `[↑]` disabled when `vs == 0 AND vc <= _VISIBLE_CAP` (can't scroll up further)
- `[↓]`/`[↓all]` disabled when `ve >= total`
- Top bar `[↑all]`/`[↑+50]` disabled when `vs == 0`

### STB mounting

`StreamingToolBlock.on_mount()`:
```python
self._omission_bar_top = OmissionBar(
    parent_block=self, position="top", classes="--omission-bar-top"
)
self._omission_bar_bottom = OmissionBar(
    parent_block=self, position="bottom", classes="--omission-bar-bottom"
)
# mount top bar before microcopy (first child of ToolBodyContainer)
self._body.mount(self._omission_bar_top, before=self._microcopy_widget)
# bottom bar mounts last (after CopyableRichLog)
self._body.mount(self._omission_bar_bottom)
self._omission_bar_top.display = False
self._omission_bar_bottom.display = False
self._omission_bar_top_mounted = True
self._omission_bar_bottom_mounted = True
```

`self._microcopy_widget` is cached in `on_mount` via `query_one(".--microcopy")`. Both
bars mount AFTER microcopy is cached so the ref is valid at mount time.

Call `_refresh_omission_bars()` at the end of `_flush_pending()`, `reveal_lines()`,
`collapse_to()`, and `rerender_window()`:
```python
def _refresh_omission_bars(self) -> None:
    total = len(self._all_plain)
    visible_start = self._visible_start
    visible_end = visible_start + self._visible_count

    if self._omission_bar_top_mounted:
        show_top = visible_start > 0
        if self._omission_bar_top.display != show_top:
            self._omission_bar_top.display = show_top
        if show_top:
            self._omission_bar_top.set_counts(
                above=visible_start,
                visible_start=visible_start,
                visible_end=visible_end,
                total=total,
            )

    if self._omission_bar_bottom_mounted:
        show_bottom = visible_end < total
        if self._omission_bar_bottom.display != show_bottom:
            self._omission_bar_bottom.display = show_bottom
        if show_bottom:
            self._omission_bar_bottom.set_counts(
                below=total - visible_end,
                visible_start=visible_start,
                visible_end=visible_end,
                total=total,
            )
```

`OmissionBar.set_counts(visible_start, visible_end, total, above=None, below=None)` —
updates cached counts, label text, and button disabled states. See implementation above.

### Remove dynamic mount from `_flush_pending`

Current code in `_flush_pending` dynamically mounts OmissionBar when
`_visible_count >= _VISIBLE_CAP`. After this change both bars are already in the DOM
from `on_mount` — the dynamic mount block must be removed:
```python
# DELETE this block from _flush_pending:
elif not self._omission_bar_mounted:
    bar = OmissionBar(parent_block=self)
    self._omission_bar = bar
    self._omission_bar_mounted = True
    self._body.mount(bar)
```
Replace `_omission_bar` (single) with `_omission_bar_bottom` everywhere in `_flush_pending`.

### ToolPanel keyboard bindings

Update `_get_omission_bar()` — two changes needed (current code reads `_omission_bar` and
checks `_omission_bar_mounted`; Phase D renames both):
```python
def _get_omission_bar(self) -> "Any | None":
    try:
        from hermes_cli.tui.tool_blocks import OmissionBar as _OB
        block = self._block
        bar = getattr(block, "_omission_bar_bottom", None)  # renamed from _omission_bar
        if isinstance(bar, _OB) and getattr(block, "_omission_bar_bottom_mounted", False):  # renamed flag
            return bar
    except Exception:
        pass
    return None
```
ToolPanel BINDINGS `+/-/*` operate on the bottom bar; top bar is mouse/click only.

### CSS

Current OmissionBar uses `Static` widgets + `on_click` handler (not real `Button` widgets).
Phase D switches to real `Button` — add `from textual.widgets import Button, Static` to
imports in `tool_blocks.py` (Button is not currently imported).

`hermes.tcss` — update internal OmissionBar rules (class names change from `omission-btn`
/ `omission-label` to the new scheme; Button height must be constrained to 1 row):
```css
/* Replace old .omission-label / .omission-btn rules with: */
OmissionBar .--ob-label {
    width: 1fr;
    color: $text-muted;
}
OmissionBar Button {
    height: 1;
    min-height: 1;
    width: auto;
    padding: 0 1;
    background: transparent;
    border: none;
}
OmissionBar Button:hover { background: $primary 20%; }
OmissionBar Button:disabled { color: $text-disabled; }
```

Container rules:
```css
.--omission-bar-top {
    margin-bottom: 0;
    border-bottom: dashed $accent 20%;
}
.--omission-bar-bottom {
    margin-top: 0;
    border-top: dashed $accent 20%;
}
```

**Tests:** update `tests/tui/test_omission_bar.py` (~15 new + update existing)
- top bar hidden when visible_start == 0
- `[↑]` button on bottom bar calls rerender_window with shifted start → top bar shows
- top bar `[↑all]` calls rerender_window(0, ve) → visible_start resets to 0
- top bar `[↑+50]` calls rerender_window(max(0, vs - 50), ve)
- `[↑cap]` resets window to (0, _VISIBLE_CAP) via rerender_window
- `[↓]` expands visible_end by PAGE_SIZE via rerender_window
- `[↓all]` expands to total via rerender_window
- disabled: `[↑]`/`[↑cap]` disabled at default; `[↓]`/`[↓all]` disabled when ve >= total
- rerender_window updates both _visible_start and _visible_count correctly

---

## Phase E — Polish (P2 items)

### E1 — MCP accent color

**`hermes.tcss`:** Add MCP category border following the same pattern as the existing rules
(all require `.tool-panel--accent` in the selector; use hardcoded hex since Textual has
no built-in purple token and `COMPONENT_VAR_DEFAULTS` vars are NOT CSS `$` vars):
```css
ToolPanel.category-mcp.tool-panel--accent { border-left: vkey #9b59b6 80%; }
```

**`COMPONENT_VAR_DEFAULTS` (`theme_manager.py`):** Add:
```python
"tool-mcp-accent": "#9b59b6",
```
This registers the color as a skin-overridable token for future use (e.g. per-skin
purple variants). **Note:** `ToolHeader._refresh_gutter_color()` reads from
`app.get_css_variables()` (CSS-side `$rule-accent-color` etc.), NOT from
`COMPONENT_VAR_DEFAULTS`. So `tool-mcp-accent` is NOT used by `_refresh_gutter_color`
today — it is reserved for future explicit wiring. It is still worth adding to
`COMPONENT_VAR_DEFAULTS` so skin authors can set it now. Adding it to the CSS
border rule requires a hardcoded hex (above) since TCSS can't reference component vars.

Update `skins/matrix.yaml` and `docs/skins/example-skin.yaml` with `tool-mcp-accent`
under `component_vars`.

### E2 — Diff colors: CSS-driven

**Problem:** `hermes_cli/tui/tool_blocks.py` hardcodes `"on #3a1a1a"` (del) and
`"on #1a3a1a"` (add) in `_render_body()` diff rendering (lines ~741, 750, 766, 771, 777).
Note: NOT in `tool_result_parse.py` — the hardcoding is in the diff render path.

**Fix:**
1. `COMPONENT_VAR_DEFAULTS` (`theme_manager.py`): add:
   ```python
   "diff-add-bg": "#1a3a1a",
   "diff-del-bg": "#3a1a1a",
   ```
2. `tool_blocks.py`: add method on the widget (needs `self.app` access for skin-aware lookup;
   `ThemeManager` has no singleton `get_instance()` — it lives at `app._theme_manager`):
```python
def _diff_bg_colors(self) -> tuple[str, str]:
    """Return (add_bg, del_bg) from skin component vars, falling back to defaults."""
    try:
        tm = getattr(self.app, "_theme_manager", None)
        if tm is not None:
            cvars: dict[str, str] = getattr(tm, "_component_vars", {})
            return cvars.get("diff-add-bg", "#1a3a1a"), cvars.get("diff-del-bg", "#3a1a1a")
    except Exception:
        pass
    return "#1a3a1a", "#3a1a1a"
```
Call at the top of the diff section of `_render_body` (it is a method of the ToolBlock/STB
widget, so `self` is available):
```python
add_bg, del_bg = self._diff_bg_colors()
```
Replace `"on #3a1a1a"` → `f"on {del_bg}"` and `"on #1a3a1a"` → `f"on {add_bg}"`.

`hermes.tcss` does NOT need new CSS `$` var declarations — these are component vars
accessed via ThemeManager, not CSS variables.

### E3 — GroupBody on narrow terminals

**Problem:** `ToolGroup.--narrow GroupBody { display: none; }` in `hermes.tcss` hides
all tool output on terminals < 80 cols.

**Fix:** Replace that CSS rule with a padding reduction only:
```css
/* Before: */
ToolGroup.--narrow GroupBody { display: none; }

/* After: */
ToolGroup.--narrow GroupBody { padding-left: 0; }
```

GroupBody always renders. The `GroupHeader.render()` "N ops" suffix already has an
existing guard (`term_w >= 60`) that suppresses it on narrow terminals — no code change
needed there. The `--narrow` class check in render() would be redundant.

### E4 — ToolsOverlay Gantt time scale

**Problem:** No absolute time reference on the Gantt axis.

**Fix:** Add a single header row above the ListView rows in `ToolsScreen`. Render
3 time markers: `0s`, `{half:.1f}s`, `{total:.1f}s` positioned to align with Gantt
column left/mid/right.

In `ToolsScreen._rebuild()`, before clearing the ListView, compute and update a
`Static("#gantt-scale")` with. `label_w` is obtained from `_split_flex(flex)[0]`
(already called earlier in `_rebuild`). `turn_total_s` is computed from the rows already
in the rebuild loop as `max(row.end_s for row in rows) if rows else 1.0`:
```python
def _gantt_scale_text(turn_total_s: float, gantt_w: int, label_w: int) -> Text:
    """label_w comes from _split_flex(flex)[0] in _rebuild()."""
    half_s = turn_total_s / 2
    result = Text(" " * label_w)  # align with gantt column
    result.append("0s", style="dim")
    half_label = f"{half_s:.1f}s"
    total_label = f"{turn_total_s:.1f}s"
    mid_pad = max(0, (gantt_w // 2) - 2)
    result.append(" " * mid_pad)
    result.append(half_label, style="dim")
    right_pad = max(0, gantt_w - (gantt_w // 2) - len(half_label) - len(total_label))
    result.append(" " * right_pad)
    result.append(total_label, style="dim")
    return result
```
`max(0, …)` guards prevent negative padding if labels are long relative to `gantt_w`.

Static is always in the DOM (composed), content updated on `_rebuild()` or resize.

---

## Implementation order

```
Phase A  →  Phase B  →  Phase C  →  Phase D  →  Phase E
(actions)   (chevron    (microcopy,  (dual       (polish:
             thresholds) stderr,      omission    MCP color,
                         chips)       bar)        diff CSS,
                                                  narrow,
                                                  Gantt)
```

Each phase is independently testable. Phases A–C can ship together; D is self-
contained (OmissionBar redesign touches STB internals); E is all CSS/cosmetic.

## Test target

~35 new tests total:
- Phase A: ~12 (action bindings + flash)
- Phase B: ~8 (chevron state, threshold boundaries per category)
- Phase C: ~10 (shimmer Text, stderr last-N, chips dedup)
- Phase D: ~15 (dual bar, disabled states, button semantics)
- Phase E: ~5 (diff CSS vars, Gantt scale render)

Total projected: ~2004 passing.
