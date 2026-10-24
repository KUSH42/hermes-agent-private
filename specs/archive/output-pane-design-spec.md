# Output Pane Design Specification
## Hermes TUI — The Scrollable Output Zone

**Status:** Design Reference v1.0
**Scope:** Everything inside `OutputPanel` — the full conversation history, streaming live line, tool blocks, reasoning panels, user echo, and the data pipeline that drives them

---

## 0. Design Philosophy

**The output pane is a conversation, not a log file.**

Each exchange is a self-contained unit of visual structure: a user echo announces the turn, a titled rule introduces the assistant's voice, reasoning surfaces thinking without demanding attention, tool output is collapsible scaffolding. The user should always know *where they are in time* and *what is happening right now*.

Three tensions define every design decision here:

1. **Recoverability vs. momentum** — auto-scroll keeps the user at the live edge during streaming; the moment they reach back to read history, auto-scroll parks. Both states feel intentional, never accidental.
2. **Density vs. legibility** — tool output can be thousands of lines. It collapses by default. Reasoning is dim, italicized, and visually recessed. The response text is the loudest thing on screen.
3. **Completeness vs. performance** — the RichLog must render wide text correctly before layout is finalized, stream 60fps without blocking the event loop, and support full-text clipboard copies without ANSI bleed.

The aesthetic target: **a Leatherman, not a Swiss Army knife** — every surface has one clear purpose, opens and closes cleanly, never rattles loose.

---

## 1. Layout Anatomy

```
╔════════════════════════════════════════════════════════════════════╗
║                        OutputPanel                                 ║  height: 1fr
║                   (ScrollableContainer)                            ║  overflow-y: auto
║  ┌──────────────────────────────────────────────────────────────┐  ║
║  │  UserEchoPanel                                               │  ║  per user turn
║  │  ── ● Message text ──────────────────────────────────────── │  ║
║  └──────────────────────────────────────────────────────────────┘  ║
║  ┌──────────────────────────────────────────────────────────────┐  ║
║  │  MessagePanel                                                │  ║  per agent turn
║  │  ┄ ⚕ Hermes ───────────────────────────────────────────── │  ║  ← TitledRule (hidden until first chunk)
║  │  ▌ Thinking process line one...                              │  ║  ← ReasoningPanel (display:none → .visible)
║  │  ▌ Thinking process line two...                              │  ║
║  │                                                              │  ║
║  │    ┊ ╌╌ Read file  3.2s  3L  ▸  ⎘                          │  ║  ← ToolHeader (collapsed)
║  │    ┊ ╌╌ bash  1.1s  47L  ▸  ⎘                              │  ║
║  │    ┊ ╌╌ Write file  0.4s  1L                                │  ║  ← (≤3 lines: no affordances)
║  │                                                              │  ║
║  │  Response text line one                                      │  ║  ← CopyableRichLog
║  │  Response text line two                                      │  ║     (inside CopyableBlock)
║  └──────────────────────────────────────────────────────────────┘  ║
║                                                                    ║
║  [next UserEchoPanel]                                              ║
║  [next MessagePanel]                                               ║
║                                                                    ║
║  ┄ bash(...)  ⠹                               ← ToolPendingLine  ║  always-last trio
║  ░░▒▒▓▓▒▒░░░░░░░░░░░░░░░░░░░░░░░░░░░           ← ThinkingWidget  ║  (before=tool_pending)
║  Response partial chunk▌                       ← LiveLineWidget   ║
╚════════════════════════════════════════════════════════════════════╝
```

**Zone breakdown:**

| Zone | Content | Lifespan |
|---|---|---|
| **History zone** | `UserEchoPanel` + `MessagePanel` pairs | Persistent — never removed |
| **Live zone** | `ToolPendingLine` + `ThinkingWidget` + `LiveLineWidget` | Per-turn; cleared on turn end |

The "always-last trio" (`ToolPendingLine`, `ThinkingWidget`, `LiveLineWidget`) is invariant — all dynamic content is mounted `before=output.tool_pending`. This contract is load-bearing; breaking it orphans live widgets.

---

## 2. Widget Inventory

| Widget | File | ID pattern | Visible | Per |
|---|---|---|---|---|
| `OutputPanel` | `widgets.py` | `#output` | Always | App |
| `UserEchoPanel` | `widgets.py` | *(no ID)* | On submit | Turn |
| `MessagePanel` | `widgets.py` | *(no ID)* | On response | Turn |
| `TitledRule` (response) | `widgets.py` | `#response-rule-{N}` | When content arrives | Turn |
| `ReasoningPanel` | `widgets.py` | `#reasoning-{N}` | When reasoning streams | Turn |
| `CopyableBlock` | `widgets.py` | `#response-block-{N}` | Always (after mount) | Turn |
| `CopyableRichLog` | `widgets.py` | `#response-{N}` | Always (after mount) | Turn |
| `ToolBlock` | `tool_blocks.py` | *(no ID)* | After tool completes | Tool call |
| `StreamingToolBlock` | `tool_blocks.py` | *(no ID)* | During + after tool | Tool call |
| `ToolHeader` | `tool_blocks.py` | *(no ID)* | Always (within block) | Tool block |
| `ToolBodyContainer` | `tool_blocks.py` | *(no ID)* | When expanded | Tool block |
| `ToolTail` | `tool_blocks.py` | *(no ID)* | When scroll-locked | Tool block |
| `ToolPendingLine` | `widgets.py` | `#tool-pending` | When tool args stream | Active tool |
| `ThinkingWidget` | `widgets.py` | `#thinking` | Waiting for first token | Turn |
| `LiveLineWidget` | `widgets.py` | `#live-line` | Streaming in progress | Turn |

---

## 3. Widget Details

### 3.1 OutputPanel

`ScrollableContainer` subclass. The outermost scroll viewport.

**Key properties:**
- `height: 1fr` — takes all remaining vertical space
- `overflow-y: auto` — scroll bar driven by content height
- `_user_scrolled_up: bool = False` — suppresses `scroll_end()` when user has paged back
- `_SCROLL_LINES = 3` — lines per mouse-wheel tick (matches browser defaults)

**Scroll logic:**
- `on_mouse_scroll_up` → sets `_user_scrolled_up = True`, `scroll_relative(y=-3, animate=False)`
- `on_mouse_scroll_down` → `scroll_relative(y=+3, animate=False)`
- `on_scroll_up` → sets `_user_scrolled_up = True` (keyboard scroll)
- `watch_scroll_y` → clears `_user_scrolled_up` when `new_y >= max_scroll_y - 1`

**Mount invariant (critical):** All MessagePanel and UserEchoPanel instances are mounted with `before=self.tool_pending`. The `[ToolPendingLine, ThinkingWidget, LiveLineWidget]` trio is always the last three children. Never mount dynamic content at the end; always use `before=output.tool_pending`.

**`new_message(user_text)`:**
1. Creates `MessagePanel(user_text=user_text)`
2. Adds `--entering` class (opacity: 0.0) before mounting
3. Mounts `before=self.tool_pending`
4. `call_after_refresh(panel.remove_class("--entering"))` → triggers CSS opacity 0 → 1 transition

**`flush_live()`:**
1. Deactivates `ThinkingWidget`
2. Calls `live.flush()` (drains typewriter char queue)
3. If `live._buf` is non-empty: gets/creates `current_message`, calls `show_response_rule()`, writes `_buf` to response log, resets `live._buf = ""`

### 3.2 UserEchoPanel

Displays the user's submitted message. Mounted into `OutputPanel` just before `new_message()` creates the paired `MessagePanel`.

**Visual structure:**
```
── ● Message text ─────────────────────  (short fade rule, max 30 chars)
                                          (echo-rule-top)
● First line (+N lines)                   (amber ● bullet, bold)
                                          (dim if multiline: truncated to first line)
  📎 N images attached                    (if images > 0)
                                          (no bottom rule — response TitledRule separates turns)
```

**Colors:**
- `●` bullet: `$chevron-file` color (`#FFBF00` default) — amber, same as file tool phase
- Rule: `PlainRule(max_width=30)` — fades from `$rule-dim-color` to `$rule-bg-color`
- Multiline: first line bold + `(+N lines)` in dim

**Multiline truncation rule:** If the message contains `\n`, only the first line is shown with a `(+N lines)` count. This prevents long pastes from dominating the scroll. Full text is always preserved in the agent's memory.

### 3.3 MessagePanel

Container for one complete assistant turn. Groups `TitledRule` + `ReasoningPanel` + `CopyableBlock`.

**Child widget IDs** use `MessagePanel._msg_counter` (module-level int) to ensure uniqueness across turns: `#response-rule-{N}`, `#reasoning-{N}`, `#response-block-{N}`, `#response-{N}`.

**Fade-in animation:**
- On mount: `--entering` CSS class applies `opacity: 0.0`
- After first refresh: class removed → CSS transition `opacity: 0 → 1` over 0.3s (`in_out_cubic`)
- Constraint: `display: none` suppresses CSS transitions — the `--entering` class must be removed while the widget is *mounted and visible*, not before

**`show_response_rule()`:** Adds `.visible` class to the per-turn `TitledRule`. Called by `LiveLineWidget._commit_lines()` and `OutputPanel.flush_live()` on the first content write. Idempotent.

**RichLog inside MessagePanel:**
```tcss
MessagePanel RichLog {
    height: auto;
    overflow-y: hidden;
    overflow-x: hidden;
}
```
`overflow-y: hidden` is critical — without it, the RichLog captures scroll events and the outer `OutputPanel` never receives them. But CSS type-selector matching uses `_css_type_name` (e.g. `"CopyableRichLog"`), not base-class names — so `MessagePanel RichLog` does NOT match `CopyableRichLog`. This is handled by `CopyableRichLog.DEFAULT_CSS` directly.

### 3.4 TitledRule (per-turn instance)

Inside each `MessagePanel`. **Hidden by default** (`display: none`). Made visible via `show_response_rule()` → `.visible` class → `display: block`.

This instance has `show_state=False` (no spinner, no pulse). It renders the `⚕ Hermes` heading with fading rule right-fill. Compared to the input-zone TitledRule, it is purely decorative / navigational — its purpose is to visually bracket each response as a named unit.

**When visible:** Once the first streaming chunk arrives for a turn, the rule shows and stays visible permanently. There is no mechanism to hide it again.

**Color source:** `_live_colors()` reads from `app.get_css_variables()` at render time — supports hot-reload of skin colors without re-mounting.

### 3.5 ReasoningPanel

Collapsible reasoning display. `display: none` by default; toggled to `display: block` via `.visible` class when the first reasoning delta arrives.

**`▌` gutter:** Each committed line is prefixed with `▌ ` in dim style. This provides visual containment using a left gutter character rather than a border or box. Reasoning is rendered as dim italic text — it is available for reading but does not compete with response text.

**API:**
- `open_box(title)` — shows panel, resets live buffer
- `append_delta(text)` — streams delta; commits complete lines with gutter prefix; buffers partials in `_live_buf`
- `close_box()` — flushes `_live_buf` (partial last line); panel stays visible as historical record

**Threading:** These three methods are DOM-accessing. Always call via `call_from_thread()` from agent threads. Direct calls from the event loop (watchers, timers) are safe.

**Collapse toggle (implemented 2026-04-12):** After `close_box()`, the panel adds `--closeable` CSS class and shows a `#reasoning-header` Static: `▌ Reasoning NL ▾ collapse`. Clicking anywhere on the panel toggles `_body_collapsed`: the `_reasoning_log` display is set to `none`/`block` and the header chevron flips to `▸ expand`. Clicking during streaming is a no-op (`_is_closed = False`). `open_box()` resets both flags and removes `--closeable`.

**Stays visible:** After `close_box()`, the panel is NOT hidden — only the body can be collapsed, the header remains. Reasoning is part of the turn's permanent record.

### 3.6 CopyableRichLog

`RichLog` subclass. The primary text rendering surface for response content and tool output.

**Critical override — width resolution:**
```python
def write(self, ...):
    region_w = self.scrollable_content_region.width
    app_w = self.app.size.width
    width = max(region_w, app_w) or None
    return super().write(content, width=width, expand=False, shrink=False, ...)
```
Without this, the first chunk written before layout completes (when `scrollable_content_region.width` is 0 or small) wraps text at 0–14 columns. The override ensures the full terminal width is used regardless of layout timing.

**Plain-text shadow:** `_plain_lines: list[str]` stores plain text for clipboard. Only populated via `write_with_source(styled, plain)`. The `write()` override does NOT append to `_plain_lines` — direct `write()` calls (e.g. from `ToolBodyContainer`) need to use `write_with_source()` if clipboard is needed.

**OSC8 hyperlinks:** `write_with_source()` attempts to inject OSC8 hyperlinks via `hermes_cli.tui.osc8.inject_osc8()` when supported. Wraps in try/except — gracefully falls back to plain write on any error.

**`overflow-y: hidden`** in `DEFAULT_CSS` prevents the RichLog from consuming scroll events. This is the "WhatsApp model" — exactly one scroll container in the widget tree (`OutputPanel`), all inner content uses `overflow-y: hidden`.

**Selection copy:** `get_selection(selection)` joins `_plain_lines` and delegates to `Selection.extract()`. Caveat: if the response log had lines written via `write()` (not `write_with_source()`), those lines are absent from `_plain_lines` and the selection may return less text than visible.

### 3.7 CopyableBlock

Thin wrapper around `CopyableRichLog` that adds a hover-reveal copy button.

**Copy button lifecycle:**
- Lazy-mounted on first `on_mouse_enter` — avoids layout interference with deferred RichLog renders
- Renders as `Static("⎘", id="copy-btn")`
- On click: calls `app._copy_text_with_hint(text)` which handles OSC52 / xclip and shows a flash hint

**Design intent:** Keep the copy affordance invisible until needed. The `⎘` glyph appears only on hover, disappearing when the user moves away. This preserves the quiet, text-first aesthetic.

### 3.8 ToolPendingLine

Shows in-progress tool call argument generation. The dict-keyed model (`{tool_id: Text}`) allows multiple concurrent tools. Ordered by insertion time (`_order: list[str]`).

**Format:** Raw styled `Text` provided by the caller — currently formatted by `app.py` as something like `"  ┊ ╌╌ bash('ls -la')"`. `ToolPendingLine` renders what it's given.

**Height adaptation:** `get_content_height()` returns `max(1, len(self._lines))` — adapts to multiple concurrent tool calls.

**Auto-hides** when `_lines` dict is empty (after `remove_line()` clears the last entry).

### 3.9 ThinkingWidget

Animated skeleton placeholder. Shown after prompt submission, hidden when the first response chunk arrives.

**Rendering path:** `render_line(y)` returning `Strip` (per-cell `Segment` control). This is the block-shimmer pattern — density chars `_SHIMMER_CHARS = " ░▒▓▒░"` sweep across the full terminal width at 8fps.

**Color:** Lerps from `#1a1a1a` to `#4a4a4a` — dark-on-dark shimmer. Visible but unobtrusive. On light skins this will need adjustment (see §10 — Future Work).

**Lifecycle:**
- `activate()` — `display: block`, starts 8fps timer
- `deactivate()` — `display: none`, stops timer, resets `_phase = 0`

`deactivate()` is called from two paths:
1. `OutputPanel.flush_live()` — covers the empty-response case (agent produces nothing)
2. `HermesApp._consume_output()` — deactivates on first non-None queue chunk

Both calls are idempotent (timer guard prevents double-stop).

### 3.10 LiveLineWidget

The in-progress streaming line. Accumulates text per chunk; commits complete lines to `MessagePanel.response_log` when newlines arrive; holds the partial last line in `_buf`.

**Two rendering paths:**

| Path | When | Cursor | Entry point |
|---|---|---|---|
| **Typewriter** | `_tw_enabled=True` | `▌` (blink style) | `feed()` → `_char_queue` → `_drain_chars()` |
| **Direct** | `_tw_enabled=False` | `▌` (dim, 0.5s interval) | `feed()` → `append()` |

**Typewriter details:**
- `feed()` splits chunks into atomic items via `_ANSI_SEQ_RE`: single visible chars OR complete ANSI escape sequences. Prevents partial escape codes in `_buf` between frames.
- `_drain_chars()` is a `@work` coroutine (not threaded) — runs on the event loop. Uses `asyncio.wait_for(queue.get(), timeout=0.5)` + `while self.is_mounted` for clean teardown.
- **Burst compensation:** when `queue.qsize() >= burst_threshold`, sync-drains a batch and yields once (`asyncio.sleep(0)`) instead of sleeping per-char. Prevents O(N) yields for fast model output.

**`flush()` — synchronous:**
1. Stops non-typewriter blink timer
2. Resets `_blink_visible = True`
3. If typewriter enabled: drains `_char_queue` via `get_nowait()` loop; sets `_animating = False`

**`_commit_lines()` contract:** Gets `OutputPanel` → `current_message` (creates new if None) → calls `show_response_rule()` → writes all `\n`-terminated lines to `response_log`; leaves trailing partial line in `_buf`. This is the only write path for streaming response text.

---

## 4. ToolBlock System

### 4.1 ToolBlock (static)

Created after a tool call completes. Lines are known at construction time.

```python
ToolBlock(label="Read file", lines=["line 1", "line 2"], plain_lines=["line 1", "line 2"])
```

**`COLLAPSE_THRESHOLD = 3`:** Blocks with ≤3 lines auto-expand with no toggle or copy affordance (`_has_affordances = False`). Blocks with >3 lines start collapsed.

**`toggle()`:** No-op for `_has_affordances=False` blocks. Otherwise flips `_header.collapsed` and `.expanded` class on `_body`.

**`copy_content()`:** Returns `"\n".join(self._plain_lines)` — no ANSI, no gutter.

### 4.2 StreamingToolBlock (live)

Extends `ToolBlock`. Created at tool start, filled line-by-line during execution, completed at tool end.

**Lifecycle:**

```
IDLE (mounted, timers starting)
  ↓ append_line() calls
STREAMING (60fps flush + 0.25s spinner timers running)
  ↓ complete(duration)
COMPLETED (timers stopped, collapse logic applied, flash)
```

**60fps flush timer:** `_flush_pending()` drains `_pending: list[tuple[str, str]]` in batches. Prevents O(N) DOM mutations per line — all lines that arrived between ticks are written in one pass.

**Caps:**
- **Visible cap:** `_VISIBLE_CAP = 200` lines in the `RichLog`. Lines beyond cap are tracked in `_all_plain` (available for clipboard) but not rendered. A marker line is written once: `"… (showing first 200 of N lines)"`.
- **Byte cap:** `_LINE_BYTE_CAP = 2000` chars per line. Lines longer than this are truncated with `"… (+N chars)"`.

**`complete(duration)`:**
1. Sets `_completed = True`
2. Stops both timers
3. Final `_flush_pending()`
4. Hides `ToolTail` if shown
5. Updates header: removes spinner, sets duration + total line count
6. Applies COLLAPSE_THRESHOLD logic (same as static ToolBlock)
7. `header.flash_complete()` — brief success-color flash (0.45s)

**`copy_content()`:** Returns `"\n".join(self._all_plain)` — all lines including those beyond the visible cap.

### 4.3 ToolHeader

Single-line header row. State machine view:

| State | Left gutter | Right side |
|---|---|---|
| STREAMING | `  ┊` (unfocused) or `  ┃` (focused) | spinner char only |
| COMPLETED, collapsed, >3L | `  ┊` or `  ┃` | `{N}L  ▸  ⎘` |
| COMPLETED, expanded, >3L | `  ┊` or `  ┃` | `{N}L  ▾  ⎘` |
| COMPLETED, ≤3L (auto-expanded) | `  ┊` or `  ┃` | `{N}L` (no toggle/copy) |

**Focused gutter:** `  ┃` (bold, `$rule-accent-color` = `#FFD700` default) vs `  ┊` (dim). Toggled by browse mode (`add_class("focused")` on the `ToolHeader` when browse cursor lands on it).

**`flash_copy()`:** `_copy_flash = True` → `⎘` → `✓` for 1.5s. Called by context menu after clipboard write.

**`flash_complete()`:** Adds `--flash-complete` class, removed after 0.45s. CSS provides the success color.

**Click handling:** `on_click()` intercepts left-click only (`event.button == 1`). Right-clicks bubble to `HermesApp.on_click()` for the context menu. Streaming blocks ignore clicks (spinner is active). Non-affordance blocks ignore clicks.

### 4.4 ToolBodyContainer

Wraps a single `CopyableRichLog`. Hidden by default (`display: none`); expanded via `.expanded` class (`display: block`).

The `CopyableRichLog` inside uses `markup=False, highlight=False, wrap=False` — tool output should be monospace and unwrapped (code, JSON, file paths).

### 4.5 ToolTail

Right-aligned badge: `↓ N new lines`. Shown when the user scrolls away from the bottom while a `StreamingToolBlock` is actively appending lines.

**Wiring (implemented 2026-04-12):** `StreamingToolBlock` now yields `ToolTail` in `compose()`. `_flush_pending()` checks `OutputPanel._user_scrolled_up`; when True, increments `_tail_new_count` and calls `self._tail.update_count()`. `OutputPanel.watch_scroll_y()` calls `tail.dismiss()` on all `ToolTail` children when the user returns to the live edge. `complete()` resets `_tail_new_count` and calls `self._tail.dismiss()` directly (no `query_one`).

---

## 5. Data Flow

### 5.1 Output Pipeline

```
Agent thread
  │
  ├── write_output(text) ──────────────────────────────────────┐
  │   [thread-safe: call_soon_threadsafe or put_nowait (CPython)]│
  │                                                             ▼
  │                                              asyncio.Queue(maxsize=4096)
  │                                                             │
  │                                              _consume_output() [@work(exclusive=True)]
  │                                                             │
  │                                 ┌─ chunk is None ──────────┼──── flush_live()
  │                                 │                          │
  │                                 └─ first chunk of turn ────┼──── ThinkingWidget.deactivate()
  │                                                            │
  │                                                       live_line.feed(chunk)
  │                                                            │
  │                                           ┌─ typewriter ──┼──── _char_queue.put_nowait()
  │                                           │               │         → _drain_chars() (async)
  │                                           │               │              → _buf += char
  │                                           └─ direct ──────┼──── _buf += chunk
  │                                                            │
  │                                              if '\n' in _buf:
  │                                              _commit_lines()
  │                                                → response_log.write_with_source()
  │                                                → show_response_rule()
  │                                                → _buf = trailing_partial
  │
  └── call_from_thread(open_streaming_tool_block, id, label)
      call_from_thread(append_streaming_line, id, line)
      call_from_thread(close_streaming_tool_block, id, duration)
```

**Backpressure:** `asyncio.Queue(maxsize=4096)` provides backpressure. On `QueueFull`, the chunk is dropped and `status_output_dropped = True` is set on the app, triggering a `⚠ output truncated` warning in the `StatusBar`.

**CPython fast path:** `_CPYTHON_FAST_PATH = True` on CPython (GIL guarantees `put_nowait` is atomic from other threads). Non-CPython (PyPy, GraalPy) uses `call_soon_threadsafe` for safety.

### 5.2 Tool Output Pipeline

```
Agent thread
  ├── app.call_from_thread(app.open_streaming_tool_block, tool_call_id, label)
  │      → creates StreamingToolBlock
  │      → mounts before=output.tool_pending
  │      → stores in app._active_streaming_blocks[tool_call_id]
  │
  ├── app.call_from_thread(app.append_streaming_line, tool_call_id, line)
  │      → block.append_line(line)
  │      → block._flush_pending() runs at 60fps (separate timer)
  │
  └── app.call_from_thread(app.close_streaming_tool_block, tool_call_id, duration_str)
         → block.complete(duration_str)
         → del app._active_streaming_blocks[tool_call_id]
```

**Interrupt safety:** `watch_agent_running(False)` calls `self._active_streaming_blocks.clear()`. Blocks left open from an interrupted turn (agent stopped without `close_streaming_tool_block`) are GC-eligible; their timers stop on unmount.

### 5.3 Reasoning Pipeline

```
Agent thread
  ├── app.call_from_thread(app.open_reasoning, "Reasoning")
  │      → msg.reasoning.open_box("Reasoning")
  │         → ReasoningPanel.add_class("visible")
  │
  ├── app.call_from_thread(app.append_reasoning, delta)
  │      → msg.reasoning.append_delta(delta)
  │         → buffers until '\n' → write gutter-prefixed line
  │
  └── app.call_from_thread(app.close_reasoning)
         → msg.reasoning.close_box()
            → flush _live_buf partial line
```

---

## 6. Visual Design

### 6.1 Section Separation

The output pane uses **horizontal rules and gutter characters**, not boxes. No rounded corners (`╭╮╰╯`) or square box-drawing (`┌┐└┘`) anywhere.

| Section | Visual |
|---|---|
| User echo | Short fade `PlainRule` above + below (max 30 chars) |
| Assistant response | `TitledRule` above (hidden until content), none below |
| Reasoning | `▌` left gutter prefix on every line |
| Tool output | `  ┊╌╌` or `  ┃╌╌` left gutter in `ToolHeader` |
| Streaming live | `▌` cursor appended to partial line |

### 6.2 Color System

| Token | Role | Default |
|---|---|---|
| `$app-bg` | All RichLog backgrounds | `#1E1E1E` |
| `$rule-accent-color` | `⚕` glyph (idle), tool header focused gutter | `#FFD700` |
| `$rule-accent-dim-color` | Rest of `⚕ Hermes` title | `#B8860B` |
| `$rule-dim-color` | Rule fade start | `#555555` |
| `$rule-bg-color` | Rule fade end (matches `$app-bg`) | `#1E1E1E` |
| `$chevron-file` | UserEchoPanel `●` bullet | `#FFBF00` |
| `$text-muted` | ToolTail, dim text | `#6e6e6e` |
| `$primary` | TitledRule `⚕` during pulse peak | `#5f87d7` |
| `$primary-darken-3` | TitledRule `⚕` during pulse trough | `#2d4a6e` |
| ThinkingWidget | `#1a1a1a` → `#4a4a4a` | Block shimmer (hardcoded) |

**Background coverage:** Every RichLog and log-containing widget must have `background: $app-bg`. Textual's `RichLog.DEFAULT_CSS` sets `background: $surface` — always override in subclasses or scoped TCSS rules.

Covered:
- `CopyableRichLog { background: $app-bg }` (in `hermes.tcss`)
- `ReasoningPanel RichLog { background: $app-bg }` (in `hermes.tcss`)

Not yet covered: `ToolBodyContainer CopyableRichLog` (inherits from `CopyableRichLog.DEFAULT_CSS` → `$app-bg`, so this is already handled).

### 6.3 Typography

**Response text:** `markup=False, highlight=False, wrap=True` — plain ANSI rendering, no Rich markup interpretation. ANSI codes arrive as-is from the model and are rendered via `Text.from_ansi()`.

**Tool output:** `markup=False, highlight=False, wrap=False` — monospace, no wrap. Tool output is code/data; wrap would break columns and diff output.

**Reasoning text:** `markup=False, highlight=False, wrap=True` — same as response, but always preceded by the `▌ ` gutter and rendered as dim italic.

**User echo first line:** Bold. Dim `(+N lines)` suffix if multiline.

### 6.4 Message Fade-In

```tcss
MessagePanel {
    margin: 1 0 0 0;
    transition: opacity 0.3s in_out_cubic;
}
MessagePanel.--entering {
    opacity: 0.0;
}
```

Turn sequence:
1. `MessagePanel` created with `--entering` class → `opacity: 0`
2. `mount(panel, before=tool_pending)` → Textual adds to DOM
3. `call_after_refresh(panel.remove_class("--entering"))` → opacity animates 0 → 1 over 0.3s

The 0.3s fade prevents the jarring "flash" of a new block popping in. `in_out_cubic` easing matches the input area's chevron transitions for a unified motion language.

---

## 7. Interaction Patterns

### 7.1 Scroll Behavior

| Action | Effect |
|---|---|
| Mouse wheel up | `_user_scrolled_up = True`; `scroll_relative(y=-3)` |
| Mouse wheel down | `scroll_relative(y=+3)`; near-bottom re-engages auto-scroll |
| Keyboard Page Up/Down | `_user_scrolled_up = True` (via `on_scroll_up`) |
| New content arrives | `scroll_end()` if `not _user_scrolled_up` |
| Scroll to bottom | `watch_scroll_y` clears `_user_scrolled_up` |

**Near-bottom threshold:** `new_y >= max_scroll_y - 1`. This 1-line tolerance prevents the flag from toggling repeatedly on fractional scroll positions. If `max_scroll_y == 0` (panel not yet laid out), the guard is skipped.

### 7.2 Tool Block Click-to-Toggle

Left-click on a `ToolHeader` calls `parent.toggle()`. Right-click bubbles to `HermesApp.on_click()` context menu. Clicks during streaming are ignored (`_spinner_char is not None`). Blocks with ≤3 lines have `_has_affordances = False` and ignore all clicks.

### 7.3 Copy Interactions

| Target | Method | Source |
|---|---|---|
| Response block | Hover → `⎘` button click | `CopyableBlock.on_click` → `_copy_text_with_hint(log.copy_content())` |
| Tool block | Context menu → "Copy tool output" | `HermesApp._build_context_items` → `block.copy_content()` |
| Selection | Ctrl+C on `OutputPanel` | `app.on_key` → `CopyableRichLog.get_selection()` |
| Full response | Context menu → "Copy full response" | `HermesApp._build_context_items` → `MessagePanel.response_log.copy_content()` |

All clipboard writes go through `app._copy_text_with_hint(text)` which:
1. Writes to clipboard (OSC52 or xclip fallback)
2. Shows `⎘ N chars copied` flash hint for 1.5s

### 7.4 Browse Mode

Browse mode (`app.browse_mode = True`) lets the user navigate between tool blocks using Tab / Shift-Tab. The focused `ToolHeader` receives `add_class("focused")` → gutter `┊` becomes `┃` in `$rule-accent-color`.

Guard: `watch_browse_mode` resets to `False` if no `ToolHeader` widgets are mounted.

---

## 8. Performance Contracts

| Hot path | Budget | Notes |
|---|---|---|
| `live_line.feed()` mid-line | 0.5ms median | PERF_STRICT=1 |
| `live_line.feed()` line-commit | 2ms median | Includes `write_with_source` |
| 100-chunk queue drain | 500ms total | PERF_STRICT=1 |
| `StreamingToolBlock._flush_pending()` | < 16ms per 60fps tick | Batches all pending lines |
| `_commit_lines()` single call | < 2ms | `CopyableRichLog.write()` + `_plain_lines.append()` |
| ThinkingWidget `_advance_phase()` | < 0.1ms | Phase increment only; repaint=True reactive |
| `new_message()` mount | < 16ms | Single DOM insert + class ops |

**Width resolution cost:** `CopyableRichLog.write()` calls `self.scrollable_content_region.width` and `self.app.size.width` on every write. These are property lookups, not queries — O(1), negligible.

**`_deferred_renders` guard:** After mounting a new `MessagePanel`, `call_after_refresh(msg.refresh, layout=True)` is called if `rl._deferred_renders` is truthy. This is a Textual internal that signals the RichLog has pending layout-dependent renders. The guard prevents unnecessary extra refreshes.

---

## 9. Key Gotchas

| Gotcha | Detail |
|---|---|
| CSS type selector vs class name | `MessagePanel RichLog` does NOT match `CopyableRichLog` — Textual matches `_css_type_name` ("CopyableRichLog"), not the RichLog base class. Always override in the subclass's `DEFAULT_CSS`. |
| `overflow-y: hidden` is mandatory | `CopyableRichLog` must have `overflow-y: hidden`. Without it, `allow_vertical_scroll=True` causes `_on_mouse_scroll_up` to stop the event — `OutputPanel` never scrolls. |
| `write()` width at pre-layout | Before layout, `scrollable_content_region.width` may be 0. `CopyableRichLog.write()` takes `max(region_w, app.size.width)` to fix this. Without it, first-chunk text wraps to 1–14 columns. |
| Mount order invariant | ALL dynamic content uses `before=output.tool_pending`. Breaking this causes `ThinkingWidget` and `LiveLineWidget` to appear in the wrong position — they must always be last. |
| `ToolBlock._has_affordances` | Checked before `toggle()`. If line count ≤ `COLLAPSE_THRESHOLD` (3), toggle is a no-op and click is ignored. Tests asserting expand/collapse must use ≥4 lines. |
| `_active_streaming_blocks.clear()` | Called in `watch_agent_running(False)`. Tests asserting that a block remains in the dict after interruption are wrong — assert it's NOT present. |
| `ToolTail` → `ToolBlock` parent walk | `ToolTail` is inside `StreamingToolBlock` (which extends `ToolBlock`). Querying `self.query_one(ToolTail)` inside `StreamingToolBlock.complete()` correctly finds it. |
| `ReasoningPanel` stays visible | `close_box()` does NOT add `display: none`. The reasoning content is a permanent part of the turn's record. |
| `StreamingToolBlock` starts expanded | `on_mount()` adds `.expanded` class to `_body` immediately. The user should always see streaming output without having to click. |
| `_VISIBLE_CAP` cap marker in `log.lines` | The cap marker is written via `log.write()` (not `write_with_source()`), so it appears in `log.lines` (list of `Strip`) but NOT in `_plain_lines`. When asserting on the cap marker in tests: iterate `log.lines`, not `_plain_lines`. |
| `flush_live()` never called from cli.py | The `None` sentinel path is dead code in practice. All per-turn cleanup (ThinkingWidget, LiveLineWidget) is driven by `watch_agent_running(False)`. Do not add per-turn teardown logic in the sentinel path. |
| TypeWriter `_char_queue` not created by default | If you force-enable `_tw_enabled=True` in a test after mount, you must also assign `live._char_queue = asyncio.Queue()` and call `live._drain_chars()`. |
| `show_response_rule()` is idempotent | Safe to call multiple times (just re-adds the `.visible` class). No need to guard against double-calls. |

---

## 10. Improvement Roadmap

### ✅ Implemented (2026-04-12)

**P0-A: ToolTail scroll-lock wiring — DONE**
`StreamingToolBlock` now overrides `compose()` to yield a `ToolTail` as a proper DOM child. `_flush_pending()` checks `OutputPanel._user_scrolled_up` via `#output-panel` attribute query; when True, increments `_tail_new_count` and calls `self._tail.update_count()`. `OutputPanel.watch_scroll_y()` now uses a `was_scrolled` gate: when `_user_scrolled_up` transitions False, it late-imports `ToolTail` and calls `dismiss()` on all visible instances. `OutputPanel.is_user_scrolled_up()` helper added. `complete()` uses `self._tail` directly (no more `query_one` / `NoMatches` swallow). Tests: `test_streaming_tool_block_mounts_tool_tail`, `test_tool_tail_dismissed_on_complete`, `test_scroll_to_bottom_dismisses_tool_tail`.

**P1-A: ReasoningPanel collapse/expand toggle — DONE**
`ReasoningPanel` now has `_is_closed: bool`, `_body_collapsed: bool`, and a `_header` Static (`id="reasoning-header"`). `on_click()` toggles body visibility when `_is_closed`. After `close_box()`, `--closeable` CSS class is added; the header shows `▌ Reasoning NL ▾/▸ collapse/expand`. `open_box()` resets all collapse state. Tests: 3 new tests in `test_reasoning_panel.py`.

**P1-C: ThinkingWidget adaptive colors — DONE**
`render_line()` reads `$app-bg` from CSS vars at render time (with `#1E1E1E` fallback). `trough = lerp_color(app_bg, "#000000", 0.3)` and `peak = lerp_color(app_bg, "#888888", 0.35)` — always visible against any background. No more hardcoded `#1a1a1a`/`#4a4a4a`.

**P2-A: Turn navigation keyboard shortcuts — DONE**
`HermesApp.BINDINGS` adds `alt+up` → `action_prev_turn` and `alt+down` → `action_next_turn`. Both actions walk `MessagePanel` instances by `virtual_region.y` relative to `OutputPanel.scroll_y` and call `scroll_visible(animate=True)`.

**P2-B: Timestamp on per-turn TitledRule — DONE**
`MessagePanel.__init__` stores `_created_at = datetime.now()` and passes it to the `TitledRule` as `created_at=`. `TitledRule._render_normal()` formats it as `HH:MM` and appends right-aligned (dim style) in the fade zone. Only applies when `show_state=False` (response rules), not the input-zone rule.

**P2-C: ToolBlock long-label truncation — DONE**
`ToolHeader.render()` truncates `label_str` to `max(8, w - 25)` characters with `…` suffix when the widget has a known width. Prevents label overflow into line count and toggle affordances.

**UX cleanup: UserEchoPanel bottom PlainRule removed**
The bottom `PlainRule` below each user echo was redundant — the response `TitledRule` already visually separates turns. Removing it reduces clutter between turns. Spec §3.2 updated. Tests updated: `test_user_echo_has_short_rulers` and `test_user_echo_panel_has_top_and_bottom_rules`.

### Priority 0 — Remaining Correctness

**P0-B: Selection copy from `CopyableRichLog` with direct `write()` calls**
Lines written via `write()` (not `write_with_source()`) don't appear in `_plain_lines`. Tool body lines use `write_with_source()` correctly, but any future code path that calls `write()` directly will produce clipboard gaps.

Approach: Audit all `CopyableRichLog.write()` call sites. Consider overriding `write()` to also append to `_plain_lines` (plain via `content.plain` if `content` is `Text`).

### Priority 1 — Capability

**P1-B: Per-turn response copy button (keyboard)**
`CopyableBlock` has a hover-reveal `⎘` button. But this button is only visible when the mouse hovers over the response block — inaccessible on keyboard-only setups.

Approach: Add a context menu action "Copy response" from `MessagePanel` right-click (already wired in `_build_context_items`). Also consider a keyboard shortcut for "copy last response".

**P1-D: Markdown rendering for response text**
Currently `CopyableRichLog` uses `markup=False, highlight=False` — raw ANSI text only. For a richer reading experience, markdown fences, headers, and bold/italic could be rendered using `Markdown` widgets or custom Rich syntax highlighting.

Approach: This is architecturally significant. The simplest path: detect code fences in committed lines and render them through `Syntax` (Rich) before writing to the RichLog. Full `Markdown` widget support would require replacing `CopyableRichLog` with a composite widget.

**P1-E: UserEchoPanel full-message expand**
Long pastes are truncated to the first line. There is no way to expand the echo to see the full text.

Approach: Make `UserEchoPanel` clickable. On click, toggle between truncated and full display (similar to ToolBlock collapse logic).

### Priority 2 — Polish

**P2-D: Streaming block collapses when scrolled away**
If the user is reading history while a `StreamingToolBlock` is streaming, the tool block header is visible but the expanding body is not. It would be better to auto-collapse streaming blocks when the user scrolls away and auto-expand on completion.

Approach: `_user_scrolled_up` flag from `OutputPanel` → `StreamingToolBlock` collapses body while user is scrolled away. On `complete()`, expands briefly then applies normal collapse logic.

---

## 11. Anti-Patterns

| Anti-pattern | Consequence |
|---|---|
| `RichLog.write()` before layout with `expand=True, width=None` | Text wraps at 0–14 columns. Always use `CopyableRichLog.write()` which resolves width correctly. |
| `overflow-y: auto` on inner `CopyableRichLog` | Swallows scroll events — `OutputPanel` never scrolls. Must be `overflow-y: hidden`. |
| Mounting dynamic content without `before=tool_pending` | `ThinkingWidget` and `LiveLineWidget` appear in wrong position. The trio must be last. |
| Calling `open_reasoning`/`append_reasoning`/`close_reasoning` from non-event-loop thread directly | These access the DOM — not thread-safe. Always `call_from_thread`. |
| Adding new per-turn teardown in the `None` sentinel path | The sentinel is never sent from cli.py. The teardown never runs. Use `watch_agent_running(False)`. |
| `write()` instead of `write_with_source()` in tool body | Plain text missing from clipboard; `copy_content()` returns empty for those lines. |
| Two scroll containers (OutputPanel + inner RichLog with `overflow-y: auto`) | Dirty-rect corruption: stale internal scroll offset causes wrong lines to render after parent scrolls. |
| `ThinkingWidget.activate()` called after first chunk | ThinkingWidget should only be active while waiting for the first chunk. `_consume_output` deactivates it on first non-None chunk. Don't reactivate mid-turn. |
| Storing content in `ToolPendingLine` long-term | `ToolPendingLine` is a transient display widget. Content is not persisted or copyable. Remove lines promptly when tool completes. |
| Adding a new `TitledRule` subclass without `_live_colors()` | Hot-reload and skin changes won't work. Always use `_live_colors()` for rule gradient colors. |

---

## 12. Quick Reference

| File | Output-pane relevance |
|---|---|
| `hermes_cli/tui/widgets.py:179` | `CopyableRichLog` — primary text surface, width fix |
| `hermes_cli/tui/widgets.py:282` | `CopyableBlock` — hover-reveal copy button |
| `hermes_cli/tui/widgets.py:337` | `ToolPendingLine` — in-progress tool arg display |
| `hermes_cli/tui/widgets.py:392` | `LiveLineWidget` — streaming partial line + typewriter |
| `hermes_cli/tui/widgets.py:572` | `MessagePanel` — one assistant turn |
| `hermes_cli/tui/widgets.py:635` | `ThinkingWidget` — skeleton placeholder |
| `hermes_cli/tui/widgets.py:681` | `OutputPanel` — scroll container |
| `hermes_cli/tui/widgets.py:795` | `UserEchoPanel` — user turn echo |
| `hermes_cli/tui/widgets.py:850` | `ReasoningPanel` — reasoning with `▌` gutter |
| `hermes_cli/tui/tool_blocks.py:39` | `ToolHeader` — collapsible block header |
| `hermes_cli/tui/tool_blocks.py:135` | `ToolBodyContainer` — collapsible body |
| `hermes_cli/tui/tool_blocks.py:149` | `ToolBlock` — static completed tool output |
| `hermes_cli/tui/tool_blocks.py:210` | `ToolTail` — scroll-lock badge |
| `hermes_cli/tui/tool_blocks.py:247` | `StreamingToolBlock` — live tool output |
| `hermes_cli/tui/app.py:357` | `_consume_output()` — queue consumer |
| `hermes_cli/tui/app.py:402` | `write_output()` — thread-safe enqueue |
| `hermes_cli/tui/hermes.tcss` | MessagePanel fade, RichLog background overrides |
| `tests/tui/test_output_panel.py` | Queue routing, sentinel flush, backpressure |
| `tests/tui/test_streaming_tool_block.py` | Lifecycle, caps, app API |
| `tests/tui/test_tool_blocks.py` | Collapse/expand, click-to-toggle |
| `tests/tui/test_turn_lifecycle.py` | Cross-widget multi-turn invariants |
| `tests/tui/test_extended_integration.py` | Full lifecycle integration |
