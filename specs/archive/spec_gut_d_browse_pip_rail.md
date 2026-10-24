# Gutter — Spec GUT-D: Browse pip & rail interaction

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** H-GUT-5, M-GUT-2, M-GUT-8, L-GUT-2
**Test file:** `tests/tui/test_gutter_browse_pip.py`
**Estimated tests:** ~9

---

## Summary

Browse-mode anchor pips collide with focus state, layout-shift the screen on mode toggle, share a flash-prone CSS path with the category rail, and inconsistently apply a top border. This spec resolves the focus collision (pip wins), normalises pip layout style (`vkey` instead of `outer`), removes the category-rail flash, and drops the asymmetric top border on code pips.

CSS-only spec. No Python logic changes. No new contract surface.

---

## H-GUT-5 — Browse pip wins focus collision

### Problem

`hermes.tcss:607-629` declares the browse pip rules — e.g. `.--anchor-pip-tool { border-left: outer $browse-tool }` (single-class specificity, 0,1,0). **GUT-D requires GUT-A to be applied first** — GUT-A drops the `border-left` from `ToolPanel:focus`, which otherwise has specificity (element + pseudo-class = 0,1,1) and beats the bare pip class. Even with GUT-A applied, the category rules `ToolPanel.category-file.tool-panel--accent` (element + 2 classes = specificity 0,2,1) outweigh the bare pip class (0,1,0), so a category-tagged panel still loses the pip.

### Fix

Bump pip rule specificity by anchoring to `ToolPanel`:

```css
ToolPanel.--anchor-pip-turn     { border-left: vkey $browse-turn; }
ToolPanel.--anchor-pip-code     { border-left: vkey $browse-code; }
ToolPanel.--anchor-pip-tool     { border-left: vkey $browse-tool; }
ToolPanel.--anchor-pip-diff     { border-left: vkey $browse-diff; }
ToolPanel.--anchor-pip-media    { border-left: vkey $browse-media; }
ToolPanel.--anchor-pip-subagent { border-left: vkey $browse-subagent; }
```

Specificity 0,2,1 — same as the category rule (0,2,1). Tie is broken by **later declaration**. Place all anchor-pip rules **after** the category block in `hermes.tcss`:

```css
ToolPanel.tool-panel--accent.--anchor-pip-tool { border-left: vkey $browse-tool; }
/* ... per pip class */
```

Specificity 0,2,1 matches category; declared later, so pip wins the cascade.

Also: `StreamingCodeBlock` pip rule unaffected — keeps existing selector.

### Behavior table

| State | Border-left |
|---|---|
| Unanchored, category-file | `$accent 80%` |
| Anchored (tool pip), category-file | `$browse-tool` (pip wins) |
| Anchored, category-file, focused | `$browse-tool` (pip still wins; focus → outline only per GUT-A) |
| Anchored, no category | `$browse-tool` (single anchor rule fires) |

### Tests (3)

- `test_browse_pip_wins_over_category_rail` — mount `ToolPanel(classes="tool-panel--accent category-file --anchor-pip-tool")`, assert resolved border-left color is `$browse-tool`.
- `test_browse_pip_survives_focus` — same panel + focus, assert border-left still `$browse-tool`.
- `test_browse_pip_not_present_when_unanchored` — without `--anchor-pip-*` class, border-left = category color.

---

## M-GUT-2 — Browse pip uses `vkey`, not `outer`

### Problem

`outer` border style occupies cells (layout-affecting). `vkey` is visual-only. Toggling browse mode adds/removes a layout cell on every anchored block → whole-pane reflow.

### Fix

Change every browse-pip border style from `outer` to `vkey` (subsumed into H-GUT-5's rules above). The `StreamingCodeBlock` variant at line 614-617 also changes:

```css
StreamingCodeBlock.--anchor-pip-code {
    border-left: vkey $browse-code;
    /* border-top: tall $browse-code 25% — REMOVED per L-GUT-2 */
}
```

### Tests (2)

- `test_browse_pip_no_layout_shift` — measure body content's `region.x` with and without `--anchor-pip-tool` class, assert delta == 0.
- `test_browse_pip_uses_vkey_style` — parse stylesheet, assert all `--anchor-pip-*` rules use `vkey` style.

---

## M-GUT-8 — Eliminate `tool-panel--accent` base-rule flash

### Problem

`hermes.tcss:882`: `ToolPanel.tool-panel--accent { border-left: vkey $accent 30% }` is the fallback. Streaming start often applies `tool-panel--accent` one paint frame before the `category-*` class lands. Brief teal flash on file/shell panels.

### Fix

Replace the base rule with a `:not(.category-*)` chain:

```css
ToolPanel.tool-panel--accent:not(.category-file):not(.category-shell):not(.category-code):not(.category-search):not(.category-web):not(.category-agent):not(.category-mcp):not(.category-vision):not(.category-unknown) {
    border-left: vkey $accent 30%;
}
```

Verbose but Textual TCSS does not support `:not()` chained with attribute or class lists. If Textual TCSS rejects this, the alternative is to drop the base rule entirely — every tool with a known category gets a category class, and the only callers of `tool-panel--accent` alone are tests / fixtures, where the rail color doesn't matter.

Recommend: **drop the base rule** unless QA finds a runtime ToolPanel without a category class. Add an invariant gate that `ToolCategory` enumeration is exhaustive at panel-mount time.

### Tests (2)

- `test_tool_panel_accent_no_flash` — mount a panel and immediately add `category-shell` class in the same call_after_refresh tick, assert border-left resolves to `$warning 80%` on first paint (no intermediate `$accent 30%`).
- `test_tool_panel_always_has_category_class` — invariant: every mounted ToolPanel in a fixture sweep has at least one `category-*` class.

---

## L-GUT-2 — Drop asymmetric `border-top` on code pips

### Problem

`hermes.tcss:614-617`:

```css
StreamingCodeBlock.--anchor-pip-code {
    border-left: outer $browse-code;
    border-top: tall $browse-code 25%;
}
```

Only code pips get a top border. No documented reason. Asymmetric visual weight across pip categories.

### Fix

Drop the `border-top`. Pip is left-rail-only across all categories. Already subsumed into M-GUT-2's rewrite above.

### Tests (2)

- `test_code_pip_no_border_top` — parse stylesheet, assert `StreamingCodeBlock.--anchor-pip-code` has no `border-top` declaration.
- `test_pip_visual_weight_symmetric` — for each pip class, assert exactly one border side declared (left).

---

## Implementation order

1. M-GUT-2 (vkey style) — atomic with H-GUT-5 (specificity bump); same rule rewrite
2. L-GUT-2 (drop border-top) — same rule rewrite
3. M-GUT-8 (flash fix) — independent

All four issues touch the same CSS block; merge into one rewrite of `hermes.tcss:882-894` + `607-635`.

---

## Test file layout

```python
# tests/tui/test_gutter_browse_pip.py

class TestBrowsePipFocusCollision:    # H-GUT-5 — 3 tests
class TestBrowsePipLayoutStyle:        # M-GUT-2 — 2 tests
class TestToolPanelAccentFlash:        # M-GUT-8 — 2 tests
class TestBrowsePipSymmetry:           # L-GUT-2 — 2 tests
# Total: 9 tests
```
