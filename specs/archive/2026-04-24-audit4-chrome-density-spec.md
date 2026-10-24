# TUI Audit 4 — Chrome Density Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** BROWSE-01, IA-01
**Test file:** `tests/tui/test_audit4_chrome_density.py`
**Estimated tests:** 23

---

## Summary

Two independent architectural changes targeting information density. BROWSE-01 widens `BrowseMinimap` from 1 to 2 cells and adds composite glyphs when multiple anchor types land in the same viewport band, so a turn with 3 tool blocks + 2 code blocks is no longer collapsed to a single glyph. IA-01 merges `InputLegendBar` into `HermesInput`'s idle placeholder slot, reducing the bottom chrome stack from 4 rows to 3 by eliminating the separate widget row above the input.

These two changes are fully independent and can be implemented or reverted in either order.

---

## BROWSE-01 — 2-cell BrowseMinimap with composite density glyphs

### Problem

`browse_minimap.py`:
- Width is 1 (`DEFAULT_CSS width: 1`).
- `render_line` iterates anchors and returns on the **first match** in each band (`content_y <= wy < content_y + band: return`). With 500 lines of output and a 30-row viewport, each band covers ~17 content rows. A turn containing 3 tool blocks + 2 code blocks all within those rows appears as a single glyph.
- Only single-width glyphs are used (`▸`, `‹`, `▣`, `▶`).

### Fix

**Step 1 — Widen to 2 cells.**

`browse_minimap.py` DEFAULT_CSS:
```css
BrowseMinimap {
    width: 2;          /* was 1 */
    dock: right;
    background: $surface;
}
```

**Step 2 — Collect all anchors in a band** (not just the first):

```python
def _anchors_in_band(
    self, anchors: list, content_y: int, band: int
) -> list:
    """Return all anchors whose widget.virtual_region.y falls in [content_y, content_y+band)."""
    result = []
    for i, anchor in enumerate(anchors):
        try:
            wy = anchor.widget.virtual_region.y
        except Exception:  # virtual_region unavailable during partial layout; skip anchor
            continue
        if content_y <= wy < content_y + band:
            result.append((i, anchor))
    return result
```

**Step 3 — Composite glyph logic.**

Define a priority-ordered composite table. When multiple anchor types hit the same band, the 2-cell column shows:
- Cell 0 (left): highest-priority anchor type glyph
- Cell 1 (right): `+` if there are additional *unique types*, ` ` if only one type (even if multiple anchors)

Priority order: `tool_block > code_block > turn_start > media`

```python
_TYPE_PRIORITY = ["tool_block", "code_block", "turn_start", "media"]

_TYPE_GLYPH: dict[str, str] = {
    "tool_block": "▣",
    "code_block": "‹",
    "turn_start": "▸",
    "media":      "▶",
}

def _composite_glyph(types_in_band: list[str]) -> tuple[str, str]:
    """Return (primary_glyph, density_char). density_char is '+' if multiple unique anchor types."""
    if not types_in_band:
        return (" ", " ")
    unique = sorted(set(types_in_band), key=lambda t: _TYPE_PRIORITY.index(t)
                    if t in _TYPE_PRIORITY else 999)
    primary = _TYPE_GLYPH.get(unique[0], "·")
    density = "+" if len(unique) > 1 else " "
    return primary, density
```

**Step 4 — Rewrite `render_line` to use 2-cell composite:**

```python
def render_line(self, y: int) -> Strip:
    app = self.app
    anchors = getattr(app, "_browse_anchors", [])
    cursor = getattr(app, "_browse_cursor", 0)

    if not anchors:
        return Strip([Segment("  ")])

    vh = self.size.height or 1
    try:
        from hermes_cli.tui.widgets import OutputPanel as _OP
        output = app.query_one(_OP)
        virtual_h = output.virtual_size.height
    except Exception:  # OutputPanel not mounted yet; fall back to viewport height
        virtual_h = vh

    if virtual_h == 0:
        return Strip([Segment("  ")])

    content_y = int(y / vh * virtual_h)
    band = max(1, virtual_h // vh)

    in_band = self._anchors_in_band(anchors, content_y, band)
    if not in_band:
        return Strip([Segment("  ")])

    types_in_band = [
        getattr(a.anchor_type, "value", "") for _, a in in_band
    ]
    primary_glyph, density_char = self._composite_glyph(types_in_band)

    # Cursor highlight: any anchor in this band at the cursor index?
    indices_in_band = [i for i, _ in in_band]
    is_cursor = cursor in indices_in_band

    _accent = "cyan"
    try:
        _accent = app.get_css_variables().get("accent", "cyan")
    except Exception:  # CSS variables not ready before first compose; default is fine
        pass

    glyph_style = Style(reverse=True) if is_cursor else Style(color=_accent)
    density_style = Style(color=_accent, dim=True) if density_char == "+" else Style()

    return Strip([
        Segment(primary_glyph, glyph_style),
        Segment(density_char, density_style),
    ])
```

**Step 5 — CSS adjustment.** `OutputPanel`'s right-side docking of BrowseMinimap already works by width. Changing `width: 1` to `width: 2` shrinks the scrollable content area by 1 extra cell. Verify that `OutputPanel` doesn't hard-code any width calculation that would break.

### Behavior table

| Anchors in band | Cell 0 | Cell 1 | Meaning |
|-----------------|--------|--------|---------|
| none | ` ` | ` ` | empty row |
| 1 tool_block | `▣` | ` ` | single tool |
| 1 code_block | `‹` | ` ` | single code |
| tool + code | `▣` | `+` | multiple types |
| 2× tool_block | `▣` | ` ` | same type, no density char |
| cursor on tool | `▣` (reverse) | ` ` | cursor row |
| cursor on tool+code | `▣` (reverse) | `+` (dim) | cursor on dense row |

### Tests (10)

- `test_render_line_width_is_two` — assert `DEFAULT_CSS` contains `width: 2` (parse string or use regex)
- `test_render_line_returns_two_segments` — call `render_line(0)` with one anchor in band; assert `len(strip.segments) == 2`
- `test_single_anchor_no_density_char` — one anchor in band; assert second segment is `" "`
- `test_multiple_type_anchor_adds_plus` — tool + code in same band; assert second segment is `"+"`
- `test_same_type_multiple_anchors_no_plus` — 3 tool blocks in same band; assert second segment is `" "`
- `test_composite_glyph_priority_tool_over_code` — `types = ["code_block", "tool_block"]`; assert primary glyph is `▣` (tool)
- `test_cursor_band_uses_reverse_style` — set cursor to anchor in band; assert primary segment `Style.reverse == True`
- `test_density_char_dimmed_on_cursor_row` — cursor + 2 types; assert density segment `dim == True`
- `test_anchors_in_band_returns_all_matching` — 3 anchors at y=10,11,12 with band=5 starting at y=10; assert 3 returned
- `test_anchors_in_band_excludes_outside` — anchor at y=20, band starts at y=10 with size 5; assert excluded

---

## IA-01 — Merge InputLegendBar into HermesInput's idle placeholder

### Problem

The bottom chrome stack (bottom-to-top in compose order):
```
StatusBar      (1 row)
HintBar        (1 row)
HermesInput    (1+ rows)
InputLegendBar (1 row)   ← separate widget above input
```

4 rows of chrome when idle. `InputLegendBar` is in flow layout above `#input-row` and shows mode-specific context (bash/rev_search/completion/ghost). `HintBar` can also show mode info (e.g. rev-search hint). The two widgets sometimes carry overlapping information.

Current `InputLegendBar.show_legend(mode)` and `hide_legend()` are called from:
- `_sync_bash_mode_ui` (bash mode)
- `action_rev_search` / `_exit_rev_mode` (rev_search)
- `CompletionOverlay.show/hide_overlay` (completion)
- `update_suggestion` (ghost)

### Fix

**Goal:** Fold `InputLegendBar` content into `HermesInput`'s placeholder slot. When a mode-specific legend is active, override the placeholder text with the legend text. When idle, show the idle placeholder. This removes the separate widget row and keeps the same visual information.

**Step 1 — Add `_legend_mode: str | None = None` to `HermesInput.__init__`:**

```python
self._legend_mode: str | None = None
```

**Step 2 — Update `_refresh_placeholder()` to include legend state.** Current priority chain:
```
locked/disabled > error > idle
```

New priority chain:
```
locked/disabled > error > legend (mode-specific) > idle
```

```python
def _refresh_placeholder(self) -> None:
    if self.disabled:
        self.placeholder = "running…  ·  Ctrl+C to interrupt"
        return
    if self.error_state is not None:
        self.placeholder = self.error_state
        return
    if self._legend_mode is not None:
        self.placeholder = self._LEGEND_PLACEHOLDER.get(
            self._legend_mode, self._idle_placeholder
        )
        return
    self.placeholder = self._idle_placeholder
```

**Step 3 — Define `_LEGEND_PLACEHOLDER` dict on `HermesInput`:**

```python
_LEGEND_PLACEHOLDER: dict[str, str] = {
    "bash":       "!shell mode  ·  any text runs as bash  ·  Esc to exit",
    "rev_search": "rev-search: type to filter  ·  ↑↓ cycle  ·  Enter accept  ·  Esc cancel",
    "completion": "Tab accept  ·  ↑↓ navigate  ·  Esc cancel",
    "ghost":      "Tab to accept suggestion  ·  ↑↓ history",
}
```

These are the same semantic strings as `InputLegendBar.LEGENDS`, adapted to fit in the placeholder slot (shorter, colon-delimited).

**Step 4 — Replace `InputLegendBar` call sites with `_legend_mode` mutations.**

In `input/widget.py` — replace `_sync_bash_mode_ui`:
```python
# was: legend.show_legend("bash") / legend.hide_legend()
# new:
self._legend_mode = "bash" if is_bash else None
self._refresh_placeholder()
```

In `input/_history.py` — replace legend calls in `action_rev_search` and `_exit_rev_mode`:
```python
# was: legend.show_legend("rev_search") / legend.hide_legend()
# new:
self._legend_mode = "rev_search"  # or None on exit
self._refresh_placeholder()
```

In `input/_path_completion.py` (or wherever `_show_completion_overlay` / `_hide_completion_overlay` live) — replace:
```python
self._legend_mode = "completion"  # or None
self._refresh_placeholder()
```

In `input/_history.py` — `update_suggestion` ghost legend:
```python
# was: legend.show_legend("ghost") if suggestion else legend.hide_legend()
# new:
_MODAL_LEGENDS = {"bash", "rev_search", "completion"}
if suggestion and self._legend_mode not in _MODAL_LEGENDS:
    # Only set ghost when no higher-priority modal legend is active
    self._legend_mode = "ghost"
elif not suggestion and self._legend_mode == "ghost":
    self._legend_mode = None
self._refresh_placeholder()
```

Note: `_MODAL_LEGENDS` guard prevents `update_suggestion` from clobbering an active bash/rev_search/completion legend when a suggestion arrives mid-mode.

**Step 5 — Remove `InputLegendBar` from the DOM.**

In `app.py` (or wherever `InputLegendBar` is yielded in `compose()`):
- Remove `yield InputLegendBar(...)` from `compose()`.
- Remove `from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar` import.

In `hermes.tcss`:
- Remove `HermesApp.density-compact InputLegendBar { display: none !important; }` rule.

In any TCSS or DEFAULT_CSS that references `InputLegendBar`: remove those rules.

**Step 6 — Delete `input_legend_bar.py`** (or keep as no-op stub if external imports exist — check with `grep -rn "input_legend_bar\|InputLegendBar"`).

**Step 7 — Update `watch__mode`** in `widget.py` (the `InputMode` enum watcher). Replace `_sync_legend_to_mode` with `_legend_mode` mutations:

```python
def watch__mode(self, old: InputMode, new: InputMode) -> None:
    self._sync_chevron_to_mode(new)
    self._sync_mode_to_legend(new)  # sets _legend_mode, calls _refresh_placeholder

def _sync_mode_to_legend(self, mode: InputMode) -> None:
    _MODE_TO_LEGEND = {
        InputMode.BASH: "bash",
        InputMode.REV_SEARCH: "rev_search",
        InputMode.COMPLETION: "completion",
    }
    # NORMAL mode: ghost is set separately by update_suggestion
    if mode in _MODE_TO_LEGEND:
        self._legend_mode = _MODE_TO_LEGEND[mode]
    elif mode in (InputMode.NORMAL, InputMode.LOCKED):
        if self._legend_mode in ("bash", "rev_search", "completion"):
            self._legend_mode = None
    self._refresh_placeholder()
```

### Behavior table

| Mode | `_legend_mode` | Placeholder shown |
|------|----------------|-------------------|
| LOCKED | — | `"running…  ·  Ctrl+C to interrupt"` |
| error_state set | — | error message |
| BASH | `"bash"` | `"!shell mode  ·  any text runs as bash  ·  Esc to exit"` |
| REV_SEARCH | `"rev_search"` | `"rev-search: type to filter  ·  …"` |
| COMPLETION | `"completion"` | `"Tab accept  ·  ↑↓ navigate  ·  Esc cancel"` |
| NORMAL + ghost | `"ghost"` | `"Tab to accept suggestion  ·  ↑↓ history"` |
| NORMAL + no ghost | `None` | idle placeholder |

### Tests (13)

- `test_refresh_placeholder_legend_overrides_idle` — set `_legend_mode = "bash"`; call `_refresh_placeholder()`; assert placeholder != idle
- `test_refresh_placeholder_legend_text_is_bash` — assert placeholder contains `"!shell"` when mode is `"bash"`
- `test_refresh_placeholder_locked_overrides_legend` — set `disabled=True, _legend_mode="bash"`; assert placeholder is locked text
- `test_refresh_placeholder_error_overrides_legend` — set `error_state="err", _legend_mode="bash"`; assert placeholder is `"err"`
- `test_refresh_placeholder_ghost_shows_tab_hint` — set `_legend_mode="ghost"`; assert placeholder contains `"Tab"`
- `test_legend_mode_cleared_on_normal_from_bash` — call `_sync_mode_to_legend(InputMode.NORMAL)` with prior `_legend_mode="bash"`; assert `_legend_mode is None`
- `test_legend_mode_set_on_bash` — call `_sync_mode_to_legend(InputMode.BASH)`; assert `_legend_mode == "bash"`
- `test_legend_mode_set_on_rev_search` — call `_sync_mode_to_legend(InputMode.REV_SEARCH)`; assert `_legend_mode == "rev_search"`
- `test_input_legend_bar_not_in_compose` — inspect `HermesApp.compose` source; assert `InputLegendBar` not yielded
- `test_input_legend_bar_file_removed_or_empty` — assert `hermes_cli.tui.widgets.input_legend_bar` either does not exist or has no `InputLegendBar` class
- `test_ghost_mode_not_cleared_by_mode_watcher` — set `_legend_mode="ghost"`, call `_sync_mode_to_legend(InputMode.NORMAL)`; assert `_legend_mode` still `"ghost"` (ghost is owned by `update_suggestion`, not the mode watcher)
- `test_ghost_does_not_clobber_modal_legend` — set `_legend_mode="bash"`, simulate `update_suggestion` with a non-empty suggestion; assert `_legend_mode` remains `"bash"` (modal guard prevents ghost from overwriting)
- `test_compact_mode_no_legend_bar_css_rule_absent` — load `hermes.tcss` as a string (or use `importlib.resources`); assert `"InputLegendBar"` does not appear (no display:none rule needed after removal)

---

## Implementation order

BROWSE-01 and IA-01 are independent — implement in either order. Suggested order:

1. BROWSE-01 Steps 1–4: width + composite render. Verify minimap renders correctly.
2. BROWSE-01 Step 5: check OutputPanel layout.
3. IA-01 Steps 1–4: add `_legend_mode`, update `_refresh_placeholder`, replace call sites.
4. IA-01 Step 5: remove `InputLegendBar` from compose.
5. IA-01 Steps 6–7: delete file, update `watch__mode`.
6. Run `python3 -c "from hermes_cli.tui.app import HermesApp; print('OK')"` to confirm no import errors.

---

## Test file layout

```python
# tests/tui/test_audit4_chrome_density.py

class TestBrowseMinimapTwoCells:    # 10 tests (BROWSE-01)
class TestInputLegendInPlaceholder: # 13 tests (IA-01)
# Total: 23 tests
```

`TestBrowseMinimapTwoCells` — pure unit tests. `render_line` called on a `BrowseMinimap.__new__` instance with mocked `app` attrs. No running app needed.

`TestInputLegendInPlaceholder` — pure unit tests using `types.SimpleNamespace` fake input objects (same pattern as existing `_HistoryMixin` tests). `_refresh_placeholder` called directly. `watch__mode` tested via `_sync_mode_to_legend`. Last two tests may require source inspection or app compose check.
