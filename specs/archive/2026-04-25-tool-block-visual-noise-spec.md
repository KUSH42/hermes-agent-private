# Tool Block — Visual Noise Cleanup Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** action-row clutter under every tool, header stats stretching to terminal edge on wide screens
**Test file:** `tests/tui/test_tool_block_visual_noise.py`
**Estimated tests:** ~12

---

## Summary

Two unrelated visual-noise problems in the tool block surface, fixed together because they touch the same widgets and ship as one user-visible polish pass.

1. **VN-1 — Action chips visible only when block focused.** Today every completed tool block renders its action row (`[r] retry  [e] copy err  [y] copy body` etc.) below the body. With many blocks in a session this is constant clutter. Gate the action row to a `:focus-within` CSS rule: visible only when the parent `ToolPanel` (or any of its descendants — including the action chip Buttons themselves) has keyboard focus.
2. **VN-2 — Cap header label→stats gap.** The header right-aligns stats by padding `label` to fill `term_w - tail_w`. On wide terminals (>120 cols) the stats fly to the far right with 100+ blank cells between label and stats, looking abandoned. Cap the gap to a configurable width (default 8 cells), so stats float near the label.

Both fixes are CSS + small render tweaks. No new resolvers, no axis changes, no skin grammar changes (one new non-hex skin var added for VN-2, slotted into the existing `_NON_HEX_COMPONENT_VARS` allowlist).

---

## VN-1 — Action chips appear only on focus

### Problem

`hermes_cli/tui/tool_panel/_footer.py:233-250` (DEFAULT_CSS):

```css
FooterPane > .action-row {
    height: 1;
    layout: horizontal;
    display: none;
}
FooterPane.has-actions > .action-row { display: block; }
```

`FooterPane._rebuild_action_buttons` (`_footer.py:461`) sets `has-actions` whenever there are ≥1 implemented action chips, which is true for almost every completed tool block. Result: every block in the scroll history shows a `[r] retry  [e] copy err  [y] copy body  ...` row, regardless of whether the user is interacting with that block.

### Why `:focus-within`, not `on_focus`/`on_blur` class toggle

A first-pass design used `add_class("--panel-focused")` from `ToolPanel.on_focus` / `on_blur`. Three problems killed that approach:

- `ToolPanel.COMPONENT_CLASSES` (`_core.py:67`) declares `tool-panel--focused` but `COMPONENT_CLASSES` entries are for child styling under the host's component-class scope, not for `add_class()` toggling on the host itself.
- `ToolPanel.on_focus` / `on_blur` already exist in `_ToolPanelActionsMixin` (`_actions.py:439`, `:452`) — augmenting them is fine but unnecessary.
- **Fatal UX bug:** action chips are `Button` widgets. Clicking one moves focus to the Button → `ToolPanel.on_blur` fires → the row disappears mid-click. Tab navigation has the same problem: tabbing onto the row's first button blurs `ToolPanel` and the row vanishes the instant focus arrives.

`:focus-within` matches when the widget *or any descendant* has focus. It is supported in Textual 8.x and already used in this codebase at `hermes_cli/tui/widgets/pane_container.py:20`. Using it here means the action row stays visible while focus is on `ToolPanel`, on a Button inside the row, or on any other descendant.

### Fix

1. **Drop the auto-show rule from `_footer.py` DEFAULT_CSS.** Edit `hermes_cli/tui/tool_panel/_footer.py:233-250`:

   ```css
   FooterPane > .action-row {
       height: 1;
       layout: horizontal;
       display: none;
   }
   /* visibility now gated by ToolPanel:focus-within (see hermes.tcss) */
   ```

   Remove the existing `FooterPane.has-actions > .action-row { display: block; }` line. The `has-actions` class still gets set by `_rebuild_action_buttons` (it is used as a "row populated" gate by the new rule).

2. **Add focus-gated rule to `hermes.tcss`.** Insert near the existing `ToolPanel:focus` cluster (around `hermes.tcss:762`):

   ```css
   ToolPanel:focus-within FooterPane.has-actions > .action-row { display: block; }
   ```

   **Companion edit at `hermes.tcss:686`** — the density-compact rule today reads:

   ```css
   HermesApp.density-compact ToolPanel:focus FooterPane             { display: block; }
   ```

   Update to `:focus-within` so the compact-mode footer gate is consistent with the new action-row gate; otherwise compact mode would hide the entire FooterPane (and therefore the action row) the moment focus moves to a Button child:

   ```css
   HermesApp.density-compact ToolPanel:focus-within FooterPane      { display: block; }
   ```

   **Lines 760 and 762 stay at `:focus`** — these rules drive the panel-level background highlight (`ToolPanel:focus { background: $accent 10%; ... }`) and the collapsed-strip dim toggle. Both should track panel-level focus only: when focus moves to a Button child, the background highlight should *not* persist (otherwise every panel along a tab path would stay highlighted). Do **not** change those rules. Only the FooterPane / action-row rules need `:focus-within` semantics.

3. **Collapsed-strip status quo.** `_refresh_collapsed_strip` (`_completion.py:66`) is currently called from `on_focus` / `on_blur` / `watch_collapsed`. It does not check focus directly — focus is implicit via call sites. The same blur-mid-click flicker exists today for the collapsed strip and is out of scope for this spec. **No changes** to `_refresh_collapsed_strip` or its call sites.

4. **No new component class, no `add_class("--panel-focused")` calls.** No edits to `_core.py` or `_actions.py`.

5. **Reserve / re-flow.** `display: none` re-flows by 1 row when the rule toggles. Acceptable; matches existing behavior of all other focus affordances.

6. **Hover is intentionally NOT a trigger.** Per discussion: focus-only.

### Behavior table

| ToolPanel focus state                       | has-actions | Show action row |
|---------------------------------------------|-------------|-----------------|
| no descendant focused                       | yes         | **no**          |
| panel itself focused                        | yes         | yes             |
| descendant Button (action chip) focused     | yes         | yes             |
| panel focused, no actions (`has-actions` absent) | no     | no              |

### Tests (6)

All tests use `App.run_test() / pilot` so that `:focus-within` is actually evaluated by the Textual style engine — direct `widget.styles.display` checks against pseudo-class rules require a live app + screen.

- `test_action_row_hidden_when_unfocused` — mount one ToolPanel with summary that has actions; do not focus it; assert `panel.query_one(".action-row").display` is `False`.
- `test_action_row_visible_when_panel_focused` — same setup, then `await pilot.press("tab")` (or `panel.focus()`) until ToolPanel has focus; assert `.action-row` has `display=True`.
- `test_action_row_visible_when_button_focused` — focus a Button inside the action row directly; assert `.action-row` still has `display=True` (`:focus-within` covers descendants).
- `test_action_row_hidden_after_focus_leaves` — focus then move focus elsewhere (e.g. another widget); assert `.action-row` hidden again.
- `test_action_row_no_actions_no_show_even_focused` — summary with empty `actions=[]` and no auto-injected retry/copy_err; focus panel; assert `has-actions` class absent and row hidden.
- `test_button_click_keeps_row_visible` — mount ToolPanel; monkeypatch one of the action chip's bound panel method (e.g. `ToolPanel.action_copy_body`) with a `MagicMock`; `await pilot.click(button)`; `await pilot.pause()`; assert the mock was called once AND `panel.query_one(".action-row").display` is `True`. The mocked method replaces the need for a fully wired panel state machine — the spec's only claim is that focus moving onto the Button does not hide the row before the Click event delivers; the mock proves the click delivered, the display check proves `:focus-within` covered the descendant.

---

## VN-2 — Cap header label→stats gap

### Problem

`hermes_cli/tui/tool_blocks/_header.py:438-441`:

```python
if term_w > 0:
    label_used = label_text.cell_len
    pad = max(0, available - label_used)
    t.append(" " * pad)
t.append_text(tail)
```

`available = term_w - FIXED_PREFIX_W - tail_w - 2` (line 421), so on a 200-col terminal with a 30-cell label and 20-cell tail and `FIXED_PREFIX_W = gutter_w + icon_cell_w + space_after_icon ≈ 4`, `pad ≈ 144` cells. Stats are pinned to the right edge with 144 blank cells between label and stats. Looks abandoned.

### Fix

1. **Add module-level fallback.** New constant in `hermes_cli/tui/tool_blocks/_header.py`:

   ```python
   MAX_HEADER_GAP_CELLS_FALLBACK = 8
   ```

2. **Resolve from skin var with fallback.** Replace the pad math at `_header.py:438-441`:

   ```python
   if term_w > 0:
       label_used = label_text.cell_len
       _gap_cap = _resolve_max_header_gap(self)
       pad = min(max(0, available - label_used), _gap_cap)
       t.append(" " * pad)
   ```

   Add module-scope helper:

   ```python
   def _resolve_max_header_gap(widget) -> int:
       try:
           v = widget.app.get_css_variables().get("tool-header-max-gap")
           if v is not None:
               return max(0, int(v))
       except Exception:
           # Three known failure modes, all recovered by falling back to the constant:
           #   1. NoActiveAppError / LookupError — widget.app accessed pre-mount, before
           #      the App ContextVar is set. NoActiveAppError lives at the private
           #      textual._context.NoActiveAppError, so we catch the base Exception
           #      rather than import a private symbol.
           #   2. ValueError — skin var present but not coercible to int (e.g. "garbage").
           #   3. TypeError — skin var resolves to a non-stringable object.
           pass
       return MAX_HEADER_GAP_CELLS_FALLBACK
   ```

   The existing `_render_v4` body already accesses `self.app.get_css_variables()` at lines 167, 270, 309, 358, 376 under similar bare-except guards; the dual catch above keeps the helper in line with the project exception-handling rule while preserving the pre-mount fallback path. Per-render call cost is acknowledged: `get_css_variables()` is uncached and is called five times per render today; this adds a sixth call, consistent with the existing convention. No new caching layer is introduced.

3. **Register the skin var.** Edit `hermes_cli/tui/theme_manager.py`:

   - Add `"tool-header-max-gap": "8"` to `COMPONENT_VAR_DEFAULTS` (line 227).
   - Add `"tool-header-max-gap"` to `_NON_HEX_COMPONENT_VARS` frozenset (line 154). It is an integer cell count, not a hex color, so it must bypass the hex validator at line 180.

   Bundled DESIGN.md skins do **not** need to set it (default applies).

4. **Behavior.** When `term_w` is small (so `available - label_used` is already < 8), nothing changes. When `term_w` is large, padding caps at 8 cells, so stats sit `label + 8 spaces + tail` regardless of terminal width.

### Behavior table

Math: `available = max(MIN_LABEL_CELLS, term_w − FIXED_PREFIX_W − tail_w − 2)`, then `pad = min(max(0, available − label_cells), gap_cap)`. `FIXED_PREFIX_W = gutter_w + icon_cell_w + space_after_icon` per `_header.py:405`; `gutter_w` is always 4, `icon_cell_w` is 0–2, `space_after_icon` is 0 or 1, so `FIXED_PREFIX_W ∈ [4, 7]`. The table below uses **icon-free headers** so `FIXED_PREFIX_W = 4` exactly. Test fixtures must construct icon-free headers (no category icon assigned) to match the table's arithmetic; tests targeting icon-bearing headers must recompute `FIXED_PREFIX_W` from the actual icon width.

| term_w | label cells | tail cells | gap-cap | available | uncapped pad | capped pad |
|--------|-------------|------------|---------|-----------|--------------|------------|
| 60     | 30          | 20         | 8       | 34        | 4            | 4          |
| 80     | 30          | 20         | 8       | 54        | 24           | 8          |
| 120    | 30          | 20         | 8       | 94        | 64           | 8          |
| 200    | 30          | 20         | 8       | 174       | 144          | 8          |
| 200    | 174         | 20         | 8       | 174       | 0            | 0          |
| 200    | 30          | 20         | 4       | 174       | 144          | 4          |

Row 1 demonstrates the test parameters for `test_header_gap_uncapped_when_already_smaller` (capped pad < 8 because available − label is already 4). Row 5 uses a label that consumes all available width, asserting pad=0.

### Tests (6)

`Widget.app` is a read-only Textual property (see memory `feedback_textual_property_mock.md`). Tests cannot set `header.app = SimpleNamespace(...)` directly. Use the **decorator form** `@patch.object(ToolHeader, "app", new_callable=PropertyMock)` on each test method (or `with patch.object(...)` context manager inside the body). The decorator form guarantees teardown even on assertion failure, and patching the class is acceptable because each test constructs a fresh `ToolHeader` instance — there is no shared instance state across tests, and the patch is unwound before the next test runs. The `PropertyMock` `return_value` is a `SimpleNamespace` exposing a `get_css_variables` callable returning a dict. Each test calls `header._render_v4()` directly and inspects `t.plain` for the run of spaces between label end and tail start. No mounting required.

Test for `test_header_gap_skin_var_invalid_fallback` uses input `"garbage"` → `int("garbage")` raises `ValueError`, caught by the named-exception clause; padding falls back to 8.

- `test_header_gap_capped_on_wide_term` — `_render_v4` at term_w=200 with short label; assert padding cells between label and tail equal 8 (default cap).
- `test_header_gap_uncapped_when_already_smaller` — term_w=80, short label; assert padding cells < 8 (uses `available - label_used`, not cap).
- `test_header_gap_zero_when_label_fills` — long label at term_w=80; assert padding is 0 (label consumes all available).
- `test_header_gap_skin_var_override` — patch `app.get_css_variables` to return `{"tool-header-max-gap": "4"}`; assert padding equals 4 at term_w=200.
- `test_header_gap_skin_var_invalid_fallback` — patch to return `{"tool-header-max-gap": "garbage"}`; assert padding equals fallback (8). `int("garbage")` raises `ValueError`, caught explicitly.
- `test_header_gap_skin_var_missing_fallback` — patch to return `{}` (or omit the key); assert padding equals fallback (8).

---

## Implementation order

1. **VN-2 first.** Local change in `_header.py` + 2 entries in `theme_manager.py`. No widget-tree change, no CSS change. Lower regression risk; ships visible improvement immediately.
2. **VN-1 second.** Two-line CSS edit (one removal in `_footer.py` DEFAULT_CSS, one addition in `hermes.tcss`). Trivial code change, but tests rely on a live Textual app to evaluate `:focus-within`, so test-harness setup is the only real cost.

---

## Test file layout

```python
# tests/tui/test_tool_block_visual_noise.py

class TestVN1ActionRowFocus:    # 6 tests — uses App.run_test/pilot
class TestVN2HeaderGapCap:      # 6 tests — uses PropertyMock for widget.app
# Total: 12 tests
```

Per project rules: do not invoke `tests/tui/` suite — run `pytest tests/tui/test_tool_block_visual_noise.py` only.

---

## Pre-existing tests to leave alone

`tests/tui/test_footer_action_buttons.py::test_action_row_shown_when_has_actions` (around line 97) asserts `_rebuild_action_buttons` adds `has-actions`. This test still passes after VN-1 because `has-actions` is still toggled at the same call site. The test does **not** check CSS visibility — it only checks the class attribute — so it remains valid. No edits or deletions required.

---

## Out of scope

- Header layout rewrite (still left-label, right-tail with caller's pad math).
- Action chip re-ordering or removal.
- Hover triggers for action row (explicitly rejected; focus-only).
- Skin DESIGN.md updates for bundled skins (default fallback covers all skins).
- Reserve-row to prevent layout jump on focus toggle (accepted re-flow; matches existing affordance behavior).
- Collapsed action strip blur-mid-click flicker (pre-existing in `_refresh_collapsed_strip`; same problem class but separate fix).
- Component-class redesign for `tool-panel--focused` (declared in `COMPONENT_CLASSES` but currently unused; left as-is — removing it is dead-code cleanup outside this spec).
