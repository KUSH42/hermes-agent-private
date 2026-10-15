# Spec: ReasoningFlowEngine — Markdown in ReasoningPanel

**File:** `/home/xush/.hermes/reasoning-flow-spec.md`
**Branch target:** `feat/textual-migration`
**Status:** Draft 2026-04-17 (rev 2 — 8 issues fixed)

---

## 1. Problem Statement

TUI reasoning output bypasses the markdown pipeline entirely:

```
tui.append_reasoning(delta)
  → msg.append_thinking(delta)
    → ReasoningPanel.append_delta(delta)
      → log.write(self._gutter_line(line))   ← raw dim italic, no MD
```

PT mode processes reasoning through `_reasoning_block_buf.process_line()` +
`_apply_inline_md` + code highlighting. TUI users get none of this.

### Suspected disappearance bug

`ReasoningPanel.open_box()` calls `self._reasoning_log.clear()` at line ~1755.
If `open_box()` fires _after_ some `append_delta()` calls (e.g. a race between
`open_thinking_block()` and an async delta arriving), committed lines are wiped.

Path analysis (`MessagePanel.open_thinking_block`, lines 959–982):
- First closes `_active_thinking_block` if set.
- Then checks if the previous `ReasoningPanel` exists, is in the DOM, AND has
  zero content (`_plain_lines`, `_live_buf`, `_reasoning_log.lines` all empty).
  If yes — reuses it. If no — creates a second `ReasoningPanel`.
- A second panel is mounted after the first. The first stays in DOM but the user
  sees only the new panel. This is scroll-displacement, not disappearance.

**Primary bug is path 1 (clear wipes streamed content).** Fix in §3.5.

---

## 2. Scope

### In scope
- `response_flow.py`: `_DimRichLogProxy` class; `_mount_code_block` hook on
  `ResponseFlowEngine`; new `ReasoningFlowEngine` class
- `widgets.py`: `ReasoningPanel.__init__`, `on_mount` (new), `append_delta`,
  `close_box`, `open_box`
- `hermes.tcss`: dim TCSS variant for `ReasoningPanel StreamingCodeBlock`
- `tests/tui/test_reasoning_panel.py`: 15 new tests

### Out of scope
- PT-mode reasoning pipeline (`agent/rich_output.py`, `agent/display.py`,
  `cli.py`) — must not change
- `ResponseFlowEngine.process_line` internals — only the `_mount_code_block`
  hook extraction touches this class's existing method

---

## 3. Architecture

### 3.1 Refactor `ResponseFlowEngine._open_code_block()`

Extract a protected hook so subclasses can redirect code-block mounting.

Current code (`response_flow.py:490–498`):
```python
def _open_code_block(self, lang: str) -> "StreamingCodeBlock":
    from hermes_cli.tui.widgets import StreamingCodeBlock
    block = StreamingCodeBlock(lang=lang, pygments_theme=self._pygments_theme)
    self._panel._mount_nonprose_block(block)   # ← hardwired
    self._active_block = block
    self._sync_prose_log()
    return block
```

Add hook, replace hardwired call:
```python
def _mount_code_block(self, block: "StreamingCodeBlock") -> None:
    """Mount block into output DOM. Override in subclasses."""
    self._panel._mount_nonprose_block(block)

def _open_code_block(self, lang: str) -> "StreamingCodeBlock":
    from hermes_cli.tui.widgets import StreamingCodeBlock
    block = StreamingCodeBlock(lang=lang, pygments_theme=self._pygments_theme)
    self._mount_code_block(block)              # ← delegated
    self._active_block = block
    self._sync_prose_log()
    return block
```

**Risk:** zero — same call path for existing `ResponseFlowEngine`.

### 3.2 `_DimRichLogProxy`

Add to `response_flow.py` before `ResponseFlowEngine`:

```python
class _DimRichLogProxy:
    """Proxy around CopyableRichLog that injects dim italic on every prose write.

    Used by ReasoningFlowEngine so the parent ResponseFlowEngine.process_line()
    logic runs unchanged, but every write_with_source() call wraps the text in
    dim italic and appends to panel._plain_lines instead of the log's internal
    _plain_lines.
    """

    def __init__(self, real_log: "CopyableRichLog", plain_list: list[str]) -> None:
        self._log = real_log
        self._plain_list = plain_list

    def write_with_source(self, text: "Text", plain: str) -> None:
        from rich.text import Text as RichText
        wrapped = RichText(style="dim italic")
        wrapped.append_text(text)
        self._log.write(wrapped, expand=True)
        self._plain_list.append(plain)

    def write(self, renderable, **kw) -> None:
        self._log.write(renderable, **kw)

    def __getattr__(self, name: str):
        return getattr(self._log, name)
```

**Why proxy, not override:** `ResponseFlowEngine.process_line()` and
`_flush_block_buf()` call `self._prose_log.write_with_source(...)` directly.
The proxy intercepts all those call sites in one place without duplicating
~100 lines of `process_line` logic.

### 3.3 `ReasoningFlowEngine` class

New class in `response_flow.py`, inherits `ResponseFlowEngine`. Bypasses
`ResponseFlowEngine.__init__` to avoid `MessagePanel`-specific setup
(`current_prose_log`, `ensure_prose_block`, etc.).

```python
class ReasoningFlowEngine(ResponseFlowEngine):
    """ResponseFlowEngine variant for ReasoningPanel.

    Key differences vs ResponseFlowEngine:
    - _prose_log is a _DimRichLogProxy — all prose writes get dim italic
    - _sync_prose_log is a no-op (proxy is stable; no section switching)
    - Code blocks mounted inside ReasoningPanel, not MessagePanel
    - _emit_rule writes directly to _reasoning_log (no _plain_lines proxy needed)
    """

    def __init__(self, *, panel: "ReasoningPanel") -> None:
        from agent.rich_output import StreamingBlockBuffer
        self._panel = panel
        # _prose_log is a proxy — all write_with_source calls get dim italic
        # and append to panel._plain_lines (not the log's internal list)
        self._prose_log: _DimRichLogProxy = _DimRichLogProxy(
            panel._reasoning_log, panel._plain_lines
        )
        self._skin_vars: dict[str, str] = {}  # set by caller after init
        self._pygments_theme: str = "monokai"
        self._block_buf: StreamingBlockBuffer = StreamingBlockBuffer()
        self._state: Literal["NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE"] = "NORMAL"
        self._fence_char: str = "`"
        self._fence_depth: int = 3
        self._active_block: StreamingCodeBlock | None = None
        self._pending_source_line: str | None = None
        self._pending_code_intro: bool = False
        self._prose_section_counter: int = 0
        self._list_cont_indent: str = ""

    # --- Overrides ---

    def _sync_prose_log(self) -> None:
        """No-op — proxy is stable; ReasoningPanel has one log section."""
        pass

    def _mount_code_block(self, block: "StreamingCodeBlock") -> None:
        """Mount dim code block inside ReasoningPanel, above the live line."""
        block.add_class("reasoning-code-block")
        self._panel.mount(block, before=self._panel._live_line)

    def _emit_rule(self) -> None:
        from rich.rule import Rule as RichRule
        self._panel._reasoning_log.write(RichRule(style="dim"))
        self._panel._plain_lines.append("---")
```

**Note:** `_write_prose_line` is NOT overridden — the parent never calls such
a method. All prose interception happens through `_prose_log` (the proxy).

### 3.4 `ReasoningPanel` wiring (`widgets.py`)

#### `__init__`

Add one attr declaration:
```python
def __init__(self, **kwargs: Any) -> None:
    ...
    self._reasoning_engine: ReasoningFlowEngine | None = None  # set in on_mount
```

#### `on_mount` (new method)

```python
def on_mount(self) -> None:
    from hermes_cli.tui.response_flow import MARKDOWN_ENABLED, ReasoningFlowEngine
    if MARKDOWN_ENABLED:
        engine = ReasoningFlowEngine(panel=self)
        engine._skin_vars = self.app.get_css_variables()
        engine._pygments_theme = engine._skin_vars.get("preview-syntax-theme", "monokai")
        self._reasoning_engine = engine
```

#### `append_delta`

Replace the `log.write(self._gutter_line(line))` call with an engine branch:

```python
def append_delta(self, text: str) -> None:
    self._live_buf += text
    while "\n" in self._live_buf:
        line, self._live_buf = self._live_buf.split("\n", 1)
        if self._reasoning_engine is not None:
            self._reasoning_engine.process_line(line)
        else:
            self._reasoning_log.write(self._gutter_line(line), expand=True)
            self._plain_lines.append(line)
    if self._reasoning_log._deferred_renders:
        self.call_after_refresh(self.refresh, layout=True)
    if self._live_buf:
        self._live_line.update(self._gutter_line(self._live_buf))
        self._live_line.styles.display = "block"
    else:
        self._live_line.styles.display = "none"
        self._live_line.update("")
    self.refresh(layout=True)
```

**Note:** When engine is active, `_plain_lines` is populated by
`_DimRichLogProxy.write_with_source()`. No double-append risk.

#### `close_box`

```python
def close_box(self) -> None:
    buf = self._live_buf
    if buf:
        if self._reasoning_engine is not None:
            self._reasoning_engine.process_line(buf)
            self._reasoning_engine.flush()
        else:
            self._reasoning_log.write(self._gutter_line(buf), expand=True)
            self._plain_lines.append(buf)
        self._live_buf = ""
    elif self._reasoning_engine is not None:
        self._reasoning_engine.flush()
    # remainder of existing close_box unchanged (live_line hide, closeable class, etc.)
```

### 3.5 `open_box()` disappearance bug fix (`widgets.py`)

`open_box()` calls `self._reasoning_log.clear()` unconditionally. Guard it:

```python
def open_box(self, title: str) -> None:
    self._live_buf = ""
    # Only clear the log if no content has been committed yet.
    # If deltas arrived before open_box (race), preserve them.
    if not self._plain_lines:
        self._reasoning_log.clear()
    self._is_closed = False
    self._body_collapsed = False
    self._live_line.styles.display = "none"
    self._live_line.update("")
    self.remove_class("--closeable")
    self.remove_class("--collapsed")
    self._sync_collapsed_state()
    self.add_class("visible")
    # Reset engine state if already initialized (e.g. second open_box call)
    if self._reasoning_engine is not None:
        from agent.rich_output import StreamingBlockBuffer
        self._reasoning_engine._block_buf = StreamingBlockBuffer()
        self._reasoning_engine._state = "NORMAL"
        self._reasoning_engine._active_block = None
        self._reasoning_engine._pending_source_line = None
        self._reasoning_engine._pending_code_intro = False
        self._reasoning_engine._list_cont_indent = ""
        self._reasoning_engine._fence_char = "`"
        self._reasoning_engine._fence_depth = 3
    self.call_after_refresh(self.refresh, layout=True)
```

### 3.6 TCSS — dim code block variant (`hermes.tcss`)

`StreamingCodeBlock` has no `COMPONENT_CLASSES`. Its children are:
- `_log` — a `CopyableRichLog` (no stable CSS class)
- `_footer` — `CodeBlockFooter` with class `code-block-footer`

Use confirmed skin variables only (`$surface-darken-2` is confirmed in
`hermes.tcss:431`; `$text-muted` confirmed at multiple lines):

```tcss
/* Reasoning panel code blocks — dimmed to match reasoning prose */
ReasoningPanel StreamingCodeBlock {
    opacity: 0.7;
    border: round $surface-darken-2;
    margin: 0 0 1 2;
}

ReasoningPanel StreamingCodeBlock .code-block-footer {
    color: $text-muted;
}
```

**Note:** `opacity` is a valid Textual 8.x CSS property. It applies to the
entire widget subtree. No component classes needed here.

---

## 4. Disappearance Bug — Full Analysis

| # | Scenario | Cause | Fix |
|---|----------|-------|-----|
| 1 | Delta arrives before `open_box()` | `open_box()` calls `_reasoning_log.clear()` wiping content | Guard clear with `if not self._plain_lines` |
| 2 | `open_thinking_block()` called twice | `MessagePanel.open_thinking_block` closes active, creates new panel. First panel stays in DOM but scrolls off viewport. | Scroll-displacement, not disappearance. No fix needed. |
| 3 | `remove_class("visible")` race | Anything strips `visible` class during streaming | `close_box()` already defensively re-adds `visible` (line 1807). OK. |

**Path 2 clarification:** `MessagePanel.open_thinking_block` (lines 959–982)
checks prev block for _empty_ state (`_plain_lines`, `_live_buf`,
`_reasoning_log.lines` all empty) before reusing. If prev has content, a new
panel mounts after it. First panel is preserved in DOM. Not a bug.

**Primary bug is path 1.** Fix in §3.5.

---

## 5. Test Plan

File: `tests/tui/test_reasoning_panel.py` — append to existing suite.

### Test isolation requirement

All new tests that exercise the raw (non-engine) path must monkeypatch
`HERMES_MARKDOWN` to `"0"` before creating the app, otherwise `on_mount`
creates the engine and the test hits the engine path instead.

All new tests that exercise the engine path should leave `HERMES_MARKDOWN`
at default (`"1"`).

Existing tests that call `append_delta` directly will now go through the
engine (if `HERMES_MARKDOWN=1`). Review existing tests for accidental
engine-path breakage after adding `on_mount`.

### New tests (15 total)

**Engine creation**
- `test_reasoning_engine_created_on_mount` — `_reasoning_engine` is not None after mount with `HERMES_MARKDOWN=1`
- `test_reasoning_engine_absent_when_disabled` — `HERMES_MARKDOWN=0` → `_reasoning_engine` is None

**Prose markdown**
- `test_inline_bold_in_reasoning` — `**bold**\n` → dim italic text in log, bold span rendered (check `_plain_lines` not raw `**`)
- `test_inline_code_in_reasoning` — `` `code`\n `` → highlighted span in log
- `test_heading_in_reasoning` — `## Heading\n` → `_plain_lines` entry not starting with `##`
- `test_list_item_in_reasoning` — `- item\n` → `_plain_lines` has bullet/item (not raw `- item`)

**Code fences**
- `test_fenced_code_block_in_reasoning` — ` ```python\ncode\n```\n ` → `StreamingCodeBlock` child mounted inside `ReasoningPanel`
- `test_reasoning_code_block_has_dim_class` — mounted block has `reasoning-code-block` CSS class
- `test_unclosed_fence_flushed_on_close_box` — fence open, then `close_box()` → block state is `FLUSHED`
- `test_code_block_content_correct` — lines inside fence land in `StreamingCodeBlock._code_lines`, not `_plain_lines`

**Fallback path (`HERMES_MARKDOWN=0`)**
- `test_fallback_raw_line_written` — raw dim italic line appears in `_reasoning_log` when engine absent

**Disappearance bug**
- `test_open_box_after_delta_preserves_content` — `append_delta("line\n")`, then `open_box("R")` → `_plain_lines` not cleared
- `test_open_box_before_delta_clears_log` — fresh panel, `open_box()` called first (`_plain_lines` empty) → `_reasoning_log.clear()` is called (verify by checking log is empty after)

**flush/close_box**
- `test_close_box_flushes_engine` — partial line in `_live_buf` + open fence → both flushed on `close_box()`; `_live_buf == ""`; block state `FLUSHED`
- `test_close_box_with_no_engine_fallback` — `HERMES_MARKDOWN=0`; partial line → raw path flush; content in `_plain_lines`

---

## 6. Validation Block

### 6.1 Latency instrumentation

```python
import time

_t0 = time.perf_counter()
engine.process_line(line)
dt = time.perf_counter() - _t0
if dt > 0.005:
    self.log.warning(f"ReasoningFlowEngine.process_line slow: {dt*1000:.1f}ms")
```

Add to `ReasoningPanel.append_delta` during development; remove before merge.

### 6.2 Devtools checks

- `textual console` → watch for layout thrash: each code block mount fires a
  resize event; verify `_deferred_renders` queue drains on `ReasoningPanel`
- `show_layout=True` → confirm `ReasoningPanel` height grows correctly as code
  blocks mount inside it
- Monitor `_deferred_renders` on `_reasoning_log` — should stay near 0

### 6.3 Stress test

Stream 200 reasoning lines (alternating prose + 3-line fenced code blocks)
while resizing terminal 80→40 columns. Assert after `close_box()`:
- All `StreamingCodeBlock` children of `ReasoningPanel` have state `FLUSHED`
  or `COMPLETE`
- `_reasoning_engine._active_block is None`
- `len(panel._plain_lines) == prose_line_count` (no double-appends)

---

## 7. Implementation Order

1. `response_flow.py`
   - Add `_DimRichLogProxy` class (before `ResponseFlowEngine`)
   - Add `_mount_code_block` hook to `ResponseFlowEngine`; update `_open_code_block`
   - Add `ReasoningFlowEngine` class (after `ResponseFlowEngine`)
2. `widgets.py`
   - `ReasoningPanel.__init__`: add `_reasoning_engine = None`
   - `ReasoningPanel.on_mount`: new method (engine init)
   - `ReasoningPanel.append_delta`: engine branch
   - `ReasoningPanel.close_box`: engine flush
   - `ReasoningPanel.open_box`: guard clear + engine reset
3. `hermes.tcss` — add `ReasoningPanel StreamingCodeBlock` selectors
4. `tests/tui/test_reasoning_panel.py` — 15 new tests; audit existing tests for engine-path breakage
5. `pytest tests/tui/test_reasoning_panel.py tests/tui/test_response_flow.py` — 0 failures
6. `pytest tests/tui/` — 0 regressions; expect ~1058 total (1043 + 15)
7. Update `tui-development` skill: `response_flow.py` section

---

## 8. Open Questions (resolved)

| Q | Resolution |
|---|-----------|
| `_DimRichLogProxy` needs `_plain_lines`? | Yes — passed as `plain_list` in constructor; proxy appends to `panel._plain_lines` on every `write_with_source` |
| `_list_cont_indent` reset on `open_box`? | Yes — included in engine reset block in §3.5 |
| `ReasoningFlowEngine._emit_rule`? | Yes — overrides parent to write directly to `_reasoning_log` and append `"---"` to `panel._plain_lines` |
| `$surface-darken-1` confirmed? | No — use `$surface-darken-2` (confirmed at `hermes.tcss:431`) |
| `.streaming-code-block--header` COMPONENT_CLASS? | Does not exist — `StreamingCodeBlock` has no `COMPONENT_CLASSES`. Use `.code-block-footer` for footer, block selector for container. |

---

## 9. Files Changed

| File | Change |
|------|--------|
| `hermes_cli/tui/response_flow.py` | `_DimRichLogProxy` class; `_mount_code_block` hook on `ResponseFlowEngine`; `ReasoningFlowEngine` class |
| `hermes_cli/tui/widgets.py` | `ReasoningPanel.__init__` (engine attr); `on_mount` (new); `append_delta` (engine branch); `close_box` (engine flush); `open_box` (clear guard + full engine reset) |
| `hermes_cli/tui/hermes.tcss` | `ReasoningPanel StreamingCodeBlock` and `ReasoningPanel StreamingCodeBlock .code-block-footer` selectors |
| `tests/tui/test_reasoning_panel.py` | 15 new tests; audit existing tests for `HERMES_MARKDOWN` isolation |

**PT-mode files untouched:** `agent/rich_output.py`, `agent/display.py`, `cli.py` — no changes.
