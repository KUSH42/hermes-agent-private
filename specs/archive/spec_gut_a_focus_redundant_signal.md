# Gutter — Spec GUT-A: Focus & redundant-signal cleanup

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** H-GUT-1, H-GUT-3, H-GUT-4, M-GUT-1, M-GUT-6, M-GUT-7
**Test file:** `tests/tui/test_gutter_focus_redundancy.py`
**Estimated tests:** ~14

---

## Summary

Tool block focus state currently fires five redundant accent channels at once (vkey rail, header text glyph, outline, background tint, browse pip), and the stall-level glyph steals the slot used by the expand/collapse state indicator. Accessibility ASCII mode loses focus distinction entirely. This spec collapses the focus signal to **two channels** (vkey rail + outline), restores the state glyph as the gutter slot's sole owner, and routes stall into the right-side chip tail. Also retires the redundant `$tool-header-gutter-color` skin token.

The frozen concept doc (v3.6) §redundant-signal explicitly caps a single axis at two channels (shape + tone). This spec brings tool-block focus and stall into compliance. No new clauses; no v3.7 bump; freeze is already lifted (2026-05-11).

---

## H-GUT-1 — Focus signal reduced from 5 channels to 2

### Problem

`hermes_cli/tui/hermes.tcss:943-947`:

```css
ToolPanel:focus {
    outline: tall $accent 60%;
    background: $accent 10%;
    border-left: vkey $accent 60%;
}
```

Combined with `ToolHeader._render_v4` painting a bold-accent glyph (`tool_blocks/_header.py:379`) and the browse anchor pip (`hermes.tcss:608-629`), a focused panel in browse mode carries: vkey rail + glyph + outline + background + pip. UX: focus state becomes background visual noise; the user can no longer locate focus by scanning.

### Fix

Drop `background` and `border-left` from `ToolPanel:focus`. Keep `outline: tall $accent 60%` (the canonical focus channel matching `ClarifyWidget`/`ApprovalWidget` per the existing comment). Rail color is owned by the category class; focus does not retint it.

```css
ToolPanel:focus {
    outline: tall $accent 60%;
}
```

Header text glyph already bolds under focus (G2, line 379) — that's channel two. Total: outline + bold glyph = two channels. Browse pip remains independent (different axis: anchor vs focus).

### Behavior table

| State | Rail | Outline | Glyph | Background |
|---|---|---|---|---|
| unfocused, no browse | category accent | none | dim glyph | panel-bg |
| focused, no browse | category accent (unchanged) | accent 60% | bold accent glyph | panel-bg |
| unfocused, browse-anchored | category accent + pip overlay (see GUT-D) | none | dim glyph | panel-bg |
| focused, browse-anchored | category accent + pip overlay | accent 60% | bold accent glyph | panel-bg |

### Tests (3)

- `test_focus_does_not_override_border_left` — mount a `category-file` ToolPanel, focus it, assert `border-left` resolves to `$accent 80%` (the category rule), not the focus rule.
- `test_focus_outline_present` — focus a ToolPanel, assert `outline` styles include `accent`.
- `test_focus_no_background_tint` — focus a ToolPanel, assert `background` resolves to `panel-bg`, not `$accent 10%`.

---

## H-GUT-3 — Stall glyph moves to right-side chip tail; gutter glyph always shows state

### Problem

`tool_blocks/_header.py:343-379`:

```python
if not self.collapsed:
    raw_glyph = raw_glyph.replace(GLYPH_EXPAND, GLYPH_COLLAPSE)
...
elif self._stall_level is not None and self._stall_level != StallLevel.NONE:
    stall_entry = _STALL_MAP.get(self._stall_level)
    if stall_entry is not None:
        stall_glyph_override, stall_style_override = stall_entry
```

The stall branch clobbers the DSR-3a expand/collapse indicator. A stalled-but-expanded block is visually identical to a stalled-but-collapsed block.

### Fix

1. Delete the stall override of `raw_glyph` in the gutter slot.
2. Add a `("stall", Text(...))` segment to `tail_segments` instead, before the `trim_header_tail` call. Stall glyph + style come from the existing `_STALL_MAP` but render in the chip tail.
3. Stall segment has the highest non-error trim priority — survives even at COMPACT tier. Add `"stall"` to `_DROP_ORDER_DEFAULT`, `_DROP_ORDER_HERO`, and `_DROP_ORDER_COMPACT` in `tool_panel/layout_resolver.py` immediately before `"exit"` (the segment that is always kept last). `_DROP_ORDER_BY_TIER` maps tiers to these lists; the TRACE tier entry is an empty list (no drops) so stall is always preserved there.

```python
# replacement snippet — _header.py near line 343
if not self.collapsed:
    raw_glyph = raw_glyph.replace(GLYPH_EXPAND, GLYPH_COLLAPSE)
if self._tool_icon_error:
    raw_glyph = GLYPH_GUTTER_FOCUSED  # ERR override unchanged
# stall glyph NO LONGER overrides raw_glyph; see tail injection below

# ... later, before trim_header_tail:
if self._stall_level is not None and self._stall_level != StallLevel.NONE:
    _stall_entry = _STALL_MAP.get(self._stall_level)
    if _stall_entry is not None:
        _sg, _ss = _stall_entry
        tail_segments.append(("stall", Text(f"  {_sg}", style=_ss)))
```

### Behavior table

| State | Stall | Gutter glyph | Tail |
|---|---|---|---|
| running, no stall | NONE | `▾ │` (expanded) or `▸ │` (collapsed) | normal chips |
| running, soft stall | SOFT | `▾ │` / `▸ │` (state preserved) | … `◌` chip |
| stalled likely | LIKELY | `▾ │` / `▸ │` | … `⚠` chip (bold warning) |
| stalled dead | DEAD | `▾ │` / `▸ │` | … `✗` chip (bold error) |
| error (icon_error) | * | `┃` (ERR override) | error-category + outcome chips |

### Tests (3)

- `test_stall_does_not_clobber_collapse_glyph` — set `stall_level=DEAD`, `collapsed=False`, assert `▾` present in gutter slot.
- `test_stall_glyph_in_tail` — set `stall_level=LIKELY`, assert `⚠` appears in rendered tail Text.
- `test_stall_survives_compact_tier_trim` — COMPACT tier, narrow term width, assert `stall` segment present in trimmed tail.

---

## H-GUT-4 — Accessibility ASCII focus distinction

### Problem

`body_renderers/_grammar.py:48-49,54`:

```python
_ASCII_GLYPHS: dict[str, str] = {
    "│": "|",
    ...
    "┃": "|",  # same as │
}
```

Under `HERMES_NO_UNICODE` / `HERMES_ACCESSIBLE`, focused and unfocused gutter glyphs render the identical `|`. With dim/bold also collapsed in mono terminals, there is no focus signal at all.

### Fix

ASCII fallback for `┃` → `"||"` (double bar). Plus: in `_header.py:378-379`, when `_accessible_mode()` is true and the panel is focused, prepend `_FOCUS_PREFIX_ASCII = ">"` (already exists at `_grammar.py:43`) inside the gutter slot.

```python
_ASCII_GLYPHS = {
    ...
    "┃": "||",  # focused gutter: double bar distinguishes from unfocused
}
```

And `_header.py` near line 378:

```python
if self._accessible_mode():
    if focused:
        _glyph_str = f" > {raw_glyph} " if len(raw_glyph) == 1 else f">{raw_glyph} "
    else:
        _glyph_str = f"   {raw_glyph} " if len(raw_glyph) == 1 else f" {raw_glyph} "
else:
    _glyph_str = f"  {raw_glyph} " if len(raw_glyph) == 1 else f" {raw_glyph} "
```

(Width stays at 4 cells in both modes.)

### Tests (2)

- `test_ascii_focused_glyph_distinct_from_unfocused` — set `HERMES_NO_UNICODE=1`, render focused + unfocused headers, assert rendered text differs in the first 4 cells.
- `test_ascii_focus_prefix_present` — accessible mode + focused, assert `>` appears at column 0 or 1 of header.

---

## M-GUT-1 — Retire `$tool-header-gutter-color` token

### Problem

`hermes.tcss:73` declares `$tool-header-gutter-color: #00bcd4`. `_header.py:200` reads `colors().tool_header_gutter` → token. The focused vkey rule (post-GUT-A H-1: now category rule) paints in `$accent` family colors. On custom skins, `tool-header-gutter-color` can be overridden independently → glyph and rail diverge in tone.

### Fix

1. Delete `$tool-header-gutter-color` from `hermes.tcss:71-73`.
2. Delete `tool_header_gutter` from `SkinColors` (`_grammar.py:114-...`).
3. In `_header.py:200`, replace `self._colors().tool_header_gutter` with `self._colors().accent` (category accent is owned by CSS already — header glyph uses the unmodified accent for focused, separator_dim for unfocused, matching existing logic).
4. Remove the SC-4 comment block.

### Tests (2)

- `test_skin_colors_no_tool_header_gutter_attr` — `SkinColors._fallback()` has no `tool_header_gutter`.
- `test_focused_glyph_color_matches_accent` — focused header glyph color equals `colors().accent` exactly.

---

## M-GUT-6 — Accessible mode replaces gutter glyph, does not stack

### Problem

`tool_blocks/_header.py:320-327`:

```python
if self._accessible_mode():
    if self._tool_icon_error:
        t.append("[ERR] ", ...)
    elif self._is_complete:
        t.append("[OK] ", ...)
    else:
        t.append("[..] ", ...)
```

Then 329-382 still renders the 4-cell gutter glyph block. Total prefix: 5 (`[ERR] `) + 4 (gutter) = 9 cells before the icon.

### Fix

Under `_accessible_mode()`, the `[ERR]`/`[OK]`/`[..]` text **replaces** the gutter slot. Set `gutter_w = len(prefix)` for this branch and skip the gutter glyph block entirely. `gutter_w` feeds `FIXED_PREFIX_W` at line 566 (`FIXED_PREFIX_W = gutter_w + icon_cell_w + ...`) which determines the available label width — shrinking the gutter here automatically adjusts the label calculation.

```python
if self._accessible_mode():
    if self._tool_icon_error:
        prefix = "[ERR] "
        prefix_style = f"bold {self._colors().error}"
    elif self._is_complete:
        prefix = "[OK]  "
        prefix_style = f"bold {self._colors().success}"
    else:
        prefix = "[..]  "
        prefix_style = f"bold {self._colors().accent}"
    if focused:
        prefix = "> " + prefix[2:]  # FS-1 ASCII focus prefix
    t.append(prefix, style=prefix_style)
    gutter_w = len(prefix)
    # skip glyph block entirely
elif self._is_child:
    ...  # unchanged
```

### Tests (2)

- `test_accessible_mode_no_gutter_glyph_after_label` — accessible mode, rendered header `.plain` starts with `[..] ` and the next cell is the icon, not `▸`.
- `test_accessible_mode_focused_uses_focus_prefix` — accessible + focused, header starts with `> `.

---

## M-GUT-7 — Inline `GLYPH_GUTTER_FOCUSED` at the single ERR override site

### Problem

`_grammar.py:25` exports `GLYPH_GUTTER_FOCUSED = "┃"` as module-level vocabulary with one caller (`_header.py:349-350`) that imports it lazily inside a function. Either vocabulary or local constant; not both.

### Fix

Delete the export from `_grammar.py:25`. At `_header.py:347-350`, inline `"┃"` with a justification comment. Also update `tests/tui/test_grammar_glyphs.py` (lines 7, 22) and `tests/tui/test_glyph_vocabulary.py` (line 20) which import `GLYPH_GUTTER_FOCUSED` — remove or rewrite those tests to assert the inline `"┃"` behavior directly:

```python
if self._tool_icon_error:
    raw_glyph = "┃"  # il-glyph-1-exempt: ERR uses heavy bar for redundant-signal (shape encodes error)
```

Keep `GLYPH_GUTTER = "│"` (multi-call surface in `body_renderers/log.py`).

### Tests (2)

- `test_glyph_gutter_focused_not_exported` — `from hermes_cli.tui.body_renderers._grammar import GLYPH_GUTTER_FOCUSED` raises `ImportError`.
- `test_err_gutter_still_uses_heavy_bar` — render ERR header, assert `┃` present in first 4 cells.

---

## Implementation order

1. M-GUT-7 — pure inline, no behavior change, lowest risk
2. M-GUT-1 — token retirement, independent
3. H-GUT-4 + M-GUT-6 together — both touch accessible-mode glyph block
4. H-GUT-3 — stall-to-tail (depends on no other axis owning the gutter slot, so after the above)
5. H-GUT-1 — focus CSS, last (depends on header glyph being the only focus paint left)

---

## Test file layout

```python
# tests/tui/test_gutter_focus_redundancy.py

class TestFocusChannels:           # H-GUT-1 — 3 tests
class TestStallTail:                # H-GUT-3 — 3 tests
class TestAccessibleFocusGlyph:     # H-GUT-4 — 2 tests
class TestToolHeaderGutterToken:    # M-GUT-1 — 2 tests
class TestAccessiblePrefixReplaces: # M-GUT-6 — 2 tests
class TestGlyphGutterFocusedInline: # M-GUT-7 — 2 tests
# Total: 14 tests
```
