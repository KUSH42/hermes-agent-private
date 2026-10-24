# Overlay Layer Design Specification
## Hermes TUI — All Floating Panels, Modals, and Context Widgets

**Status:** Design Reference v2.0
**Scope:** Every widget that floats above the main layout — KeymapOverlay, HistorySearchOverlay, ClarifyWidget, ApprovalWidget, SudoWidget, SecretWidget, UndoConfirmOverlay, ContextMenu

---

## 0. Design Philosophy

**Overlays are interruptions. Make every second count.**

A modal overlay steals the user's cursor and demands a decision. That is a debt — the overlay must repay it by being unmistakably clear, dismissible in one keypress, and gone without a trace the moment the user acts. Any overlay that lingers, obscures, or confuses costs trust.

Four principles govern every overlay in Hermes:

1. **Elevation signals urgency.** `$panel` background lifts the widget above `$app-bg`. Border brightness correlates with criticality — a dim `$primary 20%` border for informational panels, a warm `$warning 40%` border for time-sensitive choices, a hard `$error 60%` border for destructive confirmations.

2. **Countdown is always visible and honest.** If the system will auto-resolve without the user's input, a progress strip shows exactly how much time remains. The filled portion depletes rightward — like a fuel gauge draining — shifting from calm (`$primary`) to warm (`$warning`) to urgent (`$error`) in the final seconds. Users learn to trust it: it never lies.

3. **One escape to leave.** Every overlay responds to `Escape` with a safe cancel. `ctrl+c` is a second exit. `Enter` accepts the primary action. No overlay requires mouse interaction.

4. **No visual residue.** An overlay's dismiss path must leave the layout pixel-identical to its pre-show state. No lingering background tint, no focus artifacts, no stale `display: block` on hidden wrappers. Test criterion: after dismiss, `app.focused is app.query_one(HermesInput)` and no widget in the overlay layer has `display != "none"`.

The aesthetic target: **surgical precision**. Like a modal dialog in a well-designed IDE — it knows exactly what it needs to ask, asks it efficiently, and vanishes.

---

## 1. Overlay Taxonomy

**Four** distinct overlay categories, each with different visual weight:

| Category | Widgets | Trigger | Position | Background | Border |
|---|---|---|---|---|---|
| **Tray modal** | ClarifyWidget, ApprovalWidget, SudoWidget, SecretWidget | Agent request via queue | `#overlay-layer` (inline, above input) | `$panel` | varies by urgency (§2.5) |
| **Confirm modal** | UndoConfirmOverlay | User ctrl+z or `/undo` | `#overlay-layer` | `$panel` | `$warning 35%` |
| **Floating panel** | KeymapOverlay, HistorySearchOverlay | F1 / Ctrl+F keypress | `layer:overlay`, dock:top | `$surface` | `$primary 15%` |
| **Context popup** | ContextMenu | Right-click | `layer:overlay`, position:absolute | `$surface` | `$primary 20%` |

All overlays share:
- `margin: 0 1` horizontal breathing room
- `padding: 1 2` interior spacing (except ContextMenu: `padding: 0`)
- Structurally: `display: none` → mount/add class for show; remove class/`display: none` for hide
- Focus: explicitly call `.focus()` on the primary interactive element after mount
- Teardown: explicitly return focus to `#input-area` on dismiss
- Input preservation: `HermesInput` value and cursor position are preserved across overlay show/hide; `disabled = True` on show prevents text modification, but does not clear the value

---

## 2. Visual Design System

### 2.1 Elevation Palette

```
Token                   Default hex   Role
─────────────────────── ────────────────────────────────────────────────────
$panel                  #252526       Tray modal / context popup background
$surface                #2d2d30       KeymapOverlay / HistorySearch background
$primary                #5f87d7       Informational border, countdown bar default
$warning                #FFA726       Urgent countdown bar, confirm border
$error                  #ef5350       Critical border, final-second countdown
$accent                 #FFD700       Selected choice / row hover bg
$text                   #cccccc       Body text in overlays
$text-muted             #6e6e6e       Subtitles, descriptions, key labels
```

Note: `$surface` is `#2d2d30` — a concrete hex value, not a computed expression. This is ~10% brighter than `$app-bg` (#1e1e1e) in lightness, providing visual lift without high contrast.

### 2.2 Key Badge Typography

Key badges in overlays use the same convention as HintBar:

```
[Enter]   [Escape]   [Tab]   [y/n]   [Alt+Z]
```

Rendered as `[dim][[/dim][bold $primary]{key}[/bold][dim]][/dim]` — square brackets dim, key content bright. Never use box-drawing characters (they misalign in some terminal fonts) or color-block backgrounds (invisible on monochrome terminals).

### 2.3 Countdown Strip

All timed overlays (ClarifyWidget, ApprovalWidget, SudoWidget, SecretWidget, UndoConfirmOverlay) render a 1-row progress strip as their last child:

```
▓▓▓▓▓▓▓▓▓▓▓▓▓▒▒▒░░░░░░░░░░░░░░░░░░░  12s
```

**Countdown direction:** The strip represents **remaining time**. Heavy characters `▓` fill the left side — these are the seconds you still have. As time passes, `▓` blocks are consumed from right to left (the filled portion shrinks). The light characters `░` on the right represent elapsed/consumed time. The visual reads like a fuel gauge draining.

- At 30s remaining (full): `▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓  30s`
- At 14s remaining (half): `▓▓▓▓▓▓▓▓▓▓▓▓▓▒▒▒░░░░░░░░░░░░░░░  14s`
- At 2s remaining (critical): `▓▓▒░░░░░░░░░░░░░░░░░░░░░░░░░░░░   2s`

Strip anatomy:
- `▓` (remaining portion, bright — colored by phase)
- `▒▒▒` (3-cell transition/meniscus — softens the leading edge of depletion)
- `░` (elapsed portion, dim — always `$text-muted`)
- Rightmost end: `{N}s` label, right-aligned, `$text-muted`, padded to 3 chars
- Width: full `content_size.width`, computed in `render()` each tick
- Color phases (applied to the `▓▒▒▒` region only):
  - `t > 5s`: bar color = `$primary` (calm blue)
  - `1 < t ≤ 5s`: bar color = `lerp_color($primary, $warning, (5-t)/4)` — smooth warm fade
  - `t ≤ 1s`: bar color = `$error` (hard red); text count flickers via `PulseMixin`

**PulseMixin at t ≤ 1s:** The remaining `▓` blocks are few — PulseMixin drives a sinusoidal opacity pulse on those characters at 15 Hz (independent 15 Hz `set_interval` timer, separate from the 1 Hz CountdownMixin tick). The 1 Hz tick updates the count display and the phase color; the 15 Hz pulse updates only the `▓` glyph opacity. Both timers coexist on the same widget.

**Implementation constraint:** Rendered as `Text` in the `_countdown_prefix` Static's `render()` override. Do NOT use a `RichLog` for the strip — allocation per tick causes GC jitter. Use `Rich.text.Text` built once per tick and assigned via `self.update(text_obj)`.

### 2.4 Border Anatomy

**Tray modals** (ClarifyWidget, ApprovalWidget, SudoWidget, SecretWidget) use **top border only** — a single `border-top: hkey $primary 30%` accent line. This gives containment without boxing the widget on all sides — content flows naturally into the `#overlay-layer` stack. The effect is a "shelf" that the widget sits on.

```
────────────────────────────────────────  ← hkey top border ($warning 30%)
  !  Allow tool: bash("rm -rf /tmp/")?
     [Once ←]  [Always]  [Deny]
  ▓▓▓▓▓▓▓▓▓▓▓▒▒▒░░░░░░░░░░░░░░░  8s
```

Note: no bottom or side borders. No corner characters. The content terminates cleanly into the layout below.

**Exceptions:**
- **UndoConfirmOverlay**: `border: tall $warning 35%` on all four sides — elevated risk of a destructive action demands stronger containment signal.
- **KeymapOverlay**: `border: tall $primary 15%` on all four sides — reference panel, not an interruption.
- **HistorySearchOverlay**: `border: tall $primary 15%` on all four sides — same as Keymap; it is a navigation panel, not a modal.
- **ContextMenu**: `border: tall $primary 20%` on all four sides — popup visual convention.

**Terminal character note:** Textual's `border: tall` uses square corners (`┌┐└┘`), not rounded (`╭╮╰╯`). All spec diagrams use `┌┐└┘` accordingly.

### 2.5 Icon Assignment and Terminal Safety

| Widget | Icon | ASCII fallback | Border color token |
|---|---|---|---|
| ClarifyWidget | `?` | `?` | `$primary 25%` |
| ApprovalWidget | `!` | `!` | `$warning 35%` |
| SudoWidget | `#` | `#` | `$warning 35%` |
| SecretWidget | `*` | `*` | `$primary 25%` |

**Terminal safety rationale:** Emoji (`💬`, `⚠`, `🔐`, `🔑`) are unreliable in terminal environments — in tmux, non-UTF-8 locales, PuTTY, and stock Linux consoles they render as `?` or as double-width cells that break the 3-char icon column alignment. `⚠` (U+26A0) is ambiguous-width in some East Asian locale settings. Hermes uses single-width ASCII punctuation glyphs by default. A `HERMES_ICONS=emoji` env var may enable emoji icons when the terminal is known to support them (detected via `$TERM_PROGRAM` and `$COLORTERM`).

---

## 3. Tray Modals (ClarifyWidget, ApprovalWidget, SudoWidget, SecretWidget)

### 3.1 Layout Anatomy

All four tray modals share a three-row structure:

```
Row 0  [icon]  [question / prompt text]
Row 1          [choice buttons] OR [masked input field]
Row 2  [countdown strip ▓▓▒▒▒░░░  Ns]
```

Actual rendered appearance (top-border-only — no side or bottom borders):

```
────────────────────────────────────────────────────────────  ← hkey $primary 30%
  ?  The test suite uses pytest. Should I add async support?
     [Yes ←]  [No]  [Ask me later]
  ▓▓▓▓▓▓▓▓▓▓▓▓▓▒▒▒░░░░░░░░░░░░░░░░░░░░░  22s
```

### 3.2 Narrow Terminal Responsiveness

At `< 60` cols: the three-row structure may wrap. Rules:
- Icon + question on one line; if total width exceeds `content_size.width - 2`, truncate question with `…` at `content_size.width - icon_width - 5`
- Choices wrap naturally (Textual horizontal container handles it)
- Countdown strip always renders at full `content_size.width` regardless
- At `< 40` cols: single-column layout — icon removed, question and choices stack vertically

### 3.3 Choice Affordances (ClarifyWidget, ApprovalWidget)

Selected choice:
- `[bold $accent][ {label} ←][/bold $accent]` — accent-colored brackets, bold label, `←` marker
- Non-selected: `[$text-muted dim][ {label} ][$text-muted dim]` — all dim
- Hover (mouse): `background: $accent 15%` on the choice row cell

Navigation:
- `Left` / `Right` arrows: cycle selected index (wraps)
- `Tab`: cycles forward (wraps). **No conflict with autocomplete** — `HermesInput.disabled = True` while overlay is active; Tab never reaches the input's autocomplete handler. The overlay widget intercepts Tab via its own `BINDINGS` with `priority=True`.
- `Shift-Tab`: cycles backward
- `Enter`: confirm selected
- `Escape`: confirm the "deny / no / cancel" choice (always the last index)
- Single-char shortcuts (`y`, `n`, `1`, `2`, etc.) may be registered per widget via `BINDINGS` on the overlay widget

### 3.4 Masked Input (SudoWidget, SecretWidget)

Row 1 replaces the choice row with a single-line `Input` widget:
- `mask_character = "●"` — filled circle (more readable than `*` at small sizes; safe in UTF-8 terminals)
- `placeholder = "enter passphrase…"` in `$text-muted` italic
- **Peek toggle** `[Alt+P]`: temporarily unmask by removing `mask_character`; re-mask on next keypress, any click within the input, or focus loss. The `[Alt+P]` badge fades dim when input is empty, visible-on-focus.
- Input focus styling: `border: none; background: $surface` — no default Textual focus tint
- Tab-completion disabled: `suggester = None`

```
────────────────────────────────────────────────────────────  ← hkey $warning 30%
  #  sudo requires your passphrase
     ● ● ● ● ● ● ● ●_                           [Alt+P] peek
  ▓▓▓▓▓▒▒░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  31s
```

### 3.5 Focus Management

On show:
1. `#overlay-layer` becomes visible (`height: auto`)
2. Widget mounts or becomes visible
3. `self.set_timer(0, self._focus_primary)` — deferred by one event-loop tick to guarantee layout has completed before focus is set (safer than `call_after_refresh` which may fire before layout in some Textual versions)
4. `_focus_primary()`: for choice overlays, `self.focus()`; for input overlays, `self.query_one(Input).focus()`
5. `HermesInput.disabled = True` — prevents printable keys from reaching the input while overlay is active; **the current input value and cursor position are preserved unchanged**

On dismiss:
1. Response sent to `response_queue` before any visual change
2. Widget hidden or unmounted
3. `HermesInput.disabled = False`
4. `self.app.query_one("#input-area").focus()` — explicit focus return; previous text and cursor position are intact

---

## 4. UndoConfirmOverlay

### 4.1 Design Rationale

UndoConfirmOverlay is distinct from the four tray modals: it is initiated by the **user** (not the agent), represents a **destructive action** (rolling back a turn), and has a shorter timeout (10s vs 30s). It must communicate clearly what will be destroyed.

### 4.2 Layout

Actual rendered appearance (all-sides border, `$warning 35%`):

```
┌──────────────────────────────────────────────────────────┐
│  <  Undo last turn?                                       │
│                                                           │
│     This will remove the assistant's last response and    │
│     re-queue your message:                                │
│     "implement the auth middleware"                       │
│                                                           │
│     [y] Undo and retry    [n] Cancel                      │
│  ▓▓▓▓▓▓▓▓▓▓▓▓▒▒░░░░░░░░░░░░░░░░░░░░  7s                  │
└──────────────────────────────────────────────────────────┘
```

Design decisions:
- **Echo the user message** — truncated to **80 chars** (matching implementation) with `…`. User immediately recognizes what they're undoing.
- **Spell out the action** — "remove the assistant's last response and re-queue your message" — no abbreviations
- `[y]` and `[n]` are single-key shortcuts (registered in `on_key()` on the overlay with `priority=True`); also work as clickable labels
- `<` icon: backward arrow (ASCII, 1 char wide — not `◀` which is ambiguous-width)
- Border: `border: tall $warning 35%` all sides — elevated risk
- Auto-cancel (10s) sends sentinel value `"cancel"` → CLI treats as cancel, input not re-queued

### 4.3 Turn Summary Display

```python
echo_raw = (app.pending_undo_echo or "")
echo_text = echo_raw[:80] + ("…" if len(echo_raw) > 80 else "")
overlay.set_echo(echo_text)
```

`set_echo()` calls `self.query_one("#undo-echo").update(f'[dim italic]"{echo_text}"[/dim italic]')`.

If `_pending_undo_echo` is None (no recoverable turn), the overlay must not be shown — guard in `_run_undo_sequence()`.

---

## 5. KeymapOverlay (F1 Help Card)

### 5.1 Design Rationale

The F1 help card is a reference panel, not a modal. It should be skimmable in under 5 seconds and dismissible without reading. Unlike tray modals, it carries no urgency — it's a tourist map that experienced users never open.

Visual weight: lighter (`$surface` bg, thin border), full-width layout, two-column table format (action | key badge), dismissed by `F1`, `Escape`, or `q`.

**Dismiss clarification:** NOT dismissed by "any keypress." Arrow keys, letters, and numbers should not accidentally close the reference card. Only the three explicit dismiss gestures apply.

### 5.2 Layout

```
┌──────────────────────────────────────────────────────────────┐
│  Hermes  Keyboard Reference                      [F1] close  │
│────────────────────────────────────────────────────────────  │
│  Navigation                                                   │
│    Previous / next turn          [Alt+↑]   [Alt+↓]           │
│    Scroll to live edge           [End]                        │
│    Open history search           [Ctrl+F]  [Ctrl+G]           │
│                                                               │
│  Input                                                        │
│    Submit message                [Enter]                      │
│    Accept autocomplete           [Tab]                        │
│    Insert newline                [Shift+Enter]                │
│    Clear input                   [Ctrl+K]                     │
│    Previous / next history       [↑]   [↓]                   │
│                                                               │
│  Tools                                                        │
│    Expand / collapse tool block  [click header]               │
│    Expand all / collapse all     [a]   [A]  (browse mode)     │
│    Interrupt agent               [Ctrl+C]  [Escape]           │
│                                                               │
│  Panels                                                       │
│    Click reasoning               Collapse / expand            │
│    Undo last turn                [Alt+Z]                      │
│    Toggle FPS HUD                [F8]                         │
│                                                               │
│  System                                                       │
│    This help                     [F1]                         │
│    Quit                          [Ctrl+Q]                     │
└──────────────────────────────────────────────────────────────┘
```

### 5.3 Rendering

KeymapOverlay renders as a `Static` widget with `Text.from_markup()`. Content is a class-level `_CONTENT` constant — no dynamic computation needed. Width: full app width minus 2 (`margin: 0 1`). Height: `auto`, capped by `max-height: 24` — truncates gracefully if content exceeds (currently 22 rows of content, leaving 2 rows headroom for future additions).

Section headers: `[bold $text]{section}[/bold $text]` on its own row.
Key entries: left column (description, dim), right column (key badges, `$primary bold`), separated by spaces — NOT a Textual `DataTable`.

Width breakpoints:
- `≥ 80` cols: two-column layout (description | key), description up to 45 chars
- `< 80` cols: single-column, key badge on a new line — `  {description}\n    {key}`

### 5.4 Interaction

Show: `F1` → `action_show_help()` → `overlay.add_class("--visible")` → `overlay.focus()`

Dismiss:
- `F1`, `Escape`, or `q` while overlay has focus → `remove_class("--visible")` → focus returns to input
- Click anywhere outside the overlay → `HermesApp.on_click()` guard

No countdown. No queue. KeymapOverlay is purely presentational.

### 5.5 Structural Properties (DEFAULT_CSS)

```css
KeymapOverlay {
    display: none;
    layer: overlay;
    dock: top;
    height: auto;
    max-height: 24;
    margin: 0 1;
    padding: 1 2;
    background: $surface;
    border: tall $primary 15%;
}

KeymapOverlay.--visible {
    display: block;
}
```

---

## 6. HistorySearchOverlay (Ctrl+F)

### 6.1 Design Rationale

HistorySearchOverlay is a **floating panel** — it floats above the output pane but carries no urgency. The user invoked it deliberately to navigate conversation history. It must not compete with tray modals in the overlay priority stack; it is lower priority than any agent-triggered overlay.

### 6.2 Visual Properties

- Background: `$surface` (same as KeymapOverlay)
- Border: `border: tall $primary 15%` all sides
- Position: `layer: overlay; dock: top` — docked below the terminal top edge
- Height: `auto`, `max-height: 16` — shows search input + up to 10 results + header

### 6.3 Interaction in Multi-Overlay Context

HistorySearchOverlay is dismissed automatically if any tray modal or confirm modal becomes active (agent needs a decision). It is NOT paused — it simply closes and can be re-opened after the agent interaction is complete. This avoids the complexity of pause/resume for a panel that carries no state that cannot be reconstructed on re-open.

---

## 7. ContextMenu

### 7.1 Design Rationale

The context menu is the right-click affordance — it surfaces copy, expand/collapse, and paste operations without requiring the user to know the keybinding. It is a **discovery layer**, not a primary workflow. Power users never use it. It must be:

- Instantaneous to appear (no animation — right-click is already committed)
- Clamped to screen bounds (never overflows terminal edge)
- Dismissed by any click outside OR by Escape OR by selecting any item
- Contains only 3–6 items — never a mega-menu
- Supports keyboard Up/Down/Enter navigation (mouse-only is insufficient for accessibility)

### 7.2 Visual Anatomy

```
┌──────────────────────────┐
│  *  Copy tool output     │
│  <  Collapse             │
│  ─────────────────────   │  ← separator
│  *  Copy all output      │
└──────────────────────────┘
```

- Background: `$surface` (slightly lighter than tray modals — less urgent)
- Border: `border: tall $primary 20%`
- Items: `height: 1; padding: 0 1` per item
- Hover: `background: $accent 15%` — no transition duration (context menus feel snappier without hover animation)
- Selected item (keyboard nav): `background: $accent 25%`
- Separator: `_ContextSep` renders a `─` rule in `$text-muted`
- Icon column: fixed 2-char width; icon in `$text-muted`, label in `$text`
- Width: `max(26, longest_item_text + 4)`, capped at `terminal_width - 4`

### 7.3 Keyboard Navigation

ContextMenu tracks `_selected_index: int = -1` (no selection initially). `BINDINGS` with `priority=True`:

| Key | Action |
|---|---|
| `↑` | Move selection up (skip separators) |
| `↓` | Move selection down (skip separators) |
| `Enter` | Execute selected item; dismiss |
| `Escape` | Dismiss without action |

First `↓` press when `_selected_index == -1` moves to the first non-separator item.

### 7.4 Item Set by Context

Context resolution walks `event.widget` parent chain. Priority:

| Ancestor found | Items shown |
|---|---|
| `ToolBlock` or `ToolHeader` | `*` Copy tool output · `<`/`>` Collapse/Expand · — · `*` Copy all output |
| `MessagePanel` | `*` Copy selected (if selection) · `*` Copy full response |
| `HermesInput` or `#input-row` | Paste · `x` Clear input |
| None of the above (selection active) | `*` Copy selected |
| None of the above (no selection) | *(no menu shown)* |

### 7.5 Position Clamping

```python
x = min(screen_x, terminal_width - menu_width - 1)
y = min(screen_y, terminal_height - menu_height - 1)
x = max(0, x)
y = max(0, y)
```

Applied in `show(x, y)` before setting `styles.offset`.

---

## 8. Animation and Motion

### 8.1 Tray Modal Entrance

**All four tray modals**: instant show — no entrance animation. These are time-sensitive; any animation delay wastes countdown time. `display: block` immediately, opacity `1.0` immediately. Consistency matters more than visual variety: applying a fade to SudoWidget but not ApprovalWidget creates an incoherent experience.

**UndoConfirmOverlay**: 120ms opacity fade (0→1) via `transition: opacity 0.12s in_out_cubic` — user-initiated, destructive action; the brief pause reinforces intentionality and gives the user a visual cue that something significant is happening.

**KeymapOverlay / HistorySearchOverlay**: 80ms opacity fade — purely informational, non-urgent; the small fade signals "this is a reference panel opening, not an alert."

### 8.2 Dismiss

All overlays: 120ms opacity fade on dismiss (`transition: opacity 0.12s in_out_cubic`). The timer delay `0.12 + 0.016s` provides a one-frame (16ms at 60fps) buffer after the CSS transition completes, ensuring the transition has fully finished before `display: none` removes the widget from layout.

```python
def _do_dismiss(self):
    if self.app.has_class("reduced-motion"):
        self.display = False
        return
    self.styles.opacity = 0.0
    # 0.12s = transition duration; 0.016s = one frame buffer at 60fps
    self.set_timer(0.12 + 0.016, lambda: setattr(self, "display", False))
```

### 8.3 Countdown Strip Animation

The countdown strip repaints at **1 Hz** via CountdownMixin tick — this updates the count label, the depletion position, and the phase color. At `t ≤ 1s`, a **separate 15 Hz `set_interval` timer** (started on the same widget) drives the PulseMixin flicker on the remaining `▓` characters. The two timers serve different purposes and do not interfere:

- 1 Hz tick: `_tick()` method — updates display text, color phase, depletion position
- 15 Hz pulse: PulseMixin `_pulse_timer` — animates opacity of `▓` characters only

Color lerp details:
- `5s < t`: `bar_color = $primary`
- `1s < t ≤ 5s`: `bar_color = lerp_color($primary, $warning, (5 - t) / 4.0)` — 4-second gradient window
- `t ≤ 1s`: `bar_color = $error`; PulseMixin activates

### 8.4 Reduced Motion

`HermesApp.reduced-motion` class is set when the environment indicates motion sensitivity. Detection (checked at app startup, cached as `_animations_enabled: bool`):

```python
import os
def _animations_enabled() -> bool:
    for key in ("NO_ANIMATIONS", "REDUCE_MOTION"):
        if os.environ.get(key, "").strip().lower() in ("1", "true", "yes"):
            return False
    return True
```

`reduced-motion` CSS class in `hermes.tcss` disables all overlay transitions:

```css
HermesApp.reduced-motion ClarifyWidget,
HermesApp.reduced-motion ApprovalWidget,
HermesApp.reduced-motion SudoWidget,
HermesApp.reduced-motion SecretWidget,
HermesApp.reduced-motion UndoConfirmOverlay,
HermesApp.reduced-motion KeymapOverlay,
HermesApp.reduced-motion HistorySearchOverlay { transition: none; }
```

Countdown color lerp continues under reduced motion (it is a color change, not positional motion).

---

## 9. Focus Management Contract

### 9.1 Focus Trap

While any tray modal is active:
- `HermesInput.disabled = True` — printable keys bubble from disabled input; `on_key` in HermesApp routes them to the overlay
- `Tab` cycles choices within the overlay via `BINDINGS` with `priority=True` — does NOT reach HermesInput's autocomplete handler
- Overlay binds `Up/Down/Left/Right` with `priority=True`

**OutputPanel scroll is NOT blocked.** The user may scroll to read prior context while deciding. Keyboard scrolling (`PgUp`, `PgDn`, `End`) is available via Textual's default scroll handling; the overlay's `priority=True` bindings only intercept keys it explicitly registers. The user may need to scroll to understand the context behind an ApprovalWidget question — blocking this scroll is a UX regression.

### 9.2 Multi-Overlay Stacking

Only one overlay is active at a time. Priority order (highest → lowest):

```
UndoConfirmOverlay > ApprovalWidget > ClarifyWidget > SudoWidget > SecretWidget
  > HistorySearchOverlay > KeymapOverlay
```

When a higher-priority overlay becomes active:
1. If a lower-priority tray modal (agent-requested) is active: pause its countdown via `pause_countdown()`. Resume via `resume_countdown()` when the higher-priority overlay dismisses.
2. If HistorySearchOverlay is active: **dismiss it** (do not pause — it carries no blocking state). Re-open after agent interaction if desired.
3. If KeymapOverlay is active: dismiss it — the agent needs immediate attention.

**`pause_countdown()` / `resume_countdown()` protocol:**

```python
class CountdownMixin:
    _was_paused: bool = False
    _pause_start: float = 0.0

    def pause_countdown(self) -> None:
        if self._countdown_timer is not None:
            self._countdown_timer.stop()
            self._countdown_timer = None
            self._was_paused = True
            self._pause_start = time.monotonic()

    def resume_countdown(self) -> None:
        if self._was_paused:
            # Extend deadline by time spent paused
            if hasattr(self, "_state") and self._state is not None:
                elapsed_paused = time.monotonic() - self._pause_start
                self._state.deadline += elapsed_paused
            self._was_paused = False
            self._start_countdown()
```

### 9.3 Focus Return

Every dismiss path must call:
```python
self.app.query_one("#input-area").focus()
```

Without this, the terminal cursor is visually lost after overlay close. Test assertion after any overlay dismiss:
```python
assert app.focused is app.query_one(HermesInput)
assert app.query_one(HermesInput).value == original_value  # preserved
```

---

## 10. Accessibility

- **AT support**: All overlays use plain text labels — no ANSI-only content. Key badges use `[square bracket]` notation parseable as plain text. Icon column uses single-char ASCII punctuation, not ambiguous-width emoji.
- **Color-blind safe**: Status is never conveyed by color alone — the countdown strip uses density characters (`▓▒░`) as a secondary encoding of depletion level. The fuel-gauge direction (full → empty, left → right) is universally understood regardless of color.
- **Minimum contrast**: `$text` (#cccccc) against `$panel` (#252526): luminance(#cccccc) ≈ 0.601, luminance(#252526) ≈ 0.020. Ratio ≈ 11.8:1 (passes WCAG AAA). `$primary` (#5f87d7) bar chars against `$panel`: ratio ≈ 2.1:1 — below 3:1 for text, acceptable for large-area non-text indicators where the density encoding carries the meaning. `$text-muted` (#6e6e6e) countdown label against `$panel`: ratio ≈ 7.3:1 (passes WCAG AA for normal text).
- **Keyboard-only**: Zero required mouse interactions across all overlays. ContextMenu (§7.3) implements Up/Down/Enter keyboard navigation.
- **Screen reader note**: Tray modal question text is plain UTF-8 text accessible to terminal multiplexers with accessibility bridges. Badge content (`[Enter]`) is intelligible as literal text.

---

## 11. Implementation Status

| Widget | Core impl | Countdown | Focus mgmt | Reduced-motion CSS | Peek toggle | Keyboard nav |
|---|---|---|---|---|---|---|
| ClarifyWidget | ✅ | ✅ | ✅ | ⚠ missing tcss rule | N/A | ✅ |
| ApprovalWidget | ✅ | ✅ | ✅ | ⚠ missing tcss rule | N/A | ✅ |
| SudoWidget | ✅ | ✅ | ✅ | ⚠ missing tcss rule | ❌ not implemented | ✅ |
| SecretWidget | ✅ | ✅ | ✅ | ⚠ missing tcss rule | ❌ not implemented | ✅ |
| UndoConfirmOverlay | ✅ | ✅ | ✅ | ⚠ missing tcss rule | N/A | ✅ |
| KeymapOverlay | ✅ | N/A | ✅ | N/A | N/A | ✅ (F1/Esc/q dismiss) |
| HistorySearchOverlay | ✅ | N/A | ✅ | N/A | N/A | ✅ |
| ContextMenu | ✅ | N/A | — | N/A | N/A | ❌ not implemented |

---

## 12. Roadmap

### P0 — Correctness gaps

- **P0-A:** Add `reduced-motion { transition: none; }` block in `hermes.tcss` for all five timed overlays and both floating panels
- **P0-B:** Multi-overlay stacking — implement `pause_countdown()` / `resume_countdown()` on CountdownMixin; dismiss HistorySearchOverlay and KeymapOverlay when agent overlay activates
- **P0-C:** ContextMenu keyboard navigation — `_selected_index` reactive, `BINDINGS` with `priority=True` for Up/Down/Enter (currently mouse-only)
- **P0-D:** Countdown strip direction — verify implementation matches spec: `▓` = remaining (left, colored), `░` = elapsed (right, dim); fix any implementation that renders the reverse

### P1 — Polish

- **P1-A:** SudoWidget / SecretWidget peek toggle (`Alt+P`, `--unmasked` class toggle, re-mask on keypress/blur)
- **P1-B:** UndoConfirmOverlay echo text — verify 80-char truncation matches implementation sentinel `"cancel"` (not `None`)
- **P1-C:** Countdown strip color lerp — implement `$primary → $warning → $error` gradient with 4-second transition window (§8.3)
- **P1-D:** KeymapOverlay width breakpoints — single-column layout for `< 80` col terminals
- **P1-E:** Icon env var probe — `HERMES_ICONS=emoji` to enable emoji icons with terminal capability check

### P2 — Future

- **P2-A:** ClarifyWidget multi-select — allow selecting multiple choices (e.g., "Which files should I edit?" with `[x]` / `[ ]` checkboxes)
- **P2-B:** UndoConfirmOverlay entrance slide animation — 180ms slide-down from above; small delay reinforces intentionality
- **P2-C:** ContextMenu sub-menus — `▶` indicator for items that expand into a nested ContextMenu (e.g., "Copy as" → `raw`, `markdown`, `plain`)
