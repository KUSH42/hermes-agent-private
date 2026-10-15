# ResponseFlowEngine — Chunk-wise Streaming

**Spec file:** `/home/xush/.hermes/response-flow-chunk-spec.md`
**Status:** Implemented
**Priority:** P1
**Depends on:** textual-migration (implemented)
**Goal:** Route each ~12-char chunk to `ResponseFlowEngine` immediately so code
blocks update within each line, not only on `\n`.

---

## 1. Problem

`ResponseFlowEngine.process_line()` is line-gated. Content only reaches
`StreamingCodeBlock` widgets when a complete `\n` arrives in `_commit_lines()`.

Current path:
```
app._consume_output()
  → live_line.feed(chunk)          # typewriter animation
    → on \n: _commit_lines()
      → engine.process_line(committed)   # ← only fires on \n
```

For a 60-char generated function body, the code block shows no content until
each line completes — the block appears frozen between lines. Long prose lines
have the same problem (nothing in the prose log until `\n`).

---

## 2. Goals

1. `ResponseFlowEngine.feed(chunk)` routes partial fragments to the active
   `StreamingCodeBlock` immediately without waiting for `\n`.
2. `StreamingCodeBlock` renders an in-progress partial line with a dim cursor
   indicator using a `Static` child widget — no RichLog internals touched.
3. Complete-line processing (`process_line()`) remains the authoritative path
   for markdown state transitions and prose rendering (unchanged).
4. No double-processing: each line reaches `process_line()` exactly once.
5. End-of-turn sequence (`flush_live()` → `engine.flush()`) is correct with
   no content dropped or repeated.

---

## 3. Non-Goals

- Partial prose fragments in the `CopyableRichLog` (deferred: inline markdown
  can't be applied to a mid-token fragment safely, and RichLog has no
  in-place line-update API safe for wrapped prose).
- `ReasoningFlowEngine` chunk routing (reasoning content goes through
  `ReasoningPanel.append_thinking()` → `engine.process_line()` directly,
  bypassing `_consume_output()`; unchanged in this spec).
- Per-character code block updates (12-char chunk granularity is sufficient).

---

## 4. Design

### 4.1 `ResponseFlowEngine.feed(chunk: str) -> None`

New method; ONLY manages partial preview state. Does NOT call `process_line()`.
Complete-line routing stays in `_commit_lines()` → `engine.process_line()`.

```python
def feed(self, chunk: str) -> None:
    """Update partial preview for the in-progress line.

    Called from _consume_output() on every chunk.  Does NOT process
    complete lines — that remains _commit_lines() → process_line().
    Manages engine._partial so flush() can drain it at end-of-turn.
    """
    if "\n" in chunk:
        # One or more complete lines arrived — clear partial preview.
        # _commit_lines() will call process_line() for the committed lines.
        self._clear_partial_preview()
        self._partial = chunk.rsplit("\n", 1)[1]   # fragment after last \n
    else:
        self._partial += chunk
    if self._partial:
        self._route_partial(self._partial)
```

**`_partial: str = ""`** — new field, initialised in `ResponseFlowEngine.__init__`
and also in `ReasoningFlowEngine.__init__` (which has its own `__init__` and
does not call `super()`).

**Why `rsplit("\n", 1)[1]`:** We only need the new partial tail — everything
before the last `\n` is a complete line already handled by `_commit_lines()`.
No re-processing needed.

---

### 4.2 `ResponseFlowEngine._route_partial(fragment: str) -> None`

Routes the current partial fragment to the active destination based on state:

```python
def _route_partial(self, fragment: str) -> None:
    if self._state in ("IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE"):
        if self._active_block is not None:
            self._active_block.feed_partial(fragment)
    # NORMAL: visual feedback from LiveLineWidget only (prose partial deferred)
```

---

### 4.3 `ResponseFlowEngine._clear_partial_preview() -> None`

```python
def _clear_partial_preview(self) -> None:
    if self._state in ("IN_CODE", "IN_INDENTED_CODE", "IN_SOURCE_LIKE"):
        if self._active_block is not None:
            self._active_block.clear_partial()
    self._partial = ""
```

Called from `feed()` when a `\n` arrives, and from `flush()` before processing
any remaining `_partial`.

---

### 4.4 `ResponseFlowEngine.flush()` — change

Add at the very top of `flush()`, before all existing logic:

```python
if self._partial:
    pending = self._partial          # capture before _clear_partial_preview resets it
    self._clear_partial_preview()    # clears _partial → ""
    self.process_line(pending)
```

This ensures a turn ending mid-line still processes the last fragment.

---

### 4.5 `StreamingCodeBlock` — partial preview via `Static`

**New field + child widget:**

```python
def __init__(self, ...) -> None:
    ...
    self._partial_line: str = ""
    self._partial_display = Static("", classes="--code-partial")

def compose(self) -> ComposeResult:
    yield self._log
    yield self._partial_display
```

> Use `classes="--code-partial"` (not `id=`): multiple `StreamingCodeBlock`
> instances exist simultaneously per turn; duplicate IDs trigger Textual
> warnings.

**CSS** (in `DEFAULT_CSS`):

```css
StreamingCodeBlock > .--code-partial {
    display: none;
    height: auto;
    padding-left: 1;
    color: $text 50%;
}
```

**`feed_partial(fragment: str) -> None`:**

```python
def feed_partial(self, fragment: str) -> None:
    if self._state != "STREAMING":
        return
    self._partial_line = fragment          # assign, not +=: fragment is already
                                           # the full accumulated partial from engine
    highlighted = self._highlight_line(self._partial_line, self._lang)
    t = Text.from_ansi(highlighted)
    t.append("▌", style="dim")
    self._partial_display.update(t)
    self._partial_display.styles.display = "block"
```

> `fragment` is `engine._partial` — already the full accumulated string since
> the last `\n`. Setting `_partial_line = fragment` (not `+=`) is correct.

**`clear_partial() -> None`:**

```python
def clear_partial(self) -> None:
    if not self._partial_line:
        return
    self._partial_line = ""
    self._partial_display.update("")
    self._partial_display.styles.display = "none"
```

**`append_line()` — defensive guard at top:**

```python
def append_line(self, line: str) -> None:
    # Ensure partial preview is cleared before writing the committed line.
    # Normally _clear_partial_preview() is called by feed() on \n, but this
    # guards against direct callers (e.g. flush_live → process_line path).
    self.clear_partial()
    # ... existing implementation unchanged ...
```

**`complete()` — add `clear_partial()` at top:**

```python
def complete(self, skin_vars: dict[str, str]) -> None:
    self.clear_partial()   # guard: typewriter-off fence-close fires complete()
                           # before engine.feed() clears preview
    if self._state != "STREAMING":
        return
    # ... existing implementation unchanged ...
```

**`flush()` on `StreamingCodeBlock` — add `clear_partial()` at top:**

```python
def flush(self) -> None:
    self.clear_partial()   # same guard as complete()
    # ... existing implementation unchanged ...
```

---

### 4.6 `app._consume_output()` — wiring

After `panel.live_line.feed(chunk)`, add:

```python
try:
    msg = panel.current_message
    if msg is not None:
        engine = getattr(msg, "_response_engine", None)
        if engine is not None:
            engine.feed(chunk)
except Exception:
    pass
```

Place this immediately after `panel.live_line.feed(chunk)` inside the existing
`try/except NoMatches` block. Use an inner `try/except Exception` for the engine
call so unexpected engine errors don't suppress the NoMatches path:

```python
try:
    panel = self.query_one(OutputPanel)
    panel.live_line.feed(chunk)
    try:
        msg = panel.current_message
        if msg is not None:
            engine = getattr(msg, "_response_engine", None)
            if engine is not None:
                engine.feed(chunk)
    except Exception:
        pass
    panel.refresh(layout=True)
    ...
except NoMatches:
    pass
```

The `if msg is not None` guard is defensive: `MessagePanel` is created by
`watch_agent_running(True)` before streaming starts, so `current_message` is
normally non-None by the first chunk. The guard protects against edge cases
(e.g. TUI mode disabled, rapid agent restart).

**Typewriter-off ordering note:** When typewriter is disabled, `live_line.feed()`
calls `append()` synchronously, which calls `_commit_lines()` → `engine.process_line()`
BEFORE `engine.feed(chunk)` runs. This is safe: `append_line()` has a `clear_partial()`
guard that clears partial state before writing the committed line, so the
ordering does not cause double-preview.

---

### 4.7 `OutputPanel.flush_live()` — fix double-processing

**Current code (lines 1553–1555):**

```python
engine = getattr(msg, "_response_engine", None)
if engine is not None:
    engine.process_line(live._buf)
```

**Problem:** With `engine.feed(chunk)` now tracking `engine._partial`, when
`flush_live()` calls `engine.process_line(live._buf)` AND then `engine.flush()`
(line 1571) also calls `process_line(engine._partial)`, the same content is
processed twice.

**Fix — change lines 1553–1555 to:**

```python
engine = getattr(msg, "_response_engine", None)
if engine is not None:
    # Sync engine's partial with live buffer (they may diverge in typewriter
    # mode where live._buf animates slowly while engine.feed() received chunks
    # immediately).  engine.flush() in step 4 below will process it.
    engine._partial = live._buf
    live._buf = ""
```

`engine.flush()` at line 1571 then processes `engine._partial` (= `live._buf`
content) exactly once via its new step-1 `process_line(_partial)` call.

The `else` branch (no engine, raw write) is unchanged.

---

### 4.8 `_commit_lines()` in `LiveLineWidget` — no change

`_commit_lines()` continues to call `engine.process_line(committed)` exactly
as before. No change required. The `clear_partial()` guard at the top of
`StreamingCodeBlock.append_line()` handles the transition from partial preview
to committed line (clears `_partial_display` before writing the highlighted
committed line to `_log`).

---

## 5. Design Decisions

**Static widget over RichLog pop-tail:** Textual's `RichLog.lines` (the
internal `list[Strip]`) may be empty before layout completes — writes go to
`_deferred_renders` first. Popping from `lines` and `_plain_lines`
independently risks desync. A `Static` child widget has no such
timing dependency and does not touch RichLog state.

**`feed()` does not call `process_line()`:** Keeping `_commit_lines()` as the
only caller of `process_line()` means the markdown state machine has a single
authoritative clock (newlines). If `feed()` also called `process_line()`, every
complete line would be processed twice (once from `feed()`, once from
`_commit_lines()`). The split responsibility (`feed()` = partial preview,
`_commit_lines()` = complete lines) avoids this entirely.

**`engine._partial` = full accumulated tail, not delta:** `feed_partial()`
receives the full accumulated string so `StreamingCodeBlock` always has the
complete in-progress line to highlight. Passing only the new delta would
require `StreamingCodeBlock` to accumulate separately, duplicating state.

**No change to `ReasoningFlowEngine`:** Reasoning content enters via
`ReasoningPanel.append_thinking()` → `engine.process_line()`, not via
`_consume_output()`. Adding `feed()` there would be dead code in v1.

---

## 6. Files Changed

| File | Change |
|------|--------|
| `hermes_cli/tui/response_flow.py` | Add `feed()`, `_route_partial()`, `_clear_partial_preview()`, `_partial` field; update `flush()` |
| `hermes_cli/tui/widgets.py` | `StreamingCodeBlock`: add `_partial_display`, `_partial_line`, `feed_partial()`, `clear_partial()`, `append_line()` / `complete()` / `flush()` guards, CSS; `LiveLineWidget._commit_lines()`: no change |
| `hermes_cli/tui/app.py` | `_consume_output()`: add `engine.feed(chunk)` call; `OutputPanel.flush_live()`: fix double-processing |
| `tests/tui/test_response_flow_chunk.py` | 21 new tests |

---

## 7. Implementation Plan

**Step 1 — `ResponseFlowEngine` new methods**

In `response_flow.py`:
- Add `_partial: str = ""` to `ResponseFlowEngine.__init__`
- Add `_partial: str = ""` to `ReasoningFlowEngine.__init__` (does not call `super()`)
- Add `feed(chunk)`, `_route_partial(fragment)`, `_clear_partial_preview()`
- Update `flush()`: capture `pending`, call `_clear_partial_preview()`, then `process_line(pending)` as first step

**Step 2 — `StreamingCodeBlock` partial display**

In `widgets.py`:
- Add `_partial_display = Static("", classes="--code-partial")` to `__init__`
- Add `_partial_line: str = ""`
- Add `".--code-partial"` CSS rule to `DEFAULT_CSS`
- Add `feed_partial(fragment)`, `clear_partial()`
- Add `clear_partial()` guard at top of `append_line()`, `complete()`, `flush()`

**Step 3 — App wiring**

In `app.py`:
- `_consume_output()`: add `engine.feed(chunk)` call after `live_line.feed(chunk)`
- `OutputPanel.flush_live()`: change `engine.process_line(live._buf)` to
  `engine._partial = live._buf; live._buf = ""`

**Step 4 — Tests**

Write `tests/tui/test_response_flow_chunk.py` (21 tests, groups A–E below).

---

## 8. Test Plan

**File:** `tests/tui/test_response_flow_chunk.py`
**Target:** 21 tests

### Group A — `feed()` partial state management

| ID | Test | Assertion |
|----|------|-----------|
| A1 | `feed("no newline")` | `_partial == "no newline"`; `process_line` NOT called |
| A2 | `feed("hello\n")` | `_partial == ""`; `_clear_partial_preview` called; no `process_line` call (complete line handled by `_commit_lines` separately) |
| A3 | `feed("a\nb\nc")` | `_partial == "c"`; `_clear_partial_preview` called once (fires on the `"\n" in chunk` branch; `rsplit("\n", 1)` extracts tail in one pass) |
| A4 | `feed("")` | no-op; `_partial` unchanged |
| A5 | `feed("abc")` then `feed("def\n")` | after first call: `_partial == "abc"`; after second call: `_partial == ""` (the `"def"` before `\n` is a complete-line fragment handled by `_commit_lines()`, never accumulated in `_partial`) |

### Group B — partial routing to code block

| ID | Test | Assertion |
|----|------|-----------|
| B1 | `_state = "IN_CODE"`, `feed("def foo")` | `_active_block.feed_partial("def foo")` called with full string |
| B2 | `feed("def ")` then `feed("foo")` (IN_CODE) | `feed_partial("def ")` on first call; `feed_partial("def foo")` on second (engine accumulates: `"def " + "foo" = "def foo"`); NOT `"def def foo"` |
| B3 | `_state = "IN_CODE"`, `feed("line\n")` | `_clear_partial_preview()` called; `_partial == ""`; `_active_block.clear_partial()` called |
| B4 | `_state = "NORMAL"`, `feed("prose text")` | `_route_partial` does NOT call any block method |
| B5 | `_state = "IN_SOURCE_LIKE"` with block | `feed_partial` called with full partial |

### Group C — `StreamingCodeBlock.feed_partial / clear_partial`

| ID | Test | Assertion |
|----|------|-----------|
| C1 | `feed_partial("abc")` | `_partial_line == "abc"`; `_partial_display.styles.display == "block"`; display content contains `"abc"` + cursor `"▌"` |
| C2 | `feed_partial("ab")` then `feed_partial("abcd")` | second call sets `_partial_line = "abcd"` (not `"ababcd"`); display updated |
| C3 | `clear_partial()` after `feed_partial` | `_partial_line == ""`; display hidden; `styles.display == "none"` |
| C4 | `clear_partial()` when already empty | no-op; no error |
| C5 | `append_line("full line")` after `feed_partial` | `clear_partial()` guard fires; `_partial_line == ""`; full line written to `_log`; no cursor char in `_log` |

### Group D — `flush()` drains `_partial`

| ID | Test | Assertion |
|----|------|-----------|
| D1 | `feed("hello")`; `_state = "NORMAL"`; `flush()` | `process_line("hello")` called inside `flush()`; `_partial == ""` after |
| D2 | `flush()` with `_partial == ""` | `process_line` NOT called by flush step |
| D3 | `feed("def foo")`; `_state = "IN_CODE"` with block; `flush()` | `clear_partial()` called; `process_line("def foo")` called; block state updated |

### Group E — wiring / no double-processing

> E1–E3 are integration-level tests. E1/E3 require either a minimal App fixture
> (`app.run_test()`) or deep mocking of `OutputPanel` / `MessagePanel`. Prefer
> a lightweight fake panel + fake engine pattern over `run_test()` to keep
> tests synchronous.

| ID | Test | Assertion |
|----|------|-----------|
| E1 | Mock `engine.feed`; send chunk through `_consume_output` | `engine.feed(chunk)` called once |
| E2 | `_commit_lines()` with engine set | `engine.process_line` called once per complete line (unchanged) |
| E3 | `flush_live()` with partial `live._buf = "tail"` | `engine._partial` set to `"tail"`; `engine.process_line` NOT called directly; `engine.flush()` processes it; final content appears once |

---

## 9. Error Conditions

| Scenario | Handling |
|----------|----------|
| `_active_block` is None when `_route_partial()` fires | Guards in `_route_partial()` and `_clear_partial_preview()` check `is not None` |
| `_active_block` in COMPLETE/FLUSHED state receives `feed_partial` | `feed_partial()` guards on `self._state != "STREAMING"` and returns early |
| `panel.current_message` is None (pre-first-`\n`) | Explicit `if msg is not None` guard in `_consume_output()` — early chunks before MessagePanel creation don't reach the engine; no content lost since code blocks can't exist before a message |
| `engine.feed()` raises unexpectedly | Inner `try/except Exception: pass` wraps only the engine.feed() call, separate from the outer `except NoMatches` block |

---

## 10. Backward Compatibility

- `HERMES_MARKDOWN=0` path: `_response_engine` is None; `engine.feed()` is
  never called; raw `rl.write()` path in `_commit_lines()` is unchanged.
- Typewriter disabled: `live_line.feed()` calls `append()` directly;
  `_commit_lines()` still fires on `\n`; `engine.process_line()` unchanged.
- `ReasoningFlowEngine`: no change — reasoning content path bypasses `_consume_output()`.

---

## 11. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| `_partial_display` layout cost (height: auto adds CSS pass) | Low | Low | Static widget with `display: none` default; only shown during STREAMING |
| `flush_live()` sync race: `live._buf` advanced past `engine._partial` in typewriter mode | Low | Medium | `engine._partial = live._buf` sync in `flush_live()` always wins; `live.flush()` drains `_char_queue` first so `live._buf` is fully accumulated before sync |
| `_commit_lines()` called before `engine.feed()` in same event-loop tick | Negligible | None | Both paths are on the event loop; ordering within a tick is deterministic |
| Partial display flicker if `clear_partial()` and `feed_partial()` interleave | Low | Low | Both called synchronously from `feed()` on the event loop |
| Typewriter-on multi-line chunk: `_partial_display` shows next partial prematurely, then hides briefly when typewriter drains `\n` | Low | Low | Visual glitch only; not a correctness issue. Unlikely given cli.py's word-boundary chunking avoids spanning `\n`. Accepted for v1. |
