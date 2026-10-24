# Spec: TUI Capabilities Roadmap

**Status:** Draft — 2026-04-11  
**Author:** Principal Systems Architect  
**Working directory:** `/home/xush/.hermes/hermes-agent`  
**Textual version:** `>=1.0,<9` (stable: 8.2.3)  
**Context:** Competitive response to an Ink (React) TUI reference implementation — exploit Textual's architectural advantages to build a terminal UI that Ink cannot match.

---

## 1. Executive Summary

We are in direct competition with a team building an AI coding agent TUI on **Ink** (vadimdemedes/ink — React reconciler over yoga layout). Their stack targets ~30 FPS, requires a full-screen redraw on every change, cannot express CSS transitions or easing, and cannot access Python's binary extension ecosystem.

Our stack — **Textual** (8.2.3) on CPython — renders at 60–120 fps via dirty-region segment trees, supports declarative CSS animations, has a first-class reactive engine, and runs Python native extensions at zero marshalling cost. Claude Code itself discovered these Ink limitations so severely that Anthropic rewrote the renderer from scratch (anthropics/claude-code#31194). We build on a foundation that already solved those problems.

**This roadmap defines the features, implementation order, and success criteria for achieving a TUI that looks, feels, and performs at a tier that a JS/React stack cannot reach.**

---

## 2. Competitive Landscape

### 2.1 Ink's architectural constraints

| Constraint | Impact |
|---|---|
| React reconciler → virtual DOM diff → full-screen paint | Minimum latency per update is O(screen_cells); cannot isolate dirty regions |
| Yoga Flexbox layout engine (WASM) | Layout passes are synchronous and expensive; complex layouts stall the render tick |
| No CSS animation primitives | Transitions must be hand-rolled in JavaScript with `setInterval` — laggy, not easing-aware |
| Node.js event loop | All I/O shares one JS thread; CPU-bound work (syntax highlighting, fuzzy rank) blocks rendering |
| Worker threads require serialisation | Passing data between workers requires structured clone (slow for large ASTs) |
| Ink's `stdout.write` rate-limiting | Forces a 30 FPS cap internally to prevent terminal buffer overflow; cannot increase without rewrite |

### 2.2 Textual's structural advantages

| Advantage | Mechanism | Performance |
|---|---|---|
| Dirty-region rendering | Rich segment trees; only changed cells written to terminal | 60–120 fps achievable |
| CSS engine | Full cascade with specificity, pseudo-classes, transitions, animations | Declarative visual state |
| Reactive engine | `reactive()` fields + auto-wired watchers; only affected widgets repaint | Sub-millisecond propagation |
| asyncio + threads | Agent runs in `threading.Thread`; Textual on asyncio; GIL-atomic CPython fast path for queue writes | Zero overhead streaming |
| Python extensions | NumPy, tree-sitter, Pillow, etc. in-process; no serialisation | C-speed on hot paths |
| `App.suspend()` | Yields terminal control to subprocess without teardown; resume restores full state | TTE effects, external editors |

### 2.3 Feature gap (Ink ← → Textual)

| Capability | Ink | Textual |
|---|---|---|
| CSS transitions / easing | ✗ | ✓ (CSS `transition:` declarations) |
| Virtual scrolling (10k+ rows at 60fps) | ✗ | ✓ (`render_line()` pattern) |
| Inline images (Kitty/Sixel protocol) | ✗ (no terminal graphics) | Planned via `Pixels` widget (Textual 9+) / `App.suspend()` workaround |
| Collapsible tree widgets | ✗ (manual) | ✓ (`Tree` widget, native) |
| DataTable with Rich renderables in cells | ✗ | ✓ |
| Right-click context menu | ✗ | ✓ (implemented) |
| Declarative CSS skinning | ✗ | ✓ (implemented) |
| App suspend (external process) | ✗ | ✓ (`App.suspend()`) |
| 60fps typewriter streaming | ✗ | ✓ (implemented, opt-in) |
| Fuzzy completion + virtual list | ✗ | ✓ (implemented) |
| Syntax highlighting in completions | Partial (community) | ✓ (Pygments + Rich) |
| Multi-line input (TextArea) | ✗ (single line) | ✓ (Textual `TextArea`) |
| Built-in Markdown rendering | Community library | ✓ (`Markdown` widget) |
| Search in output (find bar) | ✗ | ✓ (Planned — Phase 1) |
| Session persistence / resume | ✗ | Planned — Phase 3 |
| Diff view (unified/split) | ✗ | Planned — Phase 2 |

---

## 3. Design Principles

These principles govern every feature decision in this roadmap. Violating them requires explicit approval.

### P1 — Speed is a feature
Every visible update must complete within 16 ms (one 60fps frame). Rendering work exceeding 5 ms must move to a thread or be deferred. Streaming throughput must never drop below 500 tokens/second rendered to screen.

### P2 — Smoothness over flash
Prefer eased CSS transitions to instant state changes. Prefer gradual content reveal to sudden layout jumps. Every state change the user can see should have a visual narrative: collapse → shrink → hide, not hide instantly.

### P3 — Keyboard first
Every action reachable via mouse must be reachable via keyboard. The keyboard path must be discoverable via HintBar or StatusBar. No feature ships without a documented keybinding.

### P4 — Never block the event loop
All I/O (file reads, syntax highlighting, search indexing, image loading) runs in `@work(thread=True)` workers or `asyncio` coroutines. Event loop latency > 5 ms triggers a performance regression ticket.

### P5 — Progressive disclosure
Default view is minimal. Power features (diff view, DataTable, search, multi-line edit) reveal themselves on demand. First-run experience shows < 5 UI elements.

### P6 — Textual idioms only
No manual `time.sleep()`, no `threading.Event.wait()` on the event loop, no `asyncio.run()` inside a worker. All state transitions via reactives or typed `OverlayState` dataclasses. All widget access via `query_one()`.

---

## 4. Current State (Updated — 2026-04-11)

| Area | Status | Test Count |
|---|---|---|
| Core app (HermesApp, reactives, queue) | ✅ Done | ~35 |
| Output panel (MessagePanel, OutputPanel) | ✅ Done | ~12 |
| Streaming tool blocks (StreamingToolBlock) | ✅ Done | ~26 |
| Reasoning panel | ✅ Done | ~11 |
| Overlays (clarify, approval, sudo, secret) | ✅ Done | ~19 |
| StatusBar + HintBar + VoiceStatusBar | ✅ Done | ~18 |
| HermesInput (history, ghost text, masking) | ✅ Done | ~22 |
| Autocomplete (fuzzy, virtual list, preview) | ✅ Done | ~131 |
| Skinning / CSS variables | ✅ Done | ~9 |
| Context menu (right-click) | ✅ Done | ~21 |
| TTE effects (suspend + /effects) | ✅ Done | ~22 |
| Browse mode (Tab-cycle through tool blocks) | ✅ Done | ~10 |
| Typewriter streaming (LiveLineWidget) | ✅ Done | ~8 |
| CLI/environment tests | ✅ Done | ~31 |
| SPEC-B: History search (Ctrl+F overlay) | ✅ Done | +22 |
| SPEC-C: Turn undo/retry (DOM + file revert) | ✅ Done | +23 |
| SPEC-D: ToolBlock click-to-toggle | ✅ Done | +9 |
| SPEC-E: OSC 52 clipboard detection | ✅ Done | +16 |
| OutputPanel left-click → focus input | ✅ Done | — |
| **Total** | | **460 tests** |

**All SPEC-B through SPEC-E implemented 2026-04-11.**

---

## 5. Roadmap

The roadmap is structured in four phases. Each phase is independently shippable and leaves the test suite green. Features within a phase may be parallelised across contributors.

### 5.1 Phase 1 — Rendering Fidelity (Weeks 1–2)

*Goal: Make existing features feel demonstrably more premium than Ink through smoothness and richness.*

---

#### 5.1.1 Markdown Rendering in Response Output

**What:** Render LLM response text as styled Markdown (headers, bold/italic, inline code, fenced code blocks with syntax highlighting, blockquotes, ordered/unordered lists, horizontal rules) instead of raw text.

**Why:** Ink's community `ink-markdown` package only handles a subset of CommonMark and renders as ANSI escape sequences without Textual's CSS cascade — colours are hardcoded. Our implementation uses Textual's native `Markdown` widget with Pygments syntax highlighting and full theme inheritance.

**How:**
- **Streaming phase:** Tokens accumulate in a parallel `_response_buffer: list[str]` field on `MessagePanel` (appended whenever the output queue consumer writes a chunk to the response `RichLog`). The `RichLog` continues to display streaming text in real time.
- **Turn close trigger:** `watch_agent_running(value: bool)` in `app.py` calls `close_response_turn()` when `value` transitions from `True` to `False`. `close_response_turn()` dispatches a `@work(exclusive=True)` async worker to avoid blocking the event loop.
- **Markdown swap:** Remove the streaming `RichLog` first, then mount the `Markdown` widget, then call `update()`. `Markdown.update()` requires the widget to be attached to the DOM (it calls `self.app`, `self.query()`, and `self.mount_all()` internally) — calling it on an unmounted widget raises `NoApp`. Correct sequence: `await panel.response_log.remove()` → `await panel.mount(markdown_widget)` → `await markdown_widget.update(source)`. The `await` on `update()` is mandatory — it returns `AwaitComplete`; skipping the await causes incomplete renders in Pilot tests.
- **Code block copy button:** Fenced code blocks use a `CopyableMarkdownFence(MarkdownFence)` subclass that overrides `compose()` to yield the code `Label` plus a `Button` (id `"copy-btn"`). The substitution is wired via a `CopyableMarkdown(Markdown)` subclass that overrides the `BLOCKS` class-level dict — NOT via `parser_factory` (which configures the markdown-it tokenizer, not widget dispatch):
  ```python
  class CopyableMarkdown(Markdown):
      BLOCKS = {**Markdown.BLOCKS, "fence": CopyableMarkdownFence, "code_block": CopyableMarkdownFence}
  ```
  `MarkdownResponsePanel` mounts `CopyableMarkdown(source)` (not plain `Markdown`). The copy button uses `offset` CSS (not `position: absolute` + top/right — Textual `position: absolute` positions relative to the overlay layer origin, not the widget) to position top-right within the fence container.
- **Pygments threading:** Syntax highlighting for individual fenced blocks runs in `@work(thread=True)` to avoid blocking for large blocks; the fence renders plain text initially and updates when highlighting completes.
- **Fallback:** If `Markdown.update()` raises, mount a plain `RichLog` with the raw buffer text and log a warning.

**Turn lifecycle (complete):**

The `@work(exclusive=True)` async worker is a method on `HermesApp` (not on `MessagePanel`) so it can access `self._output_queue` directly. It takes `panel: MessagePanel` as a parameter.

```
agent_running: True → False
  └── watch_agent_running(False)
        └── self.close_response_turn()  [on HermesApp]
              └── @work(exclusive=True) async _finalize_turn(self, panel: MessagePanel):
                    1. Drain self._output_queue (get_nowait loop) → append to panel._response_buffer
                       # Safe because the streaming consumer and _finalize_turn use DIFFERENT
                       # @work exclusive groups: the consumer group ("output-consumer") runs
                       # continuously while agent_running=True; _finalize_turn uses group
                       # ("turn-finalize"). When agent_running transitions to False, the consumer
                       # has already processed all queued chunks (it exits on None sentinel from
                       # the agent). _finalize_turn then drains any straggler chunks via
                       # get_nowait() loop, catching QueueEmpty as the stop condition.
                    2. source = "".join(panel._response_buffer)
                    3. await panel.response_log.remove()
                    4. await panel.mount(markdown_widget)     # must be in DOM before update()
                    5. await markdown_widget.update(source)  # returns AwaitComplete — must await
                       # update() calls self.app internally — fails if widget not yet mounted
```

**Implementation files:**
- `hermes_cli/tui/widgets.py` — `MarkdownResponsePanel`; `CopyableMarkdown(Markdown)` subclass with `BLOCKS` override; `CopyableMarkdownFence(MarkdownFence)` subclass; `MessagePanel._response_buffer`
- `hermes_cli/tui/app.py` — `close_response_turn()` called from `watch_agent_running`; queue drain before swap
- `hermes_cli/tui/hermes.tcss` — `CopyableMarkdownFence` layout; copy button `offset` positioning

**Performance target:** Markdown render for a 4000-token response < 50 ms on event loop (Pygments highlighting threaded).

**Success criteria:**
- Headers render with correct hierarchy styling
- Inline code renders with highlighted background
- Fenced blocks render with Pygments syntax colours matching active skin
- Copy button copies block content to clipboard
- `close_response_turn()` called while output queue still has chunks renders all content (race test)
- `Markdown.update()` result is awaited (verified in tests by checking all content is present after `pilot.pause()`)
- 17 new tests covering parsing, render, fallback, copy, race condition

---

#### 5.1.2 CSS Transition Animations for State Changes

**What:** Apply eased CSS transitions to every visible state change: overlay appear/dismiss, tool block expand/collapse, completion overlay show/hide.

**Why:** Ink has no animation equivalent. All Ink state changes are instant (React reconciler applies diff synchronously). Even a 150 ms ease-in-out on overlay appearance makes the UI feel fundamentally different and is technically impossible in Ink.

**How — Textual animation pattern (correct for 8.x):**

Textual's CSS transition system is the correct approach for opacity and scalar CSS property animation. There is no `widget.styles.animate()` method — the correct API is:

1. Declare `transition: <property> <duration>s <easing>;` in `DEFAULT_CSS` (or `hermes.tcss`).
2. Mutate the CSS property programmatically: `widget.styles.opacity = 1.0`. Textual's animator reads the declared transition and interpolates automatically.

For `max_height` animation (ToolBlock collapse), declare `transition: max-height 0.18s in_out_cubic;` in `ToolBodyContainer.DEFAULT_CSS` and mutate `body.styles.max_height = 0` / `body.styles.max_height = current_h` directly. **Do not use `widget.animate("styles.max_height", ...)`** — `BoundAnimator` does not resolve dotted attribute paths (`getattr(obj, "styles.max_height")` raises `AttributeError`). **Do not use `widget.styles.animate(...)`** — that method does not exist.

**Correct easing names** (from `textual.css.scalar_animation.EASING`):
- `"in_out_cubic"` ✓ (NOT `"ease_in_out_cubic"`)
- `"out_cubic"` ✓
- `"in_cubic"` ✓
- `"linear"` ✓

**Overlay migration from `display: none` to opacity:**

All four overlays currently toggle `display: none ↔ block`. Since a `display: none` widget does not participate in rendering, opacity transitions on it are no-ops. Migration path:

1. Change all four overlay `DEFAULT_CSS` entries: remove `display: none`; set `opacity: 0.0; height: 0;` as the hidden state.
2. Add `transition: opacity 0.12s out_cubic;` to `DEFAULT_CSS`.
3. Update all four `watch_*_state` watchers in `app.py`:
   - **Show:** `widget.styles.height = "auto"; widget.styles.opacity = 1.0` — height must be set first so the widget is in the layout before the opacity transition fires.
   - **Hide:** `widget.styles.opacity = 0.0` to start the 0.12 s fade; then `self.set_timer(0.13, lambda: setattr(widget.styles, "height", 0))` to collapse layout space after the fade completes. CSS `transition:` has no `on_complete` callback — `set_timer` with a small margin (1 frame past transition duration) is the correct pattern. **Do not use `call_later(delay, fn)`** — `App.call_later(callback, *args)` takes the callback as its first argument with NO delay parameter; passing a float first raises `TypeError: float object is not callable`. Use `set_timer(delay, callback)` (inherited from `MessagePump`) for delayed execution.
4. `OverlayLayer` height remains `auto` — when all overlays are `height: 0`, the layer collapses. Verify no layout regression with existing overlay tests.

**Tool block collapse:**
```python
# In ToolBlock.action_toggle():
current_h = self.query_one(ToolBodyContainer).size.height
body = self.query_one(ToolBodyContainer)
# Declare in ToolBodyContainer DEFAULT_CSS:
#   transition: max-height 0.18s in_out_cubic;
body.styles.max_height = 0 if self.collapsed else current_h
self.collapsed = not self.collapsed
```

**Completion overlay:** `CompletionOverlay` already uses CSS class `--visible`. Add to `hermes.tcss`:
```css
CompletionOverlay { transition: opacity 0.08s out_cubic; opacity: 0.0; }
CompletionOverlay.--visible { opacity: 1.0; }
```
Textual fires the transition automatically on class add/remove.

**Implementation files:**
- `hermes_cli/tui/widgets.py` — ToolBlock collapse; four overlay `DEFAULT_CSS` updates
- `hermes_cli/tui/app.py` — four `watch_*_state` watchers updated for opacity-based hide/show
- `hermes_cli/tui/hermes.tcss` — transition declarations; CompletionOverlay opacity rule

**Performance target:** All transitions complete within their declared duration. Final state assertions pass at `duration + 16 ms` (one frame margin).

**Success criteria:**
- All 4 overlays fade in/out instead of appearing instantly
- ToolBlock collapse animates smoothly (no instant jump)
- Completion overlay visibility transitions are smooth
- 8 new animation tests verifying final CSS property values after declared duration + one frame margin

---

#### 5.1.3 Enhanced StatusBar — Live Token Graph

**What:** Add a compact sparkline before the token count in StatusBar showing token usage over the last 20 turns, rendered using 8-level Braille dot characters.

**Why:** Ink's status bars are static text. A live sparkline is impossible without frame-by-frame manual management. Textual's `render()` + `reactive` pattern makes this a natural, zero-overhead extension.

**How:**
- Add `status_token_history: reactive[list[int]]` to `HermesApp` (factory form: `reactive(list)`).
- Each turn close (in `close_response_turn()`) appends `self.status_tokens` to `status_token_history[-20:]` (slice retains last 20).
- `HermesApp.watch_status_token_history(self, history: list[int])` watcher calls `self.query_one(StatusBar).refresh()` to trigger a repaint. There is no "watched attributes list" API in Textual — child widgets cannot watch a parent's reactive by adding a string to a list. The correct pattern is a watcher on the reactive's owner (`HermesApp`) that explicitly refreshes the dependent widget.
- `StatusBar.render()` calls `_to_braille_spark(values) → str` to produce a 10-character sparkline.
- Sparkline renders dim, left-aligned before the token count: `[dim]▏{spark}▕[/dim] {tokens}tok`.

**Braille sparkline spec (8 levels):**

```python
_SPARK_CHARS = "⣀⣄⣆⣇⣧⣷⣾⣿"  # 8 levels, low → high

def _to_braille_spark(values: list[int], width: int = 10) -> str:
    if not values:
        return " " * width
    mn, mx = min(values), max(values)
    span = mx - mn or 1
    chars = [_SPARK_CHARS[round((v - mn) / span * 7)] for v in values]
    # Pad/truncate to width
    chars = chars[-width:]
    return "".join(chars).ljust(width)
```

**Implementation files:**
- `hermes_cli/tui/app.py` — `status_token_history` reactive; append in `close_response_turn()`; `watch_status_token_history()` calls `self.query_one(StatusBar).refresh()`
- `hermes_cli/tui/widgets.py` — `StatusBar.render()` update; `_to_braille_spark()` helper

**Performance target:** `_to_braille_spark()` < 0.1 ms (pure arithmetic on ≤ 20 integers).

**Success criteria:**
- Sparkline appears and updates correctly in StatusBar after each turn
- Sparkline is bounded to 10 characters wide
- History correctly caps at 20 entries (FIFO)
- 5 new tests covering sparkline computation edge cases and StatusBar render

---

#### 5.1.4 Output Search (Find Bar)

**What:** A find bar (triggered by `ctrl+g`) that searches accumulated response text and tool output, with highlighted matches and `f3`/`shift+f3` next/prev navigation.

**Why:** Ink has no native search. Search-in-output is a table-stakes feature for any developer tool — its absence is immediately felt in competitive demos.

**Keybinding rationale:** `ctrl+g` (grep-style) is safe — not bound in Textual's `Input`, `TextArea`, or `HermesInput`. `ctrl+f` conflicts with Input's `"delete_right_word"` binding and must not be used.

**How:**
- `FindBar` widget: `dock: bottom` above StatusBar, `display: none` by default, activated by a `Binding("ctrl+g", "open_find_bar", priority=True)` on `HermesApp`. FindBar appears and disappears instantly (no opacity transition) — instant appearance is the standard UX convention for find bars and is a deliberate exception to P2.
- Contains: `Input` (id `"find-input"`, search query) and `Static` (id `"find-count"`, e.g. `3 / 17`).
- **Focus protocol:** FindBar `Input` has focus while the user types the query. FindBar `Input` uses `Binding("enter", "submit_query", priority=True)` to intercept Enter without submitting the agent prompt. `f3`/`shift+f3` are app-level `priority=True` bindings that work regardless of which widget has focus.
- **Match scanning:** On query change (debounced 100 ms via `set_timer`, cancelling any pending timer): launch `@work(thread=True)` to scan `CopyableRichLog._plain_lines` across all `MessagePanel`s. Returns `list[tuple[widget_id, line_idx, char_start, char_end]]`. **`_plain_lines` status:** if this field already exists in `CopyableRichLog` (populated via `write_with_source()`), reference it directly. If it does not exist, add it as `_plain_lines: list[str]` with appends on each `log.write(text)` call — this must be confirmed against the current `tool_blocks.py` before implementation.
- **Highlight mechanism:** `RichLog` is append-only; lines cannot be edited in place. Match highlight uses the parallel `_plain_lines` buffer: on match delivery, the affected `CopyableRichLog` is cleared (`log.clear()`) and all lines rewritten via `log.write(Text)` with match spans wrapped in `Text.from_markup("[on #3A5A8C]…[/]")`. Cost is O(n) over that log's lines; only logs with matches are rewritten. Stale-index guard: the worker stamps a `_scan_token: int` (increments on each new query); if the delivered results carry a stale token, discard them.
- **Navigation:** `Binding("f3", "find_next", priority=True)` and `Binding("shift+f3", "find_prev", priority=True)` on `HermesApp`. Active regardless of focus; guard in action handler: `if not self.find_bar_visible: return`. Scrolls `OutputPanel` to the widget containing the current match.
- **Dismiss:** `Escape` (priority=True binding on FindBar) clears highlights (rewrite affected logs back to unhighlighted), hides FindBar, restores focus to `HermesInput`.

**Implementation files:**
- `hermes_cli/tui/widgets.py` — `FindBar` widget; `CopyableRichLog._scan_token` field
- `hermes_cli/tui/app.py` — `ctrl+g` binding; `find_bar_visible` reactive; scroll-to-match; `f3`/`shift+f3` priority bindings

**Performance target:** Match scan completes < 200 ms for 10,000 lines across all logs (worker thread).

**Success criteria:**
- `ctrl+g` opens FindBar; Escape closes and clears highlights
- Matches highlight correctly in RichLog output
- Stale scan results from a previous query are discarded
- `f3`/`shift+f3` navigation scrolls to each match in order
- Query debounce prevents re-scans within 100 ms of last keystroke
- 14 new tests

---

### 5.2 Phase 2 — Advanced Code Rendering (Weeks 3–4)

*Goal: Make code-heavy interactions (diffs, file edits, tool output) visually richer than anything Ink can render.*

---

#### 5.2.1 Inline Diff Viewer

**What:** When tool output or LLM response contains a unified diff (`--- a/...` / `+++ b/...`), render it as a styled diff with coloured additions/deletions, line numbers, and a hunk header.

**Why:** Ink renders diffs as plain text. A coloured diff with proper gutter line numbers is immediately recognisable as "premium" in a coding agent context.

**How:**
- `DiffPanel` widget: accepts a unified diff string, parses with a custom hunk parser (the standard library `difflib.unified_diff` is a *generator* for creating diffs, not a parser — custom parsing is required), renders via `RichLog(markup=False)` with per-line styles passed as `Text` objects:
  - Addition lines (`+`): `Text.from_markup(f"[bold green]+{content}[/]")`
  - Deletion lines (`-`): `Text.from_markup(f"[bold red]-{content}[/]")`
  - Hunk headers (`@@`): `Text.from_markup(f"[bright_cyan]{line}[/]")`
  - Context lines: `Text(f" {content}", style="dim")`
  - Gutter: right-aligned 4-char line number prefix, dim style
- **Custom hunk parser:**
  ```python
  def parse_unified_diff(text: str) -> list[DiffLine]:
      """Parse unified diff string into typed DiffLine objects."""
      lines = text.splitlines(keepends=True)
      result = []
      old_lineno = new_lineno = 0
      for line in lines:
          if line.startswith("---") or line.startswith("+++"):
              result.append(DiffLine("header", line.rstrip(), 0))
          elif line.startswith("@@"):
              # Parse @@ -old_start,old_count +new_start,new_count @@
              m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
              if m:
                  old_lineno, new_lineno = int(m.group(1)), int(m.group(2))
              result.append(DiffLine("hunk", line.rstrip(), 0))
          elif line.startswith("+"):
              result.append(DiffLine("add", line[1:].rstrip(), new_lineno)); new_lineno += 1
          elif line.startswith("-"):
              result.append(DiffLine("del", line[1:].rstrip(), old_lineno)); old_lineno += 1
          elif line.startswith("\\"):
              # "\ No newline at end of file" marker — render as dim meta line, no lineno bump
              result.append(DiffLine("meta", line.rstrip(), 0))
          else:
              # Space-prefixed context line (or blank line in diff)
              result.append(DiffLine("ctx", line[1:].rstrip(), new_lineno)); old_lineno += 1; new_lineno += 1
      return result
  ```
- **Detection:** `ToolBodyContainer` content scanner checks for unified diff header pattern (`^--- .+\n\+\+\+ .+` multiline regex on the first 1 KB). If matched, mount `DiffPanel` instead of plain `CopyableRichLog`. Parsing runs in a `@work(thread=True)` worker for diffs > 200 lines.
- Collapsed by default (ToolBlock behaviour); expand shows full diff.
- File paths in the `---`/`+++` header lines are styled as `[link]...[/link]` — clicking emits `OpenFile(path)` message handled by `HermesApp.on_open_file` which opens via `App.suspend()` + `$EDITOR`.

**Implementation files:**
- `hermes_cli/tui/tool_blocks.py` — `DiffPanel` class; `DiffLine` dataclass; `parse_unified_diff()`; detection in `ToolBodyContainer.mount_content()`
- `hermes_cli/tui/app.py` — `on_open_file` handler (`App.suspend()` → `$EDITOR {path}`)
- `hermes_cli/tui/hermes.tcss` — diff gutter colour; hunk header background

**Performance target:** Diff render for 500-line diff < 30 ms on event loop (parsing in thread if > 200 lines).

**Success criteria:**
- Additions green, deletions red, hunks cyan
- Line numbers in gutter, correctly offset per hunk
- Clickable file paths open external editor via `App.suspend()`
- Malformed diffs (missing header, partial hunks) fall back gracefully to plain `CopyableRichLog`
- 14 new tests: hunk parsing, line styling, fallback, `$EDITOR` invocation mock

---

#### 5.2.2 Structured Output: DataTable for JSON/CSV Tool Results

**What:** When tool output is valid JSON array-of-objects or CSV, render it as a Textual `DataTable` with sortable columns, frozen header row, and keyboard-driven pagination.

**Why:** Ink has no DataTable widget. Rendering structured data as a table is impossible without third-party libraries that only support basic ASCII art. Textual's `DataTable` handles millions of rows, supports Rich renderables in cells, and is built-in.

**How:**
- `StructuredOutputPanel` widget: wraps `DataTable` + pagination `Button`s (id `"prev-page"`, `"next-page"`) + row count `Static`.
- Detection: `ToolBodyContainer` content scanner (after diff detection) checks:
  1. JSON: `json.loads()` in a thread; if result is `list[dict]` → DataTable. On `JSONDecodeError` → skip.
  2. CSV: detect by `,` density heuristic and header row shape; parse with `csv.DictReader`.
- Maximum 500 rows per page; `Button` "← Prev" / "Next →" (ids `prev-page`/`next-page`) load adjacent pages. **Keybinding conflict resolved:** pagination uses `[`/`]` keys when `DataTable` is focused (safe — `DataTable` does not bind these). Left/Right arrows (`←`/`→`) remain bound to `DataTable.cursor_left/cursor_right` (column navigation) as intended.
- Cell values truncated to 40 chars with `…` indicator; full value shown in HintBar on row-cursor move.
- `DataTable.cursor_type = "row"` for row selection; `ctrl+y` when DataTable focused copies selected row as JSON to clipboard (`ctrl+c` is prohibited by the §10 review checklist — it is Textual's application-level quit signal and must not be shadowed).
- Sort by column: `s` key when DataTable focused → sorts by the column under the cursor (ascending → descending → unsorted, cycling). Sort runs in a `@work(thread=True)` worker for > 1000 rows.

**Implementation files:**
- `hermes_cli/tui/tool_blocks.py` — `StructuredOutputPanel`; detection logic in `ToolBodyContainer`
- `hermes_cli/tui/hermes.tcss` — DataTable header styling; `StructuredOutputPanel` layout

**Performance target:** DataTable renders 500 rows without layout stall; column sort < 10 ms for ≤ 500 rows.

**Success criteria:**
- JSON arrays render as table with column headers from dict keys
- CSV data renders as table with header row
- `[`/`]` load prev/next page without full re-render
- Sort cycling works for each column
- Full cell value appears in HintBar on cursor move
- 15 new tests

---

#### 5.2.3 Multi-line Input (TextArea Integration)

**What:** Activate Textual's native `TextArea` widget as a sibling to `HermesInput` when multi-line mode is toggled (`f4`), preserving history, ghost text, and all keyboard shortcuts in single-line mode.

**Why:** Ink's `TextInput` is single-line only — multi-line input requires custom components. Textual ships `TextArea` (based on tree-sitter) with syntax highlighting, selection, multi-cursor, and all standard editing shortcuts.

**Architecture note:** `HermesInput` is a direct subclass of `Input` — it has no `_input_widget` child attribute. Multi-line mode is implemented by mounting a sibling `TextArea` in the `#input-row` container and hiding `HermesInput`, not by swapping an internal widget.

**How:**
- `HermesInput` gains a `multiline_mode: reactive[bool]` field (default `False`). Toggling fires `HermesInput.MultilineToggled` message (does NOT start with `_` — message class names starting with `_` produce double-underscore handler names).
- `HermesApp.on_hermes_input_multiline_toggled(event)` handler:
  - **Enter multi-line:** `hermes_input.display = False` → mount `TextArea(language="markdown", id="multiline-input")` as sibling in `#input-row`; transfer `hermes_input.value` to `TextArea.text`; focus `TextArea`.
  - **Exit multi-line:** capture `TextArea.text` → `TextArea.remove()` → `hermes_input.display = True` → `hermes_input.value = captured_text`; focus `hermes_input`.
- **Submit from TextArea:** `HermesApp` intercepts `ctrl+enter` (`shift+enter` may not be separately detectable in all terminals) as submit — reliably distinct from `Enter` (inserts newline in `TextArea`). Submit: capture `TextArea.text`, exit multi-line mode, submit to agent.
- **Multi-line mode toggle key:** `f4` — safe in both `Input` and `TextArea` (no Textual built-in binding for F-keys). **Do not use `ctrl+e`** — it is bound as `cursor_line_end` in both `Input.BINDINGS` and `TextArea.BINDINGS`. **Do not use `ctrl+j`** — it maps to the `"newline"` alias (byte `0x0A`) and is indistinguishable from `Enter` in many terminal emulators.
- `TextArea` height grows with content via `height: auto; max-height: 12;` in `DEFAULT_CSS` (CSS property names use kebab-case in CSS string contexts; Python attribute access uses `styles.max_height`).
- History navigation (`up`/`down`) is not intercepted while `TextArea` has focus — `TextArea`'s native cursor navigation takes precedence, which is correct.
- HintBar shows `[multiline] ↩ new line · ctrl+↩ submit · F4 exit` while in multi-line mode.

**Implementation files:**
- `hermes_cli/tui/input_widget.py` — `multiline_mode` reactive; `MultilineToggled` message; `f4` binding
- `hermes_cli/tui/app.py` — `on_hermes_input_multiline_toggled`; `on_hermes_input_submit` (handles `ctrl+enter` from TextArea); HintBar hint update
- `hermes_cli/tui/hermes.tcss` — `TextArea` (id `multiline-input`) sizing and styling

**Performance target:** Mode switch (single↔multi) completes within one frame (< 16 ms DOM mutation).

**Success criteria:**
- `f4` toggles mode; content preserved across toggle
- `ctrl+enter` submits from multi-line mode
- `Enter` inserts newline in multi-line mode
- `TextArea` grows up to 12 lines, scrolls beyond
- HintBar shows correct hint in multi-line mode
- 18 new tests

---

#### 5.2.4 Workspace Context Panel

**What:** A collapsible right-side panel (`width: 28`) showing the current directory's file tree, and git status summary.

**Why:** AI coding agents need ambient workspace awareness. Ink has no built-in `Tree` widget. Textual ships `DirectoryTree` with lazy expansion and keyboard navigation.

**How:**
- `WorkspacePanel` widget: `dock: right; width: 28; display: none` initially.
- Contains:
  1. `FilteredDirectoryTree(DirectoryTree)` — subclass overriding `filter_paths()` to exclude `{".git", ".venv", "__pycache__", "node_modules", ".tox", "dist", ".mypy_cache"}`. `DirectoryTree` does not hide these by default — the override is mandatory.
  2. `Rule` separator.
  3. `Static` (id `"git-status"`) — refreshed on panel open via `@work(thread=True)` subprocess: `git status -b --short` (`-b` includes branch name; `--short` omits the long-form description).
- Toggled by `ctrl+backslash`. Reactive `workspace_panel_visible: bool` on `HermesApp`. Width animation uses CSS `transition: width 0.15s in_out_cubic;` declared in `DEFAULT_CSS`. **Show ordering:** `panel.display = True` first (so the widget is in the layout), then `panel.styles.width = 28` (triggers the transition). **Hide ordering:** `panel.styles.width = 0` to animate, then `self.set_timer(0.16, lambda: setattr(panel, "display", False))` to remove from layout after the transition. This mirrors the overlay opacity pattern — `display: none` suppresses transitions, so display must be managed separately.
- **File selection communication:** `FilteredDirectoryTree` emits Textual's built-in `DirectoryTree.FileSelected` message on `Enter`. `HermesApp.on_directory_tree_file_selected(event)` computes `relative = event.path.relative_to(Path.cwd())` and calls `hermes_input.insert_text(f"@{relative} ")` (`insert_text` is a custom method defined on `HermesInput` at `input_widget.py:403` — not a Textual `Input` built-in; `insert_text_at_cursor()` does not exist).
- `Tab` from within `WorkspacePanel` returns focus to `HermesInput` (handled in `WorkspacePanel.on_key`).

**Implementation files:**
- `hermes_cli/tui/widgets.py` — `WorkspacePanel`; `FilteredDirectoryTree(DirectoryTree)` subclass
- `hermes_cli/tui/app.py` — `workspace_panel_visible` reactive; `ctrl+backslash` binding; `on_directory_tree_file_selected`
- `hermes_cli/tui/hermes.tcss` — `WorkspacePanel` visual styling; `transition: width` rule

**Performance target:** Panel opens (including `git status -b --short` subprocess) < 400 ms total; `FilteredDirectoryTree` initial render < 50 ms for a 500-file directory.

**Success criteria:**
- `ctrl+backslash` toggles panel with animated width transition
- `FilteredDirectoryTree` hides `.git`, `.venv`, `__pycache__`
- Git status line shows branch name + file change counts
- File selection inserts `@relative/path ` into `HermesInput`
- `Tab` returns focus to HermesInput
- 14 new tests

---

### 5.3 Phase 3 — Session Intelligence (Weeks 5–6)

*Goal: Features that make the agent feel persistent, aware, and intelligent across interactions.*

---

#### 5.3.1 Session Persistence and Resume

**What:** Serialize the current session (conversation history, tool output, reasoning) to a JSON file on graceful exit. On startup, offer to resume the most recent session.

**Why:** Ink applications cannot persist TUI state — the React component tree is ephemeral. Our Textual architecture serializes all state as typed dataclasses into a compact JSON representation. Resume restores the full visual conversation history.

**How:**
- `SessionSerializer` module (`hermes_cli/tui/session.py`):
  - `serialize(app: HermesApp) -> dict` — walks `OutputPanel` children, extracts text content, tool metadata (label, duration, collapsed state), reasoning text. Attaches `status_tokens`, `status_model`, `schema_version: int = 1`.
  - `async def deserialize(data: dict, app: HermesApp)` — validates `schema_version`; mounts `MessagePanel` objects via `await app.mount(panel)` (called from an `@work` async coroutine on the event loop — not via `call_from_thread`, which is for cross-thread calls and would be incorrect here).
- **Serialization trigger:** `async def on_unmount(self) -> None` in `HermesApp` (must be `async def` for an `await`-containing handler). Wrapped in:
  ```python
  try:
      await asyncio.wait_for(self._serialize_session(), timeout=2.0)
  except (asyncio.TimeoutError, OSError, Exception) as exc:
      # Best-effort: log and continue. SIGKILL and SIGTERM (without a handler) bypass on_unmount.
      log.warning(f"Session save failed: {exc}")
  ```
- Session files: `~/.hermes/sessions/{YYYY-MM-DD-HH-MM-SS}.json` (max 10 retained — oldest deleted by filename sort before writing new).
- **Resume prompt timing:** Detection and overlay emission must happen from `HermesApp.on_mount()` — NOT from `cli.py:run()` before `app.run()`. The `OverlayLayer` and all child overlay widgets are only in the DOM after `on_mount` completes; calling `query_one(OverlayLayer)` before that raises `NoMatches`. `cli.py` passes the detected session file path to `HermesApp.__init__()` as `resume_path: Path | None`; `on_mount` checks `self.resume_path` and, if set, emits the `ChoiceOverlayState` via `self.set_timer(0.1, self._prompt_resume)` (slight delay allows the first render frame to paint before the overlay appears). `_prompt_resume` sets `self.clarify_state = ChoiceOverlayState(question="Resume last session?", choices=["yes", "no"], ...)` and blocks on `response_queue.get()` inside a `@work(thread=True)` worker.
- Session file includes `schema_version: 1` for forward compatibility; unknown versions are skipped with a warning.

**Implementation files:**
- `hermes_cli/tui/session.py` — new module: `SessionSerializer`, `SessionRecord` dataclass
- `hermes_cli/tui/app.py` — `on_unmount` async hook; `resume_session()` method
- `hermes_cli/cli.py` — startup session detection and resume prompt

**Performance target:** Serialization of a 50-turn session < 500 ms. Deserialization and widget mount < 1 s.

**Success criteria:**
- Clean exit writes session file to `~/.hermes/sessions/`
- Startup detects recent session and shows resume overlay
- Resumed session displays all `MessagePanel`s with correct content
- Tool blocks restored with correct collapsed state
- Oldest sessions pruned at max 10
- `OSError` during write is caught; TUI exits cleanly
- Timeout guard prevents exit stall > 2 s
- 22 new tests

---

#### 5.3.2 Inline Command Palette

**What:** A command palette (`f1`) showing all slash commands, recent files, and context-aware actions, searchable with fuzzy matching, keyboard-navigable, displayed as a centered modal screen.

**Why:** Claude Code has a command palette; it's now table-stakes for power users. We reuse `VirtualCompletionList` + `fuzzy_rank` already implemented for autocomplete.

**Architecture note:** `align: center middle` in Textual aligns a widget's **children**, not the widget itself within its parent. A centered palette requires `ModalScreen` (Textual's built-in modal system) — not an overlay widget.

**How:**
- `CommandPaletteScreen(ModalScreen)`: `App.push_screen(CommandPaletteScreen())` from `f1` binding. Dismissed by `Escape` or item selection (`App.pop_screen()`).
- `CommandPaletteScreen.compose()` yields: `Container(id="palette-box")` containing `Input(id="palette-input")` + `VirtualCompletionList(id="palette-list")`. CSS rules: `CommandPaletteScreen { align: center middle; }` (on the Screen — centers its child `#palette-box` within the full-terminal Screen); `#palette-box { width: 60; height: auto; max-height: 20; }` (note: kebab-case `max-height` in CSS strings). Do not put `align: center middle` on `#palette-box` — that would center `#palette-box`'s own children, not the box within the screen.
- Command sources:
  1. Slash commands from `HermesInput._slash_commands: list[str]` — accessed via `self.query_one(HermesInput)._slash_commands` inside `CommandPaletteScreen`.
  2. Recent files from `HermesInput._path_history: list[str]` — a new field added to `HermesInput` (appended in `_accept_path_candidate()` each time the user accepts a `@path` completion). Last 10 entries shown.
  3. Context actions: `Resume session`, `Clear output`, `Toggle workspace panel`, `Change model`, `Apply skin`.
- Each item typed as `CommandCandidate(name: str, description: str, icon: str, action_fn: Callable)`. Implements the `Candidate` protocol for `VirtualCompletionList` reuse.
- Selection: `action_fn()` is called on the event loop after `App.pop_screen()`. Complex secondary actions (e.g., `Change model`) must first dismiss the `CommandPaletteScreen` (`App.pop_screen()`) and **then** trigger a `ChoiceOverlayState` on the main screen. Do NOT push a `ChoiceOverlayState` while `CommandPaletteScreen` is active — `ChoiceOverlayState` renders into the main `Screen`'s `OverlayLayer`, which is below the `ModalScreen` layer and would be invisible. Sequence: dismiss palette → `self.set_timer(0.05, trigger_choice_overlay)` → overlay appears on main screen.
- `VirtualCompletionList` reused directly.

**Implementation files:**
- `hermes_cli/tui/widgets.py` — `CommandPaletteScreen(ModalScreen)`; `CommandCandidate` dataclass
- `hermes_cli/tui/input_widget.py` — `_path_history: list[str]` field; append in `_accept_path_candidate()`
- `hermes_cli/tui/app.py` — `f1` binding and `action_open_command_palette()`

**Performance target:** Palette screen push < 50 ms; fuzzy filter on 200 commands < 1 ms.

**Success criteria:**
- `f1` opens palette centered on screen (ModalScreen)
- Fuzzy search filters commands in real time
- `Enter` executes selected command
- `Escape` dismisses without action
- 15 new tests

---

#### 5.3.3 Image Display (Terminal Graphics Protocol)

**What:** Display attached images inline via the Kitty terminal graphics protocol (KGP) or Sixel fallback, instead of the `📎 filename` placeholder.

**Why:** Ink cannot write Kitty/Sixel escape sequences — it routes through React's reconciler which treats all output as styled text. This is a hard capability gap: showing inline images in a terminal is impossible in Ink without rewriting the renderer.

**8.x implementation constraint — IMPORTANT:**

Neither `App.write_direct()` nor `Screen.write()` exist in Textual 8.2.3. Writing to `sys.stdout` while Textual is managing the terminal will corrupt Textual's internal screen model (Textual tracks written content and cannot reconcile raw escape sequences injected out-of-band). There is no safe inline image path in 8.x.

**8.x workaround:** Use `App.suspend()` to cede full terminal control to an external image renderer (e.g., `chafa` for Kitty/Sixel output), then resume. This is architecturally consistent with `tte_runner.py`. Images display in a dedicated "image view" mode, not inline within the chat flow.

**9.x path:** Textual 9.x is planned to ship a native `Pixels` widget with a first-class terminal graphics abstraction. The inline image feature is marked **BLOCKED on Textual 9.x** for true inline rendering.

**How (8.x suspend approach):**
- `InlineImageWidget` widget: shows `📎 {filename} ({W}×{H})` in normal chat flow.
- On `Enter`/click: detect terminal protocol support (`$TERM == "xterm-kitty"`, `$TERM_PROGRAM == "iTerm.app"`, or Sixel via `terminfo` DA2 query — run in `@work(thread=True)`).
- If protocol supported: `with self.app.suspend():` (synchronous context manager — `App.suspend()` is decorated with `@contextmanager`, not `@asynccontextmanager`; using `async with` raises `AttributeError: __aenter__`) → spawn `chafa --format=kitty {path}` (or `--format=sixels`) subprocess via `subprocess.run()` → terminal restored on exit. Chafa is an optional system dependency; if absent, show `[dim]chafa not installed — install for image preview[/dim]` in HintBar.
- If neither: HintBar shows `📎 {filename} — image preview not available in this terminal`.
- Image decode + resize for protocol detection runs in `@work(thread=True)`.
- Image cache: `~/.hermes/image_cache/{sha256_hex[:12]}` stores the chafa output string.

**Optional Python dependencies:**
- `Pillow>=10.0,<12` — for dimension detection (not encoding). Add to `[images]` optional extra.
- `libsixel-python>=0.4,<1` — optional; `chafa` is the primary path. Correct version bound: latest available is `0.5.0`.

**Implementation files:**
- `hermes_cli/tui/widgets.py` — `InlineImageWidget`; `_detect_graphics_protocol()` helper
- `hermes_cli/tui/app.py` — no changes (suspend handled inside widget)
- `pyproject.toml` — `[images]` optional extra: `Pillow>=10.0,<12`, `libsixel-python>=0.4,<1`

**Performance target:** Protocol detection < 100 ms; chafa subprocess < 2 s for a 1920×1080 JPEG.

**Success criteria:**
- Kitty/Sixel images display via `App.suspend()` + `chafa` in supported terminals
- Plain-text fallback works everywhere else
- Image dimension cache reduces repeated Pillow reads
- Protocol detection does not block startup (threaded)
- Feature marked BLOCKED for true inline rendering pending Textual 9.x
- 12 new tests (detection, suspend mock, cache, fallback)

---

### 5.4 Phase 4 — Showcase Differentiators (Weeks 7–8)

*Goal: Features that are technically impossible in Ink, suitable for competitive demos.*

---

#### 5.4.1 Animated Code Block Reveal (Typewriter for Code)

**What:** When a Markdown code block finishes rendering, animate the syntax-highlighted content with a left-to-right scan reveal (characters appear in order at configurable speed), using the same `LiveLineWidget` typewriter machinery.

**Why:** Ink cannot animate individual characters within a fenced code block without bypassing React entirely. Our typewriter engine is reusable here with minor adaptation.

**How:**
- `AnimatedCodeBlock` widget: receives final highlighted `Text` object from Pygments. Feeds characters through a drainer modelled on `LiveLineWidget._drain_chars()` at `code_reveal_speed_ms` ms/char (configurable in skin YAML, default `5`).
- Mounts inside `CopyableMarkdownFence` (from §5.1.1) replacing the static code `Label` when opt-in is active.
- Reveal respects ANSI escape boundaries via `_ANSI_SEQ_RE` (re-used from `LiveLineWidget`).
- Any keypress fires `RevealInterrupt` message → immediately writes all remaining chars to RichLog and stops the drainer.
- Opt-in: `typewriter_code_reveal: true` in skin YAML (default: `false`).

**Implementation files:**
- `hermes_cli/tui/widgets.py` — `AnimatedCodeBlock` widget
- `hermes_cli/tui/skin_loader.py` — `code_reveal_speed_ms` semantic key

**Success criteria:**
- Code blocks reveal character-by-character when opt-in enabled
- Any keypress interrupts and shows full block
- Speed configurable via skin YAML
- Reveal respects ANSI boundaries
- 8 new tests

---

#### 5.4.2 Reactive Skin Hot-Reload

**What:** Watch `~/.hermes/skin.yaml` for file changes and apply the new skin without restarting the TUI.

**Why:** Ink applications restart on code change (Babel re-compile). Textual's `get_css_variables()` + `refresh_css()` allows live CSS variable injection with zero widget teardown.

**How:**
- `SkinWatcher` (`@work(thread=True)` in `HermesApp`) polls `~/.hermes/skin.yaml` mtime at 1-second intervals as the baseline. On change: `call_from_thread(app.apply_skin, path)`. **`apply_skin` must be a plain synchronous method** — `App.refresh_css()` is synchronous in Textual 8.x; do not declare `apply_skin` as `async` (passing a coroutine to `call_from_thread` schedules the coroutine object itself, not its execution).
- Optional `watchdog` integration: at the top of `SkinWatcher`, explicitly catch `ImportError`:
  ```python
  try:
      from watchdog.observers import Observer
      from watchdog.events import FileSystemEventHandler
      _USE_WATCHDOG = True
  except ImportError:
      _USE_WATCHDOG = False
  ```
  If `_USE_WATCHDOG` is True, use `Observer` + `FileSystemEventHandler` instead of mtime polling. If the `ImportError` is not caught, the worker dies silently — explicit detection is mandatory.
- `apply_skin` extends to flash `🎨 Skin reloaded` for 1.5 s in HintBar. Parse errors show `⚠ Skin error: {msg}` (does not crash; retains previous skin).
- **Dependency classification:** `watchdog>=3.0,<4` is a **runtime feature** (skin hot-reload), not a dev tool. Add to a new `[features]` optional extra — not `[dev]` (which is for debugpy, pytest, xdist).

**Implementation files:**
- `hermes_cli/tui/app.py` — `SkinWatcher` worker; `on_mount` starts watcher
- `pyproject.toml` — `[features]` optional extra: `watchdog>=3.0,<4`

**Performance target:** Skin reload (file read + parse + CSS inject) < 100 ms.

**Success criteria:**
- Changing `~/.hermes/skin.yaml` updates colours within 2 s
- Parse errors show non-crashing HintBar warning
- `watchdog` used if installed; mtime polling fallback otherwise
- `ImportError` on `watchdog` does not kill the worker
- 8 new tests

---

#### 5.4.3 Model Switchboard

**What:** An in-TUI model switcher (`ctrl+m`) that shows available models via `ChoiceOverlayState` with speed/cost tier indicators and switches the active model mid-session.

**Why:** Ink requires a full restart to switch models. Our overlay system handles arbitrary choice prompts with no widget teardown.

**Architecture note:** `MODEL_REGISTRY` requires coordination with the agent team before touching `agent/`. Until the agent team owns a formal model registry module, inline `_MODEL_REGISTRY` in `hermes_cli/tui/app.py` as a TUI-local constant. Creating `agent/models.py` without agent team coordination crosses a package boundary.

**How:**
- `_MODEL_REGISTRY: list[ModelInfo] = [...]` in `hermes_cli/tui/app.py` (TUI-local until agent team creates `agent/models.py`).
- `ctrl+m` binding creates a `ChoiceOverlayState` with choices = `[f"{'[bold]' if m.id == current else ''}{m.display_name} [{m.tier}][/bold if ...]" for m in _MODEL_REGISTRY]`.
- Selection → `App.pop_screen()` → `action_fn(model_id)` called directly on the event loop (already on event loop post `pop_screen()`). Do NOT use `response_queue` — it is the agent output channel and must not carry UI control signals. Instead: `action_fn` calls `self.app._apply_model_switch(model_id)` directly (synchronous call on event loop, no queue needed).
- No agent restart required.

**Implementation files:**
- `hermes_cli/tui/app.py` — `_MODEL_REGISTRY`; `ctrl+m` binding; `_apply_model_switch()`
- `hermes_cli/cli.py` — reads `tui._active_model_id` before each agent call

**Performance target:** Model switcher opens < 30 ms.

**Success criteria:**
- `ctrl+m` opens model choice overlay
- Current model visually highlighted
- Selection applies to next agent invocation
- StatusBar model name updates immediately
- 10 new tests

---

#### 5.4.4 Glass Morphism Skin (Default Premium Theme)

**What:** Ship a first-party `glass` skin as the default theme for new installs, using semi-transparent backgrounds, frosted-glass widget borders, and a gradient colour palette that exploits terminal true-colour.

**Why:** Ink's styling is CSS-prop driven per-component with no concept of a coordinated theme. Our `SkinLoader` maps semantic keys to all Textual CSS variables simultaneously — a single skin file produces a fully coordinated visual system.

**How:**
- `skins/glass.yaml` in the project root:
  ```yaml
  bg: "#0D1117"
  fg: "#E6EDF3"
  accent: "#58A6FF"
  success: "#3FB950"
  warning: "#D29922"
  error: "#F85149"
  glass-tint: "rgba(88, 166, 255, 0.06)"
  glass-border: "rgba(255, 255, 255, 0.12)"
  glass-edge: "#58A6FF"
  ```
- `hermes.tcss`: completion overlay, command palette screen, and overlay widgets gain `background: $glass-tint; border: tall $glass-border` CSS rules conditional on the glass vars being present.
- `SkinLoader` already passes `glass-tint`, `glass-border`, `glass-edge` through as raw CSS variable overrides.
- First-run detection: if `~/.hermes/skin.yaml` does not exist, copy `skins/glass.yaml` → `~/.hermes/skin.yaml` on first `cli.py:run()`.

**Implementation files:**
- `skins/glass.yaml` — new file
- `hermes_cli/tui/hermes.tcss` — glass-mode border/background rules
- `hermes_cli/cli.py` — first-run skin installation
- `hermes_cli/tui/skin_loader.py` — no changes needed

**Success criteria:**
- `glass.yaml` applies correctly across all widgets
- Completion overlay, command palette show frosted glass border
- First run creates `~/.hermes/skin.yaml` from template
- 6 new tests

---

## 6. Performance Targets (Summary)

| Target | Threshold | Measurement |
|---|---|---|
| Event loop tick latency | < 5 ms (P99) | Sampled via monotonic timestamps around `_consume_output` queue.get() — excludes sleep time |
| Streaming render rate | ≥ 500 tokens/sec to screen | Measured over 1000-token burst test in `test_output_panel.py` |
| Completion overlay open | < 50 ms from keystroke to CSS class | Pilot test: record monotonic before keypress, after `pilot.pause()` with `--visible` class |
| Fuzzy rank (10k candidates) | < 3 ms on event loop | `test_autocomplete_perf.py` benchmark (existing) |
| Markdown render (4k tokens) | < 50 ms total | Test with synthetic 4000-token response buffer |
| Session deserialize (50 turns) | < 1 s to widget mount | Measured from `resume_session()` call to `OutputPanel` child count ≥ 50 |
| Skin hot-reload | < 100 ms | File write → `_skin_vars` populated test |
| Animations | Final state correct at `duration + 16 ms` | `pilot.pause()` + `asyncio.sleep(duration + 0.016)` + CSS property assert |

**Note on animation tests:** Pilot tests can verify the final CSS property value after a declared duration, but cannot measure inter-frame smoothness (60fps guarantee). Inter-frame smoothness is a visual QA concern, not an automated test concern. Do not claim "frame-perfect at 60fps" is testable via pytest.

---

## 7. Testing Strategy

### 7.1 Test organisation

All new tests follow the existing pattern:
- Async test functions with `@pytest.mark.asyncio`
- `app.run_test(size=(80, 24))` pilot fixture
- Serial execution: `pytest -o "addopts=" tests/tui/ -v`
- One test file per widget/feature (matching existing `test_*.py` naming)

**Fix required in `pyproject.toml`:** The project's `addopts = "-n auto"` forces parallel xdist execution which breaks `app.run_test()`. This must be fixed — not just worked around with manual `-o "addopts="` — by changing `pyproject.toml` to:

```toml
[tool.pytest.ini_options]
addopts = "-m 'not integration' -n auto --ignore=tests/tui/"
```

This is part of the Phase 1 review checklist for the first feature shipping.

### 7.2 New test files

| Phase | New Test File | Coverage |
|---|---|---|
| 1.1 | `test_markdown_response.py` | MarkdownResponsePanel render, copy, fallback, queue race condition, `AwaitComplete` usage |
| 1.2 | `test_animations.py` | Overlay fade, tool block collapse, completion transition — final CSS property values |
| 1.3 | `test_status_sparkline.py` | Token history, Braille encoding, StatusBar render, history cap |
| 1.4 | `test_find_bar.py` | FindBar open/close, match highlight, `f3`/`shift+f3` nav, stale token guard |
| 2.1 | `test_diff_panel.py` | Hunk parse, line styling, file path click, malformed diff fallback |
| 2.2 | `test_structured_output.py` | JSON table, CSV table, `[`/`]` pagination, sort, clipboard |
| 2.3 | `test_multiline_input.py` | Mode toggle (`f4`), content preserve, `ctrl+enter` submit, TextArea sizing |
| 2.4 | `test_workspace_panel.py` | Open/close animated, `FilteredDirectoryTree` hides dotfiles, git status, file select message |
| 3.1 | `test_session_persistence.py` | Serialize, deserialize, prune, resume prompt, `OSError` guard, timeout guard |
| 3.2 | `test_command_palette.py` | ModalScreen push/pop, fuzzy filter, action execution |
| 3.3 | `test_inline_image.py` | Protocol detect, suspend mock, cache, fallback |
| 4.1 | `test_animated_code_block.py` | Reveal sequence, interrupt, ANSI boundary |
| 4.2 | `test_skin_hot_reload.py` | Mtime detect, `watchdog` ImportError, apply, parse error, flash |
| 4.3 | `test_model_switchboard.py` | Overlay open, selection, StatusBar update |
| 4.4 | `test_glass_skin.py` | Skin load, glass key passthrough, first-run detection |

### 7.3 Target test count

| Phase | New Tests | Cumulative Total |
|---|---|---|
| Baseline | — | ~355 |
| Phase 1 | ~44 | ~399 |
| Phase 2 | ~61 | ~460 |
| Phase 3 | ~49 | ~509 |
| Phase 4 | ~32 | ~541 |

---

## 8. Implementation Dependencies

### 8.1 New Python dependencies

| Dependency | Phase | Optional Extra | Notes |
|---|---|---|---|
| (none — Textual `Markdown` built-in) | 1.1 | Core | Textual ≥ 1.0 includes `Markdown` widget and `MarkdownFence` |
| `watchdog>=3.0,<4` | 4.2 | `[features]` | File system events; mtime polling fallback if absent. Runtime feature, NOT a dev tool. |
| `libsixel-python>=0.4,<1` | 3.3 | `[images]` | Sixel encoding; `chafa` subprocess is the primary path. Latest PyPI version: `0.5.0`. |
| `Pillow>=10.0,<12` | 3.3 | `[images]` | Image dimension detection for `InlineImageWidget` |

### 8.2 Textual API stability notes

| API | Stability | Risk |
|---|---|---|
| CSS `transition:` declarations + `widget.styles.<prop> = value` | Stable (1.0+) | Low — correct pattern for CSS animations |
| `widget.animate("styles.<prop>", ...)` | NOT supported — dotted paths not resolved by BoundAnimator | **Avoid** |
| `widget.styles.animate(...)` | Does not exist | **Avoid — AttributeError at runtime** |
| Easing name `"in_out_cubic"` | Correct (in `EASING` dict) | Low |
| Easing name `"ease_in_out_cubic"` | Does not exist in `EASING` | **Avoid — KeyError at runtime** |
| `Markdown` widget | Stable (1.0+) | Low |
| `MarkdownFence` subclassing | Stable (1.0+) | Low — `compose()` override is the correct extension point |
| `DirectoryTree` + `filter_paths()` override | Stable (1.0+) | Low |
| `DataTable` widget | Stable (1.0+) | Low |
| `TextArea` widget | Stable (1.0+) | Low — `language=` param for tree-sitter highlighting |
| `ModalScreen` | Stable (1.0+) | Low — correct centering approach for palette-style dialogs |
| `App.write_direct()` / `Screen.write()` | Do NOT exist in 8.x | **Blocking for true inline images** |
| `sys.stdout.write()` during Textual runtime | Corrupts Textual display buffer | **Never use** |
| Opacity animation via CSS `transition:` | Stable (1.0+) | Low — requires widget NOT using `display: none` as hidden state |
| `display: none → block` before opacity transition | Required ordering | Medium — must set `display = True` first so widget is in layout, then mutate opacity/width |
| CSS `transition:` has no `on_complete` callback | By design | Medium — use `set_timer(duration + 0.016, fn)` for post-transition side effects. Never use `call_later(delay, fn)` — `call_later` takes no delay parameter |
| `set_timer(delay, callback)` | Stable (1.0+) | Low — inherited from `MessagePump`; available on `App` and all `Widget` subclasses |
| `call_later(callback, *args)` | Stable (1.0+), no delay | **Do not pass float as first arg** — it is the callback, not a delay |
| `Markdown.update(text)` | Stable (1.0+) | Medium — requires widget to be mounted (in DOM) before calling; calling on unmounted widget raises `NoApp` |
| CSS property names in `DEFAULT_CSS` strings | Kebab-case required | Low — use `max-height` not `max_height` in CSS strings; Python attribute uses `styles.max_height` |

### 8.3 External tool dependencies

| Tool | Used by | Notes |
|---|---|---|
| `git` | WorkspacePanel (`git status -b --short`) | Assumed present; graceful fallback if not in PATH |
| `chafa` | InlineImageWidget (image render via suspend) | Optional system tool; fallback to text placeholder |
| `$EDITOR` | DiffPanel file open | Standard POSIX; fallback to `vi` if unset |
| Pygments | MarkdownResponsePanel | Bundled with Rich — already in deps |

---

## 9. Non-Goals

- **Full async agent loop.** The agent continues to run in `threading.Thread`. This spec does not convert it.
- **Windows support for inline images.** Windows Terminal does not support Kitty protocol as of 2026-04-11; skip.
- **WebSocket / remote TUI.** Textual Web (`textual-web`) is out-of-scope.
- **Plugin / extension system.** The widget architecture supports extensions via subclassing; a formal plugin API is deferred.
- **Cursor / Copilot parity checklist.** The roadmap targets demonstrable premium quality, not feature-by-feature parity with specific products.
- **True inline images in Textual 8.x.** Blocked on `Pixels` widget (Textual 9.x). The `App.suspend()` workaround provides image viewing but not inline chat-flow embedding.

---

## 10. Review Checklist

Prior to marking any phase "Done":

- [ ] All new test files pass with `pytest -o "addopts=" tests/tui/ -v`
- [ ] No regressions in existing tests (full suite green: `pytest -o "addopts=" tests/ -v`)
- [ ] **`pyproject.toml` `addopts` updated** to `--ignore=tests/tui/` (required once, Phase 1)
- [ ] New widgets follow the Adding a New Widget Checklist from `tui-development` skill
- [ ] All thread-unsafe paths wrapped in `call_from_thread`
- [ ] All new reactives use factory form for mutable defaults
- [ ] CSS structural properties in `DEFAULT_CSS`, visual in `hermes.tcss`
- [ ] No `widget.styles.animate()` calls — use CSS `transition:` declarations instead
- [ ] No `sys.stdout.write()` calls during Textual runtime
- [ ] HintBar/StatusBar updated with keybinding hint for any new keyboard action
- [ ] No new keybindings conflicting with `Input.BINDINGS`, `TextArea.BINDINGS`, or Textual defaults (`ctrl+q`, `ctrl+c`). Known unsafe ctrl-keys: `ctrl+e` (cursor_line_end), `ctrl+f` (delete_right_word), `ctrl+j` (newline alias), `ctrl+k` (delete_to_end_of_line), `ctrl+p` (cursor_up/history prev). F-keys are safe.
- [ ] SKILL.md (`tui-development`) updated with new widget, test file, and any new Textual gotchas discovered
- [ ] Memory index updated if any new load-bearing project facts
- [ ] Spec marked `Status: Implemented (YYYY-MM-DD)` on completion

---

*Spec version: 7.0 — 2026-04-11 (revised: 29 + 12 + 10 + 6 + 2 + 1 issues addressed; total: 60)*
