# Tool Call — Renderer Framing Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit H8, L1, L7 (renderer framing fragmented; BodyFooter never mounted; log levels unlabeled)
**Test file:** `tests/tui/test_renderer_framing.py`
**Estimated tests:** ~30

---

## Summary

Renderers diverge in how they frame their output:

| Renderer | Header | Footer | Notes |
|----------|--------|--------|-------|
| Code | `build_path_header` (Group) | none | path · lexer · lines |
| Diff | per-file `build_path_header` inside body | none | structural rules |
| Search | `build_path_header` per file | none | file + context |
| Shell | none | none | cwd-rule + exit-rule prepended ad-hoc |
| Log | none | none | per-line color |
| Json | none | none | parse-fail hint hardcoded `dim` |
| Table | none | none | — |

`BodyFooter` exists in `_grammar.py` as a `Static` subclass but renders only
a hardcoded `[y] copy` and is **never mounted by any renderer**.

This spec defines a single framing contract: `BodyFrame` (header + body +
footer slots) used by every renderer. Renderers opt into header/footer slots
declaratively, not by emitting one-off rules in the body.

---

## Files Changed

### New
- `hermes_cli/tui/body_renderers/_frame.py` — `BodyFrame` widget

### Modified
- `hermes_cli/tui/body_renderers/_grammar.py` — `BodyFooter` generalised; `build_parse_failure` added
- `hermes_cli/tui/body_renderers/base.py` — `build_widget` gains optional `density` param; `footer_entries` default added
- `hermes_cli/tui/body_renderers/code.py` — migrate to `BodyFrame`
- `hermes_cli/tui/body_renderers/diff.py` — migrate to `BodyFrame`
- `hermes_cli/tui/body_renderers/search.py` — migrate to `BodyFrame`
- `hermes_cli/tui/body_renderers/shell.py` — migrate to `BodyFrame`
- `hermes_cli/tui/body_renderers/json.py` — migrate to `BodyFrame`; use `build_parse_failure`
- `hermes_cli/tui/body_renderers/table.py` — migrate to `BodyFrame`
- `hermes_cli/tui/body_renderers/log.py` — migrate to `BodyFrame`; level-label prefix

### New test file
- `tests/tui/test_renderer_framing.py`

---

## RF-1 — `BodyFrame` widget as canonical container

### Problem

Each renderer emits framing inline (`build_path_header` in body, ad-hoc
rules, `dim` text). No single shape; no tested contract. `BodyFooter`
(defined in `_grammar.py`) is dead code.

### Fix

New widget `hermes_cli/tui/body_renderers/_frame.py`:

```python
class BodyFrame(Widget):
    """Canonical body container: header slot + body slot + footer slot.

    header and footer are Rich renderables wrapped in Static children.
    body may be either a RenderableType (wrapped in Static) or a pre-built
    Widget (mounted directly) to accommodate renderers that produce complex
    Textual widget trees (DiffRenderer, SearchRenderer, JsonRenderer).
    """

    DEFAULT_CSS = """
BodyFrame {
    height: auto;
    width: 1fr;
}
BodyFrame > .body-frame--header { height: auto; }
BodyFrame > .body-frame--body   { height: auto; width: 1fr; }
BodyFrame > .body-frame--footer { height: 1; }
BodyFrame.body-frame--compact > BodyFooter { display: none; }
"""

    def __init__(
        self,
        header: "RenderableType | None",
        body: "RenderableType | Widget",
        footer: "BodyFooter | None",
        *,
        density: "DensityTier | None" = None,
        classes: str = "",
    ) -> None:
        from hermes_cli.tui.tool_panel.density import DensityTier
        _tier_class = {
            DensityTier.COMPACT: "body-frame--compact",
            DensityTier.HERO:    "body-frame--hero",
            DensityTier.TRACE:   "body-frame--trace",
        }.get(density, "")
        super().__init__(classes=f"{classes} {_tier_class}".strip())
        self._header = header
        self._body = body
        self._footer = footer
        self._density = density

    def compose(self) -> "ComposeResult":
        from textual.widgets import Static
        if self._header is not None:
            yield Static(self._header, classes="body-frame--header")
        if isinstance(self._body, Widget):
            self._body.add_class("body-frame--body")
            yield self._body
        else:
            yield Static(self._body, classes="body-frame--body")
        if self._footer is not None:
            yield self._footer
```

Header slot uses `build_path_header` (from `_grammar.py`) when path is
available; falls back to `build_rule(label)` otherwise.

Footer slot is a `BodyFooter` widget instance (see RF-5) or `None`.

### Tests (5)

- `test_frame_renders_all_three_slots` — compose yields header Static, body Static, footer BodyFooter; `len(frame.children) == 3`
- `test_frame_omits_header_when_none` — header=None; compose yields body + footer only; no `.body-frame--header` child
- `test_frame_omits_footer_when_none` — footer=None; compose yields header + body only; no BodyFooter child
- `test_frame_body_widget_mounted_directly` — body is a pre-built Widget; compose yields it as-is (not wrapped in Static); widget has class `body-frame--body`
- `test_frame_classes_propagated` — `classes="my-class"` kwarg passed through; `BodyFrame` root has class `my-class`

---

## RF-2 — Code/Diff/Search migrate to BodyFrame

### Problem

Currently embed `build_path_header` inside body Group. Header style and body
style are not separable; layout cannot collapse one without the other.

### Fix

**`CodeRenderer.build_widget`**: override (it currently only overrides
`build()`). Returns:
```python
BodyFrame(
    header=build_path_header(path, right_meta=f"{lexer} · {lines} lines", colors=self.colors),
    body=Syntax(...),   # Rich renderable
    footer=BodyFooter(("y", "copy")),
)
```

**`DiffRenderer.build_widget`**: already overrides `build_widget()`. Change
to return:
```python
BodyFrame(
    header=build_rule(f"{n_files} file(s) changed", colors=self.colors),
    body=<existing Widget tree>,   # pre-built Widget, mounted directly
    footer=BodyFooter(("y", "copy")),
)
```
`n_files` = number of distinct file headers parsed from the diff output
(`self._count_changed_files()`; add a private helper that counts `diff --git`
or `---` anchors in `self.payload.output_raw`).

**`SearchRenderer.build_widget`**: already overrides `build_widget()`. Change
to return:
```python
BodyFrame(
    header=None,   # existing per-file path headers remain inside the body Widget
    body=<existing Widget tree>,
    footer=BodyFooter(("y", "copy")),
)
```
SearchRenderer embeds per-result `build_path_header` inside its body widget;
a top-level frame header would duplicate that. Leave header=None.

### Tests (6)

- `test_code_renderer_returns_body_frame` — `isinstance(renderer.build_widget(), BodyFrame)` is True
- `test_code_frame_has_path_header` — `frame.children[0]` has class `body-frame--header` and is non-empty
- `test_code_frame_has_copy_footer` — `frame._footer` is `BodyFooter`; its rendered text contains `[y]`
- `test_diff_renderer_returns_body_frame` — `isinstance(renderer.build_widget(), BodyFrame)` is True
- `test_diff_frame_has_summary_header` — `frame._header` is not None; `plain(frame._header)` matches `r"\d+ file\(s\) changed"`
- `test_search_renderer_returns_body_frame` — `isinstance(renderer.build_widget(), BodyFrame)` is True; `frame._header is None`

---

## RF-3 — Shell/Json/Table/Log adopt BodyFrame

### Problem

These renderers have no framing today. Output blends with surrounding chrome
with no clear "this is the tool body" boundary.

### Fix

**`ShellRenderer`**: `build()` currently calls `strip_cwd()` AND prepends a
`cwd_rule` to the body renderable. Overriding `build_widget()` and then
calling `self.build()` unmodified would produce cwd in both the header slot
AND the body text. Fix: extract the body-building logic into a new private
`_build_body(cleaned: str) -> RenderableType` that takes pre-stripped text
and never adds cwd_rule. Then:

```python
def build_widget(self, density=None):
    raw = self.payload.output_raw if self.payload else ""
    cleaned, cwd = strip_cwd(raw)
    header_has_cwd = getattr(self.payload, "header_has_cwd", False)
    header = (
        build_path_header(cwd, colors=self.colors)
        if cwd and not header_has_cwd else None
    )
    return BodyFrame(
        header=header,
        body=self._build_body(cleaned),    # no cwd_rule; cwd lives in header
        footer=BodyFooter(("y", "copy")),
    )
```

`ShellRenderer.build()` is updated to call `_build_body(cleaned)` plus the
`cwd_rule` logic, preserving backward compatibility for callers that invoke
`build()` directly.

Note: `ToolPayload` has no dedicated `cwd` field. Cwd is always extracted
from `output_raw` via `strip_cwd()`.

**`JsonRenderer`**: already overrides `build_widget()`. Change to:
```python
def build_widget(self, density=None):
    ...
    return BodyFrame(
        header=build_rule("json", colors=self.colors),
        body=Syntax(json_text, lexer="json"),
        footer=BodyFooter(("y", "copy")),
    )
```
On parse failure: `body=build_parse_failure(raw, err)` (see below).

**`build_parse_failure`** — new helper in `_grammar.py`:
```python
def build_parse_failure(text: str, err: Exception, *, colors: "SkinColors | None" = None) -> "Text":
    """Returns a Rich Text renderable for a parse-failure body."""
    ...
```
Returns a `rich.text.Text` with the raw text in dim style, followed by a
styled error line `Parse error: {err}` using `colors.error` (or `"red"` as
fallback).

**`TableRenderer`**: `build()` returns Rich renderable. Override
`build_widget()`:
```python
def build_widget(self, density=None):
    renderable = self.build()
    rows = getattr(self, "_row_count", 0)
    cols = getattr(self, "_col_count", 0)
    return BodyFrame(
        header=build_rule(f"{rows} rows · {cols} cols", colors=self.colors),
        body=renderable,
        footer=BodyFooter(("y", "copy"), ("c", "csv")),
    )
```
`TableRenderer.build()` must populate `self._row_count` and `self._col_count`
before returning.

**`LogRenderer`**: override `build_widget()`:
```python
def build_widget(self, density=None):
    renderable, counts = self._build_body_with_counts()
    n_info, n_warn, n_err = counts
    return BodyFrame(
        header=build_rule("log", colors=self.colors),
        body=renderable,
        footer=BodyFooter(
            f"INFO {n_info}",
            f"WARN {n_warn}",
            f"ERROR {n_err}",
        ),
    )
```
`_build_body_with_counts()` returns the same renderable as current `build()`
plus a `(n_info, n_warn, n_err)` tuple.

**Meta-constraint**: `FallbackRenderer` and `EmptyStateRenderer` are in
`REGISTRY` but are intentionally excluded from `BodyFrame` migration — they
serve as terminal/empty-state renderers with bespoke layout. The meta-test
(below) excludes them explicitly.

### Tests (8)

- `test_shell_renderer_frame_with_cwd` — payload with cwd-tagged output; `frame._header` is not None; `plain(frame._header)` contains the cwd string
- `test_shell_renderer_frame_no_cwd` — payload without cwd tag; `frame._header is None`
- `test_json_renderer_frame_normal` — valid JSON payload; `isinstance(build_widget(), BodyFrame)` True; `frame._header` plain contains "json"
- `test_json_renderer_frame_parse_fail` — invalid JSON payload; result is `BodyFrame`; the body-slot `Static` child (`.body-frame--body`) renders text containing "Parse error" (inspect via `child.renderable` or `str(child.render())`)
- `test_table_renderer_frame_with_rows_cols` — payload yields 3 rows × 4 cols; `frame._header` plain == "3 rows · 4 cols"
- `test_log_renderer_frame_with_level_counts` — payload with 2 INFO / 1 WARN / 0 ERROR lines; footer rendered text contains "INFO 2" and "WARN 1" and "ERROR 0"
- `test_log_renderer_level_counts_match_body` — same payload; counts in footer match actual line counts parsed from body
- `test_renderers_all_use_body_frame` — meta: for each class in `REGISTRY` excluding `FallbackRenderer` and `EmptyStateRenderer`, call `build_widget()` with a minimal valid payload; assert `isinstance(result, BodyFrame)`

---

## RF-4 — Log level labels in addition to color

### Problem

`LogRenderer` colorizes lines by level (INFO/WARN/ERROR) but emits no text
label. Color-only signaling fails accessibility mode and high-contrast skins.

### Fix

In `LogRenderer._build_body_with_counts` (the new helper introduced in RF-3):

- Each line prefixed with a `[INFO]` / `[WARN]` / `[ERROR]` chip (3–5 chars
  + brackets), styled per existing color rules.
- Chips are always shown (no toggle) — they benefit accessibility and carry
  information even on monochrome terminals.
- Exception: lines already starting with a level tag (regex
  `r"^\[(INFO|WARN|WARNING|ERROR|DEBUG)\]"`) are not double-tagged.

### Tests (4)

- `test_log_line_prefixed_with_level` — an `"INFO: something"` line; rendered text starts with `"[INFO]"`
- `test_existing_level_tag_not_doubled` — a `"[INFO] already tagged"` line; rendered text starts with `"[INFO]"` exactly once (no `"[INFO] [INFO]"`)
- `test_unknown_level_no_prefix` — a line with no recognized level; no `[...]` chip prepended; line rendered as-is
- `test_accessibility_mode_still_prefixed` — regardless of any future accessibility flag, chip is still present (assert chip present unconditionally)

---

## RF-5 — `BodyFooter` + footer-action contract

### Problem

`BodyFooter` is defined as a `Static` subclass but renders only a hardcoded
`[y] copy` string (its `__init__` accepts no content). Real renderers need
multi-action footers (e.g., `[y] copy · [c] csv · [s] save`).

### Fix

Change `BodyFooter.__init__` in `_grammar.py` to accept entries:

```python
class BodyFooter(Static):
    """Sticky single-line footer advertising key affordances.

    Each entry: either plain str or (key, label) tuple.
    Entries separated by ' · ' (GLYPH_META_SEP).
    """

    def __init__(
        self,
        *entries: "str | tuple[str, str]",
        **kwargs,
    ) -> None:
        super().__init__("", **kwargs)
        self._entries = entries
        self._colors: SkinColors | None = None

    def render(self) -> "object":
        colors = self._colors if self._colors is not None else SkinColors.default()
        sep = f" {glyph('·')} "
        t = Text()
        for i, entry in enumerate(self._entries):
            if i:
                t.append(sep, style=Style(color=colors.separator_dim))
            if isinstance(entry, tuple):
                key, label = entry
                t.append(f"[{key}]", style=Style(color=colors.muted, bold=True))
                t.append(f" {label}", style=Style(color=colors.muted))
            else:
                t.append(entry, style=Style(color=colors.muted))
        return t
```

The `DEFAULT_CSS` block (`dock: bottom; height: 1; ...`) is **unchanged**.

Add `footer_entries` class variable to `BodyRenderer` base
(`base.py`) so renderers can declare their default footer without
overriding `build_widget`:

```python
from typing import ClassVar
class BodyRenderer(ABC):
    ...
    footer_entries: ClassVar[tuple[tuple[str, str] | str, ...]] = (("y", "copy"),)
```

Renderers that need no footer set `footer_entries = ()`. `BodyFrame` does
**not** read `footer_entries` — `BodyFrame` only accepts an already-
constructed `BodyFooter | None`. The convention is implemented in each
renderer's `build_widget`: renderers that haven't overridden `footer_entries`
can generate their footer with `BodyFooter(*self.footer_entries) if self.footer_entries else None`.
Renderers that pass an explicit `BodyFooter` instance bypass `footer_entries`
entirely.

### Tests (4)

- `test_body_footer_single_entry` — `BodyFooter(("y", "copy")).render()` plain text == `"[y] copy"`
- `test_body_footer_multi_entry_separator` — `BodyFooter(("y", "copy"), ("c", "csv")).render()` plain text == `"[y] copy · [c] csv"`
- `test_body_footer_plain_string_entry` — `BodyFooter("INFO 2", "WARN 1").render()` plain text == `"INFO 2 · WARN 1"` (no brackets)
- `test_renderer_no_footer_when_entries_empty` — subclass with `footer_entries = ()`; `build_widget()` returns `BodyFrame` with `_footer is None`

---

## RF-6 — Tier-aware `BodyFrame` (density)

### Problem

`BodyFrame` needs to know the current density tier to decide whether to
show/hide header/footer. Renderers currently don't receive tier.

### Fix

`BodyRenderer.build_widget` signature (in `base.py`) gains an optional
keyword argument:

```python
def build_widget(self, density: "DensityTier | None" = None) -> "Widget":
```

Default `None` → treated as `DensityTier.DEFAULT`. Existing callsite at
`tool_panel/_completion.py:208` (`renderer.build_widget()`) is backward-
compatible with zero-argument call.

`BodyFrame.__init__` already accepts `density` (see RF-1 signature). It maps
the density tier to a CSS modifier class:

| Tier | CSS class added to BodyFrame | Effect |
|------|------------------------------|--------|
| `COMPACT` | `body-frame--compact` | CSS hides `BodyFooter` child (see `DEFAULT_CSS`) |
| `DEFAULT` / `None` | (none) | Normal header and footer |
| `HERO` | `body-frame--hero` | CSS reserved for future HERO styling |
| `TRACE` | `body-frame--trace` | CSS reserved for future TRACE styling |

Renderers that need tier-specific header content (e.g., COMPACT wants a
shorter rule instead of a full path header) compute the appropriate header
value themselves before constructing `BodyFrame`:

```python
def build_widget(self, density=None):
    from hermes_cli.tui.tool_panel.density import DensityTier
    is_compact = density == DensityTier.COMPACT
    header = build_rule("code") if is_compact else build_path_header(path, ...)
    footer = BodyFooter(("y", "copy"))  # CSS hides it when COMPACT
    return BodyFrame(header=header, body=..., footer=footer, density=density)
```

BodyFrame does **not** introspect header type at runtime — all tier logic
lives in the renderer.

### Tests (3)

- `test_compact_tier_hides_footer` — `BodyFrame(header=..., body=..., footer=BodyFooter(...), density=DensityTier.COMPACT)` has CSS class `body-frame--compact`; `DEFAULT_CSS` rule causes BodyFooter to be hidden (assert `"body-frame--compact" in frame.classes`)
- `test_hero_tier_class_set` — `BodyFrame(..., density=DensityTier.HERO)` has CSS class `body-frame--hero`
- `test_trace_tier_class_set` — `BodyFrame(..., density=DensityTier.TRACE)` has CSS class `body-frame--trace`

Note: `DensityTier` already exists in
`hermes_cli.tui.tool_panel.density`. No new dependency introduced.

---

## Implementation order

1. **RF-1** — `BodyFrame` widget in `_frame.py` (additive).
2. **RF-5** — Generalise `BodyFooter` in `_grammar.py` (modifies existing class); add `footer_entries` to `base.py`; add `build_parse_failure` to `_grammar.py`.
3. **RF-2** — Migrate Code/Diff/Search (already half-using `build_path_header`).
4. **RF-3** — Migrate Shell/Json/Table/Log (no framing today).
5. **RF-4** — Log level labels (extends `_build_body_with_counts` from step 4).
6. **RF-6** — Tier-aware framing (extends `build_widget` signature; `DensityTier` already available).

---

## Dependency notes

- RF-1 through RF-5 are independent of any pending spec.
- RF-6 uses `DensityTier` from `hermes_cli.tui.tool_panel.density` (already implemented); **no new dependency**.
- No dependency on any unpublished "LayoutDecision" interface.

---

## Test file layout

```python
# tests/tui/test_renderer_framing.py

class TestRF1BodyFrame: ...             # 5 tests
class TestRF2CodeDiffSearch: ...        # 6 tests
class TestRF3ShellJsonTableLog: ...     # 8 tests
class TestRF4LogLevels: ...             # 4 tests
class TestRF5BodyFooter: ...            # 4 tests
class TestRF6TierAware: ...             # 3 tests  (compact/hero/trace CSS classes)
# Total: 30 tests
```
