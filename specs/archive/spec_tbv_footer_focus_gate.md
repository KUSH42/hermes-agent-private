# TBV — Footer Focus Gate Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-09 HIGH-2 (tool footer rendering on non-focused block)
**Test file:** `tests/tui/test_tbv_footer_focus.py`
**Estimated tests:** ~13

---

## Summary

In screenshots 16:24:46 and 16:25:17, the `nav` ToolPanel renders its action-row footer (`Enter expand · c copy · * all · t as code · +2 more · F1 help · Y copy input`) while the composer holds focus and no tool block is being browsed. The CSS gate in `tool_panel/_core.py:161-164` lists four display-block rules for `.action-row`. Of the four, two reference CSS classes (`--browsed`, `--expanded`) that are **never set in Python code** — they are dead rules. The live gates are `:focus` (`_core.py:162`) and `:focus-within` (`hermes.tcss:921`). The `:focus-within` gate fires when any focusable descendant of `ToolPanel` receives focus — including `_CollapsedActionStrip` if `can_focus` is ever True. This spec identifies the leaking gate precisely, removes the dead CSS, and consolidates the surviving `.action-row` display-block rules to a single `:focus-within` selector in `hermes.tcss:921`.

---

## TBV-FF-H1 — Remove dead `--browsed` / `--expanded` CSS rules and confirm the live leak source

### Problem

`tool_panel/_core.py:163-164` and `_core.py:167-168` reference CSS classes `--browsed` and `--expanded` on `ToolPanel`. A codebase-wide search finds no `add_class("--browsed")` or `add_class("--expanded")` call in any Python file — these classes are never applied. The four CSS rules are therefore dead and can be removed without behaviour change.

The live footer-reveal gates are:
- `_core.py:162`: `ToolPanel:focus FooterPane.has-actions > .action-row { display: block; }`
- `hermes.tcss:921`: `ToolPanel:focus-within FooterPane.has-actions > .action-row { display: block; }`

The `:focus-within` rule fires when **any descendant** of `ToolPanel` holds focus. `_CollapsedActionStrip` (defined in `tool_panel/_footer.py:110`) extends `Static`; `Static` inherits `can_focus = False` from `Widget` by default, which prevents it from receiving keyboard focus. However, if any future change sets `can_focus = True` on `_CollapsedActionStrip` or another `ToolPanel` descendant, the `:focus-within` gate will activate even when the user intends focus to be elsewhere.

The audit screenshot indicates that the `nav` ToolPanel shows the footer while the composer (`InputBar`) holds focus, suggesting the `:focus-within` gate is triggering via an already-focusable descendant in the current code, or that the `:focus` rule is not clearing when focus leaves the panel. This issue confirms which descendant is at fault and removes the dead CSS.

### Fix

**Step 1 — Remove dead CSS rules from `tool_panel/_core.py:163-164` and `_core.py:167-168`.**

Remove these four lines from `DEFAULT_CSS` in `ToolPanel` (`_core.py:159-169`):

```python
# REMOVE these four lines:
ToolPanel.--browsed FooterPane.has-actions > .action-row { display: block; }
ToolPanel.--expanded FooterPane.has-actions > .action-row { display: block; }
ToolPanel.--browsed StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: block; }
ToolPanel.--expanded StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: block; }
```

After removal, `DEFAULT_CSS` retains only:

```python
DEFAULT_CSS = """
ToolPanel { height: auto; layout: vertical; }
ToolPanel FooterPane.has-actions > .action-row { display: none; }
ToolPanel:focus FooterPane.has-actions > .action-row { display: block; }
ToolPanel StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: none; }
ToolPanel:focus StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: block; }
"""
```

**Step 2 — Add an explicit `can_focus = False` guard to `_CollapsedActionStrip` in `tool_panel/_footer.py:110`.**

Add the class attribute immediately after the class declaration to prevent any future accidental focus propagation:

```python
class _CollapsedActionStrip(Static):
    """One-line action strip shown below header when panel is collapsed+focused."""
    can_focus = False  # TBV-FF-H1: must never receive keyboard focus — would trigger :focus-within on parent ToolPanel

    DEFAULT_CSS = """
    ...
    """
```

**Step 3 — Add diagnostic assertion in `ToolPanel.on_focus` and `ToolPanel.on_blur` in `_core.py`.**

After removing the dead CSS, add DEBUG-level log lines to confirm that `:focus` transitions fire correctly:

```python
def on_focus(self) -> None:
    _log.debug("TBV-FF-H1: ToolPanel %s gained focus", id(self))

def on_blur(self) -> None:
    _log.debug("TBV-FF-H1: ToolPanel %s lost focus", id(self))
```

These log lines confirm the `:focus` gate activates and clears as expected. They may be removed or promoted to TRACE after the fix is verified.

### Behavior table

| Gate | Trigger condition | Expected footer state | Actual (before fix) |
|------|------------------|-----------------------|---------------------|
| `:focus` (`_core.py:162`) | ToolPanel itself has keyboard focus | shown | shown (correct) |
| `:focus-within` (`hermes.tcss:921`) | Any ToolPanel descendant has focus | shown | shown — fires if descendant is focusable |
| `--browsed` (`_core.py:163`) | `--browsed` class on ToolPanel | shown | **never fires** (class never set) |
| `--expanded` (`_core.py:164`) | `--expanded` class on ToolPanel | shown | **never fires** (class never set) |

### Tests (6)

- `test_dead_browsed_css_class_never_applied` — assert no Python source file under `hermes_cli/tui/tool_panel/` contains the string `"--browsed"` outside of CSS string literals; regex `r'add_class\(.*--browsed'` returns zero matches across the directory tree.
- `test_dead_expanded_css_class_never_applied` — same for `"--expanded"` (excluding the body-container `.expanded` class which is legitimately set); regex `r'add_class\(.*--expanded'` returns zero matches.
- `test_collapsed_action_strip_can_focus_is_false` — instantiate `_CollapsedActionStrip()` (no app required); assert `_CollapsedActionStrip.can_focus is False`.
- `test_action_row_hidden_when_composer_focused` — pilot test: mount a completed `ToolPanel` + `InputBar` in a minimal app; send focus to `InputBar`; query `.action-row` from `ToolPanel` scope; assert `widget.styles.display == "none"` (or `widget.display is False`).
- `test_action_row_shown_when_tool_panel_focused` — pilot test: same setup; send focus to `ToolPanel`; assert `.action-row` has `display: block` (or `widget.display is True`).
- `test_on_focus_blur_logs_debug` — mock `_log.debug` on `ToolPanel`; call `on_focus()` and `on_blur()` directly on a stub instance; assert debug was called once each with a string containing `"TBV-FF-H1"`.

---

## TBV-FF-H2 — Remove the redundant `:focus` action-row rule, leaving a single `:focus-within` gate

### Problem

After H1, two live gates remain: `:focus` (`_core.py:162`) and `:focus-within` (`hermes.tcss:921`). Having the gate split across two files with different selectors means a future edit to one file does not update the other. The `:focus-within` rule in `hermes.tcss:921` was added with the comment (lines 912-919) that it exists to ensure the `.action-row` descendant re-applies when a child widget holds focus — but now that `_CollapsedActionStrip.can_focus = False` is explicit (H1), the only child widgets that can receive focus inside a `ToolPanel` are intentional navigable children (e.g., `VirtualSearchList`, `_HunkHeader`). For those, showing the footer via `:focus-within` is correct. The consolidation therefore must preserve `:focus-within` semantics while removing the duplicate `:focus` rule (which is subsumed by `:focus-within`).

### Fix

**Step 1 — Remove the redundant `:focus` action-row rule from `_core.py:162`.**

`:focus-within` is a superset of `:focus` (a focused element is within itself). Remove:

```python
# REMOVE this line from DEFAULT_CSS in _core.py:162:
ToolPanel:focus FooterPane.has-actions > .action-row { display: block; }
```

After this removal, the single surviving display gate is `hermes.tcss:921`:
```css
ToolPanel:focus-within FooterPane.has-actions > .action-row { display: block; }
```

**Step 2 — Leave the `ToolBodyContainer.expanded` `:focus` rule in `_core.py:166` untouched.**

`_core.py:166` (`ToolPanel:focus StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: block; }`) is the only surviving gate that controls body-expand on compact-success blocks. There is no `:focus-within` equivalent for this selector in `hermes.tcss`. Removing it without a replacement would break compact-success block expansion when any descendant (rather than the panel itself) holds focus. This rule is out of scope for this spec; H2 consolidates only the `.action-row` gate.

After H1 + H2 Step 1, the final `DEFAULT_CSS` state is:

```python
DEFAULT_CSS = """
ToolPanel { height: auto; layout: vertical; }
ToolPanel FooterPane.has-actions > .action-row { display: none; }
ToolPanel StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: none; }
ToolPanel:focus StreamingToolBlock.--compact-success ToolBodyContainer.expanded { display: block; }
"""
```

**Note on `hermes.tcss:797`** — `HermesApp.density-compact ToolPanel:focus-within FooterPane { display: block; }` is a separate display gate on `FooterPane` itself (not `.action-row`). It is out of scope for this spec and must not be modified.

### Behavior table

| Selector | File | Retained after H2? | Reason |
|----------|------|-------------------|--------|
| `ToolPanel:focus .action-row { display: block }` | `_core.py:162` | **No** — removed | Subsumed by `:focus-within` |
| `ToolPanel.--browsed .action-row { display: block }` | `_core.py:163` | **No** — removed in H1 | Dead class, never set |
| `ToolPanel.--expanded .action-row { display: block }` | `_core.py:164` | **No** — removed in H1 | Dead class, never set |
| `ToolPanel:focus-within .action-row { display: block }` | `hermes.tcss:921` | **Yes** | Live gate, correct semantics |

### Tests (4)

- `test_panel_active_shows_action_row_on_focus_within` — pilot test: mount a `ToolPanel` with a focusable child widget; focus the child (not the panel itself); assert `.action-row` has `display: block`.
- `test_panel_inactive_hides_action_row_when_no_focus` — pilot test: same setup, blur the child; assert `.action-row` has `display: none`.
- `test_focus_within_subsumes_focus_for_action_row` — static CSS rule analysis: grep `DEFAULT_CSS` in `ToolPanel` for `ToolPanel:focus FooterPane.has-actions > .action-row { display: block`; assert zero matches (rule was removed in H2).
- `test_focus_within_rule_exists_in_hermes_tcss` — file text assertion: `hermes.tcss` contains the string `ToolPanel:focus-within FooterPane.has-actions > .action-row { display: block`; assert exactly one match.

---

## TBV-FF-M1 — IL-FOOTER-1 invariant

### Problem

After H1+H2 ship, regression risk is "a future PR re-adds a dead `--browsed`/`--expanded` gate or a second `:focus` action-row rule". An invariant gate is the cheapest defence.

### Fix

Add to `tests/tui/test_invariants.py`:

**IL-FOOTER-1a**: grep the Python source under `tool_panel/` for `FooterPane.has-actions > .action-row { display: block`. Assert exactly zero matches (all `.action-row` display-block rules now live exclusively in `hermes.tcss`).

**IL-FOOTER-1b**: grep `hermes.tcss` for `FooterPane.has-actions > .action-row { display: block`. Assert exactly one match, and assert it contains `:focus-within`.

**IL-FOOTER-1c**: grep the entire Python source under `hermes_cli/tui/` for `add_class.*--browsed` and `add_class.*--expanded` (on `ToolPanel`). Assert zero matches.

### Tests (3)

- `test_invariant_il_footer_1a_no_action_row_rule_in_tool_panel_python` — regex search of all `.py` files under `hermes_cli/tui/tool_panel/`; assert zero lines match `r'FooterPane\.has-actions > \.action-row \{ display: block'`.
- `test_invariant_il_footer_1b_single_action_row_rule_in_hermes_tcss` — read `hermes.tcss`; assert exactly one line matches `r'FooterPane\.has-actions > \.action-row \{ display: block'`; assert that line also contains `:focus-within`.
- `test_invariant_il_footer_1c_no_dead_class_mutations` — regex search of all `.py` files under `hermes_cli/tui/`; assert zero lines match `r'add_class\(.*--(browsed|expanded)'` (ToolPanel-scoped dead classes).

---

## Implementation order

1. **TBV-FF-H1** first — removes dead CSS and adds `can_focus = False` guard on `_CollapsedActionStrip`. This is a safe no-behaviour-change cleanup. The diagnostic `on_focus`/`on_blur` logs confirm the `:focus` gate is firing and clearing correctly before H2 consolidates it away.
2. **TBV-FF-H2** next — removes the now-redundant `:focus` rule from `DEFAULT_CSS`. Depends on H1 having confirmed that `:focus-within` covers the same cases. Do not ship H2 until the H1 diagnostic logs have confirmed that `on_focus`/`on_blur` fire correctly in a real run.
3. **TBV-FF-M1** last — invariant gate. Depends on H1+H2 being merged so the grep patterns match the post-fix codebase.

---

## Test file layout

```python
# tests/tui/test_tbv_footer_focus.py

class TestDeadCssClasses: ...               # 2 tests (test_dead_browsed_*, test_dead_expanded_*)
class TestCollapsedActionStripFocus: ...    # 1 test (test_collapsed_action_strip_can_focus_is_false)
class TestActionRowVisibilityIntegration: ... # 2 tests (pilot: composer-focused, panel-focused)
class TestFocusLogging: ...                 # 1 test (test_on_focus_blur_logs_debug)
class TestFocusWithinConsolidation: ...     # 4 tests (H2 rule analysis + pilot)
class TestInvariantILFooter1: ...           # 3 tests (IL-FOOTER-1a/1b/1c)
# Total: 13 tests + IL-FOOTER-1 entry in test_invariants.py
```

All unit tests use `_CollapsedActionStrip()` / `ToolPanel` stubs or direct CSS source inspection without a mounted DOM. Pilot tests use `run_test` / `pilot` with a minimal 2-widget app.

---

## Concept doc note

This spec is a **bug-fix edit** to the existing TBV body-footer hygiene clauses (already implemented per `project_spec_tbv_body_footer_hygiene.md`); it does NOT introduce new clauses, contract surfaces, or axis values. Therefore it is allowed under the v3.6 freeze (bug-fix / factual correction tier). The `--browsed` and `--expanded` CSS rules being dead was an implementation drift from the concept doc; this spec closes that drift without adding any new named axis values or contract surfaces.
