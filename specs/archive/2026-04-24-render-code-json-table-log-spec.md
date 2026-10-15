# CodeRenderer · JsonRenderer — Polish

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** R-C1, R-C2, R-C3, R-C4, R-J1, R-J2, R-J3
**Test file:** `tests/tui/test_render_code_json.py`
**Estimated tests:** 23
**Depends on:** `render-visual-grammar-spec` (uses `SkinColors`, `build_path_header`, `build_rule`).
**Companion spec:** `2026-04-24-render-table-log-spec.md` (TableRenderer + LogRenderer).

---

## Summary

Two renderers. The concerns are symmetrical: skin-aware syntax highlighting and graceful fallback
on malformed input.

- `CodeRenderer`: skin-driven pygments theme; conditional line numbers; regex-anchored fence
  detection; language+origin label.
- `JsonRenderer`: swap `rich.pretty.Pretty` for `rich.syntax.Syntax(json.dumps(...))`; surface parse
  failure instead of silent fallback; collapse large top-level containers with `[expand]`.

---

## R-C1 — CodeRenderer: skin-driven pygments theme and transparent background

### Problem

`code.py:72` — `Syntax(code, lexer, line_numbers=True, theme="monokai")`. Same hardcode in
streaming `CodeRenderer.finalize_code` and `FileRenderer.finalize` in
`body_renderers/streaming.py:149`, `:170`, `:264`.

### Fix

- Introduce `$syntax-theme` skin var (declared in `render-visual-grammar-spec` G-2); read through
  `SkinColors.syntax_theme`. Defaults: `"ansi_dark"` (dark skins), `"ansi_light"` (light skins).
- Both ABC and streaming CodeRenderer plus streaming FileRenderer construct
  `Syntax(..., theme=self.colors.syntax_theme, background_color="default")`.
  `background_color="default"` means "inherit parent background" — the panel background shows through.
- `test_no_monokai_literals` greps `body_renderers/*.py` for the string `"monokai"` and asserts
  zero matches.

### Tests (3)

- `test_code_renderer_uses_skin_theme` — `app.get_css_variables()` returns
  `{"syntax-theme": "dracula"}`; assert `repr(syntax_obj)` contains `"dracula"` (Rich's
  `Syntax.__repr__` includes the theme name and is stable across Rich versions we pin).
- `test_code_renderer_background_transparent` — constructed `Syntax` has
  `background_color == "default"` (check `syntax_obj.background_color`).
- `test_no_monokai_literals` — grep `"monokai"` across `body_renderers/*.py` returns zero matches.

---

## R-C2 — CodeRenderer: conditional line numbers

### Problem

`line_numbers=True` unconditional — a 3-line snippet gets a 4-column gutter that exceeds content.

### Fix

```python
lines = code.splitlines()
args = self.payload.args or {}
try:
    start_line = int(args.get("start_line") or 1)
except (ValueError, TypeError):
    start_line = 1
show_line_numbers = len(lines) >= 6 or "start_line" in args
return Syntax(
    code, lexer,
    line_numbers=show_line_numbers,
    start_line=start_line if show_line_numbers else 1,
    theme=self.colors.syntax_theme,
    background_color="default",
)
```

If `payload.args` contains `start_line`, honour it (file-read tools pass line offset). The `int()`
is wrapped in `try/except (ValueError, TypeError)` to guard against non-numeric strings or `None`.

### Tests (3)

- `test_short_snippet_no_line_numbers` — 3-line code → `line_numbers=False`.
- `test_long_snippet_line_numbers` — 6-line code → `line_numbers=True`.
- `test_start_line_forces_on` — 3-line code but `payload.args["start_line"] = 100` →
  `line_numbers=True, start_line=100`.

---

## R-C3 — CodeRenderer: fence detection preserves trailing content

### Problem

`_detect_lang_from_fence` does `rstrip()` after stripping the trailing ``` — removes trailing
whitespace that tests for the code itself might depend on. No validation that ``` isn't inside the
body content (e.g. a payload with multiple fences).

### Fix

Replace the function with a single anchored regex. The body pattern uses a negative lookahead
`(?!```)` so the body cannot consume through an inner fence marker:

```python
_FENCE_RE = re.compile(r"^```([a-zA-Z0-9_+-]*)\n((?:(?!```)[\s\S])*)\n```\s*\Z")

def _detect_lang_from_fence(text: str) -> tuple[str, str]:
    m = _FENCE_RE.match(text)
    if not m:
        return "", text
    return m.group(1), m.group(2)  # preserves trailing content inside body
```

- Anchored at `^`/`\Z` — the opening `` ``` `` must be the very start of `text`; the closing
  `` ``` `` must be at the end (followed only by optional whitespace).
- `(?:(?!```)[\s\S])*` — each character in the body is consumed only when it is **not** the
  start of a `` ``` `` sequence. Any inner `` ``` `` (e.g. a second fence block) causes the body
  match to fail, and since backtracking cannot satisfy `\n```\s*\Z` across the inner fence either,
  the whole match returns no-match. Returns `("", text)`.
- No `rstrip()` on the body; trailing whitespace and newlines are preserved.

### Tests (4)

- `test_fence_preserves_trailing_newline` — input `"```py\nx\n\n```"` → `lang="py"`, body =
  `"x\n"` (the trailing newline survives; the blank line's `\n` is the `\n` delimiter before
  closing `` ``` ``).
- `test_fence_preserves_trailing_whitespace_before_fence` — input `"```py\nx   \n```"` → body =
  `"x   "` (trailing spaces intact, no `rstrip()`).
- `test_fence_mid_string_not_matched` — input `"```py\nx\n```\nmore\n```"` (multi-fence payload) →
  no match; returns `("", text)`. This is the principal regression guard for the lookahead.
- `test_fence_unclosed_returns_unmodified` — `"```py\nx\n"` → no match; returns `("", text)`.

---

## R-C4 — CodeRenderer: language + origin label

### Problem

No indication of what language was guessed or what file the code came from.

### Fix

Return a `Group(header_text, syntax)` instead of a bare `Syntax`:

```python
from rich.console import Group
from hermes_cli.tui.body_renderers._grammar import build_path_header

origin_path = str((self.payload.args or {}).get("path", ""))
right_meta = f"{lexer or 'text'}  ·  {len(code.splitlines())} lines"
header = build_path_header(
    origin_path or f"({lexer or 'text'})",
    right_meta=right_meta,
    colors=self.colors,
)
return Group(header, Syntax(...))
```

When path is empty, the header shows `▸ (python) · 247 lines`. When detection picked `text`, the
header shows it so the user can see detection failed.

### Tests (3)

Use `rich.console.Console(force_terminal=False)` to capture plain text from the `Group`:

- `test_header_shows_path_lang_linecount` — payload has `path="foo.py"` with Python code; captured
  plain text contains `"foo.py"`, `"python"`, and `"247 lines"`.
- `test_header_no_path_shows_lang` — no `payload.args["path"]`; captured plain text contains
  `"(python)"`.
- `test_header_detection_failed_shows_text` — input without fence markers and no path; captured
  plain text contains `"(text)"`.

---

## R-J1 — JsonRenderer: swap Pretty → Syntax(json.dumps)

### Problem

`json.py:29` — `Pretty(data, indent_guides=True)` renders Python repr syntax (`'key': 'value'`,
`True`, `None`). Users can't copy it back out as valid JSON.

### Fix

```python
def build(self):
    from rich.syntax import Syntax
    raw = self.payload.output_raw or ""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, MemoryError, ValueError) as e:
        return self._render_parse_failure(raw, e)
    pretty = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=False)
    return Syntax(
        pretty, "json",
        theme=self.colors.syntax_theme,
        background_color="default",
        word_wrap=False,
    )
```

### Tests (3)

- `test_json_output_is_valid_json` — render `{"a": 1, "b": True}`; `json.loads(syntax_obj.code)`
  succeeds and round-trips equal to the input.
- `test_json_output_uses_skin_theme` — assert `colors.syntax_theme in repr(syntax_obj)`
  (Rich's `Syntax.__repr__` includes the theme name; consistent with R-C1).
- `test_json_double_quoted_keys` — `syntax_obj.code` contains `'"a": 1'` (double quotes), not
  `"'a': 1"`.

---

## R-J2 — JsonRenderer: surface parse failure

### Problem

On `JSONDecodeError` the current code returns bare `Text(raw)`. User can't tell if classification
was wrong or the JSON was malformed.

### Fix

```python
def _render_parse_failure(self, raw: str, exc: Exception):
    from rich.text import Text
    from rich.console import Group
    line = getattr(exc, "lineno", "?")
    col  = getattr(exc, "colno", "?")
    msg  = getattr(exc, "msg", str(exc))
    hint = Text(f"JSON parse failed at line {line}:{col} · {msg}", style="dim")
    body = Text()
    for l in raw.splitlines():
        body.append(l)
        body.append("\n")
    return Group(hint, body)
```

Note: signature is `exc: Exception` (not `json.JSONDecodeError`) so it also handles
`MemoryError`/`ValueError` passed from `build()`. `getattr(exc, "msg", str(exc))` covers
non-`JSONDecodeError` exceptions that lack `.msg`.

### Tests (3)

- `test_parse_failure_prepends_hint` — input `"{not json"` → first item in Group is a `Text`
  whose plain string starts with `"JSON parse failed at line"`.
- `test_parse_failure_hint_is_dim` — same Group; first `Text`'s `style` value or `_spans` include
  `"dim"`.
- `test_parse_failure_body_preserves_raw` — second item in Group; its plain string contains the
  raw input unchanged.

---

## R-J3 — JsonRenderer: collapse large objects with expand

### Problem

A 5MB JSON response renders 50K lines inline. No collapse/expand.

### Fix

When the pretty-printed output exceeds 200 lines:

1. Detect top-level container kind (array `[` or object `{`).
2. `build()` returns a dim summary `Text` with count, kind, and `[expand]` hint.
3. `build_widget()` returns a `_JsonCollapseWidget` (internal `Widget` subclass). Child
   widgets are assigned in `__init__` (not `compose()`) so they exist before mounting —
   required for the pure-unit toggle test. `summary_text` must be a `rich.text.Text` object
   (not a plain string) so that `[expand]` is not parsed as Rich markup:
   ```python
   from rich.text import Text as RichText
   from rich.markup import escape as markup_escape

   # In build() / build_widget():
   summary_text = RichText(f"{{ {n} keys · {chars}k chars collapsed · ")
   summary_text.append("[expand]")  # Text.append() is markup-safe
   summary_text.append(" }")

   class _JsonCollapseWidget(Widget):
       def __init__(self, summary_text: RichText, syntax: Syntax, full_json: str):
           super().__init__()
           self._summary = Static(summary_text)
           self._syntax_view = Static(syntax)
           self._syntax_view.display = False
           self._full_json = full_json
       def compose(self):
           yield self._summary
           yield self._syntax_view
       def _toggle_expand(self):
           self._syntax_view.display = not self._syntax_view.display
   ```

Summary format:
```
{ N keys · 247k chars collapsed · [expand] }
[ N items · 247k chars collapsed · [expand] ]
```

Threshold configurable via `tui.json.collapse_threshold` config key (default 200).

**Copy behavior:** `action_copy_body` on the host `ToolPanel` copies
`json.dumps(data, indent=2)` from the raw payload regardless of collapse state — NOT the summary
text. Implement by storing `_full_json: str` on `_JsonCollapseWidget` and wiring into the
`ToolPanel`'s copy path so that copying always produces valid JSON.

### Tests (4)

- `test_small_json_inline` — 100-line JSON → `build()` returns `Syntax` (not a `Text`).
- `test_large_json_summary` — 500-line JSON → `build()` returns `Text` whose plain string contains
  `"collapsed"`.
- `test_large_json_widget_has_expand_button` — `build_widget()` returns a `_JsonCollapseWidget`
  whose `_summary.content.plain` contains `"[expand]"` (`.plain` on the `Text` renderable) and
  whose `_syntax_view.display == False`.
- `test_large_json_toggle_shows_syntax` — call `widget._toggle_expand()` directly (pure-unit, no
  `run_test` needed); assert `widget._syntax_view.display == True`.

---

## Implementation order

1. **R-C1 / R-J1** (skin wiring) first — kills hardcoded `"monokai"` and `Pretty` usage.
2. **R-C3** (fence regex) — pure refactor, no dependency.
3. **R-C2 / R-C4** — conditional line numbers + language label.
4. **R-J2 / R-J3** — parse-failure hint + large-object collapse.

---

## Test file layout

```python
# tests/tui/test_render_code_json.py

class TestCodeRendererTheme: ...        # 3  (R-C1)
class TestCodeLineNumbers: ...          # 3  (R-C2)
class TestCodeFenceDetection: ...       # 4  (R-C3)
class TestCodeHeader: ...               # 3  (R-C4)
class TestJsonRenderer: ...             # 3  (R-J1)
class TestJsonParseFailure: ...         # 3  (R-J2)
class TestJsonCollapse: ...             # 4  (R-J3)
# Total: 23 tests

All pure-unit over renderer class methods. No `run_test` required.
```
