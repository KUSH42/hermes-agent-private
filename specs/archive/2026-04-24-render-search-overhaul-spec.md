# SearchRenderer + VirtualSearchList — Overhaul

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** R-Sr1, R-Sr2, R-Sr3, R-Sr4, R-Sr5
**Test file:** `tests/tui/test_render_search_overhaul.py`
**Estimated tests:** 30
**Depends on:** `render-visual-grammar-spec` (uses `build_path_header`, `build_gutter_line_num`,
`build_rule`, `SkinColors`, `GLYPH_*`). Verify `_grammar.py` is merged before implementing
R-Sr2, R-Sr3, and R-Sr5 — `build_rule` is required by R-Sr5.

---

## Summary

Rework `body_renderers/search.py`:

- Distinguish ripgrep hit lines (`:`) from context lines (`-`) so users can tell what matched.
- Replace flat `path  N matches` header with grammar's `▸ path · N hits` and reserve room for a
  category icon later.
- Pre-highlight query matches at list-build time so `VirtualSearchList` keeps the highlight.
- Add full keyboard nav, Enter-to-open, scrollbar, sticky `"[j/k … · 234 hits]"` footer.
- Add sticky per-group path header so group boundaries survive scroll past 100 hits.

---

## R-Sr1 — Distinguish hit lines from context lines

### Problem

`_HIT_RE = re.compile(r"^(\s*)(\d+)[:\-]\s*(.*)")` in `search.py:13` accepts both `42:content`
(hit) and `42-content` (context) indistinguishably. `_parse_search_output` produces
`list[tuple[line_num, content)]` tuples with no `is_hit` flag. All lines render in normal contrast.

### Fix

1. Replace `_HIT_RE` with two named regexes:
   ```python
   _HIT_RE     = re.compile(r"^(\s*)(\d+)[:]\s*(.*)")
   _CONTEXT_RE = re.compile(r"^(\s*)(\d+)[\-]\s*(.*)")
   ```
   Use `\s*` (zero-or-more) to handle ripgrep output with or without a trailing space after the
   separator without silently dropping lines.
2. Change the group-parse tuple to `(line_num: int, content: str, is_hit: bool)`. Update both
   `_parse_search_output` (grep path) and `_parse_search_json` (JSON path).
3. In `_parse_search_json`, determine `is_hit` by `m.get("type", "match") != "context"` — ripgrep's
   `--json` schema emits `"type":"context"` for surrounding lines when `--context N` is passed.
   Default to `True` (hit) when the field is absent.
4. In `build()`, context lines render with `Style(color=colors.muted, italic=True)` on the content
   span only. Gutter (line number + `│`) is always styled with `colors.muted` — independent of
   `is_hit`. Hit-line content uses default style (no italic, no dim).

### Behavior table

| Source line | is_hit | Content style |
|---|---|---|
| `42:matched text` | True | normal |
| `42-surrounding` | False | `colors.muted` italic |
| JSON `{"type":"match"}` | True | normal |
| JSON `{"type":"context"}` | False | `colors.muted` italic |
| JSON (no `"type"` key) | True | normal |

### Tests (5)

All pure unit — no app required.

For `test_render_*` tests: construct `SearchRenderer(mock_payload, mock_cls_result, app=None)`.
`colors` is a lazy property that returns `SkinColors.default()` when `app=None` — do not patch it.

- `test_parse_hits_only` — `"file.py\n1:foo\n2:bar\n"` → one group, both tuples `is_hit=True`.
- `test_parse_context_distinguished` — `"file.py\n1:match\n2-ctx before\n3-ctx after\n"` → three
  tuples, second/third `is_hit=False`.
- `test_render_context_is_dim_italic` — `build()` output Text's context-line content span has
  `italic=True`.
- `test_render_hit_is_normal` — hit-line content span has neither dim nor italic in its style.
- `test_parse_json_context_type` — JSON input with `"type":"context"` → `is_hit=False`; with
  `"type":"match"` and with no `"type"` key → `is_hit=True`.

---

## R-Sr2 — Path header with ▸ and dim count (uses grammar)

### Problem

`search.py:157-162` emits `<bold path>  N matches` with a two-space gap — not right-aligned, no
leading accent glyph, no file-type cue.

### Fix

Replace the header block with:

```python
# Two leading spaces reserve the future file-type icon column.
# build_path_header does NOT add them — SearchRenderer adds them here.
header_t = Text("  ")
header_t.append_text(build_path_header(path, right_meta=f"{n_matches} hits", colors=self.colors))
result.append_text(header_t)
result.append("\n")
```

`build_path_header` from `_grammar.py` emits `"▸ path · N hits"` (no leading spaces).
`SearchRenderer.build()` prepends `"  "` so the final string is `"  ▸ path · N hits"`.
This reserves the 2-col icon column without modifying `_grammar.py`.

Drop "matches" in favour of "hits" for brevity and consistency with the footer.

### Tests (3)

All pure unit.

- `test_header_format` — plain text of the header line (first line of `build()` output) matches
  `r"^  ▸ [\w./-]+ +· \d+ hits$"`. The two leading spaces are asserted explicitly.
- `test_header_uses_grammar_accent_color` — `▸` span colour equals `self.colors.accent`.
- `test_multiple_groups_blank_between` — two-group build has exactly one blank line between groups.

---

## R-Sr3 — Preserve query highlight in VirtualSearchList + unified line model

### Problem

`_build_lines_list` emits plain strings. `VirtualSearchList.on_mount` does `Text.from_ansi(line)`
which is oblivious to query highlights. Only the `<=100` path in `build()` applies
`highlight_regex`. Hit metadata (path, line number) is also not stored, blocking Enter-to-open.

### Fix — unified `_build_lines_list` return type

Change `_build_lines_list` to return `list[tuple[str, str, str | None, int | None]]`:

```
(formatted_line, kind, path_or_none, line_num_or_none)
```

- `kind ∈ {"header", "hit", "context", "rule", "blank"}`.
- `path_or_none` / `line_num_or_none`: filled for `"hit"` and `"context"` rows; `None` for
  `"header"`, `"rule"`, and `"blank"`.
- `"blank"` is only emitted when raw input contains empty lines not replaced by a rule separator
  (rare with standard ripgrep output; prefer `"rule"` for all inter-group separators).
- `_build_lines_list()` reads `query` from `self.cls_result.metadata.get("query")` (same source as
  `build()`). If `query` is absent or `None`, `_ansi_highlight()` is a no-op and lines are plain.

`VirtualSearchList.__init__` signature changes to:

```python
def __init__(self, lines: list[tuple[str, str, str | None, int | None]], **kwargs) -> None:
    super().__init__(**kwargs)
    self._lines = lines               # single source of truth; never mutated after __init__
    self._cursor_idx: int = 0
    self._viewport_height: int = 10   # unit-test default; updated to self.size.height in on_mount
    self._hit_count: int = 0          # computed in on_mount; init to 0 for __new__-constructed tests
    self._strips: list[Strip] = []
    self._line_kinds: list[str] = []
```

`SearchRenderer.build_widget()` passes the new type (update the call site):

```python
lines = self._build_lines_list()   # list[tuple[str, str, str|None, int|None]]
return VirtualSearchList(lines=lines)   # keyword arg — was lines_text=
```

In `on_mount()` (sync), derive `_strips`, `_line_kinds`, `_hit_count`, and `_viewport_height`
atomically from `self._lines`, then initialize the footer:

```python
def on_mount(self) -> None:
    self._viewport_height = self.size.height
    self._strips = [
        Strip(list(Text.from_ansi(entry[0]).render(self.app.console)))
        for entry in self._lines
    ]
    self._line_kinds = [entry[1] for entry in self._lines]
    self._hit_count = sum(1 for k in self._line_kinds if k == "hit")
    self._update_footer()   # initialize footer text before first render
```

Because both `_strips` and `_line_kinds` are derived from `self._lines` in a single pass and
`self._lines` is never mutated afterward, they cannot diverge. `on_mount` fires once per widget
mount; `render_line(y)` subsequently re-reads the same immutable `_strips`. This is intentional —
the widget is constructed once with a fixed result set and never reloaded.

### Fix — `_ansi_highlight` helper

```python
def _ansi_highlight(text: str, query: str) -> str:
    """Bold-highlight all occurrences of query in text via ANSI escapes.

    Assumes input contains no prior ANSI escape sequences. If syntax
    highlighting is later added to search lines, replace with Rich
    Text.assemble() approach to avoid mangling existing escapes.
    """
    if not query or not query.strip():
        return text
    try:
        return re.sub(
            re.escape(query),
            lambda m: f"\x1b[1m{m.group(0)}\x1b[0m",
            text,
            flags=re.IGNORECASE,
        )
    except re.error:
        return text  # safe to swallow: re.escape() should never produce invalid regex;
                     # defensive fallback for any edge case in query content
```

Apply `_ansi_highlight` to the content part only (not the gutter prefix) when constructing the
`"hit"` / `"context"` formatted lines inside `_build_lines_list`.

### Tests (4)

- `test_ansi_highlight_inserts_escapes` — pure unit: `_ansi_highlight("foo bar foo", "foo")`
  contains exactly two `\x1b[1m` sequences.
- `test_ansi_highlight_case_insensitive` — pure unit: query `"FOO"` still matches `"foo"`.
- `test_ansi_highlight_invalid_regex_returns_raw` — pure unit: empty/whitespace query returns
  input unchanged; regex-metachar-only query (e.g. `".*"`) escapes safely via `re.escape` and
  applies bold to matches (no raise).
- `test_virtual_list_preserves_bold` — `@pytest.mark.asyncio`. Mount a `VirtualSearchList` with
  200 hit tuples containing `"foo"` in content and `query="foo"`. After mounting:
  ```python
  segs = widget._strips[4]._segments
  assert any(getattr(seg.style, "bold", False) for seg in segs)
  # _segments is an internal Textual Strip attribute.
  ```

---

## R-Sr4 — VirtualSearchList keyboard nav, Enter, scrollbar, footer

### Problem

`VirtualSearchList` (search.py:89–131) binds only `j`/`k`, no scrollbar, no hint, no Enter-to-open,
no "showing 1–N of M" footer.

### Fix — required imports

Add at the top of `search.py`:

```python
import os
import shlex
from hermes_cli.tui.io_boundary import safe_edit_cmd
from hermes_cli.tui.body_renderers._grammar import glyph
```

### Fix — widget structure

`VirtualSearchList` overrides `compose()` to yield its two docked child widgets:

```python
def compose(self) -> ComposeResult:
    yield _StickyGroupHeader(id="sticky-group-header")
    yield _SearchFooter(id="search-footer")
```

`_StickyGroupHeader` docks at top (`dock: top; height: 1; display: none`).
`_SearchFooter` docks at bottom (`dock: bottom; height: 1`).

Both are always in DOM (never dynamically mounted). `render_line()` draws the main content; docked
children float above/below it via Textual's dock layout. Set `can_focus=False` on both children
so they do not intercept scroll key events from VirtualSearchList. Verify in integration testing
that `j`/`k`/`pagedown` are not swallowed by the docked children.

`SearchRenderer.build_widget()` returns `VirtualSearchList(lines=lines)` directly — no Container
wrapper needed.

### Fix — bindings

Textual 8.x expands comma-separated keys automatically into separate Binding instances.
`"j,down"` becomes two bindings that both trigger `action_cursor_down`. Tests must verify
**both** halves of each pair independently.

```python
BINDINGS = [
    Binding("j,down",       "cursor_down",    "down",   show=False),
    Binding("k,up",         "cursor_up",      "up",     show=False),
    Binding("pagedown",     "page_down",       "pgdn",   show=False),
    Binding("pageup",       "page_up",         "pgup",   show=False),
    Binding("g,home",       "cursor_top",      "top",    show=False),
    Binding("shift+g,end",  "cursor_bottom",   "bottom", show=False),
    Binding("enter",        "open_selection",  "open",   show=False),
]
```

### Fix — cursor highlight

Cursor row renders with `Style(reverse=True)` in `render_line(y)`. Cross-theme safe; no alpha
blending or SkinColors extension required. Do NOT use `bgcolor + "25%"` — unsupported in Textual.

### Fix — page scroll

```python
def action_page_down(self) -> None:
    if not self._strips:
        return
    self._cursor_idx = min(self._cursor_idx + self._viewport_height - 1, len(self._strips) - 1)
    self._update_sticky()
    self._update_footer()
    self.refresh()
```

All six scroll actions (`cursor_down`, `cursor_up`, `page_down`, `page_up`, `cursor_top`,
`cursor_bottom`) follow the same pattern: mutate `_cursor_idx`, call `_update_sticky()`,
call `_update_footer()`, then `self.refresh()`. All clamp to `[0, len(_strips)-1]`. All are
no-ops when `not self._strips`.

`_viewport_height` is initialized to `10` in `__init__` (unit-test convenience default) and
updated to `self.size.height` in `on_mount()` — `size` is available at `on_mount` time.

### Fix — action_open_selection

```python
def action_open_selection(self) -> None:
    if not self._line_kinds or self._cursor_idx >= len(self._line_kinds):
        return
    if self._line_kinds[self._cursor_idx] not in {"hit", "context"}:
        return
    # _lines and _line_kinds are co-derived from self._lines in on_mount — always same length
    _, _kind, path, line_num = self._lines[self._cursor_idx]
    if path is None:
        return
    cmd_argv = shlex.split(os.environ.get("EDITOR", "vi"))
    # on_exit is zero-arg in safe_edit_cmd; lambda calls self.refresh() after editor closes
    safe_edit_cmd(self, cmd_argv, path, line=line_num, on_exit=lambda: self.refresh())
```

Note: `on_exit` receives **no arguments** in `safe_edit_cmd` — the lambda has no parameters.

### Fix — footer

```python
def _update_footer(self) -> None:
    total = len(self._strips)
    pos = self._cursor_idx + 1 if total > 0 else 0
    sep = glyph("·")   # ASCII "." when HERMES_NO_UNICODE=1, else "·"
    hint = f"[j/k scroll {sep} g/G top/bottom {sep} enter open]"
    text = f"{hint} {sep} {pos}/{total} lines {sep} {self._hit_count} hits"
    try:
        self.query_one(_SearchFooter).update(text)  # Static.update() from Textual 8.x
    except Exception:
        pass  # not yet mounted; _update_footer is called from on_mount where children
              # are guaranteed mounted, so this path only fires in unit-test __new__ objects
```

`glyph()` from `_grammar.py` returns ASCII substitutes when `HERMES_NO_UNICODE=1` or
`HERMES_ACCESSIBLE=1`. Footer accessibility is automatic.

### Fix — scrollbar (hermes.tcss)

Replace the `VirtualSearchList { height: auto; }` rule at **line 961 of `hermes_cli/tui/hermes.tcss`** with:

```css
VirtualSearchList {
    scrollbar-size-vertical: 1;
    scrollbar-color: $text-muted 30%;
    height: 1fr;
    overflow-y: auto;
}
```

Remove `height: auto` from `DEFAULT_CSS` (the tcss rule replaces it).

### Tests (10)

Pure-unit tests (6) use `Widget.__new__(VirtualSearchList)` and set `_strips`, `_line_kinds`,
`_lines`, `_cursor_idx`, `_viewport_height`, `_hit_count` directly. Async tests (4) mount in
a test app.

- `test_cursor_down_advances_idx` — pure unit: `action_cursor_down()` sets `_cursor_idx = 1`;
  also verify `"down"` key triggers the same action (both halves of comma pair).
- `test_cursor_wraps_at_end` — pure unit: set `_cursor_idx = len-1`; `action_cursor_down()`
  keeps idx at `len-1` (clamped, no wrap).
- `test_page_down_advances_by_height` — pure unit: `_strips = [None]*20`, `_cursor_idx = 0`,
  `_viewport_height = 5`; `action_page_down()` → `_cursor_idx == 4`.
- `test_home_end` — pure unit: `action_cursor_top()` → `_cursor_idx == 0`;
  `action_cursor_bottom()` → `_cursor_idx == len-1`.
- `test_enter_opens_editor` — `@pytest.mark.asyncio`. Mount widget in test app with hit row at
  index 0: `_lines[0] = ("...", "hit", "foo.py", 42)`. Patch
  `hermes_cli.tui.body_renderers.search.safe_edit_cmd`. Call `action_open_selection()`. Assert
  `safe_edit_cmd` called with `line=42`.
- `test_enter_no_op_on_group_header` — pure unit: `_line_kinds[0] = "header"`, `_cursor_idx = 0`;
  `action_open_selection()` returns without calling `safe_edit_cmd`.
- `test_footer_shows_cursor_of_total` — `@pytest.mark.asyncio`. Mount widget with 234 strips, set
  `_cursor_idx = 4`; call `_update_footer()`; assert `_SearchFooter.content` contains `"5/234 lines"`.
- `test_footer_accessibility_ascii` — `@pytest.mark.asyncio`. Mount widget; set
  `HERMES_NO_UNICODE=1` in env; call `_update_footer()`; assert footer text uses `.` not `·`.
- `test_scrollbar_size_css_rule` — pure unit: read `hermes_cli/tui/hermes.tcss`; assert file
  contains `"scrollbar-size-vertical: 1"` within a rule block starting with `"VirtualSearchList"`.
- `test_empty_result_footer_shows_zero` — `@pytest.mark.asyncio`. Mount widget with empty lines
  list; assert `_SearchFooter.content` contains `"0/0 lines"` and `"0 hits"`;
  `action_cursor_down()` is a no-op.

---

## R-Sr5 — Sticky group header past 100 hits

### Problem

`VirtualSearchList` renders flat strings; a 500-hit result across 30 files loses group boundaries as
the user scrolls.

### Fix

1. `_build_lines_list` returns `list[tuple[str, str, str | None, int | None]]` (per R-Sr3 fix).
   Group-header entries: kind `"header"`, slot 2 = path string, slot 3 = `None`.
   Group separator entries: kind `"rule"`, both metadata slots `None`.
   `"blank"` is only used for unconverted empty lines in raw input (prefer `"rule"` for all
   inter-group separators; `"blank"` is a fallback kind for unexpected empty lines).

2. Group separator: between groups emit `(build_rule().plain, "rule", None, None)` instead of a
   blank line — consistent with DiffRenderer. The `<=100` `build()` path replaces its bare `"\n"`
   separator with `result.append_text(build_rule()); result.append("\n")`.

3. `VirtualSearchList` composes `_StickyGroupHeader(id="sticky-group-header")` via `compose()`
   (always in DOM, hidden by default). No dynamic mounting in `on_mount`.

4. `_update_sticky()` is called by every scroll action after updating `_cursor_idx`:

   ```python
   def _update_sticky(self) -> None:
       try:
           sticky = self.query_one(_StickyGroupHeader)
       except Exception:
           return   # widget not yet mounted; safe to swallow — called from on_mount
       if not self._line_kinds:
           sticky.display = False
           return
       # Hide when the header row itself is the first visible row
       if self._line_kinds[self._cursor_idx] == "header":
           sticky.display = False
           return
       # Scan backward from cursor for the nearest header.
       # _line_kinds and _lines are co-derived in on_mount — always same length, always in sync.
       for i in range(self._cursor_idx, -1, -1):
           if self._line_kinds[i] == "header":
               sticky.update(self._lines[i][2] or "")  # slot 2 = path
               sticky.display = True
               return
       sticky.display = False
   ```

   Note: scans from `_cursor_idx`, not `_scroll_offset`.

5. `_StickyGroupHeader(Static)` and `_SearchFooter(Static)`:
   ```python
   class _StickyGroupHeader(Static, can_focus=False):
       DEFAULT_CSS = "_StickyGroupHeader { dock: top; height: 1; display: none; color: $text-muted; }"

   class _SearchFooter(Static, can_focus=False):
       DEFAULT_CSS = "_SearchFooter { dock: bottom; height: 1; }"
   ```

### Tests (8)

Pure-unit tests (4) use `Widget.__new__` + set `_lines`, `_line_kinds`, `_cursor_idx` directly.
Sticky-header tests (4) are `@pytest.mark.asyncio` because they call `_update_sticky()` which
uses `self.query_one(_StickyGroupHeader)`.

**SearchRenderer fixture** for pure-unit tests that call `_build_lines_list()` or `build()`:
construct via `SearchRenderer(mock_payload, mock_cls_result, app=None)`. `colors` is a lazy
property — when `app=None` it returns `SkinColors.default()` automatically; do not patch.
`mock_cls_result.metadata = {"query": "foo"}`.

**`build_rule` signature** (confirmed from `_grammar.py`):
`build_rule(label: str = "", *, colors: "SkinColors | None" = None) → Text`. Pass
`colors=renderer.colors` in tests that need to verify muted styling.

- `test_kinds_tagged_in_lines_list` — pure unit: call `_build_lines_list()` on a SearchRenderer
  fixture with 2-group input; assert the kinds list (slot 1 of each tuple) starts
  `["header", "hit", "hit", "rule", "header", "hit"]` (rule, not blank).
- `test_sticky_header_shows_current_group` — async: mount widget with 2-group lines; set
  `_cursor_idx` to second group's first hit row; call `_update_sticky()`; assert
  `sticky.content` equals second group's path string.
- `test_sticky_header_hidden_when_header_visible` — async: set `_cursor_idx` to a `"header"`
  kind row; `_update_sticky()`; assert `sticky.display == False`.
- `test_sticky_header_updates_on_scroll` — async: move cursor to group 3's body; call
  `_update_sticky()`; assert sticky content equals group 3's path.
- `test_group_rule_replaces_blank` — pure unit: 2-group `build()` output (<=100 path) contains
  `build_rule().plain` (`"──"`) between groups; verify by splitting plain text on `"\n"` and
  asserting a line equals `"──"`.
- `test_group_rule_dim_style` — pure unit: `rule = build_rule(colors=SkinColors.default())`;
  assert `rule._spans` contains a span with `style.color` that matches `SkinColors.default().muted`.
- `test_single_group_no_rule` — pure unit: 1-group `build()` output plain text has no `"──"`.
- `test_single_group_sticky_hidden` — async: mount 1-group widget; set `_cursor_idx = 3` (past
  first hit, no second header exists); `_update_sticky()`; assert `sticky.display == False`.

---

## Implementation order

1. **R-Sr1** first — parse-layer change; strictly additive `is_hit` field. Everything after depends on it.
2. **R-Sr2** — header format; prepend `"  "` and call `build_path_header`.
3. **R-Sr3** — `_build_lines_list` return type changed to 4-tuple; `_ansi_highlight` helper added;
   `VirtualSearchList.__init__` signature updated; `on_mount` derives `_strips`, `_line_kinds`,
   `_hit_count`, `_viewport_height` atomically, then calls `_update_footer()`. Update
   `SearchRenderer.build_widget()` call site from `lines_text=` to `lines=`.
4. **R-Sr5** — sticky header (via `compose()`, no dynamic mounting) and group separator using
   `build_rule()` (confirm `render-visual-grammar-spec` is merged before this step).
5. **R-Sr4** last — bindings, cursor highlight, `action_open_selection`, footer, scrollbar CSS,
   `compose()` yielding `_StickyGroupHeader` and `_SearchFooter`. Define `_StickyGroupHeader` and
   `_SearchFooter` class bodies before writing their tests to avoid import errors.

---

## Test file layout

```python
# tests/tui/test_render_search_overhaul.py
# Imports:
#   from hermes_cli.tui.body_renderers.search import (
#       SearchRenderer, VirtualSearchList, _ansi_highlight,
#       _StickyGroupHeader, _SearchFooter, _parse_search_output,
#   )
# Test classes use no base class (plain pytest convention).

class TestContextVsHit: ...          # 5  (R-Sr1) — pure unit
class TestPathHeader: ...            # 3  (R-Sr2) — pure unit
class TestQueryHighlight: ...        # 4  (R-Sr3) — 3 pure + 1 async
class TestVirtualListNav: ...        # 10 (R-Sr4) — 6 pure + 4 async
class TestStickyGroupHeader: ...     # 8  (R-Sr5) — 4 pure + 4 async
# Total: 30 tests (21 pure unit, 9 async mounted)
```
