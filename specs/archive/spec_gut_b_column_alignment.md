# Gutter — Spec GUT-B: Column alignment & tier-glyph normalisation

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** H-GUT-6, H-GUT-7, L-GUT-3, L-GUT-4, L-GUT-5
**Test file:** `tests/tui/test_gutter_column_alignment.py`
**Estimated tests:** ~10

---

## Summary

The painted header gutter is 4 cells wide. The body content column (LP-COL-2) is 2 cells. The two disagree, so body content appears outdented relative to its header. Additionally, the tier-keyed glyph map returns 1-char and 3-char glyphs and pads them differently — the rendered glyph column drifts whenever a panel transitions between density tiers. This spec collapses both to a single 2-cell gutter that matches body-indent and anchors the glyph to a fixed column. Also removes unused gutter constants.

Concept v3.6 §LP-COL-2 already fixes body-indent at 2 cells. This spec brings the header to match — no concept change needed.

---

## H-GUT-7 — Header gutter slot shrinks from 4 cells to 2

### Problem

`tool_blocks/_header.py:332,336,381` all set `gutter_w = 4`. `hermes.tcss:902-908` declares body-indent = 2 (toolpanel padding-left 1 + bodypane padding-left 1). Header label starts at column 4; body content starts at column 2. Visual: body is outdented by 2 cells relative to header.

### Fix

Shrink the gutter slot to 2 cells in all branches. The tier glyph becomes a single character (see H-GUT-6 below), painted at column 0 with a 1-cell trailing space. ChildPanel uses 2 spaces of pad (was 4). Child-diff uses `╰─` (already 2 cells).

```python
# _header.py — all gutter branches
if self._is_child:
    gutter_text = Text("  ", style="dim")
    gutter_w = 2
elif self._is_child_diff:
    gutter_text = Text(GLYPH_GUTTER_CHILD_DIFF, style="dim")  # "╰─" = 2 cells
    gutter_w = 2
else:
    # ... see H-GUT-6 for glyph normalisation
    gutter_text = Text(_glyph_str, style=_glyph_style)
    gutter_w = 2
```

### Behavior table

| Surface | Before | After |
|---|---|---|
| ToolHeader prefix | 4 cells | 2 cells |
| Body content start column | 2 | 2 (unchanged) |
| Header label start column | 4 (+ icon) | 2 (+ icon) |
| Misalignment | 2 cells | 0 |

### Tests (3)

- `test_header_gutter_width_two_cells` — render a standard ToolHeader, assert `gutter_w == 2` and the glyph block occupies cells 0-1 of the rendered Text.
- `test_header_and_body_columns_align` — mount a ToolPanel with body content "hello", assert header label cell-column equals body line cell-column (both = 2).
- `test_child_panel_gutter_two_cells` — ChildPanel, `_is_child=True`, assert rendered prefix is exactly `"  "` (2 spaces).

---

## H-GUT-6 — Tier glyph normalised to single cell, fixed column

### Problem

`body_renderers/_grammar.py:92-98`:

```python
return MappingProxyType({
    DensityTier.HERO:    "│",
    DensityTier.DEFAULT: f"{GLYPH_HEADER} │",   # 3 cells: "▾ │"
    DensityTier.COMPACT: GLYPH_HEADER,           # 1 cell: "▾"
    DensityTier.TRACE:   "·",                    # 1 cell
})
```

`_header.py:378` then compensates with `f"  {raw_glyph} " if len(raw_glyph) == 1 else f" {raw_glyph} "`. Result: the glyph itself lands at column 2 (1-char tiers) or column 1 (3-char tier). Tier transition visibly shifts the rail.

### Fix

Every tier returns a single-cell glyph:

```python
def _build_tier_gutter_glyphs() -> "MappingProxyType[Any, str]":
    return MappingProxyType({
        DensityTier.HERO:    "│",
        DensityTier.DEFAULT: GLYPH_HEADER,  # "▾" alone — the rail is the CSS vkey, not text
        DensityTier.COMPACT: GLYPH_HEADER,
        DensityTier.TRACE:   "·",
    })
```

DEFAULT's "▾ │" combo was visually duplicating the CSS rail anyway (G1 vkey already paints `│` on every row including the header row). Dropping the text `│` removes a redundant signal without losing information.

Glyph paint becomes deterministic:

```python
# _header.py near line 378 — always single cell, always at column 0
_glyph_str = f"{raw_glyph} "  # glyph at col 0, space at col 1; gutter_w=2 total
_glyph_style = f"bold {glyph_color}" if focused else glyph_color
```

### Behavior table

| Tier | Glyph (collapsed) | Glyph (expanded) | Cell |
|---|---|---|---|
| HERO | `│` | `│` | 0 |
| DEFAULT | `▸` | `▾` | 0 |
| COMPACT | `▸` | `▾` | 0 |
| TRACE | `·` | `·` | 0 |

(HERO and TRACE don't toggle on collapse — they're terminal states.)

### Tests (3)

- `test_tier_glyph_map_all_single_cell` — every value in `get_tier_gutter_glyphs()` has `len() == 1`.
- `test_glyph_column_invariant_across_tiers` — render header at each tier, assert glyph character lands at cell 0 in every case.
- `test_default_tier_glyph_no_text_rail` — DEFAULT tier rendered header does NOT contain `│` text (it's CSS-only now).

---

## L-GUT-3 — Use `GLYPH_GUTTER_CHILD_PLAIN` or delete it

### Problem

`_grammar.py:34` defines `GLYPH_GUTTER_CHILD_PLAIN = "    "` (4 spaces). `_header.py:331` open-codes `"    "` instead of importing. With GUT-B shrinking to 2 cells, this constant becomes `"  "` if kept.

### Fix

Delete `GLYPH_GUTTER_CHILD_PLAIN` from `_grammar.py`. Inline `"  "` at the new ChildPanel branch (per H-GUT-7 above).

### Tests (1)

- `test_glyph_gutter_child_plain_not_exported` — import raises.

---

## L-GUT-4 — Delete `GUTTER_SIGN_WIDTH`

### Problem

`_grammar.py:41`: `GUTTER_SIGN_WIDTH = 2`, zero callers.

### Fix

Delete the line. Keep `GUTTER_LINE_NUM_WIDTH` (used by `build_gutter_line_num`).

### Tests (1)

- `test_gutter_sign_width_not_exported` — import raises.

---

## L-GUT-5 — Resolve `DensityTier` import contradiction in `_grammar.py`

### Problem

`_grammar.py:12` imports `DensityTier` eagerly. `_grammar.py:100-108` comments "Lazily populated on first use — avoids import-time circular dep". The eager import disproves the comment.

### Fix

Either:
- (A) Move `DensityTier` import inside `_build_tier_gutter_glyphs()`, preserving the lazy-cache rationale.
- (B) Delete the lazy cache layer; let `_TIER_GUTTER_GLYPHS` be a module-level `MappingProxyType` built at import time.

Recommend **B**: the lazy cache adds 5 LOC and a global mutable for no real benefit (no circular dep exists per the eager import). Module-level `MappingProxyType` is already used elsewhere (`_TIER_ACCENTS_EMPTY` at line 89).

```python
# replacement
TIER_GUTTER_GLYPHS: MappingProxyType[Any, str] = MappingProxyType({
    DensityTier.HERO:    "│",
    DensityTier.DEFAULT: GLYPH_HEADER,
    DensityTier.COMPACT: GLYPH_HEADER,
    DensityTier.TRACE:   "·",
})

def get_tier_gutter_glyphs() -> MappingProxyType[Any, str]:
    """Back-compat shim — returns the module-level map."""
    return TIER_GUTTER_GLYPHS
```

Function kept as shim because `_header.py:341` is the only call site and migrating it is unrelated to this spec.

### Tests (2)

- `test_tier_gutter_glyphs_module_level` — accessing `TIER_GUTTER_GLYPHS` before any function call returns the populated map.
- `test_get_tier_gutter_glyphs_returns_same_object` — two calls return `is`-identical objects.

---

## Implementation order

1. L-GUT-4 + L-GUT-5 — pure cleanup, no behavior change
2. H-GUT-6 — tier glyph normalisation (sets up the column for H-GUT-7)
3. H-GUT-7 — width shrink (depends on glyph being single-cell)
4. L-GUT-3 — drop the constant after H-GUT-7 inlines the new pad

---

## Test file layout

```python
# tests/tui/test_gutter_column_alignment.py

class TestHeaderGutterWidth:          # H-GUT-7 — 3 tests
class TestTierGlyphNormalisation:     # H-GUT-6 — 3 tests
class TestDeadGutterConstants:        # L-GUT-3, L-GUT-4 — 2 tests
class TestTierGutterGlyphsModuleLevel: # L-GUT-5 — 2 tests
# Total: 10 tests
```
