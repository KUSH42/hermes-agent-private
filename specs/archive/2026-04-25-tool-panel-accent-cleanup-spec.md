# Tool Panel — Accent Cleanup Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool-call audit UI finding: `ToolAccent` removed from compose but stale CSS/tests still expect it.
**Test file:** `tests/tui/test_tool_panel_accent_contract.py`
**Estimated tests:** 8

---

## Summary

Retire `ToolAccent` as a widget and formalize the current `ToolPanel` border-left
styling as the single accent system. This spec does not bring `ToolAccent` back.
It removes stale code, stale TCSS, and stale tests while preserving the visible
category and error signal users already see through `tool-panel--accent`,
`category-*`, and `tool-panel--error` classes.

---

## AC-HIGH-01 — Delete the stale `ToolAccent` contract

### Problem

`ToolPanel.compose()` no longer yields `ToolAccent`, but the repository still
contains `tool_accent.py`, TCSS selectors for `ToolAccent`, and tests that assert
the widget exists.

Current `ToolPanel` compose tree:

```python
# hermes_cli/tui/tool_panel/_core.py  (def compose)
def compose(self) -> ComposeResult:
    self._collapsed_strip = _CollapsedActionStrip()
    self._body_pane = BodyPane(self._block, category=self._category)
    self._footer_pane = FooterPane()
    self._hint_row = Static("", classes="--focus-hint")
    yield self._collapsed_strip
    yield self._body_pane
    yield self._footer_pane
    yield self._hint_row
```

Stale TCSS — two locations in `hermes_cli/tui/hermes.tcss`:

```css
/* Location 1 — compact-density rule (search: "density-compact ToolAccent") */
HermesApp.density-compact ToolAccent                   { display: none; }

/* Location 2 — widget state rules (search: "ToolAccent {") */
/* ToolAccent widget replaces v2 border-left AND inline ┊ from ToolHeader. */
ToolAccent              { background: $primary 15%; }
ToolAccent.-streaming   { background: $accent; }
ToolAccent.-ok          { background: $success; }
ToolAccent.-error       { background: $error; }
ToolAccent.-warning     { background: $warning; }
ToolAccent.-muted       { background: $primary 8%; }

ToolPanel.--completing > ToolAccent {
    background: $primary 25%;
}
```

The current targeted run fails four tests in `tests/tui/test_tool_accent.py`
because they still query for `ToolAccent`.

### Fix

Delete the widget contract rather than restoring it.

Required changes:

- Delete `hermes_cli/tui/tool_accent.py`.
- Remove the compact-density rule from `hermes.tcss`
  (`HermesApp.density-compact ToolAccent { display: none; }`).
- Remove the widget state block from `hermes.tcss`: the comment
  `/* ToolAccent widget replaces v2 border-left AND inline ┊ from ToolHeader. */`
  plus all `ToolAccent { … }` and `ToolPanel.--completing > ToolAccent { … }` rules.
- Delete `tests/tui/test_tool_accent.py` (replaced by the new contract test file).
- Remove any import or type reference to `ToolAccent`; after the change
  `grep -r "ToolAccent\|tool_accent" hermes_cli/` must return no results.

Do not add `ToolAccent` back to `ToolPanel.compose()`.

### Tests (3)

All three are pure-Python (no pilot/app mounting needed).

- `test_tool_panel_core_source_has_no_tool_accent` — read
  `hermes_cli/tui/tool_panel/_core.py` as text; assert neither `"ToolAccent"`
  nor `"tool_accent"` appears in the file. (Do not import `ToolAccent` — it
  will not exist after AC-HIGH-01. A runtime compose check is not viable because
  calling `compose()` on an uninitiated widget raises `AttributeError`; `__init__`
  sets the required `_block` / `_category` attributes.)
- `test_tool_accent_module_removed` — `importlib.import_module("hermes_cli.tui.tool_accent")`
  raises `ModuleNotFoundError`.
- `test_no_tool_accent_tcss_selectors` — read `hermes_cli/tui/hermes.tcss` as text;
  assert `"ToolAccent"` does not appear anywhere in the file content.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| New streaming tool panel | Any category | No `ToolAccent` child exists. |
| New streaming tool panel | Category known | Panel has `tool-panel--accent` and `category-{value}` classes. |
| Completed success | Summary is not error | Panel keeps category accent and does not add `tool-panel--error`. |
| Completed error | Summary is error | Panel adds `tool-panel--error`, and TCSS error border-left is the visual error accent. |

---

## AC-MED-01 — Make border-left the explicit visual accent contract

### Problem

The active visual accent system is already `ToolPanel` class-based TCSS, but
the now-deleted comment described `ToolAccent` as replacing the border-left
system. That makes future maintainers think the missing widget is a regression.

Current active TCSS (search anchor: `"ToolPanel.tool-panel--accent"`):

```css
ToolPanel.tool-panel--accent                 { border-left: vkey $accent 30%; }
ToolPanel.category-file.tool-panel--accent   { border-left: vkey $accent 80%; }
ToolPanel.category-shell.tool-panel--accent  { border-left: vkey $warning 80%; }
ToolPanel.category-code.tool-panel--accent   { border-left: vkey $primary 80%; }
ToolPanel.category-search.tool-panel--accent { border-left: vkey $primary 60%; }
ToolPanel.category-web.tool-panel--accent    { border-left: vkey $success 80%; }
ToolPanel.category-agent.tool-panel--accent  { border-left: vkey $accent 40%; }
ToolPanel.category-mcp.tool-panel--accent    { border-left: vkey #9b59b6 80%; }
ToolPanel.category-vision.tool-panel--accent { border-left: vkey $tool-vision-accent 80%; }
ToolPanel.tool-panel--error                  { border-left: vkey $error 80%; }
```

### Fix

Insert an explicit border-left contract comment immediately before the
`ToolPanel.tool-panel--accent` rule block (the first line of the block above):

```css
/* --- Tool panel accent contract ---
 * ToolPanel uses one class-driven border-left accent.
 * Do not add a separate ToolAccent rail; category-* and tool-panel--error are
 * the single visual state source for category and error emphasis. */
```

Keep the existing border-left rules unchanged. Do not introduce a second rail,
inline gutter, or nested accent widget.

Ensure `ToolPanel.on_mount()` remains the single place that adds
`tool-panel--accent` and `category-{value}`:

```python
# hermes_cli/tui/tool_panel/_core.py  (def on_mount)
self.add_class(f"category-{self._category.value}")
self.add_class("tool-panel--accent")
```

### Tests (3)

All three require pilot mounting via `app.run_test()`.

- `test_streaming_panel_has_border_accent_classes` — mount a `ToolPanel` wrapping
  a streaming block for category `shell`; assert the panel has both
  `tool-panel--accent` and `category-shell` classes.
- `test_error_summary_sets_error_accent_class` — mount a panel, then call
  `panel.set_result_summary(ResultSummaryV4(primary=None, exit_code=1, is_error=True))`;
  assert the panel has `tool-panel--error`.
- `test_success_summary_clears_error_accent_class` — mount a panel, call
  `set_result_summary(ResultSummaryV4(primary=None, exit_code=1, is_error=True))`
  to put it in error state, then call
  `set_result_summary(ResultSummaryV4(primary=None, exit_code=0, is_error=False))`;
  assert `tool-panel--error` is absent and `tool-panel--accent` is still present.

### Behavior table

| Input | Category | Expected class contract |
|-------|----------|-------------------------|
| `bash` panel | shell | `tool-panel--accent category-shell` |
| `write_file` panel | file | `tool-panel--accent category-file` |
| `web_search` panel | search | `tool-panel--accent category-search` |
| Error summary | any | `tool-panel--error` overrides border color. |

---

## AC-LOW-01 — Update stale references and test names

### Problem

The failing test names and stale TCSS comments encode the old architecture. Even
after deleting the widget, future searches for "accent" need to point to the
border-left contract rather than a deleted rail.

### Fix

Delete `tests/tui/test_tool_accent.py` (handled in AC-HIGH-01) and create
`tests/tui/test_tool_panel_accent_contract.py` with the 8 tests described in
this spec. Keep assertions about user-visible state, not implementation widgets.

After implementation, verify no stale references remain in production code:

```bash
grep -r "ToolAccent\|tool_accent\|single-source vertical gutter rail\|replaces v2 border-left" \
     hermes_cli/ tests/
```

Allowed remaining references after implementation:

- The completed spec file itself.
- Historical project memory files that explicitly describe old behavior, if
  updating them is out of scope for the implementation PR.

### Tests (2)

Both are pure-Python file-content scans using `pathlib`.

- `test_no_tool_accent_production_references` — walk all `.py` and `.tcss` files
  under `hermes_cli/` and assert none contains the string `"ToolAccent"` or
  `"tool_accent"`.
- `test_old_test_file_deleted_new_file_exists` — assert
  `tests/tui/test_tool_accent.py` does not exist and
  `tests/tui/test_tool_panel_accent_contract.py` does exist.

---

## Implementation order

1. AC-HIGH-01 first — delete stale widget code and old widget-based tests so the
   repository stops asserting a removed implementation.
2. AC-MED-01 second — preserve and document the border-left class contract.
3. AC-LOW-01 last — clean up names, comments, and search references.

---

## Test file layout

```python
# tests/tui/test_tool_panel_accent_contract.py

class TestNoToolAccentWidget: ...       # 3 tests  (AC-HIGH-01; pure-Python source scans)
class TestBorderAccentContract: ...     # 3 tests  (AC-MED-01; all 3 need pilot)
class TestReferenceCleanup: ...         # 2 tests  (AC-LOW-01; pure-Python)
# Total: 8 tests
```

Use `app.run_test()` pilot for all three tests in `TestBorderAccentContract`.
All other tests are pure-Python (import checks, file-content scans, pathlib
walks) — no pilot needed.

Do not run the full TUI suite for this spec; targeted run:

```
pytest tests/tui/test_tool_panel_accent_contract.py \
       tests/tui/test_tool_panel.py::test_streaming_tool_block_wrapped_in_tool_panel
```
