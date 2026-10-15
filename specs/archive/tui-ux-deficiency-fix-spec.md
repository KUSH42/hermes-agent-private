# TUI UX Deficiency Fix Spec

**Branch:** `feat/textual-migration`
**Status:** Draft v3 — pending review
**Issues:** 12 total (C1–C3 Critical, M1–M6 Major, m1–m5 Minor)

> **Note:** Original C1 (blink timer leak in `CopyableRichLog`) was a false positive.
> `LiveLineWidget` (the actual widget with `_blink_timer`) already has `on_unmount` at
> lines 359–364 that stops the timer. Removed from scope; numbering shifted.

---

## Scope

Fixes identified by the UX audit comparing Hermes TUI against Claude Code / Lazygit / GitHub Copilot CLI. Every change is surgical — no refactors beyond what each fix requires.

---

## C1 · `_compaction_color` Bypasses ThemeManager via Legacy `get_active_skin()`

**File:** `hermes_cli/tui/widgets.py`, `hermes_cli/tui/hermes.tcss`, `hermes_cli/tui/theme_manager.py`

**Root cause:** `StatusBar._compaction_color()` calls `get_active_skin()` (the old skin_engine) on every 0.1 s tick, bypassing `ThemeManager`. Additionally, `_err_color` re-calls `get_css_variables()` on line 1233, making two CSS-var dict constructions per render.

**Ordering note:** C1 Fix 4 and M3 Fix 5 both edit `StatusBar.render()`'s right-side block. Apply them as a **single unified edit** using M3 Fix 5's complete block. Do not apply C1 Fix 4's `_err_color` sub-step separately — M3 Fix 5 already includes the `_vars.get("status-error-color", ...)` conversion.

**Fix 1 — New CSS variable in `hermes.tcss`:**

```tcss
/* hermes_cli/tui/hermes.tcss — add after $status-error-color */
$status-warn-color: #FFA726;
```

**Fix 2 — Register in `ThemeManager.COMPONENT_VAR_DEFAULTS`** (so skins can override `status-warn-color` at runtime via `get_css_variables()`):

```python
# hermes_cli/tui/theme_manager.py
"status-warn-color": "#FFA726",
```

**Fix 3 — Refactor `_compaction_color` to accept `css_vars`:**

```python
# hermes_cli/tui/widgets.py — replace _compaction_color()

@staticmethod
def _compaction_color(progress: float, css_vars: dict[str, str]) -> str:
    """Lerp context-bar colour from CSS variables (no legacy skin_engine read)."""
    color_normal = css_vars.get("status-context-color", "#5F87D7")
    color_warn   = css_vars.get("status-warn-color",    "#FFA726")
    color_crit   = css_vars.get("status-error-color",   "#EF5350")
    if progress >= 0.95:
        return color_crit
    if progress >= 0.80:
        t = (progress - 0.80) / 0.15
        return lerp_color(color_warn, color_crit, t)
    if progress >= 0.50:
        t = (progress - 0.50) / 0.30
        return lerp_color(color_normal, color_warn, t)
    return color_normal
```

**Fix 4 — Fetch `_vars` once in `StatusBar.render()`, after the browse early-return.**

The browse branch (lines 1130–1158) returns early and never uses `_vars`. Insert the fetch at line 1160 (immediately after `return left`, before `model = str(getattr(app, "status_model", ""))`):

```python
# hermes_cli/tui/widgets.py — line 1160, after `return left`:
_vars = getattr(app, "get_css_variables", lambda: {})()
```

Remove the now-redundant `_vars` fetch inside the `if running:` branch (line 1223) — it is covered by this unconditional fetch.

Update the two call sites in the compaction block:

```python
# Compact path (line ~1184) — passes result directly as style=:
t.append(f"{pct_int}%", style=StatusBar._compaction_color(progress, _vars))

# Full path (line ~1195) — assigns to existing bar_color local:
bar_color = StatusBar._compaction_color(progress, _vars)
```

The `_err_color` fetch (line ~1233) also uses `_vars`:

```python
# was: getattr(app, "get_css_variables", lambda: {})().get("status-error-color", "#ef5350")
_err_color = _vars.get("status-error-color", "#EF5350")
```

**Atomicity note:** C1 Fix 3 (method signature) and C1 Fix 4 (call-sites) must be applied in a single commit — the signature change breaks the two call sites until they are updated.

**Acceptance criteria (scoped to `_compaction_color`):**
- `_compaction_color` no longer imports or calls `get_active_skin`.
- `get_css_variables()` called exactly once per non-browse `StatusBar.render()` invocation.
- Passing `{"status-warn-color": "#FF0000"}` at progress 0.60 returns `"#FF0000"`.

---

## C2 · Tool Body Silently Clips Wide Output

**File:** `hermes_cli/tui/hermes.tcss`, `hermes_cli/tui/theme_manager.py`

**Root cause:** `overflow-x: hidden` on `ToolBodyContainer CopyableRichLog` silently truncates wide lines. The global `* { scrollbar-size-horizontal: 0; }` rule at lines 52–54 would suppress any horizontal scrollbar that `overflow-x: auto` tries to show — must be overridden with a scoped rule.

**Fix 1 — Declare `$tool-body-max-height` at top of `hermes.tcss`:**

```tcss
/* hermes_cli/tui/hermes.tcss — $var declarations block */
$tool-body-max-height: 60;
```

**Fix 2 — Update `ToolBodyContainer` rule:**

```tcss
/* hermes_cli/tui/hermes.tcss — replace ToolBodyContainer block */
ToolBodyContainer CopyableRichLog {
    padding-left: 0;
    height: auto;
    max-height: $tool-body-max-height;
    overflow-y: auto;
    overflow-x: auto;
    scrollbar-size-horizontal: 1;   /* scoped override of the global size-0 rule */
}
```

**Fix 3 — Compact-mode override stays as explicit value:**

```tcss
/* hermes_cli/tui/hermes.tcss — compact mode */
HermesApp.density-compact ToolBodyContainer CopyableRichLog {
    max-height: 25;
}
```

**Note on TCSS `$variables` vs Python component vars:** `$tool-body-max-height` is a static TCSS file variable — baked in at stylesheet parse time. Do **NOT** register it in `ThemeManager.COMPONENT_VAR_DEFAULTS`. Those two namespaces are independent: `COMPONENT_VAR_DEFAULTS` feeds `get_css_variables()` which is read by Python `render()` methods, not the TCSS `$var` substitution engine. The Fix 1 declaration in `hermes.tcss` is sufficient.

**Acceptance criteria:**
- Wide tool output is horizontally scrollable (scrollbar visible via scoped override).
- `overflow-x: hidden` is absent from `ToolBodyContainer`.
- `max-height` uses `$tool-body-max-height` (value 60).
- Compact-mode `max-height: 25` is unaffected.

---

## C3 · Scroll Re-Engage Threshold Causes Flicker During Streaming

**File:** `hermes_cli/tui/widgets.py`

**Root cause:** `OutputPanel.watch_scroll_y` re-engages auto-scroll at `new_y >= self.max_scroll_y - 3`. During streaming, `max_scroll_y` temporarily increases beyond `new_y + 3` between frames, toggling `_user_scrolled_up` off and on.

**Fix:**

```python
# hermes_cli/tui/widgets.py — OutputPanel.watch_scroll_y
def watch_scroll_y(self, new_y: float) -> None:
    """Re-engage auto-scroll when the user scrolls back to the bottom.

    Uses a 1-line hysteresis (was 3): the 3-line window caused viewport flicker
    during streaming because arriving chunks temporarily widened the gap.
    """
    if self.max_scroll_y > 0 and new_y >= self.max_scroll_y - 1:
        self._user_scrolled_up = False
```

**Acceptance criteria:**
- `_user_scrolled_up` stays `False` during bottom-aligned streaming.
- Scrolling up still sets `_user_scrolled_up = True` via `on_mouse_scroll_up`.
- Scrolling back to within 1 line of bottom re-engages auto-scroll.

---

## M1 · `ctrl+r` Is Redundant (Both `ctrl+f` and `ctrl+r` Open History Search)

**Files:** `hermes_cli/tui/app.py`, `hermes_cli/tui/widgets.py`

**Root cause:** `HermesApp.BINDINGS` registers both `ctrl+f` and `ctrl+r` to `open_history_search`. Once the overlay is open, pressing `ctrl+r` again bubbles to the app and re-fires `open_history_search` (overlay's BINDINGS have no `ctrl+r` dismiss). The overlay then receives a second open call while already visible. This is a confusing and redundant binding.

**UX decision:** Replace the redundant second binding (`ctrl+r`) with `ctrl+g` (POSIX cancel convention, safe inside `Input`). `ctrl+g` is added to both app BINDINGS (open/toggle) and overlay BINDINGS (dismiss).

**Note on double-fire:** `action_open_history_search` already toggles — when the overlay is visible it calls `hs.action_dismiss()`. When the overlay's `ctrl+g: dismiss` fires via focus-chain priority, Textual consumes the key event before the app-level binding processes it. This is identical to existing `ctrl+f` behavior. No double-fire occurs.

**Fix 1 — App BINDINGS:**

```python
# hermes_cli/tui/app.py
BINDINGS = [
    Binding("ctrl+f", "open_history_search", "History search", show=False, priority=True),
    Binding("ctrl+g", "open_history_search", "History search", show=False, priority=True),
    Binding("f1",     "show_help",           "Keyboard shortcuts", show=False),
]
```

**Fix 2 — HistorySearchOverlay BINDINGS (add `ctrl+g` dismiss, no `ctrl+r` change needed — it was never there):**

```python
# hermes_cli/tui/widgets.py — HistorySearchOverlay.BINDINGS
BINDINGS = [
    Binding("escape", "dismiss", priority=True),
    Binding("ctrl+f", "dismiss", priority=True),
    Binding("ctrl+g", "dismiss", priority=True),   # new
    Binding("ctrl+c", "dismiss", priority=True),
    Binding("up",     "move_up",   priority=True),
    Binding("down",   "move_down", priority=True),
    Binding("ctrl+p", "move_up",   priority=True),
    Binding("ctrl+n", "move_down", priority=True),
    Binding("enter",  "jump",      priority=True),
]
```

**Fix 3 — Update `KeymapOverlay._CONTENT` (line 1747) to reflect the new binding:**

```python
# hermes_cli/tui/widgets.py — KeymapOverlay._CONTENT, replace the history search line:
"  [bold]Ctrl+F / Ctrl+G[/bold]  History search\n"
```

**Acceptance criteria:**
- `ctrl+g` opens and closes history search.
- `ctrl+r` is no longer bound in `HermesApp.BINDINGS`.
- `KeymapOverlay` help text shows `Ctrl+F / Ctrl+G` (not `Ctrl+R`).
- Test: open overlay with `ctrl+g`, dismiss with `ctrl+g` — overlay gone.

---

## M2 · Empty Completion State Is Visually Indistinct

**File:** `hermes_cli/tui/completion_list.py`, `hermes_cli/tui/hermes.tcss`, `hermes_cli/tui/theme_manager.py`

**Root cause:** `_NO_MATCH_TEXT` renders dim italic — same visual weight as ghost text. The overlay looks blank, not informative.

**Fix 1 — Add `$completion-empty-bg` to `hermes.tcss`:**

```tcss
$completion-empty-bg: #2A2000;
```

**Fix 2 — Register in `ThemeManager.COMPONENT_VAR_DEFAULTS`:**

```python
"completion-empty-bg": "#2A2000",
```

**Fix 3 — Cache `_completion_empty_bg` in `_refresh_fuzzy_color()` (do not call `get_css_variables()` inside `render_line`).**

```python
# hermes_cli/tui/completion_list.py — _refresh_fuzzy_color()
def _refresh_fuzzy_color(self) -> None:
    """Sync fuzzy match highlight, selection, and empty-state colors from the active skin."""
    try:
        css = self.app.get_css_variables()
        color = css.get("fuzzy-match-color", "#FFD866")
        self._fuzzy_match_style = f"bold {color}"
        sel = css.get("cursor-selection-bg", "#3A5A8C")
        self._selected_style = Style(bgcolor=sel)
        empty_bg = css.get("completion-empty-bg", "#2A2000")   # ← new
        self._completion_empty_bg: str = empty_bg              # ← new
    except Exception:
        pass
```

**Fix 4 — Apply the cached tint in `render_line`, `if not self.items:` branch only.**

Replace only the `if not self.items:` block; the rest of `render_line` is unchanged:

```python
# hermes_cli/tui/completion_list.py — render_line(), replace if-not-items block

if not self.items:
    if y == 0:
        msg = _SEARCHING_TEXT if self.searching else _NO_MATCH_TEXT
        segs = list(msg.render(self.app.console))
        strip = Strip(segs, msg.cell_len)
        strip = strip.extend_cell_length(self.size.width)
        if not self.searching:
            empty_bg = getattr(self, "_completion_empty_bg", "#2A2000")
            strip = strip.apply_style(Style(bgcolor=empty_bg))
        return strip
    return Strip.blank(self.size.width)
# ... rest of render_line() unchanged
```

**Acceptance criteria:**
- "no matches" row has amber-dark background.
- "searching…" row has no tint.
- `get_css_variables()` is not called inside `render_line`.
- Test: set `clist.items = ()`, `clist.searching = False`, verify `render_line(0)` strip has non-default background style; `render_line(1)` returns blank Strip.

---

## M3 · HintBar Errors Auto-Dismiss With No Persistent Fallback

**File:** `hermes_cli/tui/app.py`, `hermes_cli/tui/widgets.py`

**Root cause:** All errors surface as `_flash_hint()` messages that auto-dismiss in 1.5–2.5 s.

**Thread-safety note:** `set_status_error()` uses `self.set_timer()` and `self._flash_hint()`. Both must be called from the event loop. All existing clipboard error sites run on the event loop — this is safe.

**Fix 1 — Add `status_error` reactive to `HermesApp`:**

```python
# hermes_cli/tui/app.py — reactive declarations block
status_error: reactive[str] = reactive("", repaint=False)
```

**Fix 2 — Add `set_status_error()` helper:**

```python
# hermes_cli/tui/app.py
def set_status_error(self, msg: str, auto_clear_s: float = 0.0) -> None:
    """Persistent StatusBar error. Also fires a flash hint for immediate visibility.

    Thread-safety: must be called from the event loop.
    auto_clear_s=0 → sticky until next set_status_error("") call.
    auto_clear_s>0 → auto-clears after that many seconds.
    """
    self.status_error = msg
    flash_duration = auto_clear_s if 0 < auto_clear_s <= 2.5 else 2.5
    self._flash_hint(f"⚠ {msg}", flash_duration)
    if auto_clear_s > 0:
        self.set_timer(auto_clear_s, lambda: setattr(self, "status_error", ""))
```

**Fix 3 — Replace clipboard error `_flash_hint` calls:**

```python
# hermes_cli/tui/app.py — clipboard error sites
# was: self._flash_hint("⚠  Copy failed (xclip/xsel error)", 2.5)
self.set_status_error("copy failed", auto_clear_s=10.0)
# was: self._flash_hint("⚠  No clipboard (install xclip or xsel)", 2.5)
self.set_status_error("no clipboard — install xclip or xsel", auto_clear_s=0)
```

**Scope note:** The copy-success flashes (`⎘  N chars copied`) in `_copy_tool_output` and `_copy_all_output` are intentionally left as plain `_flash_hint` calls — transient confirmations, not persistent errors. Only the two error-path flashes in `_copy_text_with_hint` (Copy failed, No clipboard) are replaced by `set_status_error`.

**Fix 4 — Register `status_error` watcher in `StatusBar.on_mount()` and integrate M6 interval.**

Add two lines at the end of the existing `StatusBar.on_mount()` body (do not replace it):

```python
# hermes_cli/tui/widgets.py — StatusBar.on_mount(), add at END of existing method body:
self.watch(app, "status_error", self._on_status_change)  # triggers repaint on error change
self._hint_idx: int = 0
self.set_interval(5.0, self._rotate_hint)
```

**Fix 5 — Unified replacement for `StatusBar.render()` right-side block** (replaces lines 1221–1240, encompasses C1 Fix 4 and M3 render). Apply this as a single diff:

```python
# hermes_cli/tui/widgets.py — StatusBar.render(), right-side block
# Replaces: dropped = ... through t.append_text(state_t)

dropped = getattr(app, "status_output_dropped", False)
_err_color = _vars.get("status-error-color", "#EF5350")
_status_err = getattr(app, "status_error", "")

if running:
    _run_lo = _vars.get("status-running-color", "#FFBF00")
    _run_hi = _vars.get("chevron-file", "#FFA726")
    if self._pulse_t > 0:
        pulse_color = lerp_color(_run_hi, _run_lo, self._pulse_t)
    else:
        pulse_color = _run_hi
    state_t = Text(" ● running", style=f"bold {pulse_color}")
elif _status_err:
    state_t = Text(f" ⚠ {_status_err}", style=f"bold {_err_color}")
else:
    hint = self._IDLE_HINTS[getattr(self, "_hint_idx", 0)]
    state_t = Text(f" {hint}", style="dim")

if dropped:
    state_t = Text(f" ⚠ output truncated", style=_err_color) + state_t

pad = max(0, width - t.cell_len - state_t.cell_len)
t.append(" " * pad)
t.append_text(state_t)
```

**Note:** The "idle" branch text changes from `" idle  F1·help"` to the rotating hint (M6). This is the only text difference from the existing code in the non-error, non-running branch.

**Acceptance criteria:**
- `set_status_error("test", auto_clear_s=0)` → `StatusBar` repaints and shows "⚠ test".
- `running=True` suppresses error display (pulse takes priority).
- Sticky error (`auto_clear_s=0`) persists until `set_status_error("")`.
- Timed error (`auto_clear_s=0.1`) auto-clears within ~0.1–0.2 s (within timer resolution).

---

## M4 · VirtualCompletionList Skin Colors Stale After Hot-Reload

**File:** `hermes_cli/tui/completion_list.py`, `hermes_cli/tui/app.py`

**Root cause:** `_refresh_fuzzy_color()` only runs on `empty → non-empty` transitions. Hot-reloaded skin colors don't take effect until the next completion session.

**Also:** Module-level `_SELECTED_STYLE = Style(bgcolor="#3A5A8C")` (line 38) is dead code — `render_line` uses `self._selected_style`. Remove it.

**Fix 1 — Delete dead constant (line 38):**

```python
# hermes_cli/tui/completion_list.py — DELETE:
# _SELECTED_STYLE = Style(bgcolor="#3A5A8C")
```

**Fix 2 — Add `refresh_theme()` public method:**

```python
# hermes_cli/tui/completion_list.py

def refresh_theme(self) -> None:
    """Called by HermesApp.apply_skin() after a hot-reload.

    Forces re-read of CSS variables and triggers a repaint. Replaces the
    bare _refresh_fuzzy_color() call in apply_skin() — the added refresh()
    ensures the list repaints immediately with new colors rather than waiting
    for the next item-batch update.
    """
    self._refresh_fuzzy_color()
    self.refresh()
```

**Fix 3 — In `apply_skin()`, replace the existing `lst._refresh_fuzzy_color()` call** with `lst.refresh_theme()`:

```python
# hermes_cli/tui/app.py — in apply_skin(), replace the existing try block (lines 979–985):
try:
    from .completion_list import VirtualCompletionList
    self.query_one(VirtualCompletionList).refresh_theme()
except Exception:
    pass
```

**Acceptance criteria:**
- After `apply_skin()`, `VirtualCompletionList._selected_style` reflects new `cursor-selection-bg`.
- `_refresh_fuzzy_color()` called exactly once per `apply_skin()`.
- Module-level `_SELECTED_STYLE` constant is gone.

---

## M5 · ContextBar Reads Legacy Skin Engine (Resolved by C1)

Fixed by C1's `_compaction_color` refactor. See C1.

---

## M6 · Hotkey Hint Bar Is Undiscoverable

**File:** `hermes_cli/tui/widgets.py`

**Root cause:** Only `" idle  F1·help"` visible to new users. Claude Code and Lazygit both show cycling key hints.

**Fix — Add `_IDLE_HINTS` class attribute and `_rotate_hint` method to `StatusBar`.**

The timer registration is in M3 Fix 4 (`StatusBar.on_mount` addition). Add the class attribute and method:

```python
# hermes_cli/tui/widgets.py — StatusBar class

_IDLE_HINTS: tuple[str, ...] = (
    "F1 help · ctrl+f history",
    "ctrl+z undo · ctrl+g history",
    "@ file · / command · tab accept",
    "right-click for options",
    "ctrl+c interrupt · esc dismiss",
)

def _rotate_hint(self) -> None:
    self._hint_idx = (self._hint_idx + 1) % len(self._IDLE_HINTS)
    self.refresh()
```

The idle branch of `StatusBar.render()` is covered by M3 Fix 5 (the unified render block).

**Acceptance criteria:**
- Idle state cycles through all 5 hints, 5 s each.
- Running and error states suppress the hint.
- `_rotate_hint()` called 5× wraps `_hint_idx` back to 0.

---

## m1 · Overlay Padding Driven by Five Separate Python Strings

**Files:** `hermes_cli/tui/widgets.py`, `hermes_cli/tui/hermes.tcss`

**Scope:** `ClarifyWidget`, `ApprovalWidget`, `SudoWidget`, `SecretWidget`, `UndoConfirmOverlay`. `KeymapOverlay` has distinct structural properties — excluded intentionally.

**Behavioral change:** `UndoConfirmOverlay` gains `margin: 0 1` in non-compact mode (previously had no margin rule). This is intentional — aligns it with the other overlays.

**Fix 1 — Update shared TCSS block:**

```tcss
/* hermes_cli/tui/hermes.tcss — replace lines 98–103 */
ClarifyWidget,
ApprovalWidget,
SudoWidget,
SecretWidget,
UndoConfirmOverlay {
    margin: 0 1;
    padding: 1 2;
}
```

**Fix 2 — Remove `padding: 1 2;` from each of the five overlays' DEFAULT_CSS in `widgets.py`.** Keep all structural properties (`display: none`, `height: auto`, `border`, etc.).

**Acceptance criteria:**
- All five overlays render with `padding: 1 2` (visually unchanged for the existing four; new `margin: 0 1` for `UndoConfirmOverlay` in non-compact mode).
- `padding: 1 2` does not appear in any of the five DEFAULT_CSS strings.
- `KeymapOverlay` DEFAULT_CSS is untouched.
- Compact-mode override still applies.

---

## m2 · Color Case Inconsistency (`#ffa726` vs `#FFA726`)

**Files:** `hermes_cli/tui/widgets.py`, `hermes_cli/tui/hermes.tcss`

**Fix:**

```python
# hermes_cli/tui/widgets.py — line ~1225 (inside StatusBar render, if running: block)
_run_hi = _vars.get("chevron-file", "#FFA726")   # was "#ffa726"
```

The `_compaction_color` fallback `"#ffa726"` is eliminated by C1's refactor (replaced by `css_vars.get("status-warn-color", "#FFA726")`).

```tcss
/* hermes_cli/tui/hermes.tcss */
$status-warn-color: #FFA726;   /* normalized; uppercase canonical */
```

**Acceptance criteria:**
- `grep -r "#ffa726" hermes_cli/tui/` returns zero matches.

---

## m3 · `📋` Emoji Causes Column-Width Jitter

**Files:** `hermes_cli/tui/app.py`, `hermes_cli/tui/input_widget.py`

**Scope — all four occurrences:**
1. `app.py:~1186` — `MenuItem("📋  Paste", ...)` in `HermesInput` branch (shortcut is `""`)
2. `app.py:~1195` — `MenuItem("📋  Paste", ...)` in `#input-row` branch (shortcut is `""`)
3. `app.py:~1207` — `MenuItem("📋  Paste", ...)` in fallback branch (shortcut is `""`)
4. `input_widget.py:~494` — flash hint `f"📋  {n} chars"`

**Fix — Reuse the existing `ICON_COPY = "⎘"` constant.** Do not add a duplicate `ICON_PASTE` constant.

**Imports:** `ICON_COPY` is not currently imported in `app.py` or `input_widget.py`. Add module-level imports to both files:

```python
# hermes_cli/tui/app.py — add to module-level imports
from hermes_cli.tui.constants import ICON_COPY

# hermes_cli/tui/input_widget.py — add to module-level imports
from hermes_cli.tui.constants import ICON_COPY
```

**Call sites in `app.py`** — all three existing MenuItem calls already use `"ctrl+v"` as the shortcut; only the label changes:

```python
# hermes_cli/tui/app.py — all three MenuItem("📋  Paste", ...) sites:
MenuItem(f"{ICON_COPY}  Paste", "ctrl+v", lambda: self._paste_into_input())
```

**Call site in `input_widget.py`** — on_paste handler:

```python
# hermes_cli/tui/input_widget.py — on_paste handler
self.app._flash_hint(f"{ICON_COPY}  {n} chars pasted", 1.2)
```

**Acceptance criteria:**
- `grep -r "📋" hermes_cli/tui/` returns zero matches.
- Context menu shows "⎘  Paste" for all three sites.
- Paste flash shows "⎘  N chars pasted".

---

## m4 · ToolHeader Gutter Fallback Duplicated Three Times

**File:** `hermes_cli/tui/tool_blocks.py`

**Fix:**

```python
# hermes_cli/tui/tool_blocks.py — add after imports, before class definitions
_GUTTER_FALLBACK: str = "#FFD700"
```

Replace the three literal `"#FFD700"` occurrences in `ToolHeader._refresh_gutter_color()` and `ToolHeader.render()`:

```python
# _refresh_gutter_color() try block:
self._focused_gutter_color = self.app.get_css_variables().get(
    "rule-accent-color", _GUTTER_FALLBACK
)
# _refresh_gutter_color() except block:
self._focused_gutter_color = _GUTTER_FALLBACK
# render():
color = getattr(self, "_focused_gutter_color", _GUTTER_FALLBACK)
```

**Acceptance criteria:**
- `grep '"#FFD700"' hermes_cli/tui/tool_blocks.py` returns zero matches.
- `_GUTTER_FALLBACK` declared exactly once.

---

## m5 · Spinner Frames Choppy at < 60fps

**File:** `hermes_cli/tui/tool_blocks.py`

**Fix:**

```python
# hermes_cli/tui/tool_blocks.py
_SPINNER_FRAMES: tuple[str, ...] = (
    "⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏",
)
```

All 10 Braille Pattern characters (U+28xx) are single-column. The existing `_tick_spinner` uses `% len(_SPINNER_FRAMES)` — works correctly with 10 frames.

**Acceptance criteria:**
- `_SPINNER_FRAMES` has exactly 10 elements.
- 10 ticks of `_tick_spinner` wraps frame index back to 0.
- Characters `◐◓◑◒` do not appear in `tool_blocks.py`.

---

## Test Plan

```bash
pytest -o "addopts=" tests/tui/ -v --tb=short
```

| Fix | Location | Test |
|---|---|---|
| C1 compaction color | `test_status_widgets.py` | `{"status-warn-color": "#FF0000"}` at progress 0.60 |
| C2 overflow-x | `test_tool_blocks.py` | No `overflow-x: hidden`; `scrollbar-size-horizontal: 1` in TCSS |
| C3 scroll threshold | `test_output_panel.py` | `_user_scrolled_up` stable at bottom during write |
| M1 ctrl+g | `test_hermes_input.py` | `ctrl+g` opens/closes overlay |
| M2 empty state | `test_virtual_completion.py` | `render_line(0)` bgcolor == `#2A2000` when no items |
| M3 status error | `test_status_widgets.py` | `set_status_error` → repaint; auto-clear; sticky |
| M4 hot-reload | `test_theme.py` | `apply_skin` → `_selected_style` updated; called once |
| M6 rotating hint | `test_status_widgets.py` | `_rotate_hint()` ×5 → `_hint_idx` == 0 |
| m1 overlay padding | `test_overlays.py` | No `padding: 1 2` in the 5 DEFAULT_CSS strings |
| m3 paste icon | `test_hermes_input.py` | No `📋`; context menu shows `⎘  Paste` |
| m4 gutter constant | `test_tool_blocks.py` | No literal `"#FFD700"` in module |
| m5 spinner | `test_streaming_tool_block.py` | 10-frame wrap |

---

## Files Changed

| File | Fixes |
|---|---|
| `hermes_cli/tui/widgets.py` | C1 (`_compaction_color`, render), C3 (scroll threshold), M3 (reactive, `set_status_error`, render+watcher), M6 (hints, `_rotate_hint`), m1 (remove padding), m2 (case) |
| `hermes_cli/tui/hermes.tcss` | C1 (`$status-warn-color`), C2 (`$tool-body-max-height`, `overflow-x`, `scrollbar-size-horizontal`), m1 (overlay block) |
| `hermes_cli/tui/completion_list.py` | M2 (`_refresh_fuzzy_color` cache, `render_line` tint), M4 (`refresh_theme` + delete dead constant) |
| `hermes_cli/tui/tool_blocks.py` | m4 (`_GUTTER_FALLBACK`), m5 (Braille spinner) |
| `hermes_cli/tui/app.py` | C1 (call-sites), M1 (BINDINGS), M3 (`set_status_error`, `apply_skin` hook), m3 (paste icon) |
| `hermes_cli/tui/input_widget.py` | m3 (paste flash icon) |
| `hermes_cli/tui/theme_manager.py` | C1 (`status-warn-color`), M2 (`completion-empty-bg`) |
