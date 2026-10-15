# Tool Calls — Glyph Vocabulary Cleanup Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** TCS audit 2026-04-26 issues V-1 (gutter glyphs outside `_grammar.py`), V-2 (literal `·` separators), V-3 (chip format split across surfaces)
**Test file:** `tests/tui/test_glyph_vocabulary.py`
**Estimated tests:** 12

---

## Files Changed

- `hermes_cli/tui/body_renderers/_grammar.py` — add gutter/chip constants + `chip()` helper
- `hermes_cli/tui/tool_blocks/_header.py` — replace literal gutter glyphs with imports
- `hermes_cli/tui/tool_group.py` — replace literal gutter glyph with import
- `hermes_cli/tui/streaming_microcopy.py` — replace literal ` · ` with `_glyph(GLYPH_META_SEP)`
- `hermes_cli/tui/tool_panel/_actions.py` — migrate hint row local `_chip` to grammar `chip()`
- `hermes_cli/tui/tool_panel/_completion.py` — migrate `_refresh_collapsed_strip` to `chip()`
- `hermes_cli/tui/tool_panel/_footer.py` — migrate `_rebuild_action_buttons` to `chip()`

---

## Issues Catalog

| ID | Severity | Problem | Addressed by |
|----|----------|---------|--------------|
| V-1 | HIGH | Gutter glyphs hard-coded in `_header.py` and `tool_group.py` | GV-1 + GV-2 |
| V-2 | HIGH | Literal ` · ` separators in `streaming_microcopy.py` | GV-3 |
| V-3 | HIGH | `chip()` format split across three surfaces with different styling | GV-4 |

---

## Summary

`docs/concept.md` declares: *"`SkinColors` and `_grammar` are not styling — they are the alphabet."* Today the alphabet leaks: gutter glyphs (`┃`, `┊`, `╰─`, etc.) are hardcoded in `_header.py` and `tool_group.py`, separator dots are literal `" · "` in three call sites, and the `[key] label` chip format is implemented inconsistently across hint row, footer chip, and collapsed strip. Skins can change colors but cannot reach glyphs — a violation of the vocabulary contract.

This spec adds the missing glyph constants to `_grammar.py`, replaces literal Unicode in widget code with `glyph()` lookups, and adds a single `chip()` helper that all three chip surfaces use.

---

## GV-1 — Add gutter and chip glyph constants to `_grammar.py`

### Problem

`body_renderers/_grammar.py:18–22` already declares:

```python
GLYPH_HEADER   = "▸"
GLYPH_GUTTER   = "│"
GLYPH_META_SEP = "·"
GLYPH_RULE     = "──"
GLYPH_ELLIPSIS = "…"
```

But `tool_blocks/_header.py:213–227` and `tool_group.py:195` use distinct gutter glyphs that aren't in the vocabulary:

```python
# _header.py
"  ╰─"   # is_child_diff
"  ┃ "   # focused
"    "   # default / is_child

# tool_group.py
"  ┊ "   # group header
```

Five gutter treatments, none in `_grammar.py`. Skin authors can recolor them but cannot replace the glyph.

### Fix

Add the missing gutter constants and a chip-bracket pair to `_grammar.py`:

```python
# body_renderers/_grammar.py — extend declarations after line 22

GLYPH_GUTTER_FOCUSED      = "┃"      # focused panel left bar
GLYPH_GUTTER_GROUP        = "┊"      # group container left bar
GLYPH_GUTTER_CHILD_DIFF   = "╰─"     # child diff lead-in
GLYPH_GUTTER_CHILD_PLAIN  = "    "   # child / default 4-cell pad
GLYPH_CHIP_OPEN           = "["      # chip key bracket
GLYPH_CHIP_CLOSE          = "]"
```

**ASCII fallback decision:** `glyph()` at `_grammar.py:36-39` is NOT a passthrough — it consults `_ASCII_GLYPHS` for accessibility mode. However, the gutter glyphs (`┃`, `┊`, `╰─`) have never been routed through `glyph()` — widget code renders them directly. This spec preserves that status quo: **do not add these new constants to `_ASCII_GLYPHS`** and do not wrap them in `glyph()` calls in widget code. `GLYPH_CHIP_OPEN` and `GLYPH_CHIP_CLOSE` are ASCII (`[`, `]`) and need no fallback.

### Tests (3)

- `test_grammar_exports_gutter_focused`
- `test_grammar_exports_gutter_group`
- `test_grammar_exports_chip_brackets`

---

## GV-2 — `_header.py` and `tool_group.py` import gutter glyphs from grammar

### Problem

`tool_blocks/_header.py:213–227`:

```python
if self._is_child:
    gutter_text = Text("    ", style="dim")
elif self._is_child_diff:
    gutter_text = Text("  ╰─", style="dim")
elif focused:
    color = getattr(self, "_focused_gutter_color", _GUTTER_FALLBACK)
    gutter_text = Text("  ┃ ", style=f"bold {color}")
else:
    gutter_text = Text("    ", style="")
```

`tool_group.py:195`:

```python
t.append("  ┊ ", style="dim")
```

Both files use literal Unicode.

### Fix

Replace literals with `_grammar.py` imports:

```python
# _header.py — replacement for lines 213–227

from hermes_cli.tui.body_renderers._grammar import (
    GLYPH_GUTTER_FOCUSED,
    GLYPH_GUTTER_CHILD_DIFF,
    GLYPH_GUTTER_CHILD_PLAIN,
)

if self._is_child:
    gutter_text = Text(GLYPH_GUTTER_CHILD_PLAIN, style="dim")
    gutter_w = 4
elif self._is_child_diff:
    gutter_text = Text(f"  {GLYPH_GUTTER_CHILD_DIFF}", style="dim")
    gutter_w = 4
elif focused:
    color = getattr(self, "_focused_gutter_color", _GUTTER_FALLBACK)
    gutter_text = Text(f"  {GLYPH_GUTTER_FOCUSED} ", style=f"bold {color}")
    gutter_w = 4
else:
    gutter_text = Text(GLYPH_GUTTER_CHILD_PLAIN, style="")
    gutter_w = 4
t.append_text(gutter_text)
```

```python
# tool_group.py — replacement for line 195

from hermes_cli.tui.body_renderers._grammar import GLYPH_GUTTER_GROUP
t.append(f"  {GLYPH_GUTTER_GROUP} ", style="dim")
```

### Tests (3)

- `test_header_focused_gutter_uses_grammar_glyph` — meta-test: `grep '┃' hermes_cli/tui/tool_blocks/_header.py` returns zero hits.
- `test_header_child_diff_gutter_uses_grammar_glyph` — `grep '╰─' hermes_cli/tui/tool_blocks/` returns zero hits.
- `test_group_header_gutter_uses_grammar_glyph` — `grep '┊' hermes_cli/tui/tool_group.py` returns zero hits.

---

## GV-3 — Replace literal `" · "` separators with `glyph(GLYPH_META_SEP)`

### Problem

Three call sites use the literal:

- `tool_panel/_actions.py:548` — hint row separator (now in hint-pipeline spec H-2 already routed through `glyph()`)
- `streaming_microcopy.py:78` — microcopy separator
- `tool_panel/_footer.py:333` — uses double space (no separator) for stderr
- (other body renderer code already uses `glyph()` correctly per `_grammar.py:303`)

```python
# streaming_microcopy.py:77–79
def _elapsed_suffix() -> str:
    if elapsed_s > 2.0:
        return f" · {elapsed_s:.1f}s"
    return ""
```

### Fix

Replace literals:

```python
# streaming_microcopy.py — extend imports + replace all literal " · "

from hermes_cli.tui.body_renderers._grammar import GLYPH_META_SEP, glyph as _glyph

# Define _SEP BEFORE the inner helper functions so closures can reference it:
_SEP = _glyph(GLYPH_META_SEP)   # evaluated once per microcopy_line() call

# _elapsed_suffix — line 78 (move _SEP definition above this):
def _elapsed_suffix() -> str:
    if elapsed_s > 2.0:
        return f" {_SEP} {elapsed_s:.1f}s"
    return ""

# Inline f-string pattern for all remaining sites (lines 86, 88, 93, 95, 109, 119, 123, 125):
# Before:  f"▸ {state.lines_received} lines · {_human_size(state.bytes_received)}"
# After:   f"▸ {state.lines_received} lines {_SEP} {_human_size(state.bytes_received)}"
#
# Before:  base += f" · {state.rate_bps / 1024:.0f} kB/s"
# After:   base += f" {_SEP} {state.rate_bps / 1024:.0f} kB/s"
#
# Note: line 105 has no separator ("matches so far…") — no change needed.
```

```python
# _footer.py — _render_stderr is removed by ER-1 (recovery contract spec).
# If ER-1 lands first, no change needed here. Otherwise, no separator
# needed (stderr is full-line, not list-of-fragments).
```

### Tests (3)

- `test_microcopy_uses_grammar_separator` — meta-test: `grep ' · ' hermes_cli/tui/streaming_microcopy.py` returns zero hits matching the literal (allow it inside docstrings).
- `test_microcopy_renders_separator_via_glyph` — call `microcopy_line(...)`; result contains the glyph-resolved separator.
- `test_no_literal_dot_separator_in_tool_widget_code` — meta-grep across `tool_blocks/` and `tool_panel/` for ` · ` literal; zero hits (excluding test files).

---

## GV-4 — Single `chip()` helper for all three chip surfaces

### Problem

Three chip surfaces use three formats:

1. Hint row (`_actions.py:725-727`): `t.append(key, "bold"); t.append(f" {label}", "dim")` → renders `y copy` (no brackets)
2. Footer action chip (`_footer.py:496`): `RichText(f"[{action.hotkey}] {action.label}")` → renders `[y] copy` as one unstyled string
3. Collapsed action strip (`_completion.py:94-96`, in `_refresh_collapsed_strip`): `t.append(f"[{hotkey}]", style="dim bold"); t.append(f" {label}  ", style="dim")` → renders `[r] retry  [e] err  ...` (brackets present, but whole `[r]` is a single "dim bold" span)

Same concept, three implementations with inconsistent bracket usage (surface 1 has none) and inconsistent styling (surface 2 uses a raw f-string, surface 3 treats the whole key+brackets as one span). A skin or accessibility translation layer can't intervene uniformly.

### Fix

Add `chip()` to `_grammar.py`:

```python
# body_renderers/_grammar.py — new helper after glyph()

def chip(key: str, label: str, *, bracketed: bool = True) -> "Text":
    """Render a `[key] label` chip. The bracket pair and dim/bold styling
    are vocabulary, not styling — change once here, change everywhere.

    Args:
        key: The hotkey label (e.g. 'y', 'Enter', 'F1').
        label: The action description (e.g. 'copy', 'help').
        bracketed: If True, key is wrapped in [ ] (default — primary surfaces).
                   If False, key is bare (used by hint row).
    """
    # Text is already imported at module level in _grammar.py
    out = Text()
    if bracketed:
        out.append(GLYPH_CHIP_OPEN, style="dim")
        out.append(key, style="bold")
        out.append(GLYPH_CHIP_CLOSE, style="dim")
    else:
        out.append(key, style="bold")
    out.append(f" {label}", style="dim")
    return out
```

Migrate the three call sites:

```python
# _actions.py — two migration sites:
#
# SITE 1: _render_hints (lines 725-733)
# The local _chip(t, key, label) function is a mutation helper (appends onto t
# in-place, takes 3 args). Delete it entirely. Import the grammar chip() which
# returns a new Text object (2 positional args).
from hermes_cli.tui.body_renderers._grammar import chip as _chip

# Replace every call to the local _chip:
#   _chip(primary_t, k, l)  →  primary_t.append_text(_chip(k, l, bracketed=False))

# SITE 2: _truncate_hints (lines 796-801)
# Contains identical inline chip-formatting that was never extracted into the local helper:
#   out.append(k, style="bold")
#   out.append(f" {l}", style="dim")
# Replace with:
#   out.append_text(_chip(k, l, bracketed=False))
# (same import as SITE 1 — chip is already imported in the method's enclosing scope)
```

```python
# _footer.py — _rebuild_action_buttons (line 496)
from hermes_cli.tui.body_renderers._grammar import chip as _chip

label = _chip(action.hotkey, action.label, bracketed=True)
btn = Button(label, classes="--action-chip", name=action.kind)
```

```python
# _completion.py — _refresh_collapsed_strip (lines 92–98)
# Replace ad-hoc t.append/f-string with chip() + grammar separator.
# Visual change: current code pads with two trailing spaces "  " between chips;
# new code separates with " · " (GLYPH_META_SEP). This is intentional — it aligns
# the collapsed strip with the hint row's separator style.
from hermes_cli.tui.body_renderers._grammar import chip as _chip, GLYPH_META_SEP, glyph as _glyph

t = Text()
sep = f" {_glyph(GLYPH_META_SEP)} "
for i, (hotkey, label) in enumerate(filtered):
    if i > 0:
        t.append(sep, style="dim")
    t.append_text(_chip(hotkey, label, bracketed=True))
strip.update(t)
strip.add_class("--visible")
```

### Behavior table

| Surface              | bracketed | Example output |
|----------------------|-----------|----------------|
| Hint row             | False     | `y copy`       |
| Footer action chip   | True      | `[y] copy`     |
| Collapsed strip      | True      | `[r] retry` (was: whole `[r]` as one "dim bold" span → now: dim brackets + bold key + dim label) |
| Body footer chips    | True      | `[+] more`     |

### Tests (3)

- `test_chip_bracketed_format` — `chip("y","copy",bracketed=True).plain == "[y] copy"`.
- `test_chip_unbracketed_format` — `chip("y","copy",bracketed=False).plain == "y copy"`.
- `test_chip_uses_dim_bracket_style` — bracket spans have style containing `"dim"`.

---

## Implementation order

1. **GV-1** first — pure additions to `_grammar.py`. Zero risk.
2. **GV-4** — `chip()` helper. Add after GV-1 (uses GLYPH_CHIP_OPEN/CLOSE).
3. **GV-2** — gutter migrations. Independent of GV-4.
4. **GV-3** — separator literals. Independent.

All four can land in any order after GV-1. None have behavior implications beyond the grammar reach.

---

## Test file layout

```python
# tests/tui/test_glyph_vocabulary.py

class TestGrammarConstants:        # GV-1, 3 tests
class TestGutterMigration:          # GV-2, 3 tests
class TestSeparatorMigration:       # GV-3, 3 tests
class TestChipHelper:               # GV-4, 3 tests
# Total: 12 tests
```

Tests for GV-2 and GV-3 use `subprocess.run(["grep", ...])` or pure file-read string scans — no widget mount needed. GV-1 and GV-4 are pure unit tests on `_grammar.py` exports.

---

## Skin contract

After this spec lands, a skin author can:

- Re-glyph the focused gutter (e.g. swap `┃` for `▍`) by overriding `GLYPH_GUTTER_FOCUSED`.
- Re-glyph the group gutter (`┊` → `╎`).
- Replace the chip bracket style (`[ ]` → `< >` or `( )`) by overriding `GLYPH_CHIP_OPEN`/`CLOSE`.
- Replace the meta separator (`·` → `•`) once and reach all three chip surfaces, microcopy, and renderer code.

The `chip()` helper means a skin can re-vocabulary the chip without touching widget code. This closes the M-3 vocabulary leak and aligns the codebase with concept.md's vocabulary-as-alphabet contract.
