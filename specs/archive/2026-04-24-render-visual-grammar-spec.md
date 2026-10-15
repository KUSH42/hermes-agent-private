# Body Renderers — Shared Visual Grammar & Color Discipline

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** R-G1, R-G2, R-G3, R-G4 (+ R-D2, R-C1, R-L1 color-discipline portions — fixed here to make the grammar land uniformly)
**Test file:** `tests/tui/test_render_visual_grammar.py`
**Estimated tests:** 23

---

## Summary

Introduce a shared visual-grammar module (`hermes_cli/tui/body_renderers/_grammar.py`) used by every
renderer so headers, gutters, separators, inline-metadata glyphs, and colors come from one source.
Kills hex literals and Rich color-name strings inside renderer bodies, resolves skin colors at
widget-mount time, collapses `build()`/`build_widget()` duplication, and adds a sticky per-panel
footer `[c copy · o open]`.

No renderer selection/logic changes — those live in the other four specs. This spec is the
foundation the others build on (DiffRenderer/SearchRenderer/etc. call the grammar helpers).

---

## G-1 — `_grammar.py` module

### Problem

Every renderer makes independent choices about headers, gutters, separators, and metadata glyphs:

- Path headers: `Text.append(path, style="bold")` in `search.py:159`, bare `result.append(path_a, style="bold")` in `diff.py:83`, absent in `code.py`/`log.py`.
- Gutters: `f"{line_num:>6}"` + ` │ ` in `search.py:168`, single-char `+`/`-` in `diff.py:116`/`124`/`131`, `line_numbers=True` in `code.py:72`, none in `log.py`.
- Section separators: blank line in `search.py:153`, `── hunk {line} ──` in `diff.py:97`, none elsewhere.
- No inline-metadata glyph (the audit recommends `·`).

### Fix

Create `hermes_cli/tui/body_renderers/_grammar.py` exporting:

```python
# Glyphs (pure strings — no styling)
GLYPH_HEADER    = "▸"   # path/file headers
GLYPH_GUTTER    = "│"   # vertical gutter between metadata and content
GLYPH_META_SEP  = "·"   # inline metadata separator ("247 lines · python")
GLYPH_RULE      = "──"  # sub-section rule (hunk separators, cwd rule, etc.)
GLYPH_ELLIPSIS  = "…"

# Fixed widths for gutter columns
GUTTER_LINE_NUM_WIDTH = 6   # right-aligned line-number column width
GUTTER_SIGN_WIDTH     = 2   # "+ ", "- ", "  " for diff gutters

# Accessibility-safe fallbacks (HERMES_NO_UNICODE=1)
_ASCII_GLYPHS = {
    "▸": ">", "│": "|", "·": "-", "──": "--", "…": "...",
}


def glyph(g: str) -> str:
    """Return ASCII fallback when accessibility_mode() is on."""
    from hermes_cli.tui.constants import accessibility_mode
    return _ASCII_GLYPHS[g] if accessibility_mode() and g in _ASCII_GLYPHS else g
```

Plus header/gutter/rule builders:

```python
def build_path_header(path: str, *, right_meta: str = "", colors: "SkinColors | None" = None) -> Text:
    """Render '▸ path/to/file.py · N' with accent ▸, bold path, dim meta."""
    accent = colors.accent if colors else "cyan"
    muted = colors.muted if colors else "dim"
    t = Text()
    t.append(glyph("▸") + " ", style=Style(color=accent))
    t.append(path, style=Style(bold=True))
    if right_meta:
        t.append(f"  {glyph('·')} ", style=Style(color=muted))
        t.append(right_meta, style=Style(color=muted))
    return t


def build_gutter_line_num(line_num: int, *, colors=None) -> Text:
    """Render `    42 │ ` right-padded to 6 chars + gutter glyph."""
    muted = colors.muted if colors else "dim"
    t = Text()
    t.append(f"{line_num:>{GUTTER_LINE_NUM_WIDTH}}", style=Style(color=muted))
    t.append(f" {glyph('│')} ", style=Style(color=muted))
    return t


def build_rule(label: str = "", *, colors=None) -> Text:
    """Render '── label ──' as a dim horizontal rule; empty label → just '──'."""
    muted = colors.muted if colors else "dim"
    t = Text(style=Style(color=muted))
    t.append(glyph("──"))
    if label:
        t.append(f" {label} ")
        t.append(glyph("──"))
    return t
```

### Tests (7)

- `test_glyph_unicode_default` — `glyph("▸")` returns `"▸"` when `accessibility_mode()` False.
- `test_glyph_ascii_fallback_env` — with `HERMES_NO_UNICODE=1`, `glyph("▸")` returns `">"`, `glyph("│")` returns `"|"`, `glyph("★")` returns `"★"` (unknown glyph falls through unchanged).
- `test_build_path_header_layout` — `build_path_header("src/foo.py", right_meta="247 lines")` renders `"▸ src/foo.py  · 247 lines"` when plain string.
- `test_build_path_header_accent` — Rich spans: `▸` has `Style(color=accent)`, `"src/foo.py"` has `Style(bold=True)`, `"247 lines"` has muted style.
- `test_build_path_header_no_meta` — `right_meta=""` omits the `·` separator entirely; output is `"▸ src/foo.py"`.
- `test_build_gutter_line_num_padding` — `build_gutter_line_num(7)` plain string is `"     7 │ "` (five leading spaces, width=6).
- `test_build_rule_with_label` — `build_rule("hunk @@ -1,3 +1,4 @@")` plain string is `"── hunk @@ -1,3 +1,4 @@ ──"`; `build_rule()` is `"──"`.

---

## G-2 — Skin-color resolution (`SkinColors` dataclass)

### Problem

Renderers produce `Text` in worker threads **before** mount, so `widget.app.get_css_variables()` is
unavailable. Current mitigations are incoherent:

- `log.py:16` — dict of `"$primary"` strings that are never consumed (dead code).
- `log.py:27` — fallback dict of Rich color names `"blue"`, `"yellow"` that always win.
- `diff.py:125` — hardcoded `on #1a3a1a` hex background.
- `code.py:72` — hardcoded `theme="monokai"`.

### Fix

Add a `SkinColors` dataclass in `_grammar.py`:

```python
@dataclass(frozen=True)
class SkinColors:
    accent: str        # hex, e.g. "#0178D4"
    muted: str         # hex text-muted
    success: str       # hex success fg
    error: str         # hex error fg
    warning: str       # hex warning fg
    info: str          # hex info fg
    diff_add_bg: str   # tint — low-saturation add background
    diff_del_bg: str   # tint — low-saturation del background
    syntax_theme: str  # pygments theme name, e.g. "ansi_dark"

    @classmethod
    def from_app(cls, app) -> "SkinColors":
        """Resolve skin vars at mount time. Falls back to ansi names when unresolved."""
        ...

    @classmethod
    def default(cls) -> "SkinColors":
        """Hex defaults used when no app is available (build() without mount)."""
```

`from_app` resolves using `app.get_css_variables()` with these var names (note: `get_css_variables()` strips the `$` prefix from ALL vars — look up `"primary"`, `"text-muted"`, `"diff-add-bg"`, `"info"`, `"syntax-theme"`, etc., never with `$`):
- `$primary` → `accent`
- `$text-muted` → `muted`
- `$success` → `success`
- `$error` → `error`
- `$warning` → `warning`
- `$info` → `info` (distinct from accent — used for INFO log level, informational chips)
- new vars `$diff-add-bg` (default `#0e2a16`) and `$diff-del-bg` (default `#2a0e0e`) — declared in
  `hermes.tcss` and in all 4 bundled skins (matrix/catppuccin/solarized-dark/tokyo-night), plus
  `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` (per the "new component var requires 3 edits" rule).
- new var `$info` (default `#58A6FF`, a lighter blue) — also needs 3-edit treatment.
- `$syntax-theme` → pygments theme name string; default `"ansi_dark"` in dark skins, `"ansi_light"` in
  light skins. Also added to the 3-edit list.

**New vars requiring 3-edit treatment** (total 4): `$diff-add-bg`, `$diff-del-bg`, `$info`, `$syntax-theme`.

### Widget-mount hand-off

`BodyRenderer.__init__` gains an optional `app=` kwarg. The `colors` property resolves lazily on first access.

```python
class BodyRenderer(ABC):
    def __init__(self, payload, cls_result, *, app=None) -> None:
        self.payload = payload
        self.cls_result = cls_result
        self._app = app
        self._colors: SkinColors | None = None

    @property
    def colors(self) -> SkinColors:
        if self._colors is None:
            self._colors = SkinColors.from_app(self._app) if self._app else SkinColors.default()
        return self._colors
```

**`pick_renderer` does NOT change signature** — it returns `type[BodyRenderer]`. Call sites use a two-step pattern:

```python
# In _swap_renderer (tool_panel/_completion.py:203) and force_renderer (_actions.py:629):
renderer_cls = pick_renderer(cls_result, payload)
renderer = renderer_cls(payload, cls_result, app=self.app)  # ← add app= here
new_widget = renderer.build_widget()
```

Both existing call sites (`_completion.py:_swap_renderer` and `_actions.py:force_renderer`) must be updated.

### Tests (6)

- `test_skin_colors_from_app_resolves_primary` — mock `app.get_css_variables()` returns `{"primary": "#00aaff"}`; `SkinColors.from_app(app).accent == "#00aaff"`.
- `test_skin_colors_from_app_unresolved_falls_back` — `get_css_variables()` returns `{}`; `from_app` equals `SkinColors.default()` (no raise).
- `test_skin_colors_default_has_all_fields` — every field is a non-empty hex string (matches `^#[0-9a-fA-F]{6}$`) or, for `syntax_theme`, `"ansi_dark"`.
- `test_bodyrenderer_colors_lazy` — `r = SomeRenderer(payload, cls, app=mock_app); r._colors is None; _ = r.colors; r._colors is not None`.
- `test_bodyrenderer_colors_no_app` — `SomeRenderer(payload, cls).colors == SkinColors.default()`.
- `test_new_skin_vars_declared_in_tcss` — reads `hermes_cli/tui/hermes.tcss`, asserts `$diff-add-bg`, `$diff-del-bg`, `$info`, and `$syntax-theme` are declared; also reads `theme_manager.COMPONENT_VAR_DEFAULTS` and asserts all four keys present.

---

## G-3 — Collapse `build()` / `build_widget()` duplication

### Problem

`ShellOutputRenderer`, `FallbackRenderer`, `SearchRenderer` each re-implement per-line logic twice:
`build()` returns a single `Text`, `build_widget()` loops per line writing into `CopyableRichLog`.
`SearchRenderer.build_widget` for >100 hits skips the highlight entirely because the flat-list path
never applies `highlight_regex` (the audit's R-Sr3).

### Fix

1. `BodyRenderer.build_widget()` base implementation (base.py:30–36) is already correct: wraps
   `build()` in a `CopyableRichLog`. **Delete** overrides in `shell.py`, `fallback.py` (their
   `build_widget` body is equivalent to the base).
2. `SearchRenderer.build_widget` keeps its override **only** because of `VirtualSearchList`. Rework
   it to branch to `VirtualSearchList` only when `hit_count > 100`; the `<=100` branch must now call
   `super().build_widget()` (the single-write base). The duplicated per-line loop disappears.
3. Add a pytest-policy test `test_no_redundant_build_widget_overrides` that imports every class from
   `body_renderers/__init__.py::REGISTRY` and asserts that if the class overrides `build_widget`, the
   AST must contain at least one reference to a class other than `CopyableRichLog` (i.e. the override
   is justified by building something else — `VirtualSearchList`, `Static`, etc.).

### Tests (4)

- `test_shell_renderer_no_build_widget_override` — `"build_widget" not in ShellOutputRenderer.__dict__`.
- `test_fallback_renderer_no_build_widget_override` — same for `FallbackRenderer`.
- `test_search_renderer_le_100_uses_base` — `SearchRenderer(payload, cls).build_widget()` with
  `metadata={"hit_count": 3}` returns a `CopyableRichLog`, not a `VirtualSearchList`; the log's
  written content (spy on `.write`) equals the `build()` return value exactly once; AND the written
  `Text` object contains highlighted spans for the query term (asserts highlighting survived the delegation).
- `test_no_redundant_build_widget_overrides` — policy test: iterates every class in `REGISTRY` from
  `body_renderers/__init__.py`; for each class that defines `build_widget` in `__dict__`, parses its
  AST via `inspect.getsource` + `ast.parse`; walks all `ast.Call` nodes in the method body and asserts
  at least one `ast.Call` node calls something other than `CopyableRichLog` (i.e. the override
  instantiates a widget type besides the default log — `VirtualSearchList`, `Static`, etc.).

---

## G-4 — Sticky per-panel `[c copy · o open]` footer

### Problem

`CopyableRichLog` exposes copy via selection, and several renderers support "open in $EDITOR"
implicitly, but nothing in the body advertises either. Users never learn the affordance.

### Fix

Add a tiny `BodyFooter(Static)` widget in `_grammar.py` that renders a single-line sticky
(`dock: bottom`) footer:

```
[c] copy · [o] open in $EDITOR
```

- `BodyFooter.on_mount` calls `self._colors = SkinColors.from_app(self.app)` (one-time). `render()` uses `self._colors.muted` for key badge styling; falls back to `SkinColors.default().muted` if `_colors is None` (unmounted in tests).
- `accessibility_mode()` on → `·` → `-` (via `glyph()` helper).
- Hidden under `HermesApp.density-compact` and while streaming (via `ToolPanel.--streaming` CSS).

### Wiring — `_swap_renderer` (`tool_panel/_completion.py:194`)

The real renderer-mount call site is `_swap_renderer`. After this fix, lines 203–206 become:

```python
# _completion.py:_swap_renderer — add app= and BodyFooter mount (deduped)
renderer = new_renderer_cls(payload, cls_result, app=self.app)  # ← was: no app=
new_widget = renderer.build_widget()
self._body_pane.mount(new_widget)
if getattr(payload, "category", None) != ToolCategory.EMPTY:
    from hermes_cli.tui.body_renderers._grammar import BodyFooter
    # Remove existing footer first (force_renderer re-enters _swap_renderer on live panels)
    for old_footer in self._body_pane.query(BodyFooter):
        old_footer.remove()
    self._body_pane.mount(BodyFooter())
```

`force_renderer` in `_actions.py:629` also calls `_swap_renderer` — the dedup guard prevents duplicate footers when the renderer is swapped on an already-complete panel.

### `ToolPanel.--streaming` class lifecycle

- **Added:** `ToolRenderingService.open_streaming_tool_block` (`services/tools.py`) — add `panel.add_class("--streaming")` after the panel is retrieved/created. This is where the live streaming block is started.
- **Removed:** `_completion.py:_maybe_swap_renderer` (line 214) — add `self.remove_class("--streaming")` as the very first line of the method, before any early returns. This covers ALL categories including SHELL/TEXT/EMPTY (which early-return before reaching `_swap_renderer`). Do NOT put it only in `_swap_renderer` — SHELL tools never call `_swap_renderer` and the class would persist.
- **DOM nesting:** `BodyFooter` is mounted in `_body_pane`, which is a direct child of `ToolPanel`. The selector `ToolPanel.--streaming BodyFooter { display: none; }` correctly targets any `BodyFooter` descendant.

### TCSS

```css
BodyFooter {
    dock: bottom;
    height: 1;
    color: $text-muted 70%;
    padding: 0 1;
}
HermesApp.density-compact BodyFooter { display: none; }
ToolPanel.--streaming BodyFooter { display: none; }
```

### Tests (6)

- `test_body_footer_renders_keys` — `BodyFooter().render()` plain text is `"[c] copy · [o] open in $EDITOR"` (or ASCII equivalent under `HERMES_NO_UNICODE=1`).
- `test_body_footer_accessibility_ascii` — `monkeypatch.setenv("HERMES_NO_UNICODE", "1")`; render contains `"[c] copy - [o] open in $EDITOR"`.
- `test_body_footer_hidden_when_streaming` — mount a `ToolPanel`, add `"--streaming"` class to the panel (simulating `open_streaming_tool_block`), then mount a `BodyFooter` as a child; `query_one(BodyFooter).display == False`.
- `test_body_footer_visible_after_complete` — mount a `ToolPanel` with `--streaming` class and a `BodyFooter` child; assert `display == False`; call `panel.remove_class("--streaming")`; assert `display == True`. (Tests the CSS rule directly, not the lifecycle wiring.)
- `test_body_footer_hidden_compact` — add `density-compact` class; footer hidden via CSS.
- `test_body_footer_not_mounted_empty_category` — payload with `category=EMPTY`; `ToolPanel.query(BodyFooter)` is empty.

---

## Implementation order

1. **G-1** first — glyph/header helpers with no dependencies; all other specs import from here.
2. **G-2** — `SkinColors` + new skin vars + 3-edit enforcement. Blocks DiffRenderer/CodeRenderer/LogRenderer fixes in other specs.
3. **G-3** — mechanical deletion; lowest risk; do after G-1/G-2 so the `_grammar.py` imports resolve.
4. **G-4** — `BodyFooter` + `ToolPanel` wiring; independent of 1–3 but shares glyph helpers.

Between G-2 and G-3: run `tests/tui/test_css_var_single_source.py` (T1/T2/T3) to confirm the new vars are declared correctly in all four places.

---

---

## Review — Pass 1 (2026-04-24) — RESOLVED

All H1–H4, M1–M3, L1 issues fixed. L2 (SkinColors defaults) acknowledged low-risk; test checks hex format only.

## Review — Pass 2 (2026-04-24) — RESOLVED

All M1–M3, L1 issues fixed above. No HIGH issues in pass 2.

## Review — Pass 3 (2026-04-24) — RESOLVED

Fixed: `--streaming` removal moved to `_maybe_swap_renderer` top (catches SHELL/TEXT/EMPTY early-return paths). Fixed: `test_body_footer_visible_after_complete` rewritten to test CSS rule directly instead of calling `set_result_summary` with a live payload.

**Final score: 9.5 / 10** — zero HIGH/MEDIUM issues remaining. One acknowledged limitation: `SkinColors.default()` field values are not pinned to specific hex constants (test checks format only). Implementer has latitude on default palette; document in `COMPONENT_VAR_DEFAULTS` or inline comments at implementation time.

---

## Test file layout

```python
# tests/tui/test_render_visual_grammar.py

class TestGlyphs: ...                       # 2 tests (G-1)
class TestBuildPathHeader: ...              # 3 tests (G-1)
class TestBuildGutterAndRule: ...           # 2 tests (G-1)
class TestSkinColors: ...                   # 5 tests (G-2)
class TestSkinVarDeclarations: ...          # 1 test  (G-2)
class TestBuildWidgetCollapse: ...          # 4 tests (G-3, includes policy test)
class TestBodyFooter: ...                   # 6 tests (G-4)
# Total: 23 tests
```

All tests are pure-unit — `SimpleNamespace`/`MagicMock` for payload+cls_result+app. No `run_test`
except for the `BodyFooter` mount-order tests (two of them); they use a minimal `App` that yields a
`ToolPanel` directly.
