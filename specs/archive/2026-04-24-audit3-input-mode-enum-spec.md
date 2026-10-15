# Audit 3 Input — Input Mode Enum Spec

**Status:** IMPLEMENTED

**Date:** 2026-04-24  
**Branch base:** `feat/textual-migration`  
**Addresses:** I9 (locked state nearly invisible), I17 (chevron only swaps for bash)  
**Estimated effort:** 2–3 days  
**Test file:** `tests/tui/test_audit3_input_mode_enum.py`  
**Estimated tests:** 29  

---

## Problem

Input mode state is currently a bag of independent booleans and class flags:
- `_rev_mode: bool` — rev-search mode
- `--bash-mode` CSS class — bash passthrough
- `self.disabled` (set by callers) — locked state
- `error_state: reactive[str | None]` — error placeholder
- Completion overlay visibility (via `_completion_overlay_visible()`)

Each mode has its own affordance set wired independently:
- Bash: chevron `$`, placeholder override, InputLegendBar "bash", HintBar 30 s flash (I3 — deleted)
- Rev-search: placeholder override, InputLegendBar "rev_search", HintBar sticky hint
- Completion: InputLegendBar "completion" (wired in CompletionOverlay.show/hide_overlay)
- Locked: placeholder override, `--locked` CSS class (invisible when text present — I9)
- Ghost: InputLegendBar "ghost" (one-per-session — I6/A12)

Chevron only swaps glyph for bash. No glyph change for rev-search, completion, or locked (I17). Locked state has no visible signal when the field has text (I9).

---

## Solution

Define a first-class `InputMode` enum. Add a `_mode: InputMode` reactive to `HermesInput`. Route all mode-dependent affordances (chevron glyph + color, InputLegendBar, placeholder priority) from `watch__mode`. The existing booleans (`_rev_mode`, `disabled`, CSS classes) remain as the source of truth for their respective transitions — `_mode` is a derived display state, not authoritative.

### Why NOT remove the existing booleans

`_rev_mode` is queried in `_on_key` and `action_submit`. `self.disabled` is set by external callers (`watchers.py`). `error_state` is a reactive with its own watcher chain. Replacing them would require changes across 5+ services. The enum is a display adapter, not a rewrite of input semantics.

---

## `InputMode` enum

**New file: `hermes_cli/tui/input/_mode.py`**

```python
"""InputMode — display state enum for HermesInput chevron + affordances."""
from __future__ import annotations
from enum import Enum


class InputMode(Enum):
    NORMAL     = "normal"
    BASH       = "bash"
    REV_SEARCH = "rev_search"
    COMPLETION = "completion"
    LOCKED     = "locked"
```

Priority for resolving from multiple active conditions (highest wins):
```
LOCKED > REV_SEARCH > BASH > COMPLETION > NORMAL
```

Completion is lowest non-normal because it's triggered by text content, not a user mode gesture. BASH is above COMPLETION because bash mode in an @file context should show bash affordances, not completion affordances.

---

## Chevron glyphs + colors

| Mode | Glyph | Color |
|------|-------|-------|
| NORMAL | `❯ ` | `$accent` (skin default) |
| BASH | `$ ` | `$chevron-shell` |
| REV_SEARCH | `⟲ ` | `$warning` |
| COMPLETION | `⊞ ` | `$primary` |
| LOCKED | `⊘ ` | `$chevron-locked` (`#666666`) |

The color is applied by calling `Label.update(Text(glyph, style=Style(color=color)))` where `color` is resolved from app CSS variables via `self.app.get_css_variables()`. Use `"" ` (empty string + space) as the fallback style for color-resolution failure — never hard-code hex in this method.

New CSS vars required (3 edits each — `COMPONENT_VAR_DEFAULTS`, `hermes.tcss`, all 4 skins):
- `$chevron-rev-search: #FFBF00` — amber warning tone
- `$chevron-completion: #5F9FD7` — blue completion tone
- `$chevron-locked: #666666` — muted gray

**Do NOT use CSS variable references** (`$warning`, `$primary`, `$text-muted`) in `hermes.tcss` declarations or `COMPONENT_VAR_DEFAULTS` values — Textual 8.2.3 does not resolve variable-to-variable at parse time (documented gotcha). Use literal hex throughout.

---

## `_mode` reactive

**`hermes_cli/tui/input/widget.py`**

```python
from ._mode import InputMode

class HermesInput(...):
    _mode: reactive[InputMode] = reactive(InputMode.NORMAL)
```

### `_compute_mode() -> InputMode`

New method on `HermesInput`. Called whenever any source-of-truth boolean changes:

```python
def _compute_mode(self) -> InputMode:
    """Derive display mode from source-of-truth flags. Priority: LOCKED > REV_SEARCH > BASH > COMPLETION > NORMAL."""
    if self.disabled:
        return InputMode.LOCKED
    if getattr(self, "_rev_mode", False):
        return InputMode.REV_SEARCH
    if self.has_class("--bash-mode"):
        return InputMode.BASH
    if self._completion_overlay_visible():
        return InputMode.COMPLETION
    return InputMode.NORMAL
```

### Call sites that must trigger `_mode` recompute

Add `self._mode = self._compute_mode()` at the end of each of these:
1. `on_text_area_changed` — after `_sync_bash_mode_ui` call (line 541)
2. `_exit_rev_mode` — after clearing `_rev_mode = False`
3. `action_rev_search` — after setting `_rev_mode = True`
4. `_set_input_locked` — after `add_class`/`remove_class` (and after `self.disabled` changes in callers — but callers are in watchers.py, so `_set_input_locked` must be called alongside each `self.disabled` mutation; it already is)
5. `_show_completion_overlay` and `_hide_completion_overlay` in `_path_completion.py` — add `self._mode = self._compute_mode()` at end of each

Note: `self.disabled` is set by `watchers.py` callers. They already call `_set_input_locked(locked)` alongside. The lock recompute happens in `_set_input_locked`.

---

## `watch__mode` — route affordances

```python
def watch__mode(self, old: InputMode, new: InputMode) -> None:
    """Single source of truth for chevron glyph, chevron color, and InputLegendBar."""
    self._sync_chevron_to_mode(new)
    self._sync_legend_to_mode(new)
```

### `_sync_chevron_to_mode(mode: InputMode)`

Add at **module level** in `widget.py` (not inside the method — function-local imports in watchers are a documented gotcha):
```python
from rich.style import Style
from rich.text import Text
from textual.widgets import Label
```

```python
_CHEVRON_GLYPHS = {
    InputMode.NORMAL:     "❯ ",
    InputMode.BASH:       "$ ",
    InputMode.REV_SEARCH: "⟲ ",
    InputMode.COMPLETION: "⊞ ",
    InputMode.LOCKED:     "⊘ ",
}
_CHEVRON_VAR = {
    InputMode.NORMAL:     "$accent",
    InputMode.BASH:       "$chevron-shell",
    InputMode.REV_SEARCH: "$chevron-rev-search",
    InputMode.COMPLETION: "$chevron-completion",
    InputMode.LOCKED:     "$chevron-locked",
}

def _sync_chevron_to_mode(self, mode: InputMode) -> None:
    glyph = _CHEVRON_GLYPHS[mode]
    var_name = _CHEVRON_VAR[mode]
    try:
        color_hex = self.app.get_css_variables().get(var_name.lstrip("$"), "")
        style = Style(color=color_hex) if color_hex else Style()
        self.query_one("#input-chevron", Label).update(Text(glyph, style=style))
    except Exception:
        pass
```

**Remove the existing chevron update in `_sync_bash_mode_ui`** — it is now handled by `watch__mode`.

### `_sync_legend_to_mode(mode: InputMode)` (consolidated — single query)

Merge the two legend-sync helpers into one method to avoid double DOM query and to correctly handle the ghost legend regression.

Add `"locked"` key to `InputLegendBar.LEGENDS` first:

**`hermes_cli/tui/widgets/input_legend_bar.py`** — `LEGENDS` dict:
```python
LEGENDS: ClassVar[dict[str, str]] = {
    "bash":       "shell mode  ·  Tab=path  ·  Enter=run  ·  Ctrl+C=clear",
    "rev_search": "rev-search  ·  ↑↓=cycle  ·  Esc=accept  ·  Ctrl+G=abort",
    "completion": "@file  ·  Tab=accept  ·  Enter=accept  ·  Esc=cancel",
    "ghost":      "suggestion  ·  Tab=accept  ·  →=accept",
    "locked":     "running…  ·  Ctrl+C to interrupt",   # NEW (I9)
}
```

```python
_LEGEND_KEY = {
    InputMode.BASH:       "bash",
    InputMode.REV_SEARCH: "rev_search",
    InputMode.COMPLETION: "completion",
    InputMode.LOCKED:     "locked",
}

def _sync_legend_to_mode(self, mode: InputMode) -> None:
    """Single query; handles all modes including LOCKED (I9) and ghost preservation."""
    try:
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        legend = self.app.query_one("#input-legend-bar", InputLegendBar)
        key = _LEGEND_KEY.get(mode)
        if key:
            legend.show_legend(key)
        else:
            # NORMAL: hide legend unless a ghost suggestion is active
            if not getattr(self, "suggestion", ""):
                legend.hide_legend()
            # else: ghost legend is showing; leave it — it owns itself via update_suggestion
    except Exception:
        pass
```

**Ghost legend regression guard**: When mode transitions back to NORMAL (e.g., after completion overlay closes), blindly calling `hide_legend()` would erase the ghost suggestion legend that was showing before. The `getattr(self, "suggestion", "")` check preserves it. `update_suggestion("")` → `_hide_ghost_legend` clears it separately when the suggestion expires.

**LOCKED legend (I9)**: now handled directly in `_LEGEND_KEY` — no separate method needed. Exiting LOCKED recomputes to another mode; the legend switches automatically.

(`_sync_locked_legend_to_mode` is deleted — its logic is now inside `_sync_legend_to_mode`.)

---

## Remove redundant affordances from existing methods

After `watch__mode` owns chevron and legend:

**`_sync_bash_mode_ui`** — remove the chevron update block (now owned by `watch__mode`). Remove the InputLegendBar block (now owned by `watch__mode`). Keep only the feedback.cancel and a `_refresh_placeholder()` call:
```python
def _sync_bash_mode_ui(self, is_bash: bool) -> None:
    """Chevron/legend owned by watch__mode. Placeholder via _refresh_placeholder()."""
    self._refresh_placeholder()
    try:
        if not is_bash:
            self.app.feedback.cancel("hint-bar")
    except Exception:
        pass
```

**`_refresh_placeholder()`** — integrate bash as the second priority tier (locked > bash > error > idle):
```python
def _refresh_placeholder(self) -> None:
    if self.disabled:
        self.placeholder = "running…  ·  Ctrl+C to interrupt"
        return
    if self.has_class("--bash-mode"):
        self.placeholder = "! shell mode  ·  Enter runs  ·  Ctrl+C clear"
        return
    if self.error_state:
        self.placeholder = self.error_state
        return
    self.placeholder = self._idle_placeholder
```

This preserves the single-source-of-truth rule: `_refresh_placeholder()` is the ONLY place that sets `self.placeholder`. Every state-changing path calls it; `_sync_bash_mode_ui` no longer writes `self.placeholder` directly.

**`action_rev_search`** — remove the InputLegendBar block (now owned by `watch__mode`). Keep the HintBar feedback flash (that's not a duplicate — it's informational text, not mode affordances):
```python
# DELETE the try block that calls legend.show_legend("rev_search")
```

**`_exit_rev_mode`** — remove the InputLegendBar block. Keep `feedback.cancel`:
```python
# DELETE the try block that calls legend.hide_legend()
```

---

## CompletionOverlay show/hide wiring

`_show_completion_overlay` and `_hide_completion_overlay` are methods on `_PathCompletionMixin` in **`hermes_cli/tui/input/_path_completion.py`** — `self` IS the HermesInput instance. Add the recompute at the end of each:

```python
# In _path_completion.py:
def _show_completion_overlay(self) -> None:
    # ... existing code ...
    self._mode = self._compute_mode()  # type: ignore[attr-defined]

def _hide_completion_overlay(self) -> None:
    # ... existing code ...
    self._mode = self._compute_mode()  # type: ignore[attr-defined]
```

---

## TCSS additions

**`hermes_cli/tui/hermes.tcss`** — add CSS var declarations (literal hex — no variable-to-variable):
```css
$chevron-rev-search: #FFBF00;
$chevron-completion: #5F9FD7;
$chevron-locked: #666666;
```

**`hermes_cli/tui/theme_manager.py`** — add to `COMPONENT_VAR_DEFAULTS` (same hex as hermes.tcss):
```python
"chevron-rev-search": "#FFBF00",
"chevron-completion": "#5F9FD7",
"chevron-locked":     "#666666",
```

**All 4 bundled skins** (`matrix`, `catppuccin`, `solarized-dark`, `tokyo-night`) — add `component_vars` entries for these 3 vars. Use the same defaults unless the skin wants to customize them.

---

## Tests

```python
class TestInputModeEnum:
    def test_default_mode_is_normal(self): ...
    def test_mode_is_locked_when_disabled(self): ...
    def test_mode_is_rev_search_when_rev_mode(self): ...
    def test_mode_is_bash_when_class_set(self): ...
    def test_mode_priority_locked_over_rev_search(self): ...
    def test_mode_priority_rev_search_over_bash(self): ...

class TestInputModeChevron:
    def test_chevron_normal_glyph(self): ...   # ❯
    def test_chevron_bash_glyph(self): ...     # $
    def test_chevron_rev_search_glyph(self): ... # ⟲
    def test_chevron_completion_glyph(self): ... # ⊞
    def test_chevron_locked_glyph(self): ...   # ⊘
    def test_chevron_color_resolved_from_css_var(self): ...

class TestInputModeLegend:
    def test_legend_shows_bash_key_in_bash_mode(self): ...
    def test_legend_shows_rev_search_key_in_rev_mode(self): ...
    def test_legend_shows_completion_key_in_completion_mode(self): ...
    def test_legend_shows_locked_key_in_locked_mode(self): ...  # I9
    def test_legend_hidden_in_normal_mode(self): ...
    def test_locked_legend_visible_with_text_in_field(self): ...  # I9: key behavior

class TestInputModeTransitions:
    def test_bash_to_normal_hides_legend(self): ...
    def test_locked_to_normal_hides_legend(self): ...
    def test_rev_search_enter_triggers_recompute(self): ...
    def test_rev_search_exit_triggers_recompute(self): ...
    def test_completion_show_triggers_recompute(self): ...
    def test_completion_hide_triggers_recompute(self): ...
    def test_normal_preserves_ghost_legend_when_suggestion_active(self): ...  # M1 regression guard

class TestInputModeCSSVars:
    def test_chevron_rev_search_var_in_component_defaults(self): ...
    def test_chevron_completion_var_in_component_defaults(self): ...
    def test_chevron_locked_var_in_component_defaults(self): ...
    def test_locked_legend_key_in_input_legend_bar(self): ...
```

Total: 29 tests.

---

## Implementation order

1. Create `_mode.py` with `InputMode` enum
2. Add module-level imports (`Style`, `Text`, `Label`) to `widget.py`
3. Add `_mode` reactive + `_compute_mode()` + `watch__mode` to `widget.py`
4. Add `_sync_chevron_to_mode` and `_sync_legend_to_mode` (consolidated — no separate locked method)
5. Integrate bash priority tier into `_refresh_placeholder()` (locked > bash > error > idle)
6. Simplify `_sync_bash_mode_ui` to call only `_refresh_placeholder()` + `feedback.cancel`
7. Add TCSS vars (literal hex) + skin entries (3 vars × 6 targets = 18 edits)
8. Strip redundant chevron/legend blocks from `action_rev_search` and `_exit_rev_mode`
9. Wire completion show/hide in `_path_completion.py`
10. Add `"locked"` key to `InputLegendBar.LEGENDS`
11. Write tests

---

## Risk notes

- `watch__mode` fires on every recompute. Keep it fast: no query_one in the hot path unless needed. `_compute_mode` should be ≤ 5 lines.
- `_completion_overlay_visible()` in `_compute_mode` queries DOM — acceptable since it's already called on every key event. Cache if it becomes a perf issue.
- Chevron color resolution via `get_css_variables()` is synchronous. If the dict is large, call it once and cache per mode-change (which is rare). The existing skin system already exposes this dict.
- Skin vars use literal hex (`#FFBF00`, `#5F9FD7`, `#666666`) — Textual 8.2.3 does not resolve variable-to-variable at parse time. This is already applied in the TCSS and COMPONENT_VAR_DEFAULTS sections above.
