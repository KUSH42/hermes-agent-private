# TUI Clipboard, Selection & Input Migration Spec

Fix copy/paste/select across the Hermes TUI: migrate HermesInput to extend Textual's Input widget, unblock ctrl+c copy from output panels, and ensure all copied text is plain markdown (no ANSI, no Rich markup).

---

## Problem

1. **No selection or copy in input.** HermesInput is a custom `Widget` with a single `cursor_pos` integer. No shift+arrow selection, no mouse drag, no ctrl+c copy, no ctrl+x cut. Users cannot select/copy text they've typed.

2. **ctrl+c copy blocked globally.** `HermesApp.on_key()` intercepts ctrl+c with `prevent_default()` in all states (overlay, agent running, idle). This prevents Textual's `Screen.action_copy_text()` from firing, so users cannot copy selected text from output RichLogs even though RichLog supports mouse selection natively.

3. **Copied text contains ANSI styling.** Response text passes through `_apply_block_line` and `_apply_inline_md` which inject ANSI escape codes. When written to RichLog via `Text.from_ansi()`, the internal `_lines` list stores the ANSI-laden strings. RichLog's `get_selection()` returns text from `_lines`, so copied text contains raw ANSI escape codes. The pipeline needs a plain-text path that strips these codes before storing.

4. **ctrl+a is cursor-home.** Users expect select-all; current behavior is Emacs-style move-to-start.

---

## Design

### Approach: extend Textual's Input

Rather than bolting selection onto HermesInput from scratch, subclass `textual.widgets.Input` and layer Hermes-specific features on top. Input already provides:
- Full selection model (`Selection` NamedTuple with start/end)
- 23 keybindings: shift+arrow, ctrl+shift+a, ctrl+c/x/v, home/end with shift
- Mouse click-to-position and drag-to-select
- Component classes for styling (`input--cursor`, `input--selection`, `input--placeholder`)
- Clipboard via `action_copy()`, `action_cut()`, `action_paste()`
- Cursor blink timer, password mode, restrictor, validation

Hermes-specific features to preserve:
- **History** — up/down with FileHistory persistence
- **Slash autocomplete** — `/` prefix triggers popup with filtered command list
- **Spinner overlay** — disabled state shows animated spinner text
- **Prompt chevron** — `❯` prefix (visual only, not part of value)
- **Masked mode** — reactive `masked` toggle (maps to Input's `password`)

### Approach: plain-text copy from output

Two changes ensure copied text is clean:

1. **Dual-write in LiveLineWidget/MessagePanel.** When committing text to the response RichLog, also store the raw markdown (pre-ANSI) in a parallel `list[str]`. Override `get_selection()` on a RichLog subclass to extract from the plain-text store instead of from Strips.

2. **RichLog subclass for reasoning.** ReasoningPanel already stores text via `_gutter_line()`. Override `get_selection()` to return the original text (minus the `▌` gutter prefix).

### Approach: ctrl+c / ctrl+shift+c keybinding split

Split copy and interrupt onto separate keys to eliminate ambiguity:

```
ctrl+c pressed
  → if screen has selected text → copy to clipboard
  → else if overlay active → cancel overlay
  → else if input has content → clear input
  → else → exit app

ctrl+shift+c pressed
  → if agent running → interrupt agent
```

This means ctrl+c **never** interrupts the agent — that's exclusively ctrl+shift+c (and escape, which is unchanged).

---

## Scope

### In scope

- New `HermesInput` extending `textual.widgets.Input`
- History (up/down, FileHistory persistence)
- Slash command autocomplete popup
- Spinner text overlay when disabled
- Prompt chevron `❯` rendering
- Plain-text copy from response and reasoning panels
- ctrl+c for copy, ctrl+shift+c for interrupt (keybinding split)
- Compaction progress bar in bottom status bar (identical style to CLI: `▰`/`▱`, skin-colored fill + percentage)
- Live session duration timer in bottom status bar
- Current/last-turn tok/s throughput in bottom status bar
- Wire all status bar data from cli.py → TUI reactives
- Updated tests

### Out of scope

- Input validation / restrict patterns (no current need)
- Suggester / ghost text autocomplete (slash popup is sufficient)
- Multi-line input (Input is single-line; stays single-line)
- PT mode clipboard (terminal-only feature, not TUI)

---

## Implementation

### Step 1 — HermesInput extends Input

**File:** `hermes_cli/tui/input_widget.py`

Replace `class HermesInput(Widget)` with `class HermesInput(Input)`.

#### What Input gives us for free (delete from HermesInput)

| Feature | Current HermesInput code | Input built-in |
|---|---|---|
| Cursor movement | Manual left/right/home/end in `on_key` | Bindings + Selection model |
| Backspace/delete | `_backspace()`, `_delete()` | Built-in actions |
| ctrl+k/u/w | Manual in `on_key` | `action_delete_right_all`, `action_delete_left_all`, `action_delete_left_word` |
| ctrl+a | Manual cursor move | Input: ctrl+a bound to `cursor_home`; ctrl+shift+a bound to `select_all`. Must unbind ctrl+a from cursor_home and rebind to select_all (see Step 1 bindings) |
| Paste | `on_paste()` + `insert_text()` | `action_paste()` with clipboard |
| Placeholder | Custom Static child + conditional show/hide | Built-in `placeholder` param |
| Password masking | Custom `masked` reactive + render logic | Built-in `password` param |
| Cursor rendering | Manual reverse-char + blink bar | Built-in with CSS component class |
| Content storage | `content: reactive[str]` | `value: reactive[str]` |

#### What we keep (layer on top of Input)

**History system** — preserve exactly, remap to Input's value:
```python
class HermesInput(Input):
    _history: list[str]
    _history_idx: int = -1
    _history_draft: str = ""

    BINDINGS = [
        Binding("up", "history_prev", show=False),
        Binding("down", "history_next", show=False),
        Binding("tab", "accept_autocomplete", show=False),
        Binding("escape", "dismiss_autocomplete", show=False),
        Binding("ctrl+a", "select_all", "Select all", show=False),  # override Input's ctrl+a=cursor_home
    ]

    def action_history_prev(self) -> None:
        if self._history_idx == -1:
            self._history_draft = self.value
        if self._history_idx < len(self._history) - 1:
            self._history_idx += 1
            self.value = self._history[self._history_idx]
            self.cursor_position = len(self.value)

    def action_history_next(self) -> None:
        if self._history_idx > 0:
            self._history_idx -= 1
            self.value = self._history[self._history_idx]
        elif self._history_idx == 0:
            self._history_idx = -1
            self.value = self._history_draft
        self.cursor_position = len(self.value)
```

**Slash autocomplete popup** — keep as a child widget overlay. Input extends `ScrollView` and does **not** use `compose()` — it renders directly via strip painting. Mount the autocomplete popup imperatively in `on_mount()`:
```python
def on_mount(self) -> None:
    self._autocomplete = Static("", id="autocomplete-popup",
                                  classes="hermes-input--autocomplete")
    self.screen.mount(self._autocomplete)  # mount on screen for absolute positioning
```

Autocomplete trigger: watch `self.value` for `/` prefix, filter commands, show popup. Tab accepts, escape dismisses. This is the existing logic, just wired to `value` instead of `content`.

Add `on_unmount()` to clean up the screen-mounted popup when HermesInput is removed:
```python
def on_unmount(self) -> None:
    if hasattr(self, "_autocomplete") and self._autocomplete.is_attached:
        self._autocomplete.remove()
```

**Spinner overlay** — Input extends `ScrollView` and does **not** use `render()` — it paints via internal strip-based rendering. Overriding `render()` won't produce visible output. Instead, use a sibling overlay widget toggled via CSS visibility:
```python
# In parent compose (HermesApp or input container):
with Horizontal(id="input-row"):
    yield Static("❯ ", id="input-chevron")
    yield HermesInput(id="user-input")
    yield Static("", id="spinner-overlay")  # shown when input is disabled

# In HermesInput or parent, toggle visibility:
spinner_text: reactive[str] = reactive("")

def watch_spinner_text(self, text: str) -> None:
    overlay = self.screen.query_one("#spinner-overlay", Static)
    if text:
        overlay.update(Text.from_markup(f"[dim]{text}[/dim]"))
        overlay.display = True
        self.display = False  # hide actual input
    else:
        overlay.display = False
        self.display = True
```

**Prompt chevron `❯`** — Input has no `prefix` param or `template` feature. The only viable approach is to compose a `Static("❯ ")` sibling before Input in the parent layout.

Move the chevron out of the input widget entirely. The parent `HermesApp.compose()` yields `Static("❯ ", id="input-chevron")` beside the Input in a Horizontal container (shown in the spinner overlay section above). This keeps the chevron independent of Input's selection/cursor logic.

#### Property bridge

Callers use `inp.content` — add a bridge property:
```python
@property
def content(self) -> str:
    return self.value

@content.setter
def content(self, val: str) -> None:
    self.value = val

@property
def cursor_pos(self) -> int:
    return self.cursor_position

@cursor_pos.setter
def cursor_pos(self, val: int) -> None:
    self.cursor_position = val
```

This keeps `app.on_key()` and `cli.py` callers working without changes. Remove the bridge once all callers are migrated to `value`/`cursor_position`.

#### Submitted message

Input posts `Input.Changed` and `Input.Submitted`. HermesApp currently handles `on_hermes_input_submitted`. Update the handler:
```python
def on_input_submitted(self, event: Input.Submitted) -> None:
    # replaces on_hermes_input_submitted
    # Guard: Input.Submitted bubbles from ALL Input widgets. Only handle the
    # main user-input widget to avoid spurious triggers from overlays/modals.
    if event.input.id != "user-input":
        return
    text = event.value
    if hasattr(self, "cli") and self.cli is not None:
        if hasattr(self.cli, "_pending_input"):
            self.cli._pending_input.put(text)
```

Or keep the custom message class for compatibility — Input allows subclass messages.

#### Input.Changed → autocomplete

The current `watch_content()` triggers `_update_autocomplete()`. With Input as base class, use `watch_value()` instead (or handle `Input.Changed` messages). Input fires `Input.Changed` on every keystroke, so wire autocomplete updates to that:
```python
def watch_value(self, value: str) -> None:
    # Skip autocomplete during history navigation — those are programmatic
    # value changes, not user typing. _history_idx == -1 means live editing.
    if self._history_idx != -1:
        return
    self._update_autocomplete()
```

#### History + action_submit integration

Input already defines `action_submit()`. Override it to save history before calling super:
```python
def action_submit(self) -> None:
    self._save_to_history(self.value)
    super().action_submit()  # posts Input.Submitted

def _save_to_history(self, text: str) -> None:
    """Save text to in-memory history list and persist via FileHistory."""
    if text and (not self._history or self._history[0] != text):
        self._history.insert(0, text)
    self._history_idx = -1
    self._history_draft = ""
    # Persist to FileHistory (preserves the same path as current HermesInput):
    if hasattr(self, "_file_history") and self._file_history is not None:
        self._file_history.append_string(text)
```

#### Disabled key handling

**Important:** Textual's `disabled` state only blocks **mouse events** (`MouseEvent`, `Enter`, `Leave`). Key events pass through unrestricted — `_on_key()` processes printable characters regardless of disabled state. This means users can still type into a disabled Input.

Add an explicit guard to block character insertion when disabled:
```python
def _on_key(self, event: events.Key) -> None:
    if self.disabled and event.is_printable:
        event.prevent_default()
        return
    super()._on_key(event)
```

For ctrl+c and escape, these should bubble through when disabled (same as current behavior) — the guard above only blocks printable characters.

---

### Step 2 — Plain-text copy from output panels

**Problem:** Response text goes through `_apply_block_line()` + `_apply_inline_md()` which add ANSI codes. By the time it reaches RichLog via `Text.from_ansi()`, the raw markdown is gone.

**Solution:** Store raw markdown alongside styled output.

#### 2a — CopyableRichLog subclass

**File:** `hermes_cli/tui/widgets.py`

```python
class CopyableRichLog(RichLog):
    """RichLog that stores plain text for clipboard operations."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._plain_lines: list[str] = []

    def write_with_source(self, styled: Text, plain: str, **kwargs) -> Self:
        """Write styled text to display, store plain text for copy."""
        self._plain_lines.append(plain)
        return self.write(styled, **kwargs)

    def get_selection(self, selection: Selection) -> tuple[str, str] | None:
        """Return plain text for the selected region.

        Matches the RichLog.get_selection() signature (see _log.py:265-275),
        substituting _plain_lines for RichLog's styled internal _lines.

        Selection is a NamedTuple(start: int, end: int) of character offsets
        into the joined text. There is no .extract() method — extraction is
        direct string slicing.

        Alignment caveat: RichLog wraps long lines internally, so a single
        write_with_source() call may produce multiple entries in _lines while
        adding only one entry to _plain_lines. Selection offsets are derived
        from the rendered (wrapped) output, meaning selection.start/end can
        point into sub-line positions that don't correspond 1:1 with
        _plain_lines entries. If this causes garbled copy output in practice,
        consider switching to per-character plain-text storage (mirroring
        RichLog's Strip-level storage) rather than per-write-call strings.
        """
        if not self._plain_lines:
            return None
        text = "\n".join(self._plain_lines)
        return text[selection.start:selection.end], "\n"

    def clear(self) -> Self:
        self._plain_lines.clear()
        return super().clear()
```

**Memory note:** `_plain_lines` grows for the lifetime of the RichLog. This matches RichLog's own internal line storage, so memory usage scales linearly with output. The `clear()` method resets both. For very long sessions, consider an optional max-lines cap that trims old entries.

#### 2b — Dual-write in LiveLineWidget

When LiveLineWidget commits a complete line to the response RichLog, it currently does:
```python
rl.write(Text.from_ansi(committed))
```

Change to pass both styled and plain:
```python
# Strip ANSI from committed text for plain copy
plain = _strip_ansi(committed)
rl.write_with_source(Text.from_ansi(committed), plain)
```

The `_strip_ansi()` helper:
```python
import re
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)
```

This regex strips all CSI sequences (SGR color/style plus any other CSI codes ending in a letter). While `_apply_block_line` currently only emits SGR codes (`\x1b[...m`), the broader pattern future-proofs against cursor movement or other CSI sequences at zero extra cost.

#### 2c — Dual-write in ReasoningPanel

ReasoningPanel already has the plain text in `_live_buf` before gutter prefixing. Store it.

Add `self._plain_lines: list[str] = []` to `ReasoningPanel.__init__()` — the attribute must be declared there before `append_delta` or `close_box` can use it.

```python
def append_delta(self, delta: str) -> None:
    self._live_buf += delta
    while "\n" in self._live_buf:
        line, self._live_buf = self._live_buf.split("\n", 1)
        self._reasoning_log.write(self._gutter_line(line))
        self._plain_lines.append(line)  # store plain text

def close_box(self) -> None:
    if self._live_buf:
        self._reasoning_log.write(self._gutter_line(self._live_buf))
        self._plain_lines.append(self._live_buf)
        self._live_buf = ""
    self.remove_class("visible")
```

ReasoningPanel's RichLog can use the same `CopyableRichLog` subclass, or the panel itself can override `get_selection()` to delegate to `_plain_lines`.

#### 2d — Plain text source in _cprint pipeline

The `_cprint()` function receives ANSI-formatted text. The raw markdown is available earlier in the pipeline — in `_stream_response_delta()` and `_on_text()` before `_apply_block_line` / `_apply_inline_md` are called.

Two options:

**(a) Strip ANSI at the RichLog level** (simpler, chosen approach). The `_strip_ansi()` regex removes color codes at write time. This works because the ANSI codes are purely decorative SGR sequences added by `_apply_block_line`.

**(b) Thread raw markdown through the pipeline** (more complex). Would require `_cprint(styled_text, raw_text)` signature change across all call sites in `cli.py`. Not worth it for copy/paste.

Option (a) is sufficient. The stripped text will be clean markdown — headers, bullets, code blocks, bold/italic markers all survive since they're plain characters. Only the ANSI color/style escape sequences are removed.

---

### Step 3 — ctrl+c copy priority (depends on Step 7)

**File:** `hermes_cli/tui/app.py`

After Step 7 splits ctrl+c (copy/cancel/exit) from ctrl+shift+c (interrupt), the complete `on_key()` ctrl+c handler lives in Step 7. This step adds only **Priority 1** — output-panel copy — to the top of that handler:

```python
if key == "ctrl+c":
    # Priority 1 (added by this step): copy selected text from output panels
    selected = self.screen.get_selected_text()
    if selected:
        self.copy_to_clipboard(selected)
        event.prevent_default()
        return
    # Priority 2 (overlay cancel) and Priority 3 (clear/exit): see Step 7.
```

The full three-priority chain is defined once in Step 7 to avoid duplication.

**Note on Input-internal ctrl+c:** When `HermesInput` itself has selected text, Input's own `action_copy()` binding (`ctrl+c,super+c`) handles the copy *before* the event bubbles to `on_key`. Input's `action_copy()` calls `app.copy_to_clipboard()` and raises `SkipAction` if no selection is active — in that case ctrl+c bubbles up to `on_key` and hits the priority chain above. This is correct behavior: input-level selection is handled by Input, output-level selection is handled by `on_key`, and no-selection falls through to cancel/clear/exit.

---

### Step 4 — CSS updates

**File:** `hermes_cli/tui/hermes.tcss`

Add selection styling for the new Input:

```css
HermesInput {
    /* Visual props for the Input subclass */
    background: transparent;
    border: none;
    padding: 0;
}

HermesInput > .input--cursor {
    color: #FFF8DC;
    background: #FFF8DC;
}

HermesInput > .input--selection {
    background: #3A5A8C;
}

HermesInput > .input--placeholder {
    color: #555555;
    text-style: italic;
}
```

The `#input-chevron` Static (if moved outside):
```css
#input-chevron {
    color: #FFF8DC;
    width: 2;
    height: 1;
}
```

---

### Step 5 — Tests

**File:** `tests/tui/test_hermes_input.py` — update all tests for new base class

New tests to add:

| Test | What it verifies |
|---|---|
| `test_shift_arrow_selection` | Shift+right selects text, selection range correct |
| `test_ctrl_c_copies_selected_input` | ctrl+c with selection copies to clipboard, doesn't exit |
| `test_ctrl_x_cuts_selected_input` | ctrl+x removes selected text and copies |
| `test_ctrl_v_pastes` | ctrl+v inserts clipboard content at cursor |
| `test_ctrl_a_selects_all` | ctrl+a selects entire input value (rebound from cursor_home to select_all) |
| `test_mouse_drag_selection` | Click+drag selects range; mark `@pytest.mark.skipif(not PILOT_SUPPORTS_MOUSE, reason="Textual Pilot lacks mouse-drag support")` if the Pilot API doesn't expose drag events |
| `test_history_preserves_selection` | Up/down resets selection to cursor-at-end |
| `test_autocomplete_still_works` | Tab/escape autocomplete unaffected by Input base |
| `test_spinner_overlay_when_disabled` | Spinner renders when disabled+spinner_text set |
| `test_content_property_bridge` | `inp.content` reads/writes `inp.value` |
| `test_copy_from_output_is_plain` | Selected output text has no ANSI codes |
| `test_copy_from_reasoning_is_plain` | Selected reasoning text has no gutter prefix or ANSI |
| `test_ctrl_c_copies_when_text_selected` | ctrl+c copies output selection, doesn't interrupt agent |
| `test_ctrl_c_no_selection_clears_or_exits` | ctrl+c without selection clears input or exits (never interrupts — that's ctrl+shift+c) |
| `test_disabled_input_rejects_keystrokes` | Typing into disabled HermesInput has no effect (guard against Textual's disabled not blocking keys) |
| `test_input_changed_triggers_autocomplete` | `Input.Changed` / `watch_value` updates autocomplete popup |
| `test_history_save_on_submit` | `action_submit()` saves to history before posting `Input.Submitted` |
| `test_ctrl_c_input_selection_handled_by_input` | ctrl+c with Input-level selection copies via Input's own action_copy, doesn't bubble |
| `test_paste_long_text` | Pasting text longer than terminal width wraps correctly |
| `test_history_navigation_empty_history` | Up/down with no history entries is a no-op |
| `test_plain_lines_memory_bounded` | CopyableRichLog `_plain_lines` is cleared when `clear()` is called; verify no unbounded growth |

**File:** `tests/tui/test_interrupt.py` — update ctrl+c tests to account for selection priority

---

## Migration risks

| Risk | Mitigation |
|---|---|
| Input's `Submitted` message has different shape than HermesInput's | Bridge handler in app.py; or subclass Input.Submitted |
| Input uses `value` not `content`; callers in cli.py and app.py use `content` | Property bridge `content → value`, `cursor_pos → cursor_position` |
| Input's default CSS may conflict with hermes.tcss | Override in HermesInput's DEFAULT_CSS: `background: transparent; border: none;` |
| Input handles ctrl+c internally when focused (built-in copy action) | Good — that's the desired behavior when text is selected. When nothing is selected, Input's `action_copy()` raises `SkipAction`, so ctrl+c bubbles to `on_key` for interrupt/cancel/exit handling |
| Input does NOT block key input when disabled | Textual's `disabled` only blocks mouse events. Must add explicit `_on_key` guard to prevent typing when disabled (see Step 1 disabled key handling section) |
| Autocomplete popup positioning may differ with Input's internal layout | Test and adjust; may need to use Input's `_scroll_offset` for positioning |
| `_strip_ansi()` regex may miss edge-case escape sequences | Regex uses broad CSI pattern (`\x1b\[[0-9;]*[A-Za-z]`) covering SGR and all other CSI sequences. Does not handle OSC sequences, but none are emitted by the current pipeline |
| CopyableRichLog._plain_lines may drift out of sync with RichLog._lines | Always use `write_with_source()` instead of `write()` for response/reasoning output. If `write()` is called directly, _plain_lines indices will misalign with Selection coordinates |
| CopyableRichLog selection may return garbled text for wrapped lines | RichLog wraps long lines internally — one `write_with_source()` produces one `_plain_lines` entry but multiple `_lines` entries. Selection offsets reference the wrapped layout, not the plain store. If garbled copy is observed in testing, switch to per-character or per-Strip plain-text storage |
| OSC 52 clipboard not supported in all terminals | This is a Textual limitation, not ours. Falls back to internal clipboard (`app.clipboard` property) |
| ctrl+shift+c may not be recognized in all terminals | Some terminal emulators don't distinguish ctrl+c from ctrl+shift+c. Escape key remains as a fallback interrupt. Document ctrl+shift+c as the primary interrupt and escape as the universal fallback |
| `_push_tui_status()` called from agent thread, TUI runs on asyncio loop | Use `call_from_thread()` for all TUI reactive writes (already the established pattern in cli.py) |
| `status_duration` timer adds 1Hz refresh overhead | Negligible — only triggers StatusBar.refresh() which is a single-line re-render. No layout reflow needed since height is fixed at 1 |
| Per-turn tok/s requires accurate stream timing | Use `time.monotonic()` (not `time.time()`) to avoid clock drift. Measure from first streaming delta to turn completion, not from API call start (which includes TTFB) |

---

## Step 6 — Status bar: compaction bar, session timer, tok/s

### Problem

The TUI StatusBar (`hermes_cli/tui/widgets.py:480-508`) currently renders a minimal `model  tokens tok  duration` line. Three features need to be added/wired:

1. **Compaction bar** — The CLI already has a compaction bar (`agent/display.py:1324-1358`) using `▰`/`▱` characters with color-coded thresholds from the skin engine. This needs to be ported to the TUI bottom bar with identical visual style.

2. **Session timer** — `status_duration` reactive exists in `HermesApp` (line 93) but is **never written to** from `cli.py`. The snapshot method `_get_status_bar_snapshot()` (`cli.py:1887`) calculates elapsed time from `self.session_start` but never pushes it to the TUI. Needs a periodic timer to keep the clock ticking live.

3. **Tok/s throughput** — No tok/s metric exists anywhere in the codebase. Needs to be calculated from output tokens and stream duration, then displayed as current (last-turn) and session-average throughput.

### 6a — Compaction bar in StatusBar

Add a visual compaction progress bar to the StatusBar render. The bar shows how close the context is to the compaction threshold (0–100%), using the same visual language as the CLI version.

**New reactives in HermesApp** (`hermes_cli/tui/app.py`):
```python
# Compaction state
status_compaction_progress: reactive[float] = reactive(0.0)   # 0.0–1.0
status_compaction_enabled: reactive[bool] = reactive(True)
```

**StatusBar render update** (`hermes_cli/tui/widgets.py`):
```python
_BAR_FILLED = "▰"
_BAR_EMPTY = "▱"
_BAR_WIDTH = 20

def render(self) -> RenderResult:
    app = self.app
    t = Text()

    # Model name
    t.append(getattr(app, "status_model", ""), style="dim")

    # Compaction bar — hidden when compaction is disabled or progress is 0
    progress = getattr(app, "status_compaction_progress", 0.0)
    enabled = getattr(app, "status_compaction_enabled", True)
    if enabled and progress > 0:
        pct_int = min(int(progress * 100), 100)
        filled = min(int(progress * _BAR_WIDTH), _BAR_WIDTH)
        bar_str = _BAR_FILLED * filled + _BAR_EMPTY * (_BAR_WIDTH - filled)
        bar_color = self._compaction_color(progress)
        t.append("  ")
        t.append(bar_str, style=bar_color)
        t.append(" ")
        t.append(f"{pct_int}%", style=bar_color)

    # Tok/s
    tok_s = getattr(app, "status_tok_s", 0.0)
    if tok_s > 0:
        t.append(f"  {tok_s:.0f} tok/s", style="dim")

    # Session tokens + duration
    tokens = getattr(app, "status_tokens", 0)
    duration = getattr(app, "status_duration", "0s")
    t.append(f"  {tokens} tok  {duration}")

    return t

@staticmethod
def _compaction_color(progress: float) -> str:
    """Return Rich style string (hex foreground color) for compaction bar, matching skin config.

    Reads directly from the skin engine's ui_ext config — same source as the CLI
    compaction bar in agent/display.py:_ctx_color(). Returns a Rich-compatible
    hex color string like '#ef5350' which Text.append() interprets as foreground.

    Called on every render (1 Hz). The import is inline to avoid a circular
    import at module load time. Verify that get_active_skin() returns a cached
    singleton; if it performs disk I/O, hoist the skin reference to an instance
    variable set once in on_mount() instead.
    """
    try:
        from hermes_cli.skin_engine import get_active_skin
        skin = get_active_skin()
    except Exception:
        skin = None

    if progress >= 0.95:
        return skin.get_ui_ext("context_bar_crit", "#ef5350") if skin else "#ef5350"
    if progress >= 0.80:
        return skin.get_ui_ext("context_bar_warn", "#ffa726") if skin else "#ffa726"
    return skin.get_ui_ext("context_bar_normal", "#5f87d7") if skin else "#5f87d7"
```

**Color source:** The `context_bar_normal`, `context_bar_warn`, `context_bar_crit` colors are in `skin_engine.py` (lines 110-112) under `ui_ext`. These are read directly via `get_active_skin().get_ui_ext()` — the same path used by `agent/display.py:_ctx_color()`. No CSS variable injection needed since `Text.append()` accepts hex color strings directly as Rich styles.

**Wiring compaction data from agent to TUI:** The compaction progress is calculated in `run_agent.py:8995` as `_real_tokens / _compressor.threshold_tokens`. Currently `_emit_context_pressure()` only fires at 85%/95% thresholds. For a live bar, push the progress on every turn:

In `cli.py`, after the agent turn completes (where `_get_status_bar_snapshot()` already reads `compressor.last_prompt_tokens`), push compaction progress to the TUI:
```python
# In the status-bar update path (add to _push_tui_status or create one):
if tui_app is not None:
    snapshot = self._get_status_bar_snapshot()
    agent = getattr(self, "agent", None)
    compressor = getattr(agent, "context_compressor", None) if agent else None
    if compressor and compressor.threshold_tokens > 0:
        progress = min(1.0, (compressor.last_prompt_tokens or 0) / compressor.threshold_tokens)
    else:
        progress = 0.0
    tui_app.call_from_thread(setattr, tui_app, "status_compaction_progress", progress)
```

### 6b — Live session timer

Add a 1-second interval timer that updates `status_duration` from `cli.session_start`.

**In HermesApp** (`hermes_cli/tui/app.py`):

Add `from agent.usage_pricing import format_duration_compact` at module level in `app.py` (not inside the method — inline imports add overhead at 1 Hz).

```python
def on_mount(self) -> None:
    # ... existing setup ...
    self.set_interval(1.0, self._tick_duration)

def _tick_duration(self) -> None:
    """Update session duration every second."""
    cli = getattr(self, "cli", None)
    if cli is None:
        return
    session_start = getattr(cli, "session_start", None)
    if session_start is None:
        return
    # session_start must be a datetime object (not a monotonic float).
    # cli.py initialises it as `datetime.now()` at session start.
    elapsed = max(0.0, (datetime.now() - session_start).total_seconds())
    self.status_duration = format_duration_compact(elapsed)
```

**Change `status_duration` type** from `reactive[float]` to `reactive[str]` — store the pre-formatted string (e.g., `"5m 32s"`) to avoid formatting in the render path:
```python
status_duration: reactive[str] = reactive("0s")
```

**Watch the new reactive in StatusBar:**
```python
def on_mount(self) -> None:
    self.watch(self.app, "status_tokens", self._on_status_change)
    self.watch(self.app, "status_model", self._on_status_change)
    self.watch(self.app, "status_duration", self._on_status_change)
    self.watch(self.app, "status_compaction_progress", self._on_status_change)
    self.watch(self.app, "status_compaction_enabled", self._on_status_change)
    self.watch(self.app, "status_tok_s", self._on_status_change)
```

### 6c — Tok/s throughput display

Track output tokens per second for the current/last turn.

**New reactives in HermesApp:**
```python
status_tok_s: reactive[float] = reactive(0.0)  # last-turn tok/s
```

**Calculation:** Measure wall-clock time from first streaming delta to turn completion, divide output tokens by that duration.

In `cli.py`, the stream lifecycle is:
- `_stream_started = True` at first delta (`cli.py:2435`)
- `_stream_started = False` at turn end (`cli.py:2660`)

Add timing:
```python
# In the stream start path (cli.py ~line 2435):
self._stream_started = True
self._stream_start_time = time.monotonic()

# In _reset_stream_state() (cli.py ~line 2657), BEFORE clearing state:
def _reset_stream_state(self) -> None:
    # Calculate tok/s from the just-completed stream before resetting
    if self._stream_started and hasattr(self, "_stream_start_time"):
        stream_duration = time.monotonic() - self._stream_start_time
        agent = getattr(self, "agent", None)
        turn_output_tokens = getattr(agent, "_last_turn_output_tokens", 0)
        if stream_duration > 0.1 and turn_output_tokens > 0:  # ignore sub-100ms turns
            tok_s = turn_output_tokens / stream_duration
            if _tui_app is not None:
                _tui_app.call_from_thread(setattr, _tui_app, "status_tok_s", tok_s)
    # ... existing reset logic ...
```

Note: `_reset_stream_state()` is called at `cli.py:7234` before the next API invocation, so the calculation happens at the natural boundary between turns. The 0.1s minimum avoids division artifacts on cached/instant responses.

**Where to get per-turn output tokens:** In `run_agent.py:7900-7903`, after each API response, `canonical_usage.output_tokens` is available. Store it as `self._last_turn_output_tokens` for the CLI to read:
```python
# In run_agent.py after usage accumulation (~line 7903):
self._last_turn_output_tokens = canonical_usage.output_tokens
```

### 6d — Wire all status bar data from cli.py to TUI

Create a unified `_push_tui_status()` method in `cli.py` that pushes all status data to the TUI app. Call it after each agent turn and from the 1-second timer:

```python
def _push_tui_status(self) -> None:
    """Push status bar data to the TUI app if running."""
    tui = _tui_app  # module-level reference to HermesApp
    if tui is None:
        return

    snapshot = self._get_status_bar_snapshot()

    # Model
    tui.call_from_thread(setattr, tui, "status_model", snapshot["model_short"])

    # Total session tokens
    tui.call_from_thread(setattr, tui, "status_tokens", snapshot["session_total_tokens"])

    # Compaction progress
    agent = getattr(self, "agent", None)
    compressor = getattr(agent, "context_compressor", None) if agent else None
    if compressor and compressor.threshold_tokens > 0:
        progress = min(1.0, (compressor.last_prompt_tokens or 0) / compressor.threshold_tokens)
    else:
        progress = 0.0
    tui.call_from_thread(setattr, tui, "status_compaction_progress", progress)
    tui.call_from_thread(setattr, tui, "status_compaction_enabled",
                         getattr(self, "compression_enabled", True) if agent else True)
```

Call `_push_tui_status()`:
- After each agent turn completes (in the main loop in `cli.py`)
- On session start (after agent is initialized)
- After model fallback (when `status_model` changes)

### 6e — StatusBar height for compaction bar

The compaction bar, tok/s, tokens, and duration all fit on a single line — the StatusBar stays `height: 1`. The layout is:

```
model-name  ▰▰▰▰▰▰▰▱▱▱▱▱▱▱▱▱▱▱▱▱ 42%  35 tok/s  1234 tok  5m 32s
```

When terminal width is narrow, collapse to essentials. The `render()` in 6a becomes width-adaptive (replace the 6a version with this):

```python
def render(self) -> RenderResult:
    app = self.app
    width = self.size.width
    t = Text()

    model    = getattr(app, "status_model", "")
    duration = getattr(app, "status_duration", "0s")
    tokens   = getattr(app, "status_tokens", 0)
    progress = getattr(app, "status_compaction_progress", 0.0)
    enabled  = getattr(app, "status_compaction_enabled", True)
    tok_s    = getattr(app, "status_tok_s", 0.0)

    t.append(model, style="dim")

    if width < 40:
        # Minimal: model + duration
        t.append(f"  {duration}")
    elif width < 60:
        # Compact: model + compaction % (no bar) + tokens + duration
        if enabled and progress > 0:
            pct_int = min(int(progress * 100), 100)
            t.append(f"  {pct_int}%", style=self._compaction_color(progress))
        t.append(f"  {tokens} tok  {duration}")
    else:
        # Full: model + bar + % + tok/s + tokens + duration
        if enabled and progress > 0:
            pct_int = min(int(progress * 100), 100)
            filled  = min(int(progress * _BAR_WIDTH), _BAR_WIDTH)
            bar_str = _BAR_FILLED * filled + _BAR_EMPTY * (_BAR_WIDTH - filled)
            bar_color = self._compaction_color(progress)
            t.append("  ")
            t.append(bar_str, style=bar_color)
            t.append(" ")
            t.append(f"{pct_int}%", style=bar_color)
        if tok_s > 0:
            t.append(f"  {tok_s:.0f} tok/s", style="dim")
        t.append(f"  {tokens} tok  {duration}")

    return t
```

The 6a `render()` snippet is superseded by this version. Keep 6a for the compaction-logic commentary and `_compaction_color` definition.

### 6f — Tests

| Test | What it verifies |
|---|---|
| `test_compaction_bar_renders_at_zero` | No bar shown when `status_compaction_progress` is 0.0 |
| `test_compaction_bar_renders_filled` | Bar shows correct fill at 50%, 85%, 100% |
| `test_compaction_bar_color_thresholds` | Normal color < 80%, warn 80-94%, crit >= 95% |
| `test_compaction_bar_color_from_skin` | Colors read from `skin.get_ui_ext()`, not CSS variables |
| `test_session_timer_ticks` | `status_duration` updates every second from `cli.session_start` |
| `test_tok_s_displayed` | `status_tok_s` renders as `N tok/s` in status bar |
| `test_tok_s_zero_hidden` | Tok/s not shown when 0.0 |
| `test_status_bar_narrow_width` | Status bar gracefully degrades at narrow widths |
| `test_push_tui_status_wires_all_fields` | `_push_tui_status()` sets all TUI reactives |
| `test_status_duration_type_change` | Existing `test_status_bar_renders_model_tokens_duration` updated: `status_duration` is now `str` (e.g., `"6s"`) not `float` |

---

## Step 7 — ctrl+c / ctrl+shift+c keybinding split

### Problem

With ctrl+c now used for copy (Steps 1 and 3), using the same key for agent interrupt creates ambiguity. When the user has text selected and an agent running, ctrl+c copies but doesn't interrupt — which may surprise users who intended to interrupt.

### Solution

Split the keybindings:
- **ctrl+c** — always copies (if selection exists), otherwise falls through to clear input / exit
- **ctrl+shift+c** — always interrupts the running agent (no copy behavior)

### Updated ctrl+c priority chain

```
ctrl+c pressed
  → if screen/input has selected text → copy to clipboard
  → else if overlay active → cancel overlay
  → else if input has content → clear input
  → else → exit app

ctrl+shift+c pressed
  → if agent running → interrupt agent
  → else → no-op (or beep)
```

Note: ctrl+c **no longer interrupts the agent** — that's exclusively ctrl+shift+c. This removes the ambiguity entirely.

### Implementation

**File:** `hermes_cli/tui/app.py`

```python
def on_key(self, event: events.Key) -> None:
    key = event.key

    if key == "ctrl+c":
        # Copy if selection exists (output panels — Input handles its own)
        selected = self.screen.get_selected_text()
        if selected:
            self.copy_to_clipboard(selected)
            event.prevent_default()
            return

        # Cancel overlay
        for state_attr, ... in overlay_pairs:
            state = getattr(self, state_attr)
            if state is not None:
                state.response_queue.put("deny")
                setattr(self, state_attr, None)
                event.prevent_default()
                return

        # Clear input or exit (no interrupt here)
        inp = self.query_one("#input-area")
        if hasattr(inp, "content") and inp.content:
            inp.content = ""
            inp.cursor_pos = 0
        else:
            self.exit()
        event.prevent_default()
        return

    if key == "ctrl+shift+c":
        # Dedicated interrupt key (see "Double ctrl+shift+c" section for the
        # full implementation with double-press force-exit and agent guard)
        if self.agent_running:
            agent = getattr(self.cli, "agent", None)
            if agent is not None:
                agent.interrupt()
            # ... show interrupt feedback ...
            event.prevent_default()
            return

    if key == "escape":
        # ... existing escape behavior (cancel overlay, interrupt agent) ...
```

### Double ctrl+shift+c → force exit

Preserve the existing double-press-to-force-exit behavior, but on ctrl+shift+c instead of ctrl+c:
```python
_last_interrupt_time: float = 0.0

if key == "ctrl+shift+c":
    now = time.monotonic()
    if self.agent_running:
        if now - self._last_interrupt_time < 2.0:
            # Double ctrl+shift+c within 2s → force exit
            self.exit()
            return
        self._last_interrupt_time = now
        # Guard against race where agent_running is True but agent is
        # already being torn down (agent attribute set to None between
        # the reactive check and this call).
        agent = getattr(self.cli, "agent", None)
        if agent is not None:
            agent.interrupt()
        # ... feedback ...
```

### Escape still works for interrupt

The existing escape key behavior is preserved unchanged — escape cancels overlays and interrupts the running agent. ctrl+shift+c is an additional, unambiguous interrupt key.

### Tests

| Test | What it verifies |
|---|---|
| `test_ctrl_c_copies_not_interrupts` | ctrl+c with selection copies; does NOT interrupt running agent |
| `test_ctrl_c_no_selection_clears_input` | ctrl+c without selection clears input, does NOT interrupt |
| `test_ctrl_shift_c_interrupts_agent` | ctrl+shift+c interrupts running agent |
| `test_ctrl_shift_c_noop_when_idle` | ctrl+shift+c does nothing when no agent running |
| `test_double_ctrl_shift_c_force_exits` | Double ctrl+shift+c within 2s force exits |
| `test_escape_still_interrupts` | Escape key still interrupts running agent (unchanged) |

---

## Execution order

1. **Step 7** first (ctrl+c / ctrl+shift+c split) — must land before Step 3, since Step 3's priority chain depends on the new keybinding model
2. **Step 3** (ctrl+c copy priority) — wires up copy behavior using the new keybinding split
3. **Step 2** (plain-text copy from output) — CopyableRichLog + _strip_ansi, independent of input migration
4. **Step 6** (status bar: compaction bar, timer, tok/s) — independent of clipboard work, can be developed in parallel with Steps 2/3
5. **Step 1** (HermesInput migration) — largest change, most test updates
6. **Step 4** (CSS) — alongside step 1
7. **Step 5** (tests) — alongside each step

Steps 2 and 3 can be developed in parallel since they touch different files, but should be integration-tested together since both affect the ctrl+c → copy pipeline end-to-end. Step 6 is fully independent and can be developed in parallel with all other steps.
