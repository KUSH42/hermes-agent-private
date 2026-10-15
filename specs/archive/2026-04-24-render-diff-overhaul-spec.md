# DiffRenderer — Overhaul

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** R-D1, R-D2, R-D3, R-D4, R-D5
**Test file:** `tests/tui/test_render_diff_overhaul.py`
**Estimated tests:** 26
**Depends on:** `render-visual-grammar-spec` (uses `_grammar.build_path_header`, `build_gutter_line_num`, `build_rule`, `SkinColors`).

---

## Summary

Rework `body_renderers/diff.py`:

- Kill auto-collapse OR ship an expand affordance (we ship the affordance).
- Replace hardcoded `#1a3a1a` / `#3a1a1a` backgrounds with skin-derived low-saturation tints from
  `SkinColors.diff_add_bg` / `diff_del_bg` (defaults declared in the grammar spec).
- Rewrite `_word_diff` to preserve whitespace and punctuation (no lossy `.split()/join(" ")`).
- Add per-file header with `+A -B` summary derived from the diff.
- Fixed 2-char gutter (`"+ "`, `"- "`, `"  "` for context), separate from copyable content.

---

## R-D1 — Expand affordance for collapsed hunks

### Problem

`diff.py:69`: `auto_collapse = total_lines > 40 or hunk_count > 3`. Collapsed hunks are tracked in
`self._collapsed_hunks` but the only visual output is `── hunk {line} ──` (line 97) with the body
skipped (lines 100–105). No way to expand.

### Fix

Replace the auto-collapse branch with a clickable `_HunkHeader(Vertical, can_focus=True)` widget
rendered per-hunk when `auto_collapse` is True **and the threshold is exceeded**. `build_widget()`
returns a `_DiffContainer(Vertical)` (not a plain `Vertical`) so it can handle hunk-expand messages.
`build()` remains for the Text-only path (no DOM, no widgets).

**Required imports for `diff.py`** (add at module top if not already present):
```python
from textual.message import Message
from textual import on
from hermes_cli.tui.body_renderers._grammar import diff_gutter, glyph, SkinColors, build_path_header
from rich.text import Text
from rich.style import Style
```

**`_HunkHeader` structure:**

`_HunkHeader` is a `Vertical` with two children created in `compose()`:
- `_summary: Static` — always visible; shows the collapsed one-line description with a `▸` prefix.
- `_body: Static` — hidden by default (`display: none`); content is the pre-built `Text` passed at
  construction time. The first line of this content is a `▾ hunk header` repeat for visual anchor.

Toggle logic: `self._body.display = not self._body.display`. When expanding, update `_summary` via
`self._summary.update(...)` replacing `"▸"` with `"▾"`. When collapsing, restore `"▸"`. No DOM
manipulation — only `Static.update()` and `display` property changes.

Expanded body content is built at `build_widget()` call time using `diff_gutter()` from R-D5 (same
format as the inline hunk path). The pre-built `Text` is passed to `_HunkHeader.__init__` as
`body_text: Text`. This ensures skin colours are resolved at the same time as the rest of the diff.

**`_HunkHeader` constructor signature:**

Parameters:
- `hunk_idx` — 0-based index of this hunk within the file (hunk 0 is always inline; this widget is only created for `hunk_idx >= 1`).
- `hunk_header` — the `@@` line text (e.g. `"@@ -1,3 +1,4 @@"`), used in the summary display.
- `raw_hunk` — full hunk text (hunk_header line + body lines, joined by `"\n"`), used for clipboard copy.
- `body_text` — pre-built `Text` (gutter + content per body line, built by `build_widget()`).
- `body_line_count` — number of body lines (excluding the `@@` header), used in the summary display.

```python
class _HunkHeader(Vertical, can_focus=True):
    def __init__(
        self,
        hunk_idx: int,
        hunk_header: str,
        raw_hunk: str,
        body_text: Text,  # rich.text.Text; unconditionally imported at module top
        body_line_count: int,
    ):
        super().__init__()
        self._hunk_idx = hunk_idx
        self._hunk_header = hunk_header
        self._raw_hunk = raw_hunk
        self._body_text = body_text
        self._expanded = False
        # _summary_base is the fixed suffix; prefix (▸/▾) is prepended on each update.
        self._summary_base = (
            f"  {hunk_header}  {glyph('·')}  +{body_line_count} lines"
            f"  (c to copy {glyph('·')} space to expand)"
        )
```

`_summary` and `_body` **must be assigned as instance attributes in `__init__`**, not just yielded
from `compose()`. This makes them accessible on a directly-constructed widget before it is mounted
(required by tests that call `action_toggle_expand()` without a pilot context). Then `compose()`
yields them so Textual mounts them into the DOM:

```python
def __init__(self, hunk_idx, hunk_header, raw_hunk, body_text, body_line_count):
    super().__init__()
    ...  # (store _hunk_idx, _hunk_header, _raw_hunk, _body_text, _expanded, _summary_base)
    self._summary = Static(f"▸{self._summary_base}")
    self._body = Static(self._body_text, classes="_body")
    self._body.display = False  # reactive value set before mount; DEFAULT_CSS also hides it

def compose(self):
    yield self._summary
    yield self._body
```

`display: none` for `_body` uses **both** mechanisms (belt-and-suspenders):

1. `self._body.display = False` in `__init__` immediately after `Static()` construction. In Textual
   8.x, `Widget.display` is a reactive backed by stored state — setting it before mounting stores
   the `False` value, which is applied when the widget mounts. This makes `widget._body.display`
   return `False` on a directly-constructed (unmounted) widget, which the toggle test relies on.

2. `_HunkHeader > ._body { display: none; }` in `DEFAULT_CSS` as an additional CSS guarantee for
   when the reactive initial value might be overridden by stylesheet cascade. The CSS rule is
   belt-and-suspenders — the reactive value takes effect first.

`_HunkHeader.DEFAULT_CSS` must include:
```css
_HunkHeader > ._body {
    display: none;
}
```
This is in addition to the external TCSS block below.

**Key bindings and actions:**
```python
BINDINGS = [
    Binding("space", "toggle_expand", show=False),
    Binding("enter", "toggle_expand", show=False),
    Binding("c", "copy_hunk", show=False),
]

def action_toggle_expand(self) -> None:
    self._expanded = not self._expanded
    self._body.display = self._expanded
    prefix = "▾" if self._expanded else "▸"
    self._summary.update(f"{prefix}{self._summary_base}")  # never reads .content/.renderable
    if self._expanded:
        self.post_message(self.DiffHunkExpanded(self._hunk_idx))

def action_copy_hunk(self) -> None:
    self.app._svc_theme.copy_text_with_hint(self._raw_hunk)
```

**`DiffHunkExpanded` message** (inner class of `_HunkHeader`):

`Widget.Message` does not exist in Textual 8.x. Use `Message` from `textual.message` (already in
the required imports block above):
```python
class DiffHunkExpanded(Message):
    def __init__(self, hunk_idx: int):
        super().__init__()
        self.hunk_idx = hunk_idx
```

**`_DiffContainer(Vertical)` — returned by `build_widget()`:**

Use the `@on` decorator to avoid relying on Textual's auto-handler naming (which is unreliable for
classes with a leading `_`):
```python
class _DiffContainer(Vertical):
    @on(_HunkHeader.DiffHunkExpanded)  # 'on' from textual — already imported at module top
    def _handle_hunk_expanded(self, event: "_HunkHeader.DiffHunkExpanded") -> None:
        self.scroll_visible(event.control, animate=True)
```
`event.control` is the `_HunkHeader` that posted the message. In Textual 8.2.3, `Message.control`
is the public property for the posting widget (replaces older `Message.sender`/`Message.widget`
names from earlier versions).

**Class definition ordering:** `_DiffContainer` references `_HunkHeader.DiffHunkExpanded` at class body evaluation time (inside the `@on(...)` decorator). Therefore `_HunkHeader` **must be defined before `_DiffContainer`** in `diff.py`. The order is:
1. `_HunkHeader(Vertical, can_focus=True)` — with its `DiffHunkExpanded` inner class.
2. `_DiffContainer(Vertical)` — which references `_HunkHeader.DiffHunkExpanded` in the `@on` decorator.

**`_load_config()`** in `DiffRenderer.__init__`:
```python
try:
    from hermes_cli.config import read_raw_config
    _cfg = read_raw_config()
except Exception:
    _cfg = {}
self._cfg_auto_collapse: bool = bool(
    _cfg.get("tui", {}).get("diff", {}).get("auto_collapse", True)
)
```
If `hermes_cli.config.read_raw_config` is not the correct import, use the same function as other
`BodyRenderer` subclasses in `body_renderers/`. When `_cfg_auto_collapse` is `False`, skip the
collapse path entirely (all hunks inline).

**CSS for `_HunkHeader`:**

Textual TCSS type selectors use the Python class name as written (including leading `_`); CSS3
identifiers may begin with `_` and Textual's TCSS parser accepts them. These rules may live in
`hermes.tcss` (external) or in `_HunkHeader.DEFAULT_CSS`:

```css
_HunkHeader {
    height: auto;
}
_HunkHeader > ._body {
    display: none;
    height: auto;
}
_HunkHeader > ._summary {
    height: 1;
}
_HunkHeader:focus ._summary {
    background: $primary 15%;
}
```

Note: `._body { display: none }` here is the DEFAULT_CSS rule establishing the initial hidden
state via CSS cascade. The reactive `self._body.display = False` set in `__init__` takes effect
first; this CSS rule is belt-and-suspenders for any cascade override.

**`DiffRenderer.__init__` signature** must accept `**kwargs` and forward to `super()` so the `app`
parameter is available for colour resolution and config loading:
```python
def __init__(self, payload, cls_result, *, app=None, **kwargs):
    super().__init__(payload, cls_result, app=app)
    # self._app is now set by BodyRenderer.__init__; read it for config
    try:
        from hermes_cli.config import read_raw_config
        _cfg = read_raw_config()
    except Exception:
        _cfg = {}
    self._cfg_auto_collapse: bool = bool(
        _cfg.get("tui", {}).get("diff", {}).get("auto_collapse", True)
    )
```

**`build_widget()` pseudocode** (replaces the existing `build_widget` from `BodyRenderer`):

**Children delivery:** `_DiffContainer` inherits `Vertical.__init__(*children)` which forwards to
`Widget.__init__(*children)`. Collect all child widgets into a `list[Widget]` during the rendering
pass, then construct `_DiffContainer(*children)` at the end. Do NOT use `container._nodes.append()`
— that bypasses Textual's DOM wiring and produces an empty container at runtime.
In Textual 8.2.3, `Widget.__init__(*children)` (and by extension `Vertical.__init__(*children)`)
accepts positional child widgets and mounts them during `compose()`. This is a stable public API —
verified against `textual==0.82.x` (`feat/textual-migration` branch pinned version).

```python
def build_widget(self) -> Widget:
    lines = self.payload.body.splitlines()          # buffer all lines (two-pass)
    file_stats = _parse_file_stats(lines)           # first pass: per-file counts
    colors = SkinColors.from_app(self._app) if self._app else SkinColors.default()

    # Threshold: collapse is active only when the diff is large enough to warrant it.
    # Mirrors the existing build() logic: total_lines > 40 OR hunk_count > 3.
    total_lines = len(lines)
    hunk_count = sum(1 for l in lines if l.startswith("@@"))
    _auto_collapse = (total_lines > 40 or hunk_count > 3) and self._cfg_auto_collapse

    # Path-keyed dict avoids iterator misalignment on malformed diffs.
    # _parse_file_stats only emits entries for valid ---/+++ pairs, so consuming
    # from an iterator every time '---' is seen would desync on bare '---' lines.
    stat_map: dict[str, tuple[int, int]] = {
        path: (added, removed) for path, added, removed in file_stats
    }
    children: list[Widget] = []
    hunk_idx = 0        # resets per confirmed ---/+++ file pair
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("--- "):  # 4 chars: avoids matching content lines that begin with '---'
            # Peek ahead: only emit header AND reset hunk_idx when next line is '+++'
            if i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
                path = lines[i + 1][4:].removeprefix("b/")   # strip leading 'b/'
                added, removed = stat_map.get(path, (0, 0))
                stat_text = _build_stat_text(added, removed, colors)  # see R-D4
                children.append(
                    Static(build_path_header(path, right_meta=stat_text, colors=colors))
                )
                hunk_idx = 0  # reset only on confirmed file boundary
            i += 1; continue
        if line.startswith("+++ "):  # 4 chars: matches file header only
            i += 1; continue
        if line.startswith("@@"):
            next_boundary = _next_hunk_boundary(lines, i)
            body_line_count = next_boundary - i - 1
            raw_hunk = "\n".join(lines[i:next_boundary])
            body_text = _build_body_text(lines[i+1:next_boundary], colors)
            if hunk_idx == 0 or not _auto_collapse:
                # Render inline: emit @@ header line first, then body lines
                children.append(Static(_render_line(line, colors)))  # @@ line itself
                for body_line in lines[i+1:next_boundary]:
                    children.append(Static(_render_line(body_line, colors)))
            else:
                children.append(
                    _HunkHeader(hunk_idx, line, raw_hunk, body_text, body_line_count)
                )
            # Shared post-hunk: advance index and counter regardless of inline vs. collapsed
            hunk_idx += 1
            i = next_boundary
            continue
        # Regular diff content line (fallback, shouldn't occur outside hunk blocks)
        i += 1
    return _DiffContainer(*children)
```

**Helper pseudocode** (private module-level functions in `diff.py`):

```python
def _next_hunk_boundary(lines: list[str], hunk_start: int) -> int:
    """Return index of the next @@ or '--- ' (file header) line after hunk_start, or len(lines)."""
    return next(
        (i for i in range(hunk_start + 1, len(lines))
         if lines[i].startswith("@@") or lines[i].startswith("--- ")),
        len(lines)
    )

def _render_line(diff_line: str, colors: SkinColors) -> Text:
    """Build a single-line Text for inline rendering: gutter + content."""
    sign = diff_line[0] if diff_line and diff_line[0] in "+-" else " "
    content = diff_line[1:] if diff_line and diff_line[0] in "+- " else diff_line
    t = diff_gutter(sign, colors=colors)
    t.append(content)
    return t

def _build_body_text(body_lines: list[str], colors: SkinColors) -> Text:
    """Build a multi-line Text (newline-separated) for a _HunkHeader body."""
    parts: list[Text] = []
    for line in body_lines:
        parts.append(_render_line(line, colors))
    result = Text()
    for idx, part in enumerate(parts):
        result.append_text(part)
        if idx < len(parts) - 1:
            result.append("\n")
    return result

def _build_stat_text(added: int, removed: int, colors: SkinColors) -> Text:
    """Build a '+A -B' Text with success/error colours for use as right_meta."""
    t = Text()
    t.append(f"+{added}", style=Style(color=colors.success))
    t.append(" ")
    t.append(f"-{removed}", style=Style(color=colors.error))
    return t
```

**`build_widget()` output layout** (when threshold exceeded and `_cfg_auto_collapse=True`):
- A per-file header `Static` (from R-D4).
- Hunk 0: rendered inline as a block of `Static` lines (never collapsed).
- Hunks 1..N: each becomes a `_HunkHeader(hunk_idx, hunk_header_line, raw_hunk, body_text, body_line_count)`.

**Counting body lines for the `build()` hint text:** `N` in `"+N lines"` is the number of content
lines in this specific hunk — everything between its `@@` header and the next `@@` header (or end
of the file-diff). Excludes the `@@` header line itself. Inclusive of `+`, `-`, and context (` `)
lines. Use `_next_hunk_boundary(lines, i)` (defined above) where `i` is the index of this hunk's
`@@` line:
```python
# i = index of this hunk's @@ line in the buffered lines list
next_boundary = _next_hunk_boundary(lines, i)  # helper defined above
body_line_count = next_boundary - i - 1  # -1 excludes the @@ header itself
```

**`build()` vs `build_widget()` invocation:** `BodyRenderer.build_widget()` is the primary entry point called by `ToolRenderingService` to mount diff output as DOM widgets. When `build_widget()` is overridden, `BodyRenderer`'s base `build_widget()` is **not** called, and `build()` is **not** called by the framework. `build()` on `DiffRenderer` serves only as the Text-only path (used by `can_render()` preview and any legacy callers that call `build()` directly). The auto-collapse threshold guard and `_HunkHeader` widgets live exclusively in `build_widget()`. Focus all implementation effort on `build_widget()`.

**`build()` (Text-only path)** — collapsed hunks render as:
```
  ── hunk @@ -1,3 +1,4 @@ · +N lines (c to copy · space to expand) ──
```
The leading `"  "` is the context gutter (see R-D5; non-copyable). `·` uses `glyph("·")` from
`_grammar.py` so it degrades to `"-"` in accessibility mode. `N` is the body-line count as above.

### Behavior table

Threshold logic: collapse triggers when `total_lines > 40 OR hunk_count > 3`. No-collapse requires
BOTH `total_lines <= 40` AND `hunk_count <= 3` (De Morgan dual).

In `build_widget()`, the local `_auto_collapse` flag combines both conditions:
```python
_auto_collapse = (total_lines > 40 or hunk_count > 3) and self._cfg_auto_collapse
```
Hunks 1..N are collapsed only when `_auto_collapse` is True.

| Condition | auto_collapse config | `_auto_collapse` | Output |
|---|---|---|---|
| `lines<=40 AND hunks<=3` | any | `False` | All hunks inline, no `_HunkHeader` widgets |
| `lines>40 OR hunks>3` | `true` (default) | `True` | Hunk 0 inline; hunks 1..N become `_HunkHeader` widgets |
| `lines>40 OR hunks>3` | `false` | `False` | All hunks inline (config override, zero `_HunkHeader` widgets) |
| `_HunkHeader` + space/enter (collapsed) | — | `_body.display = True`; `_summary` prefix → `"▾"`; `DiffHunkExpanded` posted; container scrolls to widget |
| `_HunkHeader` + space/enter (expanded) | — | `_body.display = False`; `_summary` prefix → `"▸"`; no message posted |
| `_HunkHeader` + c | — | `_raw_hunk` copied to clipboard via `copy_text_with_hint`; flash hint `"✓ copied"` |

Expanded/collapsed state is **ephemeral** — it resets if the parent widget is remounted.

### Tests (9)

- `test_no_collapse_under_thresholds` — 20-line, 2-hunk diff → zero `_HunkHeader` widgets in `_DiffContainer`.
- `test_collapse_over_hunk_threshold` — 4 hunks, 30 lines → 3 `_HunkHeader` widgets (hunks 1–3); hunk 0 is inline `Static`. (30 lines does not exceed the 40-line threshold; collapse triggers via `hunk_count > 3`.)
- `test_collapse_text_path_has_expand_hint` — collapsed hunk's `build()` Text output contains `"space to expand"` and `"+7 lines"` when the hunk body has 7 lines.
- `test_hunk_header_toggle_expand_and_collapse` — construct a `_HunkHeader` directly (no async pilot needed; `_summary` and `_body` are accessible as instance attributes set in `__init__`); assert `widget._expanded == False` and `widget._body.display == False` initially; call `widget.action_toggle_expand()` → assert `widget._expanded == True`, `widget._body.display == True`, and `str(widget._summary.renderable)` contains `"▾"`; call `action_toggle_expand()` again → assert `widget._expanded == False`, `widget._body.display == False`, and `str(widget._summary.renderable)` contains `"▸"`. Additionally, verify that `DiffHunkExpanded` is posted only on the first call (expansion): patch `widget.post_message` with `Mock(wraps=widget.post_message)` before the first toggle, assert `call_count >= 1` after expansion, then after the collapse call assert that no additional `DiffHunkExpanded` was posted (call count unchanged). Note: `str(widget._summary.renderable)` returns the plain-text representation of the stored `RenderableType` (a `Text` object), which includes the glyph prefix.
- `test_hunk_header_copy` — construct `_HunkHeader` directly; create `mock_app = MagicMock()` and set `mock_app._svc_theme.copy_text_with_hint = MagicMock()`; patch the `app` property on the instance's class via `unittest.mock.patch.object(type(widget), "app", new_callable=unittest.mock.PropertyMock, return_value=mock_app)`; call `widget.action_copy_hunk()` inside the `with` block; assert `mock_app._svc_theme.copy_text_with_hint` was called with the exact `_raw_hunk` string. (Do NOT use `widget._app = mock_app` — `Widget.app` in Textual 8.x walks the DOM tree and `_app` is not a guaranteed backing attribute.)
- `test_config_disables_collapse` — set `_cfg_auto_collapse = False` on renderer; 10-hunk diff produces zero `_HunkHeader` widgets.
- `test_hunk_count_reported_in_header_line_count` — construct a hunk with 7 body lines (one `@@` header + 7 content lines); collapsed `build()` Text contains `"+7 lines"`.
- `test_expanded_body_uses_diff_gutter` — inspect `body_text` passed to `_HunkHeader`; call `body_text.plain.splitlines()` and verify each resulting line starts with exactly `"+ "`, `"- "`, or `"  "` (sign + space, 2 chars).
- `test_config_import_works` — `from hermes_cli.config import read_raw_config` does not raise; validates the import path used in `_load_config()`.

---

## R-D2 — Skin-derived backgrounds

### Problem

`diff.py:125` / `diff.py:135` / `diff.py:144` use hardcoded `"on #1a3a1a"` / `"on #3a1a1a"`. Light
themes get near-invisible dark patches; transparent terminals get punched.

### Fix

Resolve `self.colors = SkinColors.from_app(self._app) if self._app else SkinColors.default()` at
`build()` entry; use `Style(bgcolor=self.colors.diff_add_bg)` and `Style(bgcolor=self.colors.diff_del_bg)`.
Delete the two hex string literals from diff.py.

`SkinColors.default().diff_add_bg = "#0e2a16"` (low-sat green) and `diff_del_bg = "#2a0e0e"` (low-sat
red) — declared in grammar spec; skin YAMLs get entries for these in all 4 bundled skins with
palette-matched tints. Light-skin values (`#d4f4df` / `#fad9d9`) are set via skin YAML only; they are
not in `SkinColors.default()` (which is the dark-terminal fallback used when `app=None`).

### Tests (3)

- `test_add_line_uses_skin_add_bg` — construct renderer with a mock `app` whose `get_css_variables()`
  returns `{"diff-add-bg": "#abcdef"}`; call `build()`; assert at least one Rich span on an added
  line has `bgcolor=Color.parse("#abcdef")`. (Mock `app` is required to override the dark default.)
- `test_del_line_uses_skin_del_bg` — same pattern for del lines with `{"diff-del-bg": "#fedcba"}`.
- `test_no_hex_literals_in_diff_py` — parses `body_renderers/diff.py` via `ast.parse(source)` and
  walks all nodes. (1) For `ast.Constant` nodes where the value is a `str`, assert it does not match `re.fullmatch(r'#[0-9a-fA-F]{6}', s)`. (2) For `ast.Constant` nodes where the value is an `int`, assert it is not equal to any banned hex integer — specifically `0x1a3a1a` (1719578) and `0x3a1a1a` (3808794), the original hardcoded background colours. Hex integer literals (`0x1a3a1a`) are `ast.Constant` nodes with an integer value, not `ast.Attribute` or `ast.Name` nodes. Using AST avoids the fragility of regex-based comment stripping (which breaks on hex strings inside comments or adjacent to quote chars).

---

## R-D3 — Word-diff preserves whitespace and punctuation

### Problem

`diff.py:17-40` `_word_diff` does `removed.split()` / `added.split()` then `" ".join(...)`. This
collapses runs of whitespace, drops tabs, and destroys punctuation grouping. Users copying a
word-diff'd line get a string that doesn't match the source.

### Fix

Tokenise on `\b` boundaries preserving whitespace runs. `\s+` in `_TOK` matches **any contiguous
run of whitespace characters** (spaces, tabs, newlines) as a single token, so mixed-whitespace strings
like `"  \t  "` become one token and survive the round-trip unchanged. Replacement (all imports at
module level, not inside the function):

```python
import difflib  # already in diff.py; confirm or add
import re as _re
# Text is already imported at module top (see required imports in R-D1)

_TOK = _re.compile(r"\s+|\w+|[^\w\s]")

def _tokenise(s: str) -> list[str]:
    return _TOK.findall(s)

def _word_diff(removed: str, added: str) -> tuple[Text, Text]:
    rem_tok = _tokenise(removed)
    add_tok = _tokenise(added)
    sm = difflib.SequenceMatcher(None, rem_tok, add_tok, autojunk=False)
    rem_t, add_t = Text(), Text()
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        rem_chunk = "".join(rem_tok[i1:i2])
        add_chunk = "".join(add_tok[j1:j2])
        if tag == "equal":
            rem_t.append(rem_chunk); add_t.append(add_chunk)
        elif tag == "replace":
            rem_t.append(rem_chunk, style="bold underline")
            add_t.append(add_chunk, style="bold underline")
        elif tag == "delete":
            rem_t.append(rem_chunk, style="bold underline")
        elif tag == "insert":
            add_t.append(add_chunk, style="bold underline")
    return rem_t, add_t
```

No space-rejoining. `rem_t.plain == removed` always holds because every character of `removed` ends
up in exactly one token via `_tokenise`.

### Behavior table

| Removed | Added | Expected |
|---|---|---|
| `"foo  bar"` (two spaces) | `"foo bar"` (one space) | `rem_t.plain == "foo  bar"` (two spaces preserved) |
| `"a\tb"` (tab) | `"a b"` | `rem_t.plain == "a\tb"` |
| `"x.y"` | `"x_y"` | `rem_t.plain == "x.y"`, `add_t.plain == "x_y"` |
| `"  \t  "` (mixed ws) | `"   "` (3 spaces) | `rem_t.plain == "  \t  "` (whole run is one token) |

### Tests (5)

- `test_word_diff_preserves_whitespace_runs` — input `("foo  bar", "foo bar")`; `rem_t.plain == "foo  bar"`.
- `test_word_diff_preserves_tabs` — input `("a\tb", "a b")`; `rem_t.plain == "a\tb"`.
- `test_word_diff_preserves_punctuation` — `("x.y", "x_y")` → `rem_t.plain == "x.y"`, `add_t.plain == "x_y"`.
- `test_word_diff_equal_chunks_plain_style` — input `("foo bar", "foo baz")`; `"foo "` is equal (offset 0–4 in `rem_t.plain`), `"bar"` is removed (offset 4–7). Assert: (1) `rem_t.plain == "foo bar"`. (2) For the equal region, no span in `rem_t._spans` has both `start < 4` AND `end > 0` AND a non-default style (i.e., no span has `start=0`, `end=4`, and any style — if Rich omits zero-span entries for default appends, there are simply no such spans; if it includes them, their style must equal `Style()`). In practice, check that `rem_t._spans` contains at least one span where `span.start == 4` and `span.end == 7` and `span.style == Style(bold=True, underline=True)`, and that `rem_t.plain[0:4] == "foo "` (the equal prefix exists).
- `test_word_diff_roundtrip_copy` — fixed-seed corpus: call `random.seed(42)` at the **start of the test function** (not at module level — module-level seeding creates cross-test ordering dependency); generate 50 `(removed, added)` pairs using `"".join(random.choices([c for c in string.printable if c not in "\x0b\x0c\r"], k=random.randint(5, 40)))` for each string; assert `rem_t.plain == removed` and `add_t.plain == added` for every pair.

---

## R-D4 — Per-file header with `+A -B` summary

### Problem

`diff.py:80-85` — `--- path` renders bold, `+++ path` is skipped entirely; no `+N -M` line summary.
Users count `+`/`-` visually to gauge change size.

### Fix

**Two-pass architecture:** `build()` first buffers all payload lines into a `list[str]`, calls
`_parse_file_stats(lines)` to compute per-file counts, then iterates for rendering.

```python
def _parse_file_stats(lines: list[str]) -> list[tuple[str, int, int]]:
    """Return [(path, added_count, removed_count), ...] for each file pair.

    Rules:
    - A file pair is a '--- ' line (4 chars: 3 dashes + space) on line N, with a '+++ ' line
      on line N+1 (the very next line; no blank lines or other lines between them).
      If line N+1 is not '+++ ', the '--- ' is skipped (resets accumulator only).
      Using '--- ' (4 chars) avoids false matches on diff content lines that begin with '---'.
    - added_count: lines starting with '+' that are NOT '+++ '. (Content '+' lines.)
    - removed_count: lines starting with '-' that are NOT '--- '. (Content '-' lines.)
    - Lines starting with '@@' (hunk headers) are NOT counted in either.
    - Path comes from the '+++ ' line only, with leading 'b/' stripped.
      There is no '--- '-line fallback; if '+++ ' is absent, no entry is output.
    - Malformed input: silently produces no entry for that partial pair; never raises.
    - Each '--- ' line commits the previous file (if any) and resets the accumulator,
      but only starts a new file entry when the very next line is '+++ '.
    """
    results: list[tuple[str, int, int]] = []
    current_path: str | None = None
    added = removed = 0
    for idx, line in enumerate(lines):
        if line.startswith("--- "):  # 4 chars — file header only, not content lines
            # Commit any in-progress file (if valid path was set)
            if current_path is not None:
                results.append((current_path, added, removed))
            current_path = None
            added = removed = 0
            # Start new file only if next line is '+++ '
            if idx + 1 < len(lines) and lines[idx + 1].startswith("+++ "):
                current_path = lines[idx + 1][4:].removeprefix("b/")
        elif line.startswith("+++ "):
            pass  # already handled above
        elif line.startswith("@@"):
            pass  # hunk headers not counted
        elif current_path is not None:
            # Only reached for lines that don't start with '--- ', '+++ ', or '@@'
            if line.startswith("+"):
                added += 1
            elif line.startswith("-"):
                removed += 1
    # Flush last file
    if current_path is not None:
        results.append((current_path, added, removed))
    return results
```

Then emit per-file via `build_path_header` from the grammar:

```
▸ path/to/file.py  · +A -B
```

`right_meta` is a pre-built `rich.text.Text` object so that `+A` and `-B` carry independent colors:
```python
stat_text = Text()
stat_text.append(f"+{added}", style=Style(color=colors.success))
stat_text.append(" ")
stat_text.append(f"-{removed}", style=Style(color=colors.error))
build_path_header(path, right_meta=stat_text, colors=colors)
```

`build_path_header` in `_grammar.py` must update its signature to widen `right_meta` from `str` to
`str | Text`. The grammar spec already declares `right_meta` and `colors` as keyword-only parameters
(after `*`), so this change is backward-compatible — no positional callers can exist. The updated
signature:
```python
def build_path_header(
    path: str,
    *,
    right_meta: "str | Text" = "",
    colors: "SkinColors | None" = None,
) -> "Text":
```
If `colors` is `None`, fall back to `SkinColors.default()` inside the function body. (`Text` and `SkinColors` are unconditionally imported in `_grammar.py` — use bare names, not string annotations, after confirming the imports are at module top.)

Then extend the body to dispatch on the type of `right_meta`:
```python
# In build_path_header (body_renderers/_grammar.py):
if right_meta:
    t.append(f"  {glyph('·')} ", style=Style(color=muted))
    if isinstance(right_meta, str):
        t.append(right_meta, style=Style(color=muted))  # existing behaviour
    else:
        t.append_text(right_meta)  # Text: preserve internal span colours
```
`t.append_text(right_meta)` copies all spans from `right_meta` with their original styles intact,
so the `+A` (success) and `-B` (error) colours survive. This is the only change to `_grammar.py`
from this spec; note it explicitly in the PR.

### Tests (4)

- `test_file_header_has_plus_minus_counts` — 3 added content lines (`+foo`), 2 deleted content lines
  (`-bar`), plus `+++`/`---` headers and `@@` hunk header → header `Text.plain` contains `"+3"` and
  `"-2"` (markers and hunk lines excluded).
- `test_file_header_uses_success_error_colors` — the `"+3"` span in the header has `Style(color=colors.success)` and `"-2"` has `Style(color=colors.error)`.
- `test_file_header_accent_glyph` — leading `"▸"` span has `Style(color=colors.accent)`.
- `test_multiple_files_each_get_header` — diff with 3 `---`/`+++` file-pairs produces 3 path header
  lines with correct per-file counts (each file's counts are independent).

---

## R-D5 — Fixed 2-char gutter separated from content

### Problem

Current: `result.append("+", style="green")` then `result.append(content, style=...)`. Gutter and
content are mixed — copying selects the `+`; lines wrap at different effective indents; context lines
have no leading character.

### Fix

Always emit a 2-column fixed gutter: `"+ "`, `"- "`, `"  "` (context). The gutter occupies its own
`Style(meta={"copyable": False})` span at the start of each line's `Text`. The content spans are
appended **after** the gutter in the same `Text` object; they carry no `meta` flag and are always
copyable.

Wrapped continuation lines do **not** get a repeated gutter — the gutter appears only on the first
visual line of each diff line (standard terminal diff behaviour).

**`diff_gutter` helper** (added to `body_renderers/_grammar.py`):
```python
def diff_gutter(sign: str, *, colors: SkinColors) -> Text:
    """sign: '+', '-', or ' '. Returns a 2-col non-copyable Text span.

    `colors` is always a SkinColors instance at the call site — `BodyRenderer.colors`
    guarantees it via SkinColors.default() when app=None. Never pass None.
    """
    if sign not in ("+", "-", " "):
        raise ValueError(f"diff_gutter: sign must be '+', '-', or ' ', got {sign!r}")
    color = {"+": colors.success, "-": colors.error, " ": colors.muted}[sign]
    t = Text()
    t.append(sign + " ", style=Style(color=color, meta={"copyable": False}))
    return t
```

Call sites: `diff_line = diff_gutter(sign, colors=colors); diff_line.append_text(content_text)`.
The combined `Text` has two span regions: the 2-char gutter (non-copyable) and the content (copyable).
These are never overlapping. Diff content lines do not contain embedded `\n` (unified diff is
pre-split on newlines before rendering), so the `\s+` token in `_word_diff` never matches a newline
from within a content line.

**`CopyableRichLog` change** (file: `hermes_cli/tui/widgets/renderers.py` — confirmed location;
import in tests as `from hermes_cli.tui.widgets.renderers import CopyableRichLog`):

Add a static helper and call it in the copy action. The helper returns a plain `str` (copy is always
plain text) by walking `text._spans` and skipping non-copyable spans, while also preserving unstyled
gaps between spans:

```python
@staticmethod
def _filter_non_copyable(text: "Text") -> str:  # rich.text.Text
    """Return copy-safe plain text, omitting spans with meta={'copyable': False}.

    Handles string-style spans (e.g. 'red') safely — they are always copyable.
    """
    result: list[str] = []
    prev_end = 0
    for span in text._spans:  # type: ignore[attr-defined]
        # Preserve unstyled text gap before this span
        if span.start > prev_end:
            result.append(text.plain[prev_end:span.start])
        # string styles (e.g. 'red') have no .meta — treat as copyable
        meta = getattr(span.style, "meta", None) or {}
        if meta.get("copyable", True) is not False:
            result.append(text.plain[span.start:span.end])
        prev_end = max(prev_end, span.end)
    # Append any trailing unstyled text after the last span
    if prev_end < len(text.plain):
        result.append(text.plain[prev_end:])
    return "".join(result)
```

In `action_copy_text` (or equivalent copy method), wrap the assembled text:
```python
copy_str = self._filter_non_copyable(assembled_text)
self.app._svc_theme.copy_text_with_hint(copy_str)
```

**`build()` (Text-only path):** Each diff line is `diff_gutter(sign, colors=colors)` with content
appended via `.append_text(content_text)`. Collapsed hunk hint lines use `diff_gutter(" ", ...)`.

### Tests (5)

- `test_gutter_width_always_two` — every rendered diff line starts with exactly 2 chars (`"+ "`, `"- "`, or `"  "`).
- `test_context_line_has_gutter` — a unified-diff context line produces a line whose first two chars are `"  "`.
- `test_gutter_is_not_copyable` — build a diff added-line `Text` using `diff_gutter("+", colors=colors)` + content; call `CopyableRichLog._filter_non_copyable(line_text)`; assert result does not start with `"+ "` (gutter removed) but the content substring is present.
- `test_gutter_add_uses_success_color` — `diff_gutter("+", colors=colors)._spans[0].style` has `color == colors.success`.
- `test_gutter_del_uses_error_color` — `diff_gutter("-", colors=colors)._spans[0].style` has `color == colors.error`.

---

## Implementation order

1. **R-D2** — skin colours; isolated change; blocks nothing else.
2. **R-D3** — `_word_diff` rewrite; pure function; unlocks snapshot stability for R-D5 tests.
3. **R-D5** — gutter contract (affects every line). Add `diff_gutter` to `_grammar.py` and
   `_filter_non_copyable` to `CopyableRichLog` simultaneously. Also add `_render_line`,
   `_build_body_text`, `_build_stat_text`, and `_next_hunk_boundary` as private helpers in `diff.py`
   (pseudocode in R-D1).
4. **R-D4** — per-file header + `+A -B`; reads full diff before emit. Update `build_path_header`
   signature in `_grammar.py` to `right_meta: str | Text = ""` — this is the R-D4 grammar change,
   separate from R-D5's `diff_gutter` addition.
5. **R-D1** — expand affordance last; largest change (touches `build_widget` structure).

---

## Test file layout

```python
# tests/tui/test_render_diff_overhaul.py

class TestCollapseAffordance: ...    # 9  (R-D1)
class TestSkinBackgrounds: ...       # 3  (R-D2)
class TestWordDiffFidelity: ...      # 5  (R-D3)
class TestFileHeader: ...            # 4  (R-D4)
class TestGutter: ...                # 5  (R-D5)
# Total: 26 tests
```

Eight tests exercise `_HunkHeader` widget internals (no async pilot needed — direct method calls).
Rest are pure-unit.
