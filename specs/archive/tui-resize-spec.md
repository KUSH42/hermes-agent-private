# TUI Terminal Resize Spec

**Status:** Draft 3 — 2026-04-20  
**Branch:** feat/tool-panel-v4  
**Target tests:** ~40

---

## 1. Problem Statement

Terminal resize is partially handled — 12 widgets have individual `on_resize()` methods but no coordination, debounce, or shared contract. Issues:

- Rapid resize fires redundant cache invalidations, paint rebuilds, and layout thrashes
- Threshold boundaries flicker (widget toggles class on every event near the edge)
- No minimum viable size: below ~40 cols or 8 rows the UI renders garbage instead of a graceful floor
- Several widgets have no resize handler but display content that changes meaning at different widths (LiveLineWidget, StatusBar, AssistantNameplate, OmissionBar)
- Scroll anchor lost in some paths during resize
- DrawilleOverlay resize re-scales animation but doesn't repaint with new dimensions
- No tests for resize during: drawille overlay active, media playing, reasoning streaming, completion open + resize
- Threshold values scattered (60, 80, 100, 12) — no single source of truth
- CompletionOverlay and VirtualCompletionList each resize independently; can produce inconsistent state

---

## 2. Current State Audit

### Working correctly (tests exist)

| Widget | Behavior | Tests |
|--------|----------|-------|
| HistorySearchOverlay | Re-renders results with new truncation width | test_history_search.py:646 |
| ToolGroup | `--narrow` ↔ wide at 80 cols | test_tool_group_widget.py:402 |
| InlineProseLog | Cache invalidation + paint rebuild | test_inline_prose.py:272 |
| CompletionOverlay | `--narrow` at 100 cols | test_input_completion_ux.py:291 |
| ToolsScreen | Dismiss if width < 60 | (impl only, no dedicated test) |
| mid-stream resize | No crash (40↔80 cols) | test_p2_gaps.py:74 |
| scroll lock across resize | `_user_scrolled_up` state preserved | test_p2_gaps.py:102 |
| ReasoningPanel | `_reasoning_log` has `wrap=True`; reflows automatically | test_reasoning_panel.py:203 |

### Gaps — no handler or incomplete

| Widget/System | Gap |
|--------------|-----|
| LiveLineWidget | No resize handler; ghost text suffix not recalculated on width change |
| StatusBar | Width-responsive label truncation missing |
| AssistantNameplate | Matrix/morph effects use fixed-width canvas; no resize |
| OmissionBar | `[--][-][+][++]` label strings not recalculated |
| InlineMediaWidget | SeekBar doesn't `refresh()` after resize (already width-aware in render) |
| DrawilleOverlay | Re-scales animation engine but no `refresh()` after → stale pixels |
| VirtualCompletionList + CompletionOverlay | Independent handlers; can diverge |
| Minimum size floor | No enforcement below ~40 cols or 8 rows |
| Threshold hysteresis | 0-col dead-band around every threshold → class flip-flop on drag |
| App-level resize debounce | No throttle; each event fires app-level reflow (min-size, bar visibility, emoji reload) |

---

## 3. Design

### 3.1 Shared Resize Utils

New file: `hermes_cli/tui/resize_utils.py`

```python
# All threshold comparisons use these — no magic numbers in widget code
THRESHOLD_ULTRA_NARROW = 40   # below: show MinSizeOverlay, hide all decorations
THRESHOLD_NARROW       = 60   # ToolPanel compact, ToolsScreen dismiss
THRESHOLD_TOOL_NARROW  = 80   # ToolGroup --narrow
THRESHOLD_COMP_NARROW  = 100  # CompletionOverlay --narrow
THRESHOLD_MIN_HEIGHT   = 8    # below: show MinSizeOverlay
THRESHOLD_BAR_HIDE     = 12   # below: hide bottom bar widgets

HYSTERESIS             = 2    # dead-band ± cols around each threshold


def crosses_threshold(old: int, new: int, threshold: int, hyst: int = HYSTERESIS) -> bool:
    """True only when crossing cleanly through the dead-band zone.

    Dead-band is [threshold-hyst, threshold+hyst). Within this zone no state
    change fires, preventing class flip-flop on drag near a boundary.
    Initial state: passing old=0 always triggers for thresholds ≥ HYSTERESIS.
    """
    lo, hi = threshold - hyst, threshold + hyst
    was_above = old >= hi
    now_below = new < lo
    was_below = old < lo
    now_above = new >= hi
    return (was_above and now_below) or (was_below and now_above)
```

Each widget that uses hysteresis stores `_last_resize_w: int = 0` initialized in `__init__`. Canonical pattern:

```python
def on_resize(self, event: Resize) -> None:
    w = event.size.width
    if crosses_threshold(self._last_resize_w, w, THRESHOLD_TOOL_NARROW):
        self.set_class(w < THRESHOLD_TOOL_NARROW, "--narrow")
    self._last_resize_w = w
```

### 3.2 App-Level Resize Coordinator

`HermesApp.on_resize()` gains a debounce guard that coalesces rapid events before running app-level coordination (min-size overlay, bar visibility, emoji reload). Individual widget `on_resize()` methods still fire on every Textual event — for expensive widget-level work, use `call_after_refresh()` to defer until layout is committed.

```python
# app.py — extend existing on_resize
_RESIZE_DEBOUNCE_MS = 60

# In __init__:
#   self._pending_resize: Resize | None = None
#   self._resize_timer: Timer | None = None

def on_resize(self, event: Resize) -> None:
    self._pending_resize = event
    if self._resize_timer is not None:
        self._resize_timer.stop()          # Timer.stop(), not .cancel()
    self._resize_timer = self.set_timer(
        self._RESIZE_DEBOUNCE_MS / 1000,
        self._flush_resize,
    )

def _flush_resize(self) -> None:
    event = self._pending_resize
    if event is None:
        return
    self._pending_resize = None
    self._resize_timer = None
    w, h = event.size.width, event.size.height
    self._maybe_reload_emoji(event)        # extracted from existing on_resize inline block
    self._apply_min_size_overlay(w, h)
    self._apply_bar_visibility(w, h)
```

> **Scope:** Debounce applies to app-level work only. Widget `on_resize()` still fires every event; use `call_after_refresh()` for anything that reads committed layout dimensions.

### 3.3 Minimum Size Floor

New widget: `hermes_cli/tui/min_size_overlay.py`

```
┌──────────────────────┐
│  ⚠  Terminal too     │
│     small (38×6)     │
│  Resize to ≥40×8     │
└──────────────────────┘
```

- **`MinSizeBackdrop`**: full-screen widget (`width: 100%; height: 100%`), `layer: overlay` (already in `layers: base overlay tooltip` at hermes.tcss:45), `can_focus = False`, `ALLOW_MAXIMIZE = False`
- Contains a centered `MinSizeBox` child with the message
- Mounted on `self.screen` (not OutputPanel) via `_apply_min_size_overlay()`
- Dismissed automatically (removed from DOM) when size exceeds floor
- Full-screen coverage dims the unrenderable terminal content beneath it

`_apply_min_size_overlay(w, h)` in HermesApp:

```python
def _apply_min_size_overlay(self, w: int, h: int) -> None:
    too_small = w < THRESHOLD_ULTRA_NARROW or h < THRESHOLD_MIN_HEIGHT
    existing = self.screen.query("MinSizeBackdrop")
    if too_small and not existing:
        self.screen.mount(MinSizeBackdrop(w, h))
    elif too_small and existing:
        existing.first(MinSizeBackdrop).update(w, h)
    elif not too_small and existing:
        existing.first(MinSizeBackdrop).remove()
```

### 3.4 Widget-Specific Fixes

#### LiveLineWidget

`on_resize` in Textual delivers the widget's own new size (not app size):

```python
# New attribute in __init__:
#   self._full_ghost_suffix: str = ""   # untruncated ghost completion text
#   self._visible_cols: int = 80        # updated each resize

def on_resize(self, event: Resize) -> None:
    self._visible_cols = event.size.width
    self._recalc_ghost_truncation()
```

`_recalc_ghost_truncation()` uses `cell_len()` (not `len()`) to handle wide characters:

```python
from rich.cells import cell_len

def _recalc_ghost_truncation(self) -> None:
    avail = self._visible_cols - cell_len(self._display_text) - 2
    self._ghost_suffix = self._full_ghost_suffix[:max(0, avail)]
```

`_full_ghost_suffix` is set by the existing ghost-text assignment path (wherever `_ghost_suffix` is currently written) — store the full untruncated value there, then call `_recalc_ghost_truncation()` to derive the display slice. `_ghost_suffix` is the display-truncated slice used at render time.

#### AssistantNameplate

`_canvas_width` is a new attribute initialized in `__init__` to `80` (safe default):

```python
# __init__:
#   self._canvas_width: int = 80
#   self._last_nameplate_w: int = 0

def on_resize(self, event: Resize) -> None:
    new_w = event.size.width
    if abs(new_w - self._canvas_width) > HYSTERESIS * 2:
        self._canvas_width = new_w
        self._restart_animation()
    self._last_nameplate_w = new_w
```

`_restart_animation()` sets `_canvas_width` then lets the next timer tick pick it up — no explicit frame clear, so the last rendered frame holds until the new frame renders.

#### OmissionBar

`on_resize` delivers the widget's own rendered width (not terminal width). OmissionBar may be narrower than the terminal if it doesn't span full width, so icon-only mode (< 36 widget cols) is reachable even when terminal is > 40 cols wide and MinSizeBackdrop is not shown.

`_rerender_labels(w)` selects label text based on available widget width. Four shrink steps with explicit thresholds:

| Width | Label format |
|-------|-------------|
| ≥ 60 | `[--]  [-]  [+]  [++]` (full with spaces) |
| 48–59 | `[--] [-] [+] [++]` (compact, no extra space) |
| 36–47 | `--  -  +  ++` (no brackets) |
| < 36 | `▾▾ ▾ ▴ ▴▴` (icon-only) |

```python
# __init__:
#   self._last_omission_w: int = 0

def on_resize(self, event: Resize) -> None:
    w = event.size.width
    for threshold in (60, 48, 36):
        if crosses_threshold(self._last_omission_w, w, threshold):
            self._rerender_labels(w)
            break
    self._last_omission_w = w
```

#### InlineMediaWidget / SeekBar

`SeekBar` already computes `bar_cols = width - self._ICON_COLS - self._TIME_COLS` at render time via `self.size.width`. No `update_width()` needed — just trigger a repaint:

```python
# InlineMediaWidget
def on_resize(self, event: Resize) -> None:
    self._seekbar.refresh()
```

#### DrawilleOverlay

Existing handler re-scales engine but doesn't call `refresh()`, leaving stale pixels:

```python
def on_resize(self, event: Resize) -> None:
    w, h = event.size.width, event.size.height
    self._engine.resize(w * 2, h * 4)
    # Canvas always fills 100% of terminal (w*2 braille dots = w cols)
    # No x-offset needed; just repaint with new engine dimensions
    self.refresh()
```

#### CompletionOverlay + VirtualCompletionList coordination

Both fire `on_resize`. Extract shared state to a module-level helper in `completion_overlay.py`:

```python
def _apply_completion_width_state(
    overlay: "CompletionOverlay",
    vlist: "VirtualCompletionList",
    w: int,
) -> None:
    if w == getattr(overlay, "_last_applied_w", None):
        return
    overlay._last_applied_w = w
    overlay.set_class(w < THRESHOLD_COMP_NARROW, "--narrow")
    vlist._update_overflow_badge()
```

Both `CompletionOverlay.on_resize()` and `VirtualCompletionList.on_resize()` call this. `_last_applied_w: int | None = None` initialized in `CompletionOverlay.__init__`.

### 3.5 Scroll Anchor Preservation

OutputPanel uses `_user_scrolled_up: bool` (existing, widgets.py:2131). Add explicit handler:

```python
def on_resize(self, event: Resize) -> None:
    if not self._user_scrolled_up:
        # pinned to bottom — stay there after reflow
        self.call_after_refresh(self.scroll_end, animate=False)
    else:
        # preserve fractional scroll position through reflow
        frac = self.scroll_y / max(1, self.virtual_size.height)
        def _restore():
            self.scroll_y = int(frac * self.virtual_size.height)
        self.call_after_refresh(_restore)
```

`scroll_end(animate=False)` is available via `ScrollableContainer` inheritance (used in app.py:988).

This makes explicit what was previously implicit — existing test at test_p2_gaps.py:102 should still pass.

### 3.6 StatusBar Truncation

```python
# In __init__:
#   self._last_status_w: int = 0

def on_resize(self, event: Resize) -> None:
    w = event.size.width
    # Use independent ifs — a jump from w=90 to w=50 must cross both thresholds
    if crosses_threshold(self._last_status_w, w, THRESHOLD_TOOL_NARROW):
        mode = "full" if w >= THRESHOLD_TOOL_NARROW else "medium"
        self._set_label_mode(mode)
    if crosses_threshold(self._last_status_w, w, THRESHOLD_NARROW):
        if w < THRESHOLD_NARROW:
            self._set_label_mode("short")
        elif w >= THRESHOLD_TOOL_NARROW:
            self._set_label_mode("full")
        # else: medium already set by first block
    self._last_status_w = w
```

`_set_label_mode(mode)` switches between pre-rendered label strings per widget:
- `"full"` — complete text (e.g. `"Session: abc123"`)
- `"medium"` — abbreviated (e.g. `"abc123"`)
- `"short"` — icon only (e.g. `"◈"`)

Label strings generated in `compose()` / `on_mount()`.

---

## 4. CSS Updates

`hermes.tcss` additions:

```css
/* MinSizeBackdrop — full-screen dim layer */
MinSizeBackdrop {
    layer: overlay;
    width: 100%;
    height: 100%;
    background: $surface 70%;
    align: center middle;
}

MinSizeBackdrop MinSizeBox {
    width: auto;
    height: auto;
    min-width: 26;
    min-height: 4;
    border: round $warning;
    padding: 0 2;
    background: $surface;
}

MinSizeBackdrop .min-size-warning {
    color: $warning;
    text-style: bold;
}

MinSizeBackdrop .min-size-hint {
    color: $text-muted;
}
```

> `$text-muted` is a Textual built-in design token — no custom declaration needed (confirmed in hermes.tcss:597 comment).

> Layer ordering: `layers: base overlay tooltip` at hermes.tcss:45. `layer: overlay` on MinSizeBackdrop is correct and sufficient — no `z-index` needed.

---

## 5. Test Plan

~40 tests across 3 files.

### 5.1 `tests/tui/test_resize_spec.py` — core resize (~20 tests)

| # | Test | Assertion |
|---|------|-----------|
| R01 | `test_min_size_overlay_shown_narrow` | MinSizeBackdrop mounted at 30×10 |
| R02 | `test_min_size_overlay_shown_short` | MinSizeBackdrop mounted at 60×6 |
| R03 | `test_min_size_overlay_dismissed_on_grow` | MinSizeBackdrop removed when terminal grows past floor |
| R04 | `test_hysteresis_no_class_change_in_dead_band` | `--narrow` NOT toggled when width stays in dead-band [78, 82) around threshold 80 |
| R05 | `test_hysteresis_class_applied_on_clear_crossing` | `--narrow` applied when width moves from 90 → 70 (clear crossing of 80) |
| R06 | `test_debounce_fires_single_flush` | 10 rapid resize events → 1 `_flush_resize` call |
| R07 | `test_debounce_uses_last_size` | Final size (not first) applied after burst |
| R08 | `test_output_panel_scroll_pinned_stays_bottom` | Panel with `_user_scrolled_up=False` stays at bottom after resize |
| R09 | `test_output_panel_fractional_scroll_preserved` | Panel with `_user_scrolled_up=True` preserves fractional position |
| R10 | `test_statusbar_full_mode_wide` | Full labels when w=100 |
| R11 | `test_statusbar_medium_mode_mid` | Medium labels when w=70 |
| R12 | `test_statusbar_short_mode_narrow` | Short labels when w=50 |
| R13 | `test_live_line_ghost_truncated_on_narrow` | Ghost suffix trimmed at w=40 |
| R14 | `test_live_line_ghost_full_on_wide` | Ghost suffix untrimmed at w=120 |
| R15 | `test_omission_bar_icon_only_below_36` | OmissionBar widget shows icon-only labels when widget width=35 (widget width, not terminal width — OmissionBar can be narrower than terminal) |
| R16 | `test_omission_bar_full_labels_wide` | Full labels at w=70 |
| R17 | `test_seekbar_refreshed_on_resize` | SeekBar.refresh() called on InlineMediaWidget resize |
| R18 | `test_crosses_threshold_rising` | `crosses_threshold(50, 85, 80)` → True |
| R19 | `test_crosses_threshold_falling` | `crosses_threshold(85, 50, 80)` → True |
| R20 | `test_crosses_threshold_within_dead_band` | `crosses_threshold(81, 83, 80)` → False (both in [78, 82)) |

### 5.2 `tests/tui/test_resize_widgets.py` — widget-level (~12 tests)

| # | Test | Assertion |
|---|------|-----------|
| W01 | `test_nameplate_restarts_on_significant_resize` | `_restart_animation` called when delta > HYSTERESIS*2 |
| W02 | `test_nameplate_no_restart_small_delta` | No restart when delta ≤ HYSTERESIS*2 |
| W03 | `test_drawille_engine_resize_called` | `engine.resize(w*2, h*4)` called on resize event |
| W04 | `test_drawille_refresh_called_after_resize` | `refresh()` called after engine resize |
| W05 | `test_completion_vlist_coordinated_width` | CompletionOverlay and VList share same `_last_applied_w` after resize |
| W06 | `test_completion_no_double_update_same_width` | `_apply_completion_width_state` skips if w unchanged |
| W07 | `test_tools_screen_dismisses_narrow` | ToolsScreen pops at w < 60 |
| W08 | `test_tools_screen_stays_on_adequate_width` | ToolsScreen stays at w = 60 |
| W09 | `test_keymap_wide_layout_over_80` | Wide content selected at w ≥ 80 |
| W10 | `test_keymap_narrow_layout_under_80` | Narrow content selected at w < 80 |
| W11 | `test_inline_image_refit_on_resize` | InlineImageWidget triggers watch_image on resize |
| W12 | `test_statusbar_jump_across_both_thresholds` | Jump from w=90 to w=50 sets mode="short" (not "medium") |

### 5.3 `tests/tui/test_resize_integration.py` — integration (~8 tests)

| # | Test | Assertion |
|---|------|-----------|
| I01 | `test_resize_during_reasoning_stream_no_crash` | Resize mid-reasoning → no exception |
| I02 | `test_resize_during_completion_open_no_crash` | Resize with completion overlay visible → no crash |
| I03 | `test_resize_during_drawille_overlay_no_crash` | Resize with drawille active → no crash + refresh fired |
| I04 | `test_resize_during_media_playback_no_crash` | Resize with InlineMediaWidget mounted → no crash |
| I05 | `test_resize_history_search_stays_synced` | HistorySearchOverlay re-renders results after resize |
| I06 | `test_resize_to_floor_and_back` | Shrink to 30×6 shows MinSizeBackdrop; grow back to 80×24 removes it, no stale state |
| I07 | `test_resize_burst_no_crash_no_stale_state` | Burst of 15 resize events → no crash, final widget state matches last size |
| I08 | `test_crosses_threshold_initial_state` | Widget at `_last_resize_w=0` → w=90 fires handler (old=0 → new=90 crosses threshold 80) |

---

## 6. Implementation Order

1. `resize_utils.py` — thresholds + `crosses_threshold()` util  
2. Migrate existing widgets to use constants from `resize_utils` (no behavior change)  
3. Add hysteresis (`_last_resize_w`, `crosses_threshold`) to all existing threshold comparisons  
4. Add debounce to `HermesApp.on_resize()` — `_resize_timer`, `_flush_resize`, `_maybe_reload_emoji`  
5. `OutputPanel.on_resize()` — scroll anchor using `_user_scrolled_up`  
6. `MinSizeBackdrop` + `MinSizeBox` widgets + CSS + `_apply_min_size_overlay()` in HermesApp  
7. `LiveLineWidget.on_resize()` — `_full_ghost_suffix` attribute + `_recalc_ghost_truncation()` with `cell_len()`  
8. `AssistantNameplate.on_resize()` — `_canvas_width` attribute + `_restart_animation()` dead-band  
9. `InlineMediaWidget.on_resize()` — `self._seekbar.refresh()`  
10. `OmissionBar.on_resize()` — `_rerender_labels()` with 4 breakpoints + hysteresis  
11. `StatusBar.on_resize()` — label mode with independent `crosses_threshold()` calls  
12. `DrawilleOverlay.on_resize()` — add `self.refresh()` after engine resize  
13. `CompletionOverlay` + `VirtualCompletionList` — extract `_apply_completion_width_state()`  
14. Tests (R01–R20, W01–W12, I01–I08)

---

## 7. Out of Scope

- SIGWINCH handling (Textual owns this)
- Font/DPI changes (cell pixel change detected by existing `_emoji_cell_px` path)
- Split-pane / multi-pane layouts (not implemented)
- RTL/BiDi reflow (not in project scope)
- Static analysis for magic numbers (separate CI concern)
- ReasoningPanel: `_reasoning_log` uses `wrap=True` — reflows automatically, no handler needed
