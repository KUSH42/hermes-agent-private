# TUI Design 01 — Tool Panel Affordances Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** TOOL-1, TOOL-2, TOOL-3, TOOL-4
**Test file:** `tests/tui/test_tool_panel_affordances.py`
**Estimated tests:** 6

---

## Summary

Fix the highest-impact tool panel affordance failures from the design audit: clickable footer chips that silently do nothing, a collapsed action strip that advertises the wrong key action, header feedback that disappears under narrow widths, and static file previews that ignore the configured syntax theme.

---

## TOOL-1 — Footer action chips are clickable but most do nothing

### Problem

`hermes_cli/tui/tool_panel/_footer.py:L37-L42` declares nine implemented footer action kinds:

```python
_IMPLEMENTED_ACTIONS: frozenset[str] = frozenset({
    "copy_body", "open_first", "copy_err", "copy_paths", "retry",
    "copy_invocation", "copy_urls",
    "edit_cmd", "open_url",
})
```

`hermes_cli/tui/tool_panel/_footer.py:L424-L440` only routes four of them,
and the map is local to `FooterPane.on_button_pressed()`:

```python
_CHIP_ACTION_MAP = {
    "retry":      getattr(panel, "action_retry", None),
    "copy_err":   getattr(panel, "action_copy_err", None),
    "open_first": getattr(panel, "action_open_primary", None),
    "copy_body":  getattr(panel, "action_copy_body", None),
}
```

Users can click rendered chips for copy paths, copy invocation, copy URLs, edit command, and open URL, but those clicks silently do nothing.

### Fix

Add a module-level action map in `hermes_cli/tui/tool_panel/_footer.py`
so the route table is inspectable without duplicating dispatch internals in
tests:

```python
ACTION_KIND_TO_PANEL_METHOD: dict[str, str] = {
    "retry": "action_retry",
    "copy_err": "action_copy_err",
    "open_first": "action_open_primary",
    "copy_body": "action_copy_body",
    "copy_paths": "action_copy_paths",
    "copy_invocation": "action_copy_invocation",
    "copy_urls": "action_copy_urls",
    "edit_cmd": "action_edit_cmd",
    "open_url": "action_open_url",
}
```

`open_first` intentionally maps to `action_open_primary`, not
`action_open_first`, because the panel's primary-open behavior already owns
the "first artifact" path.

Route every action kind admitted by `_IMPLEMENTED_ACTIONS` through
`ACTION_KIND_TO_PANEL_METHOD`. Keep `event.stop()` after dispatch. If the
method name is missing from the map or the panel doesn't expose the mapped
handler, flash explicit feedback with
`panel._flash_header("Action unavailable", tone="error")` when `panel` is
mounted, using `getattr(panel, "is_mounted", False)` as the mounted guard. If
the handler raises, do not swallow the failure silently: flash
`panel._flash_header("Action failed", tone="error")` when mounted, then
re-raise the exception so test failures and real defects stay visible.

### Behavior table

| Rendered action kind | Click result |
|----------------------|--------------|
| `copy_paths` | Calls `ToolPanel.action_copy_paths()` |
| `copy_invocation` | Calls `ToolPanel.action_copy_invocation()` |
| `copy_urls` | Calls `ToolPanel.action_copy_urls()` |
| `edit_cmd` | Calls `ToolPanel.action_edit_cmd()` |
| `open_url` | Calls `ToolPanel.action_open_url()` |
| Missing mapped handler | Flashes `Action unavailable` with `tone="error"` when the panel is mounted |
| Handler raises | Flashes `Action failed` with `tone="error"` when the panel is mounted, then re-raises |

### Tests (2)

- `test_footer_action_chip_routes_every_rendered_action` — render one footer
  button for every `_IMPLEMENTED_ACTIONS` kind, click each, and assert the
  mapped `ToolPanel.action_*` method is called. Assert `open_first` calls
  `action_open_primary`. In the same test, use a mounted fake panel to assert
  a missing mapped handler calls
  `_flash_header("Action unavailable", tone="error")`, and a raising handler
  calls `_flash_header("Action failed", tone="error")` before the exception
  propagates.
- `test_footer_action_map_covers_implemented_actions` — assert
  `_IMPLEMENTED_ACTIONS - set(ACTION_KIND_TO_PANEL_METHOD) == set()` and
  `set(ACTION_KIND_TO_PANEL_METHOD) - _IMPLEMENTED_ACTIONS == set()`.

---

## TOOL-2 — Collapsed file action strip advertises the wrong `c` action

### Problem

`hermes_cli/tui/tool_panel/_footer.py:L53-L63` advertises `c diff` for file panels:

```python
ToolCategory.FILE: [("o", "open"), ("y", "copy"), ("c", "diff"), ("?", "keys")]
```

`hermes_cli/tui/tool_panel/_core.py:L70-L88` binds `c` to copy body:

```python
Binding("c", "copy_body", "Copy output", show=False)
```

The visual hint and actual key behavior disagree.

### Fix

Change the file collapsed action strip label to match the existing binding:

```python
ToolCategory.FILE: [("o", "open"), ("y", "copy"), ("c", "copy"), ("?", "keys")]
```

Do not introduce a new diff action in this spec; the minimal fix removes the false affordance.

### Tests (1)

- `test_collapsed_file_strip_c_label_matches_binding` — build a file-category collapsed strip and assert it contains `c copy` and not `c diff`.

---

## TOOL-3 — Header copy/open feedback is dropped before lower-value hero text

### Problem

`hermes_cli/tui/tool_blocks/_header.py:L33-L62` contains a special case in `_trim_tail_segments()` that removes `flash` when the only tail segments are `hero` and `flash`:

```python
if total_w > budget and names <= {"hero", "flash"} and "flash" in names:
    for i in reversed(range(len(result))):
        if result[i][0] == "flash":
            total_w -= result[i][1].cell_len
            result.pop(i)
            break
```

This contradicts the intended `_DROP_ORDER`, where `flash` is last so copy/open feedback survives longest.

### Fix

Remove the special case entirely, or change it to drop `hero` first:

```python
if total_w > budget and names <= {"hero", "flash"} and "hero" in names:
    for i in reversed(range(len(result))):
        if result[i][0] == "hero":
            total_w -= result[i][1].cell_len
            result.pop(i)
            break
```

Preferred fix: delete the special case and rely on `_DROP_ORDER`, after confirming current `_DROP_ORDER` still puts `flash` last.

### Tests (1)

- `test_tool_header_flash_survives_hero_under_narrow_budget` — pass `hero`
  and `flash` segments to `_trim_tail_segments()` with a cell-width budget
  that can fit `flash` but not both segments. Use
  `budget = flash.cell_len`, or any value where
  `flash.cell_len <= budget < hero.cell_len + flash.cell_len`, and assert
  `flash` remains while `hero` is dropped.

---

## TOOL-4 — Static file previews ignore configured syntax theme

### Problem

`hermes_cli/tui/tool_blocks/_block.py:L184-L193` hardcodes Monokai for static file previews:

```python
rl.write(Syntax(
    "\n".join(self._plain_lines),
    lang,
    line_numbers=True,
    theme="monokai",
))
```

`hermes_cli/tui/overlays/config.py:L640-L645` persists user syntax changes to
`display.skin_overrides.vars.preview-syntax-theme`. Existing preview and
render paths read `preview-syntax-theme`. After the user changes syntax theme
in ConfigOverlay, this static file preview path still renders with Monokai
because it doesn't read that configured value.

### Fix

Resolve syntax theme from app CSS/config variables before falling back. Read
`preview-syntax-theme` first because it is the key ConfigOverlay persists and
the existing preview/render paths consume. `syntax-theme` is only an optional
legacy fallback:

```python
theme = "monokai"
try:
    css = self.app.get_css_variables()
    theme = css.get("preview-syntax-theme") or css.get("syntax-theme") or theme
except Exception:
    # Best-effort theme lookup only; rendering must still fall back to Monokai.
    pass
```

Use `theme=theme` in `Syntax(...)`. Do not add new TCSS vars unless they are declared in `hermes.tcss` and `COMPONENT_VAR_DEFAULTS` at parse time.

### Tests (2)

- `test_static_toolblock_file_preview_uses_configured_preview_syntax_theme` —
  set app CSS variables to `{"preview-syntax-theme": "nord",
  "syntax-theme": "monokai"}`, render a Python file block, and assert
  `Syntax` receives `theme="nord"`. In the same test, assert
  `{"syntax-theme": "dracula"}` is accepted only when
  `preview-syntax-theme` is absent.
- `test_static_toolblock_file_preview_falls_back_to_monokai` — render without CSS variables and assert fallback theme is `monokai`.

---

## Implementation order

1. TOOL-1 first — fixes a critical silent no-op and establishes action routing coverage.
2. TOOL-2 second — trivial label correction and no dependency on other changes.
3. TOOL-3 third — isolated header priority fix with one pure-function test.
4. TOOL-4 last — renderer/theme path needs more careful mocking but does not block the affordance bugs.

---

## Test file layout

```python
# tests/tui/test_tool_panel_affordances.py

class TestFooterActionRouting: ...  # 2 tests
class TestCollapsedActionStrip: ... # 1 test
class TestToolHeaderTrim: ...       # 1 test
class TestStaticFileSyntaxTheme: ...# 2 tests
# Total: 6 tests
```

Use targeted widget/method tests and mocks. Do not run the full TUI suite.
