# Spec: Tool Block Click-to-Expand + Path/URL Linkification

**Date:** 2026-04-20  
**Status:** Reviewed — issues addressed  
**Scope:** `hermes_cli/tui/tool_blocks.py`, `hermes_cli/tui/tool_panel.py`,
`hermes_cli/tui/widgets.py`, `hermes_cli/tui/osc8.py`, `hermes_cli/tui/app.py`

---

## Goals

1. **Always-clickable toggle** — clicking any completed tool block header expands/collapses
   it, regardless of line count. Currently blocked for ≤3-line blocks by `_has_affordances`.

2. **Full args on expand** — when a block expands, show all non-primary tool input args in
   a slim row inside the body container, above the output lines.

3. **Path/URL linkification** — file paths and URLs in body output are:
   - Visually highlighted (underline only — no color override, preserves ANSI color)
   - Clickable in-TUI (left-click → `xdg-open`/`open`)
   - OSC8 hyperlinks extended to URLs (existing file-path OSC8 already working)

---

## Non-Goals

- Streaming-in-progress blocks: no click toggle while spinner active (preserve existing guard)
- Per-character click position precision: line-level detection + line-level link fallback
- Replacing the context menu (right-click unchanged)
- Color overrides for linked spans (underline only)

---

## Feature 1: Always-clickable toggle

### Root cause

`ToolHeader.on_click`:
```python
if self._spinner_char is not None:
    return                          # streaming guard — KEEP
if self._path_clickable and self._full_path:
    ...open file...
    return
if not self._has_affordances:
    return                          # ← blocks small-block toggle
parent.toggle()                     # never reached for small blocks
```

`_has_affordances = False` when `_total_received <= COLLAPSE_THRESHOLD (3)`.
Click is silently swallowed for small SEARCH/WEB results.

### Fix

Insert `_panel` delegation AFTER the `_path_clickable` check and BEFORE the
`_has_affordances` guard (streaming guard and path-open must remain above this):

```python
if self._spinner_char is not None:
    return
if self._path_clickable and self._full_path:
    ...open file...
    return
# Always delegate to ToolPanel if present — bypasses _has_affordances gate
panel = getattr(self, "_panel", None)
if panel is not None:
    event.prevent_default()
    panel.action_toggle_collapse()
    return
# Legacy non-panel path: keep guard
if not self._has_affordances:
    return
event.prevent_default()
parent = self.parent
if parent is not None:
    parent.toggle()
```

`ToolBlock.toggle()` already routes to `panel.action_toggle_collapse()` when `_panel`
is set, but is never reached because `on_click` returns early. This fix is sufficient;
`ToolBlock.toggle()` is unchanged.

`_panel` is set by `ToolPanel.on_mount()` via `header._panel = self`. For headers not
wrapped in a ToolPanel (legacy static blocks), `_panel` is absent → `getattr` returns
None → falls through to legacy path unchanged.

---

## Feature 2: Full args on expand (ArgsRow inside ToolBodyContainer)

### Visual placement — corrected

**Wrong (draft):** ArgsRow in ToolPanel between BodyPane and FooterPane. This renders
it BELOW the output lines.

**Correct:** ArgsRow lives inside `ToolBodyContainer`, at the top, before the
`CopyableRichLog`. Compose order: `OmissionBarTop, ArgsStatic, microcopy, CopyableRichLog,
OmissionBarBottom`.

Desired layout when expanded:
```
┌─ web_search  MoE research papers ─────────────────────────────────────────────────┐
│  [args]  num_results: 10   date_range: 2024-2026   …                               │
│  [body]  result line 1                                                              │
│          result line 2                                                              │
└─ ✓ 37 results  [copy body]  [open first] ─────────────────────────────────────────┘
```

### Implementation

**`ToolBodyContainer.compose()`** — add `ArgsStatic` before `CopyableRichLog`:
```python
def compose(self) -> ComposeResult:
    yield Static("", classes="--args-row")   # hidden until populated
    yield Static("", classes="--microcopy")
    yield CopyableRichLog(markup=False, highlight=False, wrap=False)
```

**`ToolBodyContainer.set_args_row(text: str | None)`** — called by STB at completion:
```python
def set_args_row(self, text: str | None) -> None:
    w = self._args_static()
    if w is None:
        return
    if text:
        w.update(text)
        w.add_class("--active")
    else:
        w.remove_class("--active")
        w.update("")
```

**`StreamingToolBlock.complete()`** — after finalizing header, call:
```python
try:
    from hermes_cli.tui.tool_category import spec_for as _spec_for
    _spec = _spec_for(self._tool_name or "")
    _args_text = _build_args_row_text(_spec, self._tool_input)
    if _args_text:
        self._body.set_args_row(_args_text)
except Exception:
    pass
```

**`_build_args_row_text(spec, tool_input) -> str | None`** — module-level helper:
```python
def _build_args_row_text(spec, tool_input: dict | None) -> str | None:
    if not tool_input:
        return None
    primary_key = getattr(spec, "primary_arg", None)
    parts = []
    for k, v in tool_input.items():
        if k == primary_key:
            continue
        v_str = str(v)
        if len(v_str) > 60:
            v_str = v_str[:59] + "…"
        parts.append(f"{k}: {v_str}")
    if not parts:
        return None
    return "  ".join(parts)
```

**ToolPanel.watch_collapsed** does NOT need to control ArgsRow — it's inside
`ToolBodyContainer._body` which ToolPanel already hides/shows entirely.

**CSS** (in `hermes.tcss`):
```css
ToolBodyContainer .--args-row {
    height: auto;
    max-height: 2;
    padding: 0 2;
    color: $text-muted;
    display: none;
}
ToolBodyContainer .--args-row.--active { display: block; }
```

### Timing

`complete()` is called when all lines are received and the block is in COMPLETED state.
`_tool_input` is set in `STB.__init__` and never changes. Population is single-path
(at `complete()` time only). No double-population issue.

---

## Feature 3: Path/URL linkification

### 3.1 `osc8.py` — extend inject_osc8 to URLs

Add `_URL_RE` with trailing-punctuation strip:
```python
_URL_RE = re.compile(r'https?://[^\s<>"\']+')
_URL_TRAILING_PUNCT = re.compile(r'[.,;:!?)\]>]+$')
```

Extend `inject_osc8` to also handle URLs (single unified function, no rename):
```python
def inject_osc8(text: str, *, _enabled: bool | None = None) -> str:
    enabled = _enabled if _enabled is not None else _osc8_supported()
    if not enabled:
        return text
    text = _PATH_RE.sub(_path_replace, text)

    def _url_replace(m: re.Match) -> str:
        url = _URL_TRAILING_PUNCT.sub("", m.group(0))
        suffix = m.group(0)[len(url):]   # stripped punctuation, re-appended outside link
        return _OSC8_OPEN.format(url=url) + url + _OSC8_CLOSE + suffix

    text = _URL_RE.sub(_url_replace, text)
    return text
```

### 3.2 Rich linkification — where to call it

**Critical:** `_flush_pending()` rebuilds `Text.from_ansi(raw)` from the raw ANSI
string — it does NOT use `_all_rich`. So linkifying `_all_rich` in `append_line()` has
no effect on what is displayed.

`rerender_window()` and `reveal_lines()` DO use `_all_rich`. These fire on expand/collapse
and on OmissionBar scroll.

**Decision:** linkify in BOTH places consistently:

- **`append_line()`**: replace `self._all_rich.append(Text.from_ansi(raw))` with
  `self._all_rich.append(_linkify_text(plain, Text.from_ansi(raw)))`.
  This ensures `rerender_window` / `reveal_lines` get linkified text.

- **`_flush_pending()`**: replace `Text.from_ansi(raw)` in the write call with the
  linkified text from `_all_rich`:
  ```python
  # _all_plain and _all_rich grow in lockstep; _pending uses same indices
  rich_idx = len(self._all_plain) - len(batch) + i
  log.write_with_source(self._all_rich[rich_idx], plain)
  ```
  This avoids calling `_linkify_text` twice.

  **Note:** `_pending` is a list of `(raw, plain)` tuples. After `append_line` populates
  `_all_rich`, `_flush_pending` can read from `_all_rich` using the offset from when
  the batch was drained. Requires tracking the index. Simpler alternative: store
  `(rich_text, plain)` tuples in `_pending` instead of `(raw, plain)`:
  ```python
  # append_line: store rich in _pending instead of raw
  rich = _linkify_text(plain, Text.from_ansi(raw))
  self._all_rich.append(rich)
  self._pending.append((rich, plain))   # was (raw, plain)
  
  # _flush_pending: unpack rich directly
  for rich, plain in batch:
      log.write_with_source(rich, plain)
  ```
  This is the cleanest approach — no index arithmetic, no duplicate linkify calls.
  `_pending` type changes from `list[tuple[str, str]]` to `list[tuple[Text, str]]`.

### 3.3 `_linkify_text(plain: str, rich_text: Text) -> Text`

Module-level function in `tool_blocks.py`:

```python
import re as _re
_LINK_URL_RE = _re.compile(r'https?://[^\s<>"\']+')
_LINK_PATH_RE = _re.compile(
    r"(?<![=\w])(/[\w./\-_]+|\.{1,2}/[\w./\-_]+)(?![\w])"
)
_LINK_TRAIL_RE = _re.compile(r'[.,;:!?)\]>]+$')

def _linkify_text(plain: str, rich_text: Text) -> Text:
    """Apply underline + click meta to URL and path spans."""
    import os as _os
    for pat, is_url in ((_LINK_URL_RE, True), (_LINK_PATH_RE, False)):
        for m in pat.finditer(plain):
            raw_target = m.group(0)
            target = _LINK_TRAIL_RE.sub("", raw_target)
            start, end = m.start(), m.start() + len(target)
            if is_url:
                url = target
            else:
                url = f"file://{_os.path.abspath(target)}"
            # underline only — do not override existing ANSI color
            rich_text.stylize(
                Style(underline=True, meta={"_link_url": url}),
                start, end,
            )
    return rich_text
```

Use `meta={"_link_url": url}` (underscore prefix avoids collision with Textual's own
`@click` key). The click handler reads `_link_url` specifically.

### 3.4 CopyableRichLog — `write_with_source` extended + `on_click`

**`_line_links: list[str | None]`** stored on `CopyableRichLog` (parallel to `_plain_lines`).
Populated via extended `write_with_source`:

```python
def write_with_source(self, styled: Text, plain: str,
                      link: str | None = None, **kwargs) -> "CopyableRichLog":
    self._plain_lines.append(plain)
    self._all_rich.append(styled)
    self._line_links.append(link)   # NEW — per-line fallback link
    ...
```

STB passes a line-level link when calling from `_flush_pending`:
```python
# Extract first link found in plain (for truncation fallback)
line_link = _first_link(plain)   # returns first URL or file:// path found
log.write_with_source(rich, plain, link=line_link)
```

**`_first_link(plain: str) -> str | None`** — helper in `tool_blocks.py`:
```python
def _first_link(plain: str) -> str | None:
    m = _LINK_URL_RE.search(plain)
    if m:
        return _LINK_TRAIL_RE.sub("", m.group(0))
    m = _LINK_PATH_RE.search(plain)
    if m:
        return f"file://{os.path.abspath(_LINK_TRAIL_RE.sub('', m.group(0)))}"
    return None
```

**`CopyableRichLog.on_click`** — click dispatch:

```python
def on_click(self, event: Click) -> None:
    # Compute logical line index (viewport-relative y + scroll offset)
    y = event.y + int(self.scroll_y)
    if not (0 <= y < len(self.lines)):
        return
    strip = self.lines[y]
    x = event.x
    # Walk segments at click x to find _link_url meta
    col = 0
    for seg in strip:
        seg_len = len(seg.text)
        if col <= x < col + seg_len:
            meta = seg.style.meta if seg.style else {}
            url = meta.get("_link_url")
            if url:
                self.post_message(CopyableRichLog.LinkClicked(url))
                event.stop()
                return
        col += seg_len
    # Fallback: no meta hit → use per-line link
    if 0 <= y < len(self._line_links) and self._line_links[y]:
        self.post_message(CopyableRichLog.LinkClicked(self._line_links[y]))
        event.stop()
```

**`CopyableRichLog.LinkClicked`** message defined on the class:
```python
class LinkClicked(Message):
    def __init__(self, url: str) -> None:
        super().__init__()
        self.url = url
```

**`HermesApp.on_copyable_rich_log_link_clicked`** handler:
```python
def on_copyable_rich_log_link_clicked(self, event: CopyableRichLog.LinkClicked) -> None:
    self._open_external_url(event.url)
```

### 3.5 `HermesApp._open_external_url(url: str)` — with validation

```python
def _open_external_url(self, url: str) -> None:
    import subprocess
    # Whitelist: only safe schemes
    if not (url.startswith("http://") or url.startswith("https://")
            or url.startswith("file://")):
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    try:
        subprocess.Popen(
            [opener, url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass
```

---

## Edge cases (revised)

- **Truncated display paths**: `_linkify_text` operates on `plain` (untruncated). When
  the display text has `…`, the Rich span positions diverge. The `_line_links` fallback
  (populated from plain, stored on CopyableRichLog) covers this case — even if the
  clickable meta span is missing from the truncated display, clicking anywhere on the line
  triggers the fallback.

- **`_pending` type change** (`(raw, plain)` → `(Text, str)`): `_LINE_BYTE_CAP` truncation
  happens in `append_line()` on `raw` before `Text.from_ansi`. The linkified `Text` is built
  from the already-truncated `raw`. No change to the truncation logic.

- **Rerender paths** (`rerender_window`, `reveal_lines`): use `_all_rich` which now stores
  linkified `Text` objects. Links are preserved through collapse/expand/OmissionBar scroll. ✓

- **URL with special characters in meta**: using `{"_link_url": url}` (dict value, not
  string interpolation into action call). No quote-escaping issues. ✓

- **Streaming blocks**: linkification happens in `append_line()` — applies to lines as they
  arrive. The `_pending` list stores linkified Text. No special handling needed.

- **`clear()` on CopyableRichLog**: must also clear `_line_links`. Add `self._line_links.clear()`
  to `CopyableRichLog.clear()`.

---

## File changes

| File | Change |
|------|--------|
| `hermes_cli/tui/tool_blocks.py` | `ToolHeader.on_click` fix; `_linkify_text()`, `_first_link()`, `_build_args_row_text()` helpers; `_pending` stores `(Text, str)`; `append_line` linkifies; `_flush_pending` reads Text from pending; `complete()` calls `set_args_row` |
| `hermes_cli/tui/tool_panel.py` | ArgsRow removed (now in ToolBodyContainer) — no changes needed |
| `hermes_cli/tui/widgets.py` | `CopyableRichLog`: `_line_links` list; extended `write_with_source(link=)`; `on_click`; `LinkClicked` message; `clear()` extended |
| `hermes_cli/tui/osc8.py` | URL detection in `inject_osc8`; `_URL_RE`, `_URL_TRAILING_PUNCT` |
| `hermes_cli/tui/app.py` | `on_copyable_rich_log_link_clicked`; `_open_external_url` |
| `hermes_cli/tui/hermes.tcss` | `.--args-row` CSS rule in `ToolBodyContainer` block |

`tool_panel.py` requires no changes.

---

## Tests (~28)

**`tests/tui/test_tool_blocks.py`** (new group `TestClickToggle`):
- `test_small_block_click_routes_to_panel` — mock `_panel`, verify `action_toggle_collapse` called even when `_has_affordances=False`
- `test_streaming_block_click_ignored` — `_spinner_char` set → no toggle
- `test_path_clickable_opens_file_not_toggle` — `_path_clickable=True` → file open, not panel toggle
- `test_linkify_text_url` — URL gets underline + `_link_url` meta
- `test_linkify_text_path` — file path gets underline + `file://` meta
- `test_linkify_text_no_match` — plain line unchanged
- `test_linkify_text_trailing_punct_stripped` — `https://foo.com,` → link to `https://foo.com`
- `test_first_link_url` — returns URL
- `test_first_link_path` — returns `file://` path
- `test_first_link_none` — returns None for plain text
- `test_build_args_row_text_skips_primary` — primary arg key excluded
- `test_build_args_row_text_empty_when_only_primary` — returns None
- `test_build_args_row_text_truncates_long_values` — value > 60 chars → `…`
- `test_pending_stores_text_not_raw` — `_pending` contains `Text` after `append_line`

**`tests/tui/test_tool_blocks.py`** (new group `TestArgsRow`):
- `test_args_row_populated_on_complete` — complete() → `_body.set_args_row()` called
- `test_args_row_hidden_when_no_secondary_args` — no secondary args → `--active` not added

**`tests/tui/test_tool_output_integration.py`**:
- `test_click_on_richlog_fires_link_clicked` — on_click at URL span → `LinkClicked` posted
- `test_click_on_richlog_fallback_to_line_link` — no span meta → `_line_links` fallback
- `test_osc8_injects_url` — URL in inject_osc8 output

**`tests/tui/test_osc8.py`** (new or extend existing):
- `test_url_injection_basic` — `https://foo.com` gets OSC8 wrapped
- `test_url_trailing_punct_stripped` — trailing `.` not in URL
- `test_path_and_url_combined` — both detected in one string
- `test_url_injection_disabled_when_unsupported` — returns unchanged when `_enabled=False`

**`tests/tui/test_widgets.py`** (or existing):
- `test_write_with_source_stores_line_link` — link arg stored in `_line_links`
- `test_clear_clears_line_links` — `clear()` empties `_line_links`
- `test_open_external_url_blocked_for_bad_scheme` — `javascript:` scheme → no-op

---

## Issues addressed (review record)

| # | Issue | Fix |
|---|-------|-----|
| I1 | `_panel` check inserted before `_path_clickable` | Fixed: panel check goes AFTER path_clickable, BEFORE `_has_affordances` |
| I2 | ArgsRow in ToolPanel renders below output lines | Fixed: ArgsRow moved into `ToolBodyContainer` above `CopyableRichLog` |
| I3 | Double-population (on_mount + set_result_summary_v4) | Fixed: single population at `complete()` only |
| I4 | Primary arg key detection unspecified | Fixed: use `spec_for(tool_name).primary_arg` |
| I5 | `watch_collapsed` fires before ArgsRow is populated | Fixed: ArgsRow in ToolBodyContainer, visibility handled by body container show/hide |
| I6 | `_flush_pending` uses raw ANSI, not `_all_rich` | Fixed: `_pending` stores `(Text, str)`; `_flush_pending` reads Text directly |
| I7 | `rerender_window`/`reveal_lines` would skip links if only done at flush | Fixed: `_all_rich` stores linkified Text (from `append_line`) |
| I8 | `app.action(link_action)` wrong API; URL quote injection risk | Fixed: custom `LinkClicked` message; no string interpolation into action |
| I9 | `scroll_y` needs `int()` cast | Fixed: `int(self.scroll_y)` |
| I10 | `_all_links` owned by CopyableRichLog awkwardly | Fixed: `_line_links` on CopyableRichLog, populated via `write_with_source(link=)` |
| I11 | Rerender paths wouldn't get links (if flush-only) | Fixed: same as I6/I7 |
| I12 | Trailing punctuation in URL matches | Fixed: `_URL_TRAILING_PUNCT` regex strips `. , ; : ! ? ) ] >` |
| I13 | Color override conflicts with ANSI output | Fixed: underline only, no `color=` param |
| I14 | No URL scheme validation before subprocess | Fixed: whitelist `http://`, `https://`, `file://` in `_open_external_url` |
| I15 | `inject_osc8` spec inconsistent (new fn vs unified) | Fixed: unified `inject_osc8` extended in-place |
