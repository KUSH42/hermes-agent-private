# TUI Mouse UX — Comprehensive Spec

**Date:** 2026-04-20  
**Branch:** `feat/mouse-ux`  
**Scope:** `hermes_cli/tui/app.py`, `widgets.py`, `tool_blocks.py`, `tool_group.py`,
`overlays.py`, `context_menu.py`, `hermes.tcss`, `config.py`  
**Target tests:** ~65

---

## Executive Summary

17 mouse interactions work correctly. 5 are partial. 12 gaps remain — 2 break
expected terminal conventions (P0), 4 hurt daily workflow (P1), and 6 are polish (P2).

This spec addresses all 22 issues across 6 phases.

---

## Severity Classification

| Tier | Meaning |
|------|---------|
| P0 | Breaks terminal convention; confuses or frustrates on first encounter |
| P1 | Significant friction every session |
| P2 | Polish / power-user gaps |

---

## Issue Inventory

### Theme A — Broken Affordances (P0)

#### A1 — Dead scrollbar track (P0)

**Current:** `OutputPanel` has `scrollbar-size-vertical: 1` — scrollbar is rendered and
visible but clicking/dragging it does nothing. Textual does not wire scrollbar drag
to `CopyableRichLog` (the inner log, not `OutputPanel`) because the log has
`overflow-y: hidden`.

**Impact:** Visible affordance that silently fails. Users click, nothing happens. Classic
"liar element" antipattern.

**Fix (option A — hide):** Remove `scrollbar-size-vertical: 1` from `OutputPanel` CSS.
Scroll is already mouse-wheel driven; the track provides nothing extra.

**Fix (option B — wire):** Add `scrollbar-size-vertical: 1` to `CopyableRichLog` CSS
and remove from `OutputPanel`. `CopyableRichLog` has `overflow-y: scroll` internally
(or set it), so Textual drives the scrollbar natively. Remove `OutputPanel.on_mouse_scroll_*`
and let Textual's native scroll handle it.

**Chosen approach:** Option A (hide). Option B is a large scroll refactor. Removing
the dead scrollbar is a one-line fix; scroll via wheel + keyboard remains fully functional.

**Implementation:**
- `hermes.tcss`: remove `scrollbar-size-vertical: 1` from `OutputPanel` block.
- No logic changes.

**Tests:** 1 — `OutputPanel` default CSS contains no `scrollbar-size-vertical` key
set to non-zero value.

---

#### A2 — `GroupHeader.on_click` fires on right-click, triggers both toggle + context menu (P0)

**Current:** `tool_group.py` `GroupHeader.on_click()` does NOT filter by button number —
any click fires the collapse toggle. When user right-clicks a group header, both the
toggle fires AND `HermesApp.on_click` context menu fires. Group collapses unexpectedly.

**Fix:** Add `if event.button != 1: return` at top of `GroupHeader.on_click()`.

**Tests:** 2 — right-click (button 3) does not toggle; left-click (button 1) does toggle.

---

### Theme B — Missing Terminal Conventions (P0/P1)

#### B1 — Middle-click paste missing (P0)

**Current:** Middle-click (button 2) is ignored everywhere. On Linux/X11 and many
terminal emulators, middle-click pastes the primary selection (X11 clipboard).
This is one of the most muscle-memory interactions in any terminal tool.

**Fix:** In `HermesInput.on_click()` (or add handler if absent):

```python
def on_click(self, event: Click) -> None:
    if event.button == 2:
        try:
            import subprocess
            result = subprocess.run(
                ["xclip", "-o", "-selection", "primary"],
                capture_output=True, text=True, timeout=0.5
            )
            if result.returncode == 0 and result.stdout:
                self.insert(result.stdout)
        except Exception:
            pass  # xclip absent or failed — silent fallback
        event.stop()
```

Fallback chain: `xclip -selection primary` → `xsel --primary` → silent no-op.
Guard with `sys.platform == "linux"` to avoid confusing macOS users (no primary
selection concept there).

**Tests:** 3 — middle-click on `HermesInput` inserts primary clipboard text (mocked
subprocess); middle-click ignored silently when xclip absent; right/left click
unaffected.

---

#### B2 — Ctrl+click should copy, plain click should open (P1)

**Current:** Left-click on any URL or file path in `CopyableRichLog.on_click()`
immediately calls `os.startfile`/`xdg-open`. Users who click to check what the link
is get an immediate browser open. No way to copy without right-click context menu.

**Impact:** Every accidental click on a path in tool output opens a file.

**Fix:** Invert the convention:

| Click type | Behavior |
|------------|----------|
| Plain left-click | Copy URL/path to clipboard (with `⎘ Copied` flash) |
| Ctrl+left-click | Open URL/path in browser/file manager |

In `CopyableRichLog.on_click()`:
- Check `event.ctrl` modifier
- `not event.ctrl` → copy via existing clipboard helper, flash hint
- `event.ctrl` → existing open logic

**Note:** `event.ctrl` is a bool on Textual's `Click` event. Verify name at
implementation time (may be `event.ctrl` or `event.modifiers` set).

**Tests:** 4 — ctrl+click triggers open; plain click copies; no-link click is no-op;
modifier check does not affect right-click path.

---

### Theme C — Scroll Improvements (P1/P2)

#### C1 — Scroll sensitivity hardcoded at 3 lines (P1)

**Current:** `_SCROLL_LINES = 3` constant in `widgets.py`. No config, no scaling.
Trackpad users and high-DPI mouse users get the same 3-line jumps as keyboard navigation.

**Fix:**
- Add `terminal.scroll_lines: int = 3` to `DEFAULT_CONFIG` in `config.py` (valid range 1–20).
- Wire through `cli.py` → `HermesApp._scroll_lines: int` attr (set in `__init__`).
- `OutputPanel.on_mouse_scroll_up/down`: replace `_SCROLL_LINES` constant with
  `self.app._scroll_lines` (or pass via constructor; prefer app attr for simplicity).
- Keep `_SCROLL_LINES` as module-level fallback default only.

**Tests:** 3 — default is 3; config value 7 is respected in scroll handler; out-of-range
config clamps to 1–20.

---

#### C2 — Scrollbar fully removed from layout (P2)

Covered by A1 fix above (remove the CSS line). No separate implementation needed.

---

### Theme D — Hover Affordances (P1/P2)

#### D1 — No tooltip system (P1)

**Current:** 7 CSS hover rules provide background-color feedback only. No text hints.
Users discover shortcuts by accident or reading docs. Critical for discoverability:
`ToolHeader` hover gives no hint that left-click opens, right-click shows menu.

**Implementation: `Tooltip` widget**

```
hermes_cli/tui/tooltip.py  (new, ~80 lines)
```

```python
class Tooltip(Widget):
    """Ephemeral hover tooltip. Mount via TooltipMixin; unmounts on mouse_leave."""
    DEFAULT_CSS = """
    Tooltip {
        layer: tooltip;
        background: $surface;
        border: tall $accent 50%;
        padding: 0 1;
        width: auto;
        height: auto;
        max-width: 40;
        color: $text-muted;
        display: none;
    }
    """
    text: reactive[str] = reactive("")

    def render(self) -> str:
        return self.text
```

**`TooltipMixin`** — mixin for any `Widget` that wants a tooltip:

```python
class TooltipMixin:
    _tooltip_text: str = ""
    _tooltip_timer: Timer | None = None
    _tooltip_widget: Tooltip | None = None
    _TOOLTIP_DELAY_MS: int = 500

    def on_mouse_enter(self, event: MouseEnter) -> None:
        if not self._tooltip_text:
            return
        self._tooltip_timer = self.set_timer(
            self._TOOLTIP_DELAY_MS / 1000,
            self._show_tooltip
        )

    def on_mouse_leave(self, event: MouseLeave) -> None:
        if self._tooltip_timer:
            self._tooltip_timer.cancel()
            self._tooltip_timer = None
        self._dismiss_tooltip()

    def _show_tooltip(self) -> None:
        if self._tooltip_widget and self._tooltip_widget.is_mounted:
            return
        t = Tooltip()
        t.text = self._tooltip_text
        self.app.screen.mount(t)
        # Position near widget — use offset_in(screen) + height
        region = self.content_region
        t.offset = Offset(region.x, region.y + region.height)
        self._tooltip_widget = t

    def _dismiss_tooltip(self) -> None:
        if self._tooltip_widget and self._tooltip_widget.is_mounted:
            self._tooltip_widget.remove()
        self._tooltip_widget = None
```

**Apply `TooltipMixin` to:**

| Widget | `_tooltip_text` |
|--------|----------------|
| `ToolHeader` | `"Left-click: open  Right-click: menu"` |
| `StreamingCodeBlock` header area | `"Left-click: expand/collapse  Right-click: copy"` |
| `ReasoningPanel` (when `--closeable`) | `"Click to collapse reasoning"` |
| `OmissionBar` scroll buttons | `"[↑] Scroll up  [↓] Scroll down"` |
| `InlineThumbnail` | `"Click to scroll to image"` |
| `SeekBar` | `"Click to seek"` |

**TCSS:** Add `layer: tooltip;` declaration at app-screen level (Textual layers system).
Tooltip must be on a named layer that renders above all other content.

```css
Screen {
    layers: base overlay tooltip;
}
```

**Tests:** 8 — tooltip shows after delay; dismissed on mouse_leave; dismissed if timer
cancelled before firing; tooltip text rendered; mixin on ToolHeader produces correct
text; mixin on StreamingCodeBlock produces correct text; layer is above other content
(CSS check); Tooltip with empty `_tooltip_text` does not mount.

---

#### D2 — `CopyableBlock` copy button: no hover hint (P2)

**Current:** "⎘" button appears on hover but has no tooltip and no label. New users
don't recognize the symbol.

**Fix:** Apply `TooltipMixin` to the lazily-mounted copy button widget inside
`CopyableBlock`. Set `_tooltip_text = "Copy block"`. Alternatively, add a `title`
attribute (`Widget.tooltip` is not a Textual built-in — use `TooltipMixin`).

**Tests:** 1 — copy button in `CopyableBlock` has `_tooltip_text == "Copy block"`.

---

### Theme E — Double-Click (P2)

#### E1 — No double-click handlers anywhere (P2)

**Context:** Textual does not fire a native "double-click" event. Must be emulated via
timestamp comparison in `on_click`.

**Pattern (shared helper, add to `widgets.py` module level):**

```python
_DOUBLE_CLICK_MS = 300

def _is_double_click(widget: Widget, event: Click) -> bool:
    """Returns True and resets state if this click is within double-click window."""
    now = event.time  # Textual Click carries a timestamp
    last = getattr(widget, "_last_click_time", 0.0)
    widget._last_click_time = now
    return (now - last) * 1000 < _DOUBLE_CLICK_MS
```

**Apply to:**

| Widget | Single-click | Double-click |
|--------|-------------|--------------|
| `StreamingCodeBlock` | (unchanged) toggle collapse | Select all text in block (copy to clipboard) |
| `ReasoningPanel` | (unchanged) toggle collapse | Expand to full height (remove `max-height` cap if any) |
| `ToolHeader` (finalized, no path) | (unchanged) toggle collapse | Copy tool result summary to clipboard |

**Implementation notes:**
- `event.time` — verify Textual `Click` attribute name at implementation time.
  May be `event.time` (float, seconds since epoch) or absent; fallback:
  `import time; now = time.monotonic()` stored on widget as `_last_click_time`.
- Use `time.monotonic()` fallback pattern — safer than relying on event attribute.
- Double-click on `StreamingCodeBlock` "copy all": iterate `self._log.lines`, join,
  copy via clipboard helper. Flash `"⎘ Copied"` hint.

**Tests:** 6 — double-click on SCB copies text; single-click on SCB toggles; double-click
on ReasoningPanel expands; single-click collapses; double-click on ToolHeader (no path)
copies summary; `_is_double_click` threshold boundary (within 300ms = True, beyond = False).

---

### Theme F — Modifier Keys (P2)

#### F1 — Shift+click in history search (P2)

**Current:** `TurnResultItem.on_click()` handles single left-click only. Multiple results
cannot be selected.

**Fix:**
- Add `_last_selected_idx: int | None = None` to `HistorySearchOverlay`.
- In `TurnResultItem.on_click()`:
  - If `event.shift` and overlay has `_last_selected_idx`: select range
    `[min(last, current), max(last, current)]` inclusive; post
    `HistorySearchOverlay.RangeSelected(indices)` message.
  - Else: single select as before; update `overlay._last_selected_idx = self._idx`.
- `HistorySearchOverlay.on_range_selected()`: add CSS class `--selected` to all
  items in range; store `_selected_indices: set[int]`.
- `Enter` key in overlay: if `_selected_indices` non-empty, scroll to first selected
  turn; otherwise existing single-jump behavior.
- CSS: `TurnResultItem.--selected { background: $accent 20%; }` in `hermes.tcss`.

**Tests:** 5 — shift+click selects range; plain click clears range, selects single;
enter with multi-select jumps to first; `--selected` class applied to range; shift+click
without prior click = single select.

---

#### F2 — Context menu position stale when invoked without mouse event (P2)

**Current:** `_show_context_menu(event)` uses `event.screen_x`, `event.screen_y` for
position. But `_show_context_menu` can be called from keyboard shortcuts where there
is no real `Click` event. In those cases position can be (0, 0) or stale.

**Fix:**
- Add `x: int | None = None, y: int | None = None` kwargs to `_show_context_menu`.
- When called from keyboard: pass focused widget's screen region center as x/y.
  ```python
  widget = self.focused
  if widget:
      region = widget.content_region
      x, y = region.x + region.width // 2, region.y + region.height // 2
  ```
- Context menu clamp logic already handles viewport bounds — just supply a valid
  starting position.

**Tests:** 2 — keyboard-invoked context menu appears at focused widget center; mouse-
invoked context menu appears at click position.

---

## Phase Plan

### Phase 1 — Bug fixes + conventions (P0 + B1 + B2)

**Issues:** A1, A2, B1, B2  
**Files:** `hermes.tcss`, `tool_group.py`, `input_widget.py`, `widgets.py`  
**Tests:** ~10

1. `A1` Remove dead scrollbar CSS line.
2. `A2` Add button guard to `GroupHeader.on_click`.
3. `B1` Middle-click paste in `HermesInput`.
4. `B2` Invert click/ctrl+click behavior in `CopyableRichLog.on_click`.

---

### Phase 2 — Scroll config + Tooltip system (C1, D1, D2)

**Issues:** C1, D1, D2  
**Files:** `config.py`, `cli.py`, `widgets.py`, `tooltip.py` (new), `tool_blocks.py`,
`overlays.py`, `hermes.tcss`  
**Tests:** ~22

1. `C1` Add `terminal.scroll_lines` config; wire through to `OutputPanel`.
2. `D1` Implement `tooltip.py` with `Tooltip` widget + `TooltipMixin`; apply to 6 widgets.
3. `D2` Apply `TooltipMixin` to copy button in `CopyableBlock`.

---

### Phase 3 — Double-click, modifiers, context menu fix (E1, F1, F2)

**Issues:** E1, F1, F2  
**Files:** `widgets.py`, `overlays.py`, `hermes.tcss`, `app.py`  
**Tests:** ~13

1. `E1` `_is_double_click` helper; wire to SCB, ReasoningPanel, ToolHeader.
2. `F1` Shift+click range select in `HistorySearchOverlay`.
3. `F2` Fallback position for keyboard-triggered context menu.

---

## Test Count Summary

| Phase | Issues | Tests |
|-------|--------|-------|
| 1 | A1, A2, B1, B2 | 10 |
| 2 | C1, D1, D2 | 22 |
| 3 | E1, F1, F2 | 13 |
| **Total** | **9 issues** | **~45** |

---

## Implementation Notes

### Textual `Click` event attributes

Verify at implementation time — Textual 8.x `Click` event fields:
- `event.button: int` — 1=left, 2=middle, 3=right ✓ (confirmed used in existing code)
- `event.ctrl: bool` — ctrl modifier ✓ (check; may be `event.ctrl` or `event.modifiers`)
- `event.shift: bool` — shift modifier (check at implementation time)
- `event.time` — may not exist; use `time.monotonic()` for double-click detection

### Linux-only guards

Middle-click paste (`B1`) should be guarded:
```python
import sys
if sys.platform != "linux":
    return
```
macOS has no primary selection. Windows has no `xclip`. Guard prevents confusing
silent failures on non-Linux hosts.

### Tooltip layer ordering

`Screen { layers: base overlay tooltip; }` must be declared in `hermes.tcss`.
If `overlay` layer already exists (overlays use it), add `tooltip` after it.
Check current `Screen` CSS block before editing.

### Ctrl+click modifier access

Textual `Click` may expose modifiers as `event.ctrl` (bool) or `event.modifiers`
(set of strings). Check `textual.events.Click` source in the installed venv before
implementing. Both patterns are used in the Textual codebase.

### `_is_double_click` — thread safety

`_last_click_time` is a plain float attribute on the widget. Click events fire on
the event loop (main thread). No lock needed.

---

## Non-Goals

- Drag-to-resize panels (requires major layout refactor)
- Mouse capture / drag-scroll affordance (no use case justifies complexity)
- Long-press / hold detection (no mobile target)
- Triple-click line-select (rare; keyboard `Shift+End` covers this)
- Scroll wheel delta scaling (terminal emulators normalize to line increments; sub-line
  precision not available via Textual events)
- macOS primary selection paste (no concept on macOS)
