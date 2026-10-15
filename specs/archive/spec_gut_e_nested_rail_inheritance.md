# Gutter — Spec GUT-E: Nested rail inheritance & sub-agent skinning

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** M-GUT-3, M-GUT-4, M-GUT-5, L-GUT-1, L-GUT-6
**Test file:** `tests/tui/test_gutter_nested_rails.py`
**Estimated tests:** ~10

---

## Summary

Nested widgets (math blocks, inline code fences, reasoning panel code blocks) paint their own border-left rails using hardcoded `$primary` / `$accent` regardless of the parent ToolPanel category. `ToolGroup` paints a rail and its nested `ToolPanel` also paints one — visible double bar. `SubAgentHeader` paints a hardcoded text connector with no skin token and no density variant. This spec routes nested rails through the parent category, suppresses the inner ToolPanel rail when grouped, and skins the sub-agent connector through `SkinColors`.

---

## M-GUT-3 — `SubAgentHeader` connector goes through SkinColors

### Problem

`sub_agent_panel.py:39,109-118`:

```python
self._gutter = Static("  ┃ ", classes="--gutter")
...
self._gutter.update(" └─ " if not acc else " \\- ")
self._gutter.update(" ├─ " if not acc else " +- ")
```

Hardcoded text, hardcoded width (4 cells), no skin lookup, no density variant. Custom skins cannot retint.

### Fix

1. Add `subagent_connector: str` field to `SkinColors` (in `_grammar.py`), defaulting to `colors.muted`.
2. Add `$sub-agent-connector` CSS var to `hermes.tcss` next to the `$sub-agent-border` **definition** at line 106 (not the usage at line 1153), default = `$text-muted`.
3. `SubAgentHeader.compose` reads color from `app.get_css_variables().get("sub-agent-connector", ...)` and applies as a `Text` style on the Static via `.update(Text("  ┃ ", style=color))`.
4. Tier branching: in COMPACT, connector becomes `" ┃ "` (3 cells); in TRACE, `"┃"` (1 cell) — to match the new gutter slot widths from GUT-B.

```python
# replacement
def _connector_text(self, kind: Literal["top", "branch", "last"]) -> "Text":
    from rich.text import Text
    from hermes_cli.tui.body_renderers._grammar import SkinColors
    acc = _accessibility_mode()
    colors = SkinColors.from_app(self.app) if self.app else SkinColors._fallback()
    tier = getattr(self.parent, "density_tier", DensityTier.DEFAULT)
    if tier == DensityTier.TRACE:
        glyph = {"top": "┃", "branch": "├", "last": "└"}[kind]
    elif tier == DensityTier.COMPACT:
        glyph = {"top": " ┃ ", "branch": " ├ ", "last": " └ "}[kind]
    else:
        glyph = {"top": "  ┃ ", "branch": " ├─ ", "last": " └─ "}[kind]
    if acc:
        glyph = glyph.replace("┃", "|").replace("├─", "+-").replace("└─", "\\-").replace("├", "+").replace("└", "\\")
    return Text(glyph, style=colors.subagent_connector)  # bare hex string — codebase convention
```

Integration: replace `_set_gutter(self, is_child_last: bool)` in `sub_agent_panel.py` (line 110) to call `_connector_text()`:

```python
def _set_gutter(self, is_child_last: bool) -> None:
    kind = "last" if is_child_last else "branch"
    self._gutter.update(self._connector_text(kind))
```

The `"top"` kind is used in `compose()` at `self._gutter = Static(...)` initial render — replace the hardcoded `"  ┃ "` string with `self._connector_text("top")`.

### Tests (3)

- `test_subagent_connector_uses_skin_token` — set `SkinColors.subagent_connector = "#FF0000"`, render `SubAgentHeader`, assert rendered text contains the color.
- `test_subagent_connector_tier_compact` — COMPACT tier, assert connector is 3 cells.
- `test_subagent_connector_tier_trace` — TRACE tier, assert connector is 1 cell.

---

## M-GUT-4 — Nested rails inherit parent category

### Problem

`hermes.tcss:975-981` (line 974 is a comment):

```css
MathBlockWidget {
    border-left: vkey $accent 40%;
}
```

And line 1128:

```css
InlineCodeFence { border-left: vkey $primary 30%; }
```

Both ignore the parent ToolPanel's category. A math block inside a `category-shell` ToolPanel renders with `$accent 40%` while the parent rail is `$warning 80%`. Visual incoherence.

### Fix

Add descendant-selector rules that override the default for each category:

```css
ToolPanel.category-shell MathBlockWidget   { border-left: vkey $warning 40%; }
ToolPanel.category-file  MathBlockWidget   { border-left: vkey $accent 40%; }
ToolPanel.category-shell InlineCodeFence   { border-left: vkey $warning 30%; }
ToolPanel.category-file  InlineCodeFence   { border-left: vkey $accent 30%; }
/* ... per category × per nested widget */
```

If the matrix is too large (10 categories × N nested widgets), an alternative is to use a CSS variable that ToolPanel sets per category:

```css
ToolPanel.category-shell { --nested-rail: $warning; }
ToolPanel.category-file  { --nested-rail: $accent; }
...
MathBlockWidget   { border-left: vkey var(--nested-rail) 40%; }
InlineCodeFence   { border-left: vkey var(--nested-rail) 30%; }
```

Textual TCSS supports `var()` in declarations. Validate before committing to the variable approach; fall back to the descendant matrix if `var()` does not resolve in `border-left` declarations.

### Tests (3)

- `test_math_block_inherits_shell_category` — mount MathBlockWidget inside `category-shell` ToolPanel, assert border-left color matches `$warning` family.
- `test_inline_code_fence_inherits_file_category` — same for inline code in `category-file`.
- `test_nested_rail_falls_back_to_accent_when_no_category` — MathBlockWidget mounted standalone (no ToolPanel parent), assert default `$accent` rail.

---

## M-GUT-5 — Suppress inner ToolPanel rail when inside ToolGroup

### Problem

`hermes.tcss:987-994` (ToolGroup, line 986 is a comment) + `882-894` (ToolPanel) — both paint border-left. When ToolGroup wraps a ToolPanel, two parallel rails appear 1 cell apart.

### Fix

Add a suppression rule:

```css
ToolGroup > ToolPanel { border-left: none; }
```

The group rail is the parent signal; child panels inherit by spatial inclusion, no extra rail needed. The category accent moves to a different channel for grouped children — recommend a 1-cell left-padding tint via `background-tint` or a class chip in the header, since the rail slot is already owned by the group.

Trade-off: grouped tool blocks lose their per-block category accent. Alternative: ToolGroup drops its own rail when child count > 0, letting child rails through. This preserves per-block category at the cost of group signal.

**Recommendation:** ToolGroup keeps its rail; children drop. The group is the higher-level signal; categories of grouped tools are visible in their headers via icon tier (already painted by `A-7` icon tinting).

### Tests (2)

- `test_grouped_tool_panel_no_inner_rail` — mount `ToolGroup` containing a `ToolPanel`, assert inner ToolPanel border-left is `none`.
- `test_standalone_tool_panel_still_has_rail` — mount `ToolPanel` outside a `ToolGroup`, assert border-left = category color.

---

## L-GUT-1 — Drop stale `(was 1)` comment

### Problem

`tool_blocks/_header.py:330`: `# D2: ChildPanel — 4-cell gutter (was 1) for column alignment`. After GUT-B reduces this to 2 cells, the comment is doubly stale.

### Fix

Replace with: `# Child panel: 2-cell pad — aligns with body column (LP-COL-2)`.

### Tests (1)

- `test_child_panel_comment_present` — grep-style scan of `_header.py` for the new comment. (Documentation-only; covered as part of GUT-B test sweep — included here for completeness.)

---

## L-GUT-6 — Reasoning panel nested code block uses left rail, not full box

### Problem

`hermes.tcss:294`: `ReasoningPanel StreamingCodeBlock { border: round $surface-darken-2; ... }`. Every other tool-content surface uses border-left only. Visual inconsistency.

### Fix

```css
ReasoningPanel StreamingCodeBlock {
    opacity: 0.7;
    border-left: vkey $surface-darken-2;
    margin: 0 0 1 2;
}
```

### Tests (1)

- `test_reasoning_code_block_left_rail_only` — parse stylesheet, assert `ReasoningPanel StreamingCodeBlock` has `border-left` only (no `border`, no `border-top`, etc.).

---

## Implementation order

1. L-GUT-1, L-GUT-6 — pure hygiene, no deps
2. M-GUT-5 — single CSS rule, independent
3. M-GUT-4 — category inheritance; validate `var()` support first
4. M-GUT-3 — sub-agent connector skin (depends on GUT-B tier widths if applied for tier branching)

---

## Test file layout

```python
# tests/tui/test_gutter_nested_rails.py

class TestSubAgentConnectorSkin:       # M-GUT-3 — 3 tests
class TestNestedRailCategoryInherit:   # M-GUT-4 — 3 tests
class TestToolGroupSuppressInnerRail:  # M-GUT-5 — 2 tests
class TestStaleCommentReplaced:        # L-GUT-1 — 1 test
class TestReasoningCodeBlockBorder:    # L-GUT-6 — 1 test
# Total: 10 tests
```
