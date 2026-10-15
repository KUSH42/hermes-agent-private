# TUI `body_renderers/` Migration Spec

**Item:** 7 — consolidate two BodyRenderer systems, delete legacy `body_renderer.py`  
**Branch:** `worktree-tui-audit-fixes` → merge to `feat/textual-migration`  
**Risk:** Medium — touches 4 source files + deletes one; streaming render path must stay intact

---

## Background

Two parallel `BodyRenderer` systems exist:

### Legacy — `body_renderer.py` (549 L)

Stateless singletons. Per-line streaming API.

```
BodyRenderer (base)
  .for_category(ToolCategory) → BodyRenderer  ← factory classmethod
  .render_stream_line(raw, plain, **kw)
  .finalize(all_plain, **kw)
  .preview(all_plain, max_lines)
  .extract_sidecar(tool_call, all_plain)
ShellRenderer, CodeRenderer, FileRenderer, SearchRenderer,
WebRenderer, AgentRenderer, TextRenderer, MCPBodyRenderer,
PlainBodyRenderer
```

`FileRenderer` specifically adds:
```
  .render_diff_line(plain) → Text | None
```

`CodeRenderer` adds:
```
  .highlight_line(line, theme) → str
  .finalize_code(code, theme, bg) → ConsoleRenderable | None
```

### New — `body_renderers/` (ABC-based, Phase C)

Instantiated with payload. Single `build()` call.

```
BodyRenderer (ABC, base.py)
  .can_render(cls_result, payload) → bool   ← classmethod
  .build() → ConsoleRenderable
  .build_widget() → Widget
  .refresh_incremental(chunk)
pick_renderer(cls_result, payload) → type[BodyRenderer]   ← in __init__.py
```

### The problem

Seven call sites in the streaming path still import from legacy:

| File | Line | Usage |
|---|---|---|
| `tool_panel.py` | 115–116 | `for_category(cat)` → streaming instance |
| `tool_panel.py` | 122 | `PlainBodyRenderer()` → fallback |
| `execute_code_block.py` | 294 | `for_category(CODE).highlight_line(line, theme)` |
| `execute_code_block.py` | 347 | `for_category(CODE).finalize_code(code, theme, bg)` |
| `tool_blocks/_block.py` | 124–126 | `for_category(FILE).render_diff_line(plain)` |
| `write_file_block.py` | 173–177 | `for_category(FILE).render_stream_line(line, line, lang=lang)` |
| `write_file_block.py` | 254–258 | `for_category(FILE).finalize(lines, lang=lang)` |

The two systems serve genuinely different roles:
- **Legacy streaming API** — per-line progressive rendering during live tool execution (`WriteFileBlock`, `ExecuteCodeBlock`, `ToolBlock`)
- **New build API** — post-hoc rich rendering after tool completion (`ToolPanel`)

The migration must **not** unify the APIs — the streaming paradigm is intentional and used correctly. The goal is a clean module boundary, not API consolidation.

---

## Migration strategy

Move legacy classes into `body_renderers/` as a first-class streaming module, make `body_renderer.py` a thin backward-compat shim, migrate call sites to import from `body_renderers`, then delete the shim.

---

## Phase A — Move legacy classes to `body_renderers/streaming.py`

Create `hermes_cli/tui/body_renderers/streaming.py` containing everything currently in `body_renderer.py` except the module docstring changes:

- `BodyRenderer` (legacy base, renamed to `StreamingBodyRenderer` — see note below)
- `ShellRenderer`, `CodeRenderer`, `FileRenderer`, `SearchRenderer`
- `WebRenderer`, `AgentRenderer`, `TextRenderer`, `MCPBodyRenderer`
- `PlainBodyRenderer`
- `_lazy_for_category` patch
- All module-level constants and helpers

**Naming**: the legacy `BodyRenderer` conflicts with the ABC `BodyRenderer` in `base.py`. Rename the legacy class to `StreamingBodyRenderer` inside `streaming.py`. Update all internal references:

- Subclass declarations: `class ShellRenderer(BodyRenderer):` → `class ShellRenderer(StreamingBodyRenderer):` (applies to all 9 subclasses)
- `_lazy_for_category` patch (line 544 in legacy): `BodyRenderer.for_category = _lazy_for_category  # type: ignore[method-assign]` → `StreamingBodyRenderer.for_category = _lazy_for_category  # type: ignore[method-assign]`. **This line is critical** — if left as `BodyRenderer.for_category`, Python will resolve `BodyRenderer` as the ABC from `base.py` and silently patch the wrong class.
- `_orig_for_category` capture (line 533): `BodyRenderer.for_category.__func__` → `StreamingBodyRenderer.for_category.__func__`; the `# type: ignore[attr-defined]` comment stays.
- Type annotations inside `_build_renderers()` and `_RENDERERS` dict: `dict[ToolCategory, type[BodyRenderer]]` → `dict[ToolCategory, type[StreamingBodyRenderer]]`
- Module-level constants and helpers (`_DIFF_HEADER_RE`, `_DIFF_ARROW_RE`, `_LANG_MAP`, `_lang_for_path()`, `_render_web_search_results()`) move unchanged — no renaming required.

Update `body_renderers/__init__.py` to also export:
```python
from hermes_cli.tui.body_renderers.streaming import (
    StreamingBodyRenderer,
    PlainBodyRenderer,
    ShellRenderer,
    CodeRenderer,
    FileRenderer,
    SearchRenderer as _LegacySearchRenderer,
    WebRenderer,
    AgentRenderer,
    TextRenderer,
    MCPBodyRenderer,
)
```

Do **not** add `_LegacySearchRenderer` to `__all__` — it is private to avoid exporting two `SearchRenderer` implementations from the same package. The existing ABC `SearchRenderer` (from `body_renderers/search.py`) remains the public one. Add all other streaming exports to `__all__`.

Make `body_renderer.py` a shim (replaces the 549-line file):
```python
"""Backward-compat shim — import from hermes_cli.tui.body_renderers.streaming instead."""
from hermes_cli.tui.body_renderers.streaming import (
    StreamingBodyRenderer as BodyRenderer,
    PlainBodyRenderer,
    ShellRenderer,
    CodeRenderer,
    FileRenderer,
    SearchRenderer,
    WebRenderer,
    AgentRenderer,
    TextRenderer,
    MCPBodyRenderer,
)

__all__ = [
    "BodyRenderer", "PlainBodyRenderer", "ShellRenderer", "CodeRenderer",
    "FileRenderer", "SearchRenderer", "WebRenderer", "AgentRenderer",
    "TextRenderer", "MCPBodyRenderer",
]
```

**No call sites change in Phase A.** All existing imports `from hermes_cli.tui.body_renderer import BodyRenderer` still work — the shim re-exports `StreamingBodyRenderer` as `BodyRenderer`.

### Validation

```bash
python3 -c "from hermes_cli.tui.body_renderer import BodyRenderer, PlainBodyRenderer; print('shim OK')"
python3 -c "from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer; print('streaming OK')"
python3 -c "from hermes_cli.tui.app import HermesApp; print('app OK')"
```

---

## Phase B — Migrate call sites to import from `body_renderers`

Update each of the 7 import sites to use `body_renderers.streaming` directly:

### `tool_panel.py:115–122`

```python
# Before
from hermes_cli.tui.body_renderer import BodyRenderer
self._renderer = BodyRenderer.for_category(category)
...
from hermes_cli.tui.body_renderer import PlainBodyRenderer
self._renderer = PlainBodyRenderer()

# After
from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
self._renderer = StreamingBodyRenderer.for_category(category)
...
from hermes_cli.tui.body_renderers.streaming import PlainBodyRenderer
self._renderer = PlainBodyRenderer()
```

### `execute_code_block.py:292–295`

```python
# Before
from hermes_cli.tui.body_renderer import BodyRenderer
renderer = BodyRenderer.for_category(ToolCategory.CODE)
return renderer.highlight_line(line, theme)

# After
from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
renderer = StreamingBodyRenderer.for_category(ToolCategory.CODE)
return renderer.highlight_line(line, theme)
```

### `execute_code_block.py:345–348`

```python
# Before
from hermes_cli.tui.body_renderer import BodyRenderer
renderer = BodyRenderer.for_category(ToolCategory.CODE)
renderable = renderer.finalize_code(code, theme=theme, bg=bg)

# After
from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
renderer = StreamingBodyRenderer.for_category(ToolCategory.CODE)
renderable = renderer.finalize_code(code, theme=theme, bg=bg)
```

### `tool_blocks/_block.py:122–128`

```python
# Before
from hermes_cli.tui.body_renderer import BodyRenderer
return BodyRenderer.for_category(ToolCategory.FILE).render_diff_line(plain)

# After
from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
return StreamingBodyRenderer.for_category(ToolCategory.FILE).render_diff_line(plain)
```

### `write_file_block.py:173–177`

```python
# Before
from hermes_cli.tui.body_renderer import BodyRenderer
renderer = BodyRenderer.for_category(ToolCategory.FILE)
renderable = renderer.render_stream_line(line, line, lang=lang)

# After
from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
renderer = StreamingBodyRenderer.for_category(ToolCategory.FILE)
renderable = renderer.render_stream_line(line, line, lang=lang)
```

### `write_file_block.py:254–258`

```python
# Before
from hermes_cli.tui.body_renderer import BodyRenderer
renderer = BodyRenderer.for_category(ToolCategory.FILE)
renderable = renderer.finalize(self._content_lines, lang=lang)

# After
from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
renderer = StreamingBodyRenderer.for_category(ToolCategory.FILE)
renderable = renderer.finalize(self._content_lines, lang=lang)
```

### Validation

```bash
python3 -c "from hermes_cli.tui.app import HermesApp; print('OK')"
grep -rn "from hermes_cli.tui.body_renderer import" hermes_cli/tui/ --include="*.py"
# expect: 0 hits (shim is the only remaining user, and it imports from streaming)
```

---

## Phase C — Delete `body_renderer.py`

Once all call sites use `body_renderers.streaming` directly, the shim has no non-test importers.

1. Verify no remaining imports:
   ```bash
   grep -rn "from.*body_renderer import\|import body_renderer" hermes_cli/ tests/ --include="*.py" | grep -v __pycache__ | grep -v "body_renderers"
   ```
   Expect 0 hits outside `body_renderer.py` itself.

2. Delete `body_renderer.py`.

3. Check tests:
   ```bash
   grep -rn "body_renderer" tests/ --include="*.py" | grep -v "body_renderers"
   ```
   Update any test imports found to use `body_renderers.streaming`.

### Validation

```bash
python3 -c "from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer; print('OK')"
python3 -c "from hermes_cli.tui.app import HermesApp; print('OK')"
ls hermes_cli/tui/body_renderer.py  # expect: No such file
```

---

## Tests

Run the test files that cover the migrated call sites:

```bash
python -m pytest \
  tests/tui/test_tool_blocks.py \
  tests/tui/test_tool_panel.py \
  tests/tui/test_execute_code_block.py \
  tests/tui/test_write_file_block.py \
  tests/tui/test_body_renderer.py \
  -x -q --override-ini="addopts="
```

Four test files import from `body_renderer.py` (legacy path) — update all imports to `body_renderers.streaming` in Phase C:
- `tests/tui/test_body_renderer.py`
- `tests/tui/test_body_renderers.py`
- `tests/tui/test_ux_phase1.py`
- `tests/tui/test_ux_phase4_p3.py`

---

## Acceptance criteria

- [ ] `body_renderers/streaming.py` exists and exports `StreamingBodyRenderer` + all subclasses
- [ ] `body_renderer.py` deleted
- [ ] Zero `from hermes_cli.tui.body_renderer import` lines in production code
- [ ] All 7 call sites use `from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer`
- [ ] No name collision between `StreamingBodyRenderer` (streaming base) and `BodyRenderer` (ABC base)
- [ ] `python3 -c "from hermes_cli.tui.app import HermesApp"` exits 0
- [ ] Targeted test suite passes
- [ ] `test_body_renderer.py` updated to import from `body_renderers.streaming`
