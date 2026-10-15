# TUI ResponseFlow Specification
## Hermes TUI — Streaming Markdown Rendering in the Output Pane

**Status:** Draft 2026-04-12 (rev 5)
**Scope:** Markdown processing for response text in TUI mode.  
**Estimated effort:** 2–3 sessions.

---

## 0. Problem Statement

In PT (plain terminal) mode, every response line passes through `agent/rich_output.py`:
- `apply_inline_markdown()` — bold, italic, inline code, strikethrough
- `apply_block_line()` — headings, blockquotes, lists, horizontal rules
- `StreamingBlockBuffer` — setext headings, table accumulation, blockquote continuation, code fence state
- `StreamingCodeBlockHighlighter` — fenced code blocks with Pygments syntax highlighting

In TUI mode, `LiveLineWidget._commit_lines()` writes raw text directly to `CopyableRichLog` via `Text.from_ansi(committed)`. No markdown processing happens. Users see plain prose with no formatting.

This is the last major functional gap from PT parity.

**Note on PT mode code block behavior:** `StreamingCodeBlockHighlighter` in PT mode buffers every code line and emits nothing until the closing fence arrives. The block appears all at once, after a wait proportional to its length. TUI mode does better — see §4.

---

## 1. Design Philosophy

**Streaming first, no suppression.** Text arrives chunk-by-chunk from the model. Every line that can be shown MUST appear promptly. For prose: committed to `CopyableRichLog` immediately. For code blocks: streamed into a `StreamingCodeBlock` widget line by line as they arrive. Nothing is held back from the user.

**Line-gated, not character-gated.** Markdown structure is defined at line boundaries (headers at BOL, code fences are complete lines, blockquotes start with `>`). We process **one complete line at a time**, committing each line when `\n` lands.

**Code blocks: stream-then-finalize.** Fenced code blocks are rendered live as lines arrive (per-line Pygments pass), then fully re-highlighted when the fence closes. This beats PT mode (which shows nothing during streaming) and avoids the "flash of unhighlighted content" that a pure-deferred approach produces. See §4 for the mechanism.

**Reuse existing machinery.** `rich_output.py` already has `StreamingBlockBuffer` (with `flush()` method), `apply_inline_markdown()`, `apply_block_line()`, and `_MD_HR_RE`. The TUI renderer wraps these rather than reimplementing. New code is a thin integration layer.

---

## 2. Architecture

### 2.1 Actual `MessagePanel` Structure

`MessagePanel` currently composes three fixed children:

```
MessagePanel (Widget)
├── TitledRule          (response header rule — hidden until first content)
├── ReasoningPanel      (display:none → .visible during reasoning)
└── CopyableBlock       (wraps CopyableRichLog; hover copy button)
    └── CopyableRichLog (prose: headings, bullets, blockquotes, inline-md)
```

`StreamingCodeBlock` widgets are mounted **dynamically** into `MessagePanel` by `ResponseFlowEngine` when a code fence opens, appended after `CopyableBlock`. There is no static placeholder for them.

`ThinkingWidget` and `LiveLineWidget` are children of **`OutputPanel`**, not `MessagePanel`. `OutputPanel.compose()` yields:

```
OutputPanel
├── [MessagePanel]* (per-turn, mounted before ToolPendingLine)
├── ToolPendingLine  (id="tool-pending")
├── ThinkingWidget   (id="thinking")
└── LiveLineWidget   (id="live-line")
```

`MessagePanel.response_log` is the correct accessor for the prose `CopyableRichLog` — it returns `self._response_block.log`.

### 2.2 Component Map After ResponseFlow

The engine maintains a **current prose section** — a `CopyableBlock` that receives all prose writes. Each time a code fence opens, the engine mounts a new `CopyableBlock` immediately after the `StreamingCodeBlock`, then switches `_prose_log` to point to the new block. This keeps prose and code interleaved correctly in DOM order.

```
MessagePanel (one per assistant turn)
├── TitledRule
├── ReasoningPanel
├── CopyableBlock #1          (initial prose — before first fence)
│   └── CopyableRichLog
├── StreamingCodeBlock #1     (mounted dynamically on first fence open)
│   ├── CodeBlockHeader
│   └── CopyableRichLog
├── CopyableBlock #2          (mounted by engine immediately after SCB #1)
│   └── CopyableRichLog       (prose between fence 1 and fence 2)
├── StreamingCodeBlock #2
│   ├── CodeBlockHeader
│   └── CopyableRichLog
├── CopyableBlock #3          (prose after last fence)
│   └── CopyableRichLog
└── ...
```

**Empty prose sections** (no text between consecutive fences, or no text after the last fence) produce a `CopyableBlock` with an empty `CopyableRichLog`. `height: auto` on an empty block → zero height → invisible. No visual artefact.

`MessagePanel._response_block` (the initial `CopyableBlock`) is still the first prose section. `response_log` remains a valid accessor for it. All sections are tracked in `_prose_blocks: list[CopyableBlock]`.

### 2.3 `ResponseFlowEngine`

New class in `hermes_cli/tui/response_flow.py`.

```python
class ResponseFlowEngine:
    """Stateful per-turn markdown processor for TUI streaming output.

    One instance per MessagePanel (per assistant turn).  Created in
    MessagePanel.on_mount() so self.app is available.

    Receives complete lines from LiveLineWidget._commit_lines(); routes
    prose to the panel's CopyableRichLog and code to StreamingCodeBlock widgets.

    Wraps agent.rich_output.StreamingBlockBuffer for block-level state.
    Wraps apply_inline_markdown() and apply_block_line() for line-level prose.
    """

    def __init__(self, *, panel: "MessagePanel") -> None:
        self._panel = panel
        self._prose_log: CopyableRichLog = panel.response_log  # updated on each fence open
        self._skin_vars: dict[str, str] = panel.app.get_css_variables()
        self._pygments_theme: str = self._skin_vars.get("preview-syntax-theme", "monokai")
        self._block_buf = StreamingBlockBuffer()
        self._state: Literal["NORMAL", "IN_CODE"] = "NORMAL"
        self._fence_char: str = "`"
        self._fence_depth: int = 3
        self._active_block: "StreamingCodeBlock | None" = None
        self._prose_section_counter: int = 0   # for unique CopyableBlock IDs

    def process_line(self, raw: str) -> None: ...
    def flush(self) -> None: ...
    def refresh_skin(self, css_vars: dict[str, str]) -> None: ...
```

**Lazy init:** Engine is created in `MessagePanel.on_mount()` (not `__init__`), so `self.app` is always available:

```python
# In MessagePanel:
def on_mount(self) -> None:
    from hermes_cli.tui.response_flow import MARKDOWN_ENABLED, ResponseFlowEngine
    self._response_engine: ResponseFlowEngine | None = (
        ResponseFlowEngine(panel=self) if MARKDOWN_ENABLED else None
    )
```

### 2.4 Integration Point — `_commit_lines()`

`LiveLineWidget._commit_lines()` at `widgets.py:446`. The loop body changes from a direct write to an engine-routed write:

```python
# Context: panel, msg, rl already established above the loop
for committed in lines[:-1]:
    engine = getattr(msg, "_response_engine", None)
    if engine is not None:
        engine.process_line(committed)   # engine routes to prose log or code block
    else:
        plain = _strip_ansi(committed)
        if isinstance(rl, CopyableRichLog):
            rl.write_with_source(Text.from_ansi(committed), plain)
        else:
            rl.write(Text.from_ansi(committed))
```

### 2.5 Flush on Turn End — `flush_live()`

`OutputPanel.flush_live()` at `widgets.py:791`. Two changes, applied in order:

**Change 1** — Route the partial final buffer through the engine (not directly to `rl`). Replaces the existing `if live._buf:` block:

```python
if live._buf:
    msg = self.current_message   # already established above
    rl = msg.response_log
    engine = getattr(msg, "_response_engine", None)
    if engine is not None:
        engine.process_line(live._buf)
    else:
        plain = _strip_ansi(live._buf)
        if isinstance(rl, CopyableRichLog):
            rl.write_with_source(Text.from_ansi(live._buf), plain)
        else:
            rl.write(Text.from_ansi(live._buf))
    if rl._deferred_renders:
        self.call_after_refresh(msg.refresh, layout=True)
    live._buf = ""
```

**Change 2** — After Change 1, close any open code block. `msg` here is re-acquired independently (Change 1's `msg` is scoped inside the `if live._buf:` block):

```python
# Change 2: placed after the if live._buf: block and live._buf = "" assignment
msg2 = self.current_message
if msg2 is not None:
    engine = getattr(msg2, "_response_engine", None)
    if engine is not None:
        engine.flush()   # closes open StreamingCodeBlock if mid-fence; flushes StreamingBlockBuffer
```

**Execution order in `flush_live()`:**
1. `ThinkingWidget.deactivate()` (existing)
2. `live.flush()` (drain typewriter char queue) (existing)
3. Change 1: route `live._buf` through engine or direct write (inside `if live._buf:`)
4. Change 2: `engine.flush()` — called unconditionally after Change 1 (re-acquires `msg`)

---

## 3. Prose Rendering (non-code-block lines)

Prose lines go through the existing PT-mode pipeline:

```
committed line
  → StreamingBlockBuffer.process_line()   (setext lookahead, table accumulation, BQ continuation)
  → [HR intercept]                        (emit rich.rule.Rule instead of ANSI string)
  → apply_block_line()                    (headings, bullets, blockquotes)
  → apply_inline_markdown()               (bold, italic, inline code, strikethrough)
  → Text.from_ansi(result)
  → CopyableRichLog.write_with_source(styled, plain)
```

`StreamingBlockBuffer.process_line()` may return `None` (still accumulating — setext underline, table row). When `None`, no write; wait for next line.

**`StreamingBlockBuffer` fence tracking:** `StreamingBlockBuffer._handle_line()` internally tracks `_fence_depth` to match its own fence-detection logic. Since the engine intercepts fence lines before they reach `StreamingBlockBuffer.process_line()`, the buffer's `_fence_depth` stays 0 throughout — this is correct and expected. The engine's `_state` is the authoritative fence tracker.

### 3.1 Horizontal Rules — emit Rich `Rule` renderable

When a standalone `---` / `***` / `___` line arrives, the engine emits a `rich.rule.Rule` renderable to the prose log rather than an ANSI string. The HR check fires AFTER `StreamingBlockBuffer` (which handles setext disambiguation) and BEFORE `apply_block_line()` (which would render `─` ANSI chars).

```python
from rich.rule import Rule as RichRule   # Rich renderable — NOT textual.widgets.Rule

# Use the same regex as apply_block_line() in rich_output.py:
_HR_RE = re.compile(r"^(-{3,}|\*{3,}|_{3,})$")

def _is_horizontal_rule(line: str) -> bool:
    return bool(_HR_RE.match(line.strip()))
```

In `process_line()`:
```python
if _is_horizontal_rule(block_result):
    self._prose_log.write(RichRule(style="dim"))
    self._prose_log._plain_lines.append("---")   # plain copy source
    return
```

**Critical:** `RichLog.write()` accepts Rich renderables. `rich.rule.Rule` IS a Rich renderable. `textual.widgets.Rule` is a Textual Widget — passing it to `RichLog.write()` silently fails or produces garbage output. Always `from rich.rule import Rule`.

**Why not `apply_block_line()` result?** `apply_block_line()` renders `---` as `─ * cols` ANSI chars via `shutil.get_terminal_size()` — a fixed-width string at render time. A `rich.rule.Rule` renderable is resize-responsive and matches the hermes visual design system (no box-drawing borders; rule chars instead). This is a deliberate TUI improvement over PT mode.

### 3.2 Supported Elements

| Priority | Element | PT source | TUI rendering |
|---|---|---|---|
| **P0** | Inline: bold, italic, inline code, strikethrough | `apply_inline_markdown()` | Same ANSI → `Text.from_ansi()` |
| **P0** | Fenced code blocks | `StreamingCodeBlockHighlighter` | `StreamingCodeBlock` widget (§4) |
| **P0** | Block headings (`#`, `##`, `###`) | `apply_block_line()` | Same ANSI → `Text.from_ansi()` |
| **P0** | Bullet lists (`-`, `*`, `+`) | `apply_block_line()` | Same ANSI → `Text.from_ansi()` |
| **P0** | Blockquotes (`>`) | `StreamingBlockBuffer` | Same ANSI → `Text.from_ansi()` |
| **P0** | Horizontal rules (`---`, `***`) | `apply_block_line()` | `rich.rule.Rule` renderable |
| **P1** | Numbered lists (`1.`, `2.`) | `apply_block_line()` | Same ANSI → `Text.from_ansi()` |
| **P1** | Setext headings (text + `===`/`---`) | `StreamingBlockBuffer` | Same ANSI → `Text.from_ansi()` |
| **P1** | Tables | `StreamingBlockBuffer` | Same ANSI → `Text.from_ansi()` |
| **P2** | Links `[text](url)` | `apply_inline_markdown()` | Passes through (renders text+url) |

---

## 4. Code Block Rendering — `StreamingCodeBlock`

This is the key departure from PT mode. PT mode shows nothing while buffering; TUI shows every line as it arrives, then finalizes to full highlighting.

### 4.1 `StreamingCodeBlock` Widget

New widget in `hermes_cli/tui/widgets.py` (same file as all other widgets; `response_flow.py` contains engine logic only).

```
StreamingCodeBlock (Widget, can_focus=True)
├── CodeBlockHeader (Static)  — "python  14 lines" / spinner / collapse affordance
└── CopyableRichLog           — code content (markup=False)
```

**State field:**
```python
_state: Literal["STREAMING", "COMPLETE", "FLUSHED"] = "STREAMING"
```

**`DEFAULT_CSS`:**
```tcss
StreamingCodeBlock {
    height: auto;
    border-left: vkey $primary 30%;
    margin-left: 2;
    margin-top: 1;
    margin-bottom: 1;
}
StreamingCodeBlock.--complete CodeBlockHeader {
    color: $text-muted;
}
StreamingCodeBlock.--collapsed > CopyableRichLog {
    display: none;
}
```

### 4.2 Streaming Phase — Per-Line Highlighting

As each code line arrives, it is written to the `CopyableRichLog` using a per-line Pygments pass:

```python
def append_line(self, line: str) -> None:
    """Called by ResponseFlowEngine for each code line during streaming."""
    self._code_lines.append(line)
    highlighted = self._highlight_line(line, self._lang)
    self._log.write_with_source(Text.from_ansi(highlighted), line)
    self._update_header_count()
```

`_highlight_line(line, lang)`:
```python
def _highlight_line(self, line: str, lang: str) -> str:
    """Pygments single-line highlight — loses multi-line string context
    but gives correct token highlighting for 90%+ of code."""
    try:
        from pygments import highlight
        from pygments.lexers import get_lexer_by_name, TextLexer
        from pygments.formatters import TerminalTrueColorFormatter
        try:
            lexer = get_lexer_by_name(lang, stripall=False) if lang else TextLexer()
        except Exception:
            lexer = TextLexer()   # unknown language name → plain text
        return highlight(line, lexer, TerminalTrueColorFormatter(style=self._pygments_theme)).rstrip("\n")
    except Exception:
        return line  # safe fallback — plain text
```

**`TerminalTrueColorFormatter`** is used (not `Terminal256Formatter`) because:
- Hermes targets modern terminals that support 24-bit color (`COLORTERM=truecolor`)
- `Text.from_ansi()` in Rich handles both 256-color and truecolor ANSI correctly
- Truecolor gives visually richer output than 256-color quantization

If the terminal doesn't support truecolor, Rich's `Text.from_ansi()` / `Console` will gracefully downgrade on output. The choice is safe.

**Theme:** `self._pygments_theme` is set from `skin_vars.get("preview-syntax-theme", "monokai")` at construction (in `ResponseFlowEngine.__init__`, passed to `StreamingCodeBlock` at `_open_code_block` time). Per-line streaming and finalization both use this same value. If skin changes mid-stream, the streamed lines and the final `Syntax` block use the theme active at construction — acceptable for v1.

**Line count badge in header:** Updated on each `append_line()`. Header format while streaming:
```
  python   14 lines  ···
```

### 4.3 Finalization on Fence Close — Full `rich.Syntax` Re-render

When `ResponseFlowEngine.process_line()` detects the closing fence, it calls `block.complete()`. To avoid a visible flash (log cleared briefly before new content renders), the clear+write is deferred to a single repaint frame via `call_after_refresh`:

```python
def complete(self, skin_vars: dict[str, str]) -> None:
    """Fence closed — replace per-line content with full rich.Syntax block."""
    if self._state != "STREAMING":
        return
    self._state = "COMPLETE"
    self.add_class("--complete")
    self._update_header_done()   # remove spinner, show final count
    # Defer clear+write to a single repaint — prevents flash of empty log
    self.call_after_refresh(self._finalize_syntax, dict(skin_vars))

def _finalize_syntax(self, skin_vars: dict[str, str]) -> None:
    from rich.syntax import Syntax
    code = "\n".join(self._code_lines)
    lang = self._lang or _detect_lang(code)   # see §4.3 note on lang detection
    syntax = Syntax(
        code,
        lexer=lang,
        theme=skin_vars.get("preview-syntax-theme", "monokai"),
        line_numbers=True,
        word_wrap=False,
        indent_guides=False,
        background_color=skin_vars.get("app-bg", "#1e1e1e"),
    )
    self._log.clear()
    # write_with_source type annotation says Text, but Syntax is accepted at runtime
    # (CopyableRichLog.write_with_source calls self.write(styled) which accepts any Rich renderable)
    self._log.write_with_source(syntax, code)   # type: ignore[arg-type]
```

**Language detection for unlabeled fences:**
```python
def _detect_lang(code: str) -> str:
    """Best-effort language detection for fences with no language specifier."""
    try:
        from pygments.lexers import guess_lexer
        lexer = guess_lexer(code)
        return lexer.aliases[0] if lexer.aliases else "text"
    except Exception:
        return "text"
```

**Why `dict(skin_vars)` copy in `call_after_refresh`:** `skin_vars` is `self._skin_vars` (a mutable dict). Between `complete()` and the deferred `_finalize_syntax()` call, `refresh_skin()` may update `self._skin_vars`. The `dict(skin_vars)` copy snapshots the theme at fence-close time, ensuring the finalized `Syntax` block uses the theme visible during streaming — not a theme applied a frame later.

**Why `call_after_refresh`:** Textual may schedule a repaint between `clear()` and `write()` if they're called synchronously in different event-loop continuations. Deferring via `call_after_refresh` ensures both operations execute before the next paint cycle — the log is never visibly empty for even one frame.

### 4.4 Collapse Affordance

`CodeBlockHeader` is a `Static` with `on_click()`. Click toggles `--collapsed` on the parent `StreamingCodeBlock`. Collapse is only available in `COMPLETE` state — checked via `_state` on the parent:

```python
class CodeBlockHeader(Static):
    def on_click(self) -> None:
        block = self.parent
        if not isinstance(block, StreamingCodeBlock):
            return
        if block._state != "COMPLETE":
            return   # no collapse during streaming or after incomplete flush
        block.toggle_class("--collapsed")
```

Header rendering (COMPLETE state):
```
  python   23 lines  [▼]
```
Header rendering (STREAMING state):
```
  python   14 lines  ···
```
Header rendering (FLUSHED state):
```
  python   14 lines  (incomplete)
```

### 4.5 Partial Fence on `flush()`

If `flush()` is called while a `StreamingCodeBlock` is open (turn interrupted, model stopped mid-block):

```python
def flush(self) -> None:
    """Turn ended before fence closed. Commit as plain text; no re-render."""
    if self._state != "STREAMING":
        return
    self._state = "FLUSHED"
    self.add_class("--flushed")
    self._update_header_flushed()   # removes spinner, adds "(incomplete)"
```

Plain text content is already visible (written per-line during streaming). No `clear()`, no `Syntax`. No content lost.

### 4.6 Mounting Into `MessagePanel` — Multi-Section Prose

When a fence opens, the engine mounts the `StreamingCodeBlock` and then immediately mounts a **new `CopyableBlock`** for the next prose section. The new block is appended after the code block, so post-code prose renders below it:

```python
def _open_code_block(self, lang: str) -> "StreamingCodeBlock":
    # 1. Mount the code block (appended as last child of MessagePanel)
    block = StreamingCodeBlock(lang=lang, pygments_theme=self._pygments_theme)
    self._panel.mount(block)
    self._active_block = block

    # 2. Mount the next prose section immediately after the code block
    self._prose_section_counter += 1
    new_prose = CopyableBlock(
        id=f"prose-{self._panel._msg_id}-{self._prose_section_counter}",
        _log_id=f"prose-log-{self._panel._msg_id}-{self._prose_section_counter}",
    )
    self._panel.mount(new_prose)              # appended after the code block
    self._panel._prose_blocks.append(new_prose)
    self._prose_log = new_prose.log           # future prose writes go here

    return block
```

**DOM order is preserved:** `mount()` without `before=` appends, so the sequence is always: `[prev prose block] → [code block] → [new prose block]`. Post-code prose writes go to `_prose_log` (the new block) and appear visually after the code block.

---

## 5. `ResponseFlowEngine` — Detailed `process_line`

### 5.1 Fence Regexes

```python
import re

# Matches opening fence: ```lang or ~~~lang (3+ backticks or tildes)
# Group 1: fence chars (backticks or tildes, length = fence depth)
# Group 2: language specifier (may be empty string)
_FENCE_OPEN_RE = re.compile(r"^(`{3,}|~{3,})(\S*)\s*$")

# Matches closing fence — char type and depth checked in process_line
# Group 1: fence chars
_FENCE_CLOSE_RE = re.compile(r"^(`{3,}|~{3,})\s*$")
```

These are module-level constants in `response_flow.py`.

### 5.2 `process_line` Logic

```python
def process_line(self, raw: str) -> None:
    # Phase 1: Code block boundary detection (bypass StreamingBlockBuffer entirely)
    if self._state == "NORMAL":
        stripped = raw.strip()
        m = _FENCE_OPEN_RE.match(stripped)
        if m:
            lang = m.group(2).strip() if m.group(2) else ""
            fence_char = m.group(1)[0]          # '`' or '~'
            fence_depth = len(m.group(1))        # minimum closing fence length
            # Flush pending setext/table state BEFORE changing state (state-safe)
            self._flush_block_buf()
            # Change state and record fence params only after pending prose is emitted
            self._state = "IN_CODE"
            self._fence_char = fence_char
            self._fence_depth = fence_depth
            self._active_block = self._open_code_block(lang)
            return  # fence open line itself not written to any log

    if self._state == "IN_CODE":
        stripped = raw.strip()
        close_m = _FENCE_CLOSE_RE.match(stripped)
        if (
            close_m
            and close_m.group(1)[0] == self._fence_char   # same fence char type
            and len(close_m.group(1)) >= self._fence_depth  # same or greater depth
        ):
            self._active_block.complete(self._skin_vars)
            self._active_block = None
            self._state = "NORMAL"
            return  # fence close line itself not written to any log
        self._active_block.append_line(raw)
        return  # code lines go to StreamingCodeBlock, not prose log

    # Phase 2: Prose — through StreamingBlockBuffer (setext, tables, BQ continuation)
    block_result = self._block_buf.process_line(raw)
    if block_result is None:
        return  # buffered (table row or setext lookahead pending)

    # Phase 3: Horizontal rule intercept — emit Rich Rule renderable instead of ANSI string
    if _is_horizontal_rule(block_result):
        self._emit_rule()
        return

    # Phase 4: Block + inline rendering via existing PT-mode pipeline
    block_ansi = apply_block_line(block_result)
    inline_ansi = apply_inline_markdown(block_ansi)

    # Phase 5: Write to prose log
    plain = _strip_ansi(inline_ansi)
    self._prose_log.write_with_source(Text.from_ansi(inline_ansi), plain)
```

### 5.3 `_emit_rule()` Helper

Extracted from §3.1 into a named method for use in both `process_line()` and `_flush_block_buf()`:

```python
def _emit_rule(self) -> None:
    """Emit a resize-responsive horizontal rule to the prose log."""
    from rich.rule import Rule as RichRule
    self._prose_log.write(RichRule(style="dim"))
    self._prose_log._plain_lines.append("---")   # plain copy source
```

### 5.4 Flushing Pending `StreamingBlockBuffer` State

`StreamingBlockBuffer` has a `flush()` method that emits any pending setext, table, or buffered lines. Call it when entering code block mode and at turn end:

```python
def _flush_block_buf(self) -> None:
    """Emit any pending StreamingBlockBuffer state to the prose log."""
    result = self._block_buf.flush()
    if result:
        # result may be multi-line (e.g. rendered table) — split and emit each
        for line in result.splitlines():
            if _is_horizontal_rule(line):
                self._emit_rule()
            else:
                block_ansi = apply_block_line(line)
                inline_ansi = apply_inline_markdown(block_ansi)
                plain = _strip_ansi(inline_ansi)
                self._prose_log.write_with_source(Text.from_ansi(inline_ansi), plain)
```

### 5.5 `flush()` — Turn End

Called by `OutputPanel.flush_live()` when the agent turn ends (after routing `live._buf`):

```python
def flush(self) -> None:
    """Turn ended — close any open code block; flush StreamingBlockBuffer pending state."""
    if self._active_block is not None and self._state == "IN_CODE":
        self._active_block.flush()   # marks FLUSHED, stops spinner
        self._active_block = None
        self._state = "NORMAL"
    # Flush any prose pending in StreamingBlockBuffer (setext, tables)
    self._flush_block_buf()
```

---

## 6. File Map

```
hermes_cli/tui/
├── response_flow.py          NEW
│   ├── MARKDOWN_ENABLED      module-level bool (HERMES_MARKDOWN env var)
│   ├── _FENCE_OPEN_RE        module-level regex
│   ├── _FENCE_CLOSE_RE       module-level regex
│   ├── _HR_RE                module-level regex (same pattern as rich_output._MD_HR_RE)
│   ├── _is_horizontal_rule() module-level helper
│   ├── _detect_lang()        module-level helper
│   └── ResponseFlowEngine    class
│       ├── __init__()
│       ├── process_line()       (§5.2)
│       ├── flush()              (§5.5)
│       ├── _emit_rule()         (§5.3)
│       ├── _flush_block_buf()   (§5.4)
│       ├── _open_code_block()   (§4.6)
│       └── refresh_skin()       (§8)
└── widgets.py
    ├── StreamingCodeBlock    NEW widget class
    │   ├── _state            Literal["STREAMING","COMPLETE","FLUSHED"]
    │   ├── _code_lines       list[str]
    │   ├── _lang             str
    │   ├── _pygments_theme   str
    │   ├── _log              CopyableRichLog (child)
    │   ├── _header           CodeBlockHeader (child)
    │   ├── append_line()
    │   ├── complete()
    │   ├── flush()
    │   ├── _finalize_syntax()
    │   ├── _highlight_line()
    │   ├── _update_header_count()
    │   ├── _update_header_done()
    │   └── _update_header_flushed()
    └── CodeBlockHeader       NEW Static subclass (collapse click handler)

Modifications to widgets.py:
  MessagePanel.__init__()     add: self._prose_blocks: list[CopyableBlock] = [self._response_block]
  MessagePanel.on_mount()     create _response_engine (lazy init)
  MessagePanel               add two new methods (see below)
  LiveLineWidget._commit_lines()  route loop body through engine (§2.4)
  OutputPanel.flush_live()    two changes: route partial buf + engine.flush() (§2.5)

New methods on MessagePanel:
  all_prose_text() -> str
    """Plain text from all prose sections — for copy-all and history search."""
    parts = []
    for block in self._prose_blocks:
        text = block.log.copy_content()
        if text:
            parts.append(text)
    return "\n".join(parts)

  first_response_line() -> str
    """First non-empty display line from any prose section — for history search preview."""
    for block in self._prose_blocks:
        for line in block.log._plain_lines:
            if line.strip():
                return line
    return ""

Updated call sites (3 places, no new files):
  app.py:1539   panel.response_log.copy_content()          → panel.all_prose_text()
  app.py:2592   "\n".join(p.response_log._plain_lines)     → p.all_prose_text()
  app.py:2593   next((ln for ln in p.response_log._plain_lines if ln.strip()), "")
                → p.first_response_line()
```

`agent/rich_output.py` — imported as-is, no modifications.

---

## 7. Configuration

`HERMES_MARKDOWN=0` — disable ResponseFlow entirely, revert to raw text. Checked once at module import:

```python
# response_flow.py
import os
MARKDOWN_ENABLED: bool = os.environ.get("HERMES_MARKDOWN", "1").strip() not in ("0", "false", "no")
```

`MessagePanel.on_mount()` (lazy init, `self.app` is guaranteed available):
```python
def on_mount(self) -> None:
    from hermes_cli.tui.response_flow import MARKDOWN_ENABLED, ResponseFlowEngine
    self._response_engine: ResponseFlowEngine | None = (
        ResponseFlowEngine(panel=self) if MARKDOWN_ENABLED else None
    )
```

**Why `on_mount` not `__init__`:** `ResponseFlowEngine.__init__` calls `panel.app.get_css_variables()`. `panel.app` raises `NoApp` if called before the widget is mounted. `on_mount` is the first lifecycle point where `self.app` is guaranteed.

---

## 8. Skin / Theme Integration

`ResponseFlowEngine.__init__()` calls `panel.app.get_css_variables()` once and caches as `_skin_vars`. Two values are consumed:
- `preview-syntax-theme`: Pygments theme name for code blocks (default: `"monokai"`)
- `app-bg`: Syntax block background color (default: `"#1e1e1e"`)

`refresh_skin(css_vars)` — called from `HermesApp.apply_skin()` after hot-reload:
```python
# In HermesApp.apply_skin():
for msg in self.query(MessagePanel):
    if msg._response_engine is not None:
        msg._response_engine.refresh_skin(self.get_css_variables())
```

`refresh_skin` updates `self._skin_vars` and `self._pygments_theme`. Effect on existing blocks: none — completed and streaming blocks keep their construction-time theme. Effect on new blocks: next `_open_code_block()` uses the updated `_pygments_theme`. Acceptable for v1.

---

## 9. Copy Behavior

**Prose lines:** `plain = _strip_ansi(inline_ansi)`. Inline markdown markers (`**`, `*`) are consumed by `apply_inline_markdown()` — plain text has no markers, no ANSI. Correct.

**Code block:** `_code_lines` holds the raw un-highlighted source lines. After finalization, `_finalize_syntax()` calls:
```python
self._log.write_with_source(syntax, code)   # code = "\n".join(self._code_lines)
```
`write_with_source` stores `code` in `_plain_lines`. Copy gives the exact source code — no Pygments ANSI, no line numbers.

**Copy-all for a turn:** With multi-section prose, `response_log` only covers the first prose section. Use `panel.all_prose_text()` to collect from all `_prose_blocks`. This concatenates the plain text from every `CopyableBlock.log` in source order, separated by `\n`. The three call sites that previously used `response_log._plain_lines` directly are updated to use this method (see §6).

**`write_with_source` type note:** The signature is `write_with_source(styled: Text, plain: str)`. Passing `rich.Syntax` as `styled` violates the type annotation but works at runtime because `CopyableRichLog.write_with_source()` delegates to `self.write(styled)`, which calls `RichLog.write()` — a method that accepts any Rich renderable. The `# type: ignore[arg-type]` comment is intentional.

---

## 10. `StreamingCodeBlock` vs `StreamingToolBlock` Comparison

| Aspect | `StreamingToolBlock` | `StreamingCodeBlock` |
|---|---|---|
| Trigger | `app.open_streaming_tool_block()` | `ResponseFlowEngine` fence detection |
| Lines arrive from | tool execution thread | model streaming via `_commit_lines()` |
| Per-line rendering | ANSI passthrough | per-line Pygments `TerminalTrueColorFormatter` |
| Finalization | `close_streaming_tool_block()` | fence close → `complete()` → `call_after_refresh(_finalize_syntax)` |
| Final render | last ANSI lines + duration | `rich.Syntax` (full block, `call_after_refresh`) |
| Scroll lock | ToolTail badge | none — code blocks have fixed, finite content |
| Collapse | yes (COLLAPSE_THRESHOLD = 3 lines) | yes (COMPLETE state only, via `CodeBlockHeader.on_click` → `_state` check) |
| Copy | `_plain_lines` source | `_code_lines` joined, stored in `_plain_lines` via `write_with_source` |
| Mount location | `OutputPanel` (before `tool_pending`) | `MessagePanel` (appended, no anchor) |
| State field | implicit IDLE/STREAMING/COMPLETED | `_state: Literal["STREAMING","COMPLETE","FLUSHED"]` |

**Why no ToolTail for code blocks:** ToolTail exists for open-ended tool output (shell commands, processes — potentially unlimited lines with no known end). Code blocks in a response are finite (bounded by the model context and closing fence). The user can scroll freely; the fence close triggers a single `call_after_refresh` repaint, not a continuous stream after finalization.

---

## 11. Test Plan

**File:** `tests/tui/test_response_flow.py`

Tests are categorized by what they require: **unit** tests use `ResponseFlowEngine` with a mock/stub panel (no Pilot), **widget** tests need `app.run_test()` because they call `mount()` or `call_after_refresh()`.

### Unit tests — no Pilot (mock panel + mock log)

**Mock setup for unit tests:**
```python
from unittest.mock import MagicMock, patch
from hermes_cli.tui.widgets import CopyableRichLog

def make_engine():
    """Create a ResponseFlowEngine with mocked DOM dependencies."""
    log = CopyableRichLog()  # real log — needed for _plain_lines inspection
    panel = MagicMock()
    panel.response_log = log
    panel.app.get_css_variables.return_value = {
        "preview-syntax-theme": "monokai",
        "app-bg": "#1e1e1e",
    }
    # panel.mount is a MagicMock — code block mounts won't actually happen,
    # but _open_code_block() won't crash. For tests that need mounted blocks,
    # use the widget tests below.
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    engine = ResponseFlowEngine(panel=panel)
    engine._prose_log = log   # wire the real log
    return engine, log, panel
```

Note: unit tests that inspect `StreamingCodeBlock` children cannot use mock panels — use the widget tests (which use `app.run_test()`).

```
test_prose_passthrough
  engine, log, _ = make_engine()
  engine.process_line("hello world") → log._plain_lines[0] == "hello world"

test_bold_inline
  engine, log, _ = make_engine()
  engine.process_line("**bold** text")
  → log._plain_lines[0] == "bold text" (no ** markers)
  → len(log.lines) == 1 and line has styled spans

test_h1_heading
  engine, log, _ = make_engine()
  engine.process_line("# Section Header")
  → "Section Header" in log._plain_lines[0] (no # prefix)

test_bullet_list
  engine, log, _ = make_engine()
  engine.process_line("- item one")
  → log._plain_lines[0] has bullet prefix (•, -, or ❯ — skin-dependent)

test_blockquote
  engine, log, _ = make_engine()
  engine.process_line("> quoted text")
  → log._plain_lines[0] has ▌ gutter char

test_setext_heading_lookahead
  engine, log, _ = make_engine()
  engine.process_line("Section") + engine.process_line("=======")
  → len(log._plain_lines) == 1 (StreamingBlockBuffer resolved setext correctly)
  → "Section" in log._plain_lines[0]

test_markdown_disabled
  monkeypatch.setattr("hermes_cli.tui.response_flow.MARKDOWN_ENABLED", False)
  In app.run_test(): new MessagePanel mounted → on_mount creates engine=None
  app.write_output("**bold**\n") → await pilot.pause()
  → panel.response_log._plain_lines[0] == "**bold**" (raw text, no markdown processing)
```

### Widget tests — require `app.run_test()` (DOM operations: mount, call_after_refresh)

```
test_horizontal_rule_emits_rich_rule
  In run_test(): process_line("---") → verify prose_log contains a Rule renderable
  (len(prose_log.lines) == 1 after flushing StreamingBlockBuffer empty state)

test_code_block_opens_streaming_block
  process_line("```python") → panel has one StreamingCodeBlock child
  StreamingCodeBlock._lang == "python"

test_code_block_streams_lines
  open fence + 3 code lines → StreamingCodeBlock._code_lines has 3 entries
  len(StreamingCodeBlock._log.lines) == 3 (written per-line during streaming)

test_code_block_complete_on_close
  open fence + 2 lines + close fence → await pilot.pause() (let call_after_refresh fire) →
  StreamingCodeBlock._state == "COMPLETE"
  StreamingCodeBlock.has_class("--complete")
  len(StreamingCodeBlock._log._plain_lines) == 1 (single Syntax write replaces per-line content)
  StreamingCodeBlock._log._plain_lines[0] == "line1\nline2" (raw source, no ANSI)

test_code_block_flush_incomplete
  open fence + 2 lines + engine.flush() →
  StreamingCodeBlock._state == "FLUSHED"
  StreamingCodeBlock.has_class("--flushed")
  len(StreamingCodeBlock._log.lines) == 2 (no clear, no Syntax — per-line content persists)
  not StreamingCodeBlock.has_class("--complete")

test_multiple_code_blocks_in_one_turn
  2 code fences (with prose between) → panel has 2 StreamingCodeBlock children
  both _state == "COMPLETE"

test_code_fence_after_pending_prose
  process_line("potential heading") immediately followed by process_line("```python")
  → 1 prose line emitted (the "potential heading" was flushed from StreamingBlockBuffer)
  → 1 StreamingCodeBlock mounted
  (exercises _flush_block_buf() path when setext lookahead holds a line)

test_prose_after_code_block_in_new_section
  open fence + 1 code line + close fence → then process_line("post-code prose")
  → panel has 2 CopyableBlock children + 1 StreamingCodeBlock child
  → panel._prose_blocks has 2 entries
  → panel._prose_blocks[1].log._plain_lines[0] == "post-code prose"
  → panel._prose_blocks[0].log._plain_lines is empty (no pre-code prose in this test)
  → DOM order: CopyableBlock#1, StreamingCodeBlock, CopyableBlock#2

test_multiple_fences_correct_prose_sections
  process: prose1 → fence1 → code1 → /fence1 → prose2 → fence2 → code2 → /fence2 → prose3
  → panel._prose_blocks has 3 entries
  → _prose_blocks[0]._plain_lines contains "prose1"
  → _prose_blocks[1]._plain_lines contains "prose2"
  → _prose_blocks[2]._plain_lines contains "prose3"
  → panel.all_prose_text() == "prose1\nprose2\nprose3"
  → panel has 3 CopyableBlock children (in correct DOM order: CB1 SCB1 CB2 SCB2 CB3)

test_all_prose_text_empty_sections
  fence immediately followed by fence (no prose between)
  → panel._prose_blocks[1].log._plain_lines is empty (no content between fences)
  → panel.all_prose_text() == ""  (or first section text if pre-fence prose exists)
  → no visual artefact (empty CopyableBlock has zero height)
```

### Integration tests — full Pilot, `write_output()` → DOM visible

```
test_streaming_bold_visible_in_log
  app.write_output("**bold** text\n") → await pilot.pause() →
  MessagePanel.response_log._plain_lines[0] has no ** markers

test_code_block_streams_live
  write_output("```python\n") → await pilot.pause() →
  write_output("print('hello')\n") → await pilot.pause() →
  StreamingCodeBlock exists AND len(_log.lines) == 1 before fence close

test_code_block_finalizes_on_close
  complete code block including "```\n" → await pilot.pause() →
  StreamingCodeBlock._state == "COMPLETE"
  _log._plain_lines[0] contains raw source code (no ANSI)

test_code_block_flush_on_agent_stop
  write_output("```python\n") + write_output("x = 1\n") → set agent_running = False →
  await pilot.pause() →
  StreamingCodeBlock._state == "FLUSHED"
  _log has 1 line (content not lost)

test_copy_prose_plain_text
  write_output("**bold** text\n") → await pilot.pause() →
  assert "**" not in msg.response_log._plain_lines[0]
  assert "\x1b" not in msg.response_log._plain_lines[0]
  (tests source of truth directly — no OSC 52 / clipboard dependency)

test_code_block_collapse_click
  complete code block → await pilot.pause() (let _finalize_syntax fire) →
  click CodeBlockHeader → await pilot.pause() (CSS class applied) →
  await pilot.pause() (CSS display property computed) →
  StreamingCodeBlock.has_class("--collapsed")
  not StreamingCodeBlock._log.display
  # Note: TWO pauses after click — one for on_click to fire toggle_class,
  # one for Textual's CSS engine to compute display:none from --collapsed rule
```

**Total: 23 new tests** (7 unit + 10 widget + 6 integration).  
**Target total: ~884 TUI tests passing** (861 baseline + 23).

---

## 12. Known Risks

| Risk | Mitigation |
|---|---|
| Per-line Pygments highlight is O(line_len) per line — for a 500-line block, this runs 500 times during streaming | Each call is ~1–2ms for typical lines; 500 calls spread across ~30s of streaming (model speed limit). No frame-drop risk — `_commit_lines()` runs on the event loop only when `\n` arrives, not at character granularity |
| `CopyableRichLog.clear()` on fence close may flash if terminal repaints mid-clear | `complete()` defers via `call_after_refresh(_finalize_syntax, skin_vars)` — clear+write happen before the next paint cycle (§4.3) |
| Multi-line strings lose context in per-line highlight | Acceptable. Re-highlight on fence close restores correct context. Users see "good enough" streaming, then correct final result |
| `StreamingBlockBuffer` setext lookahead holds a line when code fence opens | `_flush_block_buf()` (calls `StreamingBlockBuffer.flush()`) is called before entering `IN_CODE` state. `StreamingBlockBuffer.flush()` is a confirmed method on the class (verified in `agent/rich_output.py:1876`) |
| `HERMES_MARKDOWN=0` test requires patching module-level constant | Use `monkeypatch.setattr("hermes_cli.tui.response_flow.MARKDOWN_ENABLED", False)`, then mount a new `MessagePanel` in `run_test()` — `MARKDOWN_ENABLED` is read only at `on_mount` time, not at import |
| `panel.app` not available in `__init__` | Avoided by creating engine in `on_mount()` instead of `__init__()` (§7) |
| `ResponseFlowEngine` holds strong reference to `MessagePanel` and `CopyableRichLog` | Both are DOM widgets that live as long as the app. When `MessagePanel` is removed (undo/retry), Python's GC collects the engine — no explicit cleanup needed. No reference cycle: engine → panel, panel has a plain attribute `_response_engine` (no back-ref from engine to panel's parent). |
| `write_with_source(Syntax, code)` type annotation mismatch | Works at runtime (Python ignores type annotations; `RichLog.write()` accepts any Rich renderable). Marked `# type: ignore[arg-type]` in implementation |
| `_detect_lang()` using `guess_lexer` can produce unhelpful results on short snippets | `guess_lexer()` works best on ≥ 10 lines. For short snippets it often returns `TextLexer`. Acceptable — unlabeled fences with short content display as plain text, which is still readable. The `if lexer.aliases else "text"` conditional ensures `Syntax(lexer="text")` is always a valid fallback. |

---

## 13. Out of Scope

- **PT mode parity changes.** `agent/rich_output.py` is unchanged. PT mode continues using the deferred buffer approach.
- **Textual's built-in `Markdown` widget.** Requires full text at construction; doesn't support streaming.
- **LaTeX / math rendering.** Not in scope.
- **Image rendering.** Handled by `ImageBar` widget.
- **Table width adaptation.** `StreamingBlockBuffer` uses PT-mode fixed column widths. V1 accepts this.
- **Re-highlighting historical code blocks on skin change.** Only new blocks use a newly applied theme.
- **Copy-all for code blocks.** `action_copy_all_output` copies the full turn response (all prose sections via `all_prose_text()`). Code block content is accessible via right-click → "Copy code" on the `StreamingCodeBlock` context menu. Wiring the context menu copy action to `StreamingCodeBlock` is out of scope for this spec — use the existing `ToolBlock` copy pattern as reference.
