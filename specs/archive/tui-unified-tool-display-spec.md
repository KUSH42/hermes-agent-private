# Spec: Unified Tool Display — Always-Animated StreamingToolBlock

**Status:** Draft  
**Date:** 2026-04-15  
**Branch:** `feat/textual-migration`

---

## 1. Problem

Tool calls currently have **three display phases** with inconsistent UX:

```
Phase 1: _on_tool_gen_start(tool_name)
  └─ model starts generating tool call arguments
  └─ shows: ToolPendingLine  "┊ ⌁ terminal  …"     ← NO timer, NO animation
  
Phase 2: _on_tool_start(tool_call_id, function_name, function_args)  
  └─ tool actually starts executing
  └─ shows: StreamingToolBlock  "┊ ╌╌ ls -la  ⠋ 0.5s"  ← YES timer, YES spinner
  └─ removes ToolPendingLine
  └─ ONLY fires for terminal/execute_code (line 6521-6526 gates early return)
  
Phase 3: _on_tool_complete(tool_call_id, ...)
  └─ tool finished
  └─ shows: static ToolBlock  "┊ ╌╌ diff  +5 -2  ▾"    ← just duration string, NO live timer
  └─ closes StreamingToolBlock (green flash)
```

**Three problems:**

1. **Phase 1 gap:** No timer or animation while the model generates tool-call arguments. For large payloads (e.g. a 45 KB write_file), this can take seconds of frozen UI. ToolPendingLine shows `┊ ⌁ terminal  …` but with no elapsed counter.

2. **Phase 3 gap:** Static ToolBlock replaces the live StreamingToolBlock after completion. The static block shows a hard-coded duration string (e.g. `0.8s`) but the user never sees the timer *counting*. If the tool was fast (<500ms), StreamingToolBlock may flash and disappear before the user notices.

3. **ToolPendingLine is redundant:** It shows the tool name + icon briefly, then gets removed when StreamingToolBlock opens. If StreamingToolBlock opened at gen_start, ToolPendingLine serves no purpose.

**Additionally:** StreamingToolBlock currently only opens for `terminal` (foreground) and `execute_code`. All other tools (`read_file`, `write_file`, `patch`, `web_search`, `web_extract`, etc.) have *no* animated display at all — the user just waits until the static ToolBlock appears after completion.

---

## 2. Goals

- **G1:** Every tool call shows an animated header with a live timer from the moment the model starts generating arguments to the moment the tool completes.
- **G2:** Eliminate ToolPendingLine entirely — StreamingToolBlock replaces it.
- **G3:** StreamingToolBlock opens for **all** tools (not just terminal/execute_code). Non-streaming tools show a header-only block (spinner + timer + tool icon, empty body).
- **G4:** After completion, the existing StreamingToolBlock transitions to completed state (stops spinner, shows duration, green flash). No replacement with static ToolBlock unless a diff/preview is needed.
- **G5:** Diffs and code/file previews still appear as separate static ToolBlocks after completion (unchanged behavior — they're supplementary content, not the primary display).

---

## 3. Design

### 3.1 Current key–by–tool_call_id architecture

StreamingToolBlock is keyed by `tool_call_id` in `HermesApp._active_streaming_blocks: dict[str, StreamingToolBlock]`. The `tool_call_id` is only available at `_on_tool_start` time (when the tool actually executes), not at `_on_tool_gen_start` (when argument generation begins).

### 3.2 Queue-based correlation (gen_start → tool_start)

Since `tool_call_id` is unavailable at gen_start time, we use a **queue** to correlate gen_start events with tool_start events. Both the OpenAI and Anthropic streaming paths fire gen_start and tool_start callbacks in deterministic call order, so FIFO ordering is sufficient.

```
State:
  On HermesApp (TUI): _pending_gen_queue: list[StreamingToolBlock]   # ordered queue
  On HermesApp (TUI): _active_streaming_blocks: dict[str, StreamingToolBlock]  # existing
  On HermesCLI:       _stream_start_times: dict[str, float]         # ALL tools
  On HermesCLI:       _active_stream_tool_ids: set[str]             # ALL tools
  On HermesCLI:       _stream_callback_tokens: dict[str, object]    # streaming tools ONLY
```

**gen_start flow** (called during streaming, one per tool_use block, runs on agent thread):

```python
def _on_tool_gen_start(self, tool_name: str) -> None:
    # Existing reasoning-box closure (unchanged)
    if getattr(self, "_stream_box_opened", False):
        self._flush_stream()
        self._stream_box_opened = False
    self._close_reasoning_box()

    # Open StreamingToolBlock via TUI (thread-safe via call_from_thread)
    tui = _hermes_app
    if tui is None:
        return  # PT mode: no ToolPendingLine, no StreamingToolBlock

    # call_from_thread to mount on event loop, capture block reference
    result = [None]
    def _open():
        result[0] = tui._open_gen_block(tool_name)
    tui.call_from_thread(_open)
    if result[0] is not None:
        self._pending_gen_queue.append(result[0])
```

**New TUI helper** `HermesApp._open_gen_block()` (event-loop only):

```python
def _open_gen_block(self, tool_name: str) -> "StreamingToolBlock | None":
    """Open a StreamingToolBlock at gen_start time. Event-loop only."""
    try:
        output = self.query_one(OutputPanel)
        msg = output.current_message or output.new_message()
        block = msg.open_streaming_tool_block(label=tool_name, tool_name=tool_name)
        self._browse_total += 1
        if not output._user_scrolled_up:
            self.call_after_refresh(output.scroll_end, animate=False)
        return block
    except NoMatches:
        return None
```

**tool_start flow** (called after response parsing, one per tool_call, runs on agent thread):

```python
def _on_tool_start(self, tool_call_id: str, function_name: str, function_args: dict):
    # Self-gate: only act when TUI is active or inline_diffs enabled
    tui = _hermes_app
    if tui is None and not self._inline_diffs_enabled:
        return

    # Capture edit snapshot (unchanged)
    try:
        from agent.display import capture_local_edit_snapshot
        snapshot = capture_local_edit_snapshot(function_name, function_args)
        if snapshot is not None:
            self._pending_edit_snapshots[tool_call_id] = snapshot
    except Exception:
        pass

    # --- Background terminal: discard pending gen block, no animated display ---
    if function_name == "terminal" and function_args.get("background"):
        if tui is not None and self._pending_gen_queue:
            discarded = self._pending_gen_queue.pop(0)
            tui.call_from_thread(discarded.remove)  # remove from DOM
        return  # no streaming block for background tools

    if tui is None:
        return  # PT mode: no streaming block

    # --- Dequeue pending gen block, re-key to tool_call_id ---
    block = self._pending_gen_queue.pop(0) if self._pending_gen_queue else None

    if block is not None:
        # Re-key: move from gen queue to active dict
        tui._active_streaming_blocks[tool_call_id] = block
        # Update label with actual command
        self._update_block_label(block, function_name, function_args)
    else:
        # Fallback: gen_start didn't fire (tool_gen_callback was None, or queue race)
        # Create a new StreamingToolBlock directly
        label = self._build_tool_label(function_name, function_args)
        tui.call_from_thread(tui.open_streaming_tool_block, tool_call_id, label, function_name)

    # Track ALL tools (not just streaming-capable ones)
    import time as _t
    self._stream_start_times[tool_call_id] = _t.monotonic()
    self._active_stream_tool_ids.add(tool_call_id)

    # Register streaming callback for terminal/execute_code only
    if function_name in ("terminal", "execute_code"):
        try:
            from tools.terminal_tool import set_streaming_callback as _set_cb
            token = _set_cb(
                lambda line, _tid=tool_call_id: tui.call_from_thread(
                    tui.append_streaming_line, _tid, line
                )
            )
            self._stream_callback_tokens[tool_call_id] = token
        except Exception:
            pass
```

**Label helpers:**

```python
def _update_block_label(self, block, function_name, function_args):
    """Update a StreamingToolBlock's label from tool name to actual command."""
    label = self._build_tool_label(function_name, function_args)
    block._header._label = label
    block._header._tool_name = function_name
    block._header._refresh_tool_icon()
    block._header.refresh()

def _build_tool_label(self, function_name, function_args):
    """Build a human-readable label for a tool header."""
    if function_name == "terminal":
        label = function_args.get("command", "terminal")
    elif function_name == "execute_code":
        code = function_args.get("code", "execute_code")
        label = next((l.strip() for l in code.splitlines() if l.strip()), "execute_code")
    else:
        label = function_name
    if len(label) > 60:
        label = label[:57] + "…"
    return label
```

### 3.3 Multi-tool-call ordering

The ordering guarantee comes from the agent loop:

**OpenAI path:** `_fire_tool_gen_started(name)` fires per `tc_delta.tool_calls` entry during streaming (lines 4551-4556 of run_agent.py). `tool_start_callback` fires per `parsed_calls` entry (line 6305). Both iterate the same `tool_calls` list in order.

**Anthropic path:** `_fire_tool_gen_started(tool_name)` fires per `content_block_start` event of type `tool_use` (line 4629). `tool_start_callback` fires per `parsed_calls` entry. Both process tool_use blocks in stream order (same order as the final message's content blocks).

**Queue invariant:** After all gen_start callbacks fire, `_pending_gen_queue` has N entries. Then tool_start callbacks fire N times, each popping one entry. Queue is empty after all tool_start callbacks complete.

### 3.4 Non-streaming tools: header-only mode

For tools that don't stream output (read_file, write_file, patch, web_search, etc.):
- StreamingToolBlock opens at gen_start with the tool icon + name
- Body stays empty (0 lines streamed)
- Spinner spins, timer counts
- On complete: block transitions to completed state, body stays expanded-but-empty (0 lines ≤ COLLAPSE_THRESHOLD)
- **Hide the empty body** when `_total_received == 0`: add `display: none` to the body container in `complete()` when no lines were received
- Diffs/previews still mount as separate static ToolBlocks below

### 3.5 Remove ToolPendingLine

**Delete from:**
- `hermes_cli/tui/widgets.py`: `ToolPendingLine` class definition (~lines 421-480)
- `cli.py._on_tool_gen_start`: remove ToolPendingLine creation (replaced by StreamingToolBlock open)
- `cli.py._on_tool_start`: remove `ToolPendingLine.remove_line()` call (line 6549-6554)
- `hermes_cli/tui/widgets.py`: `MessagePanel.compose()` — remove `yield ToolPendingLine()`
- `hermes_cli/tui/widgets.py`: `MessagePanel` methods referencing ToolPendingLine
- Tests: remove all ToolPendingLine-specific tests

---

## 4. `_on_tool_complete` Changes

Currently, `_on_tool_complete` gates streaming block closure on `_was_streaming` (whether the tool_call_id was in `_active_stream_tool_ids`). With the new design, ALL tools are in `_active_stream_tool_ids`, so `_was_streaming` is always True.

### 4.1 Always close streaming blocks

```python
def _on_tool_complete(self, tool_call_id, function_name, function_args, function_result):
    snapshot = self._pending_edit_snapshots.pop(tool_call_id, None)

    # Self-gate: only close streaming blocks when TUI is active
    tui = _hermes_app
    if tui is not None:
        was_in_active = tool_call_id in self._active_stream_tool_ids
        self._active_stream_tool_ids.discard(tool_call_id)
        if was_in_active:
            # Reset streaming callback (only if registered — streaming tools only)
            try:
                from tools.terminal_tool import reset_streaming_callback as _reset_cb
                token = self._stream_callback_tokens.pop(tool_call_id, None)
                if token is not None:
                    _reset_cb(token)
            except Exception:
                pass
            # Compute duration and close the block
            import time as _t
            start = self._stream_start_times.pop(tool_call_id, None)
            duration = f"{_t.monotonic() - start:.1f}s" if start is not None else ""
            tui.call_from_thread(tui.close_streaming_tool_block, tool_call_id, duration)

    # Static ToolBlock mounting: self-gated on inline_diffs_enabled
    if not self._inline_diffs_enabled:
        return
    if self.tool_progress_mode == "off":
        return
    # ... existing diff/preview mounting code unchanged ...
```

### 4.2 Static preview mounting — no double-showing

The existing static preview code has its own `_was_streaming` guards for terminal/execute_code:
```python
if function_name == "execute_code":
    if not _was_streaming and _result_succeeded(function_result):
        # mount static preview
```

With the new design, `_was_streaming` is always True, so these static previews are **never mounted**. This is correct — the StreamingToolBlock already showed the output live. No double-display.

`render_captured_diff_preview` and `render_read_file_preview` have NO `_was_streaming` guard — they always mount when output exists. This is also correct — diffs and file previews are supplementary content that adds value on top of the StreamingToolBlock header.

---

## 5. Callback Wiring Changes

### 5.1 Always register callbacks (self-gate inside handlers)

**Current code** (lines 3084-3087 of `_init_agent`):
```python
tool_start_callback=self._on_tool_start if self._inline_diffs_enabled else None,
tool_complete_callback=self._on_tool_complete if self._inline_diffs_enabled else None,
stream_delta_callback=self._stream_delta if self.streaming_enabled else None,
tool_gen_callback=self._on_tool_gen_start if self.streaming_enabled else None,
```

**Problem:** If `_inline_diffs_enabled=False` or `streaming_enabled=False`, callbacks are None. Gen_start never fires → no StreamingToolBlock at gen time. But if gen_start fired from streaming mode and tool_start doesn't fire (callback None), the gen blocks leak.

**Solution:** Always register callbacks. Self-gate inside each handler based on TUI state:

```python
# In _init_agent (lines 3084-3087):
tool_start_callback=self._on_tool_start,       # always; handler self-gates
tool_complete_callback=self._on_tool_complete, # always; handler self-gates
stream_delta_callback=self._stream_delta if self.streaming_enabled else None,  # unchanged
tool_gen_callback=self._on_tool_gen_start,     # always; handler self-gates
```

**Self-gating in each handler:**

- `_on_tool_gen_start`: returns early if `_hermes_app is None` (PT mode). In PT mode, the only thing it does is close reasoning boxes (existing behavior — desirable regardless of mode).
- `_on_tool_start`: returns early if `_hermes_app is None and not self._inline_diffs_enabled`. In PT mode with inline_diffs: existing behavior. In TUI mode: always opens StreamingToolBlock.
- `_on_tool_complete`: closes StreamingToolBlock if TUI active (always). Mounts static previews only if `self._inline_diffs_enabled` (existing gate).

### 5.2 PT mode compatibility

When `_hermes_app is None` (prompt_toolkit mode, no TUI):
- `_on_tool_gen_start` fires → closes reasoning boxes → returns (no visual change, no ToolPendingLine)
- `_on_tool_start` fires → returns early (no streaming block)
- `_on_tool_complete` fires → closes streaming block (no-op, nothing to close) → mounts static diffs/previews (unchanged)

No PT mode regression.

### 5.3 `_stream_delta` callback — unchanged

`stream_delta_callback` stays gated on `self.streaming_enabled`. This controls actual token streaming to the output pane, which is a separate feature from tool display. No change needed.

---

## 6. StreamingToolBlock Changes

### 6.1 Empty body suppression on complete

In `StreamingToolBlock.complete()`, after the existing body-collapse logic:

```python
# Existing:
if self._total_received > COLLAPSE_THRESHOLD:
    self._header._has_affordances = True
    self._header.collapsed = True
    self._body.remove_class("expanded")
else:
    self._header.collapsed = False

# New: hide empty body entirely
if self._total_received == 0:
    self._body.styles.display = "none"
```

This prevents a visible empty body area for non-streaming tools that had no output.

### 6.2 No other StreamingToolBlock changes needed

The existing timer/spinner/flush logic works correctly for the extended lifecycle (gen_start → tool_start → complete). The `_stream_started_at` timestamp is set in `on_mount()` and the duration timer ticks from there — the timer naturally starts counting at gen_start. No change needed to StreamingToolBlock's timer logic.

---

## 7. Initialization and Cleanup

### 7.1 `_pending_gen_queue` on HermesCLI

Add `self._pending_gen_queue: list = []` to `HermesCLI.__init__()` (near line 1610, alongside `_active_stream_tool_ids` and `_stream_start_times`).

### 7.2 Remove `getattr()` defensive patterns

With all tools using StreamingToolBlock, `_stream_start_times` and `_active_stream_tool_ids` are always needed. Change from `getattr(self, "_stream_start_times", {})` to direct access:

```python
# In _on_tool_start (replacing getattr patterns at line 6533-6534):
self._stream_start_times[tool_call_id] = _t.monotonic()
self._active_stream_tool_ids.add(tool_call_id)
```

### 7.3 Cleanup in `watch_agent_running(False)` (TUI)

In `hermes_cli/tui/app.py`, `watch_agent_running` (line ~802-805), add cleanup for the gen queue after existing `_active_streaming_blocks.clear()`:

```python
# Existing:
self._active_streaming_blocks.clear()

# New: clear any gen blocks left open from interrupted turns
pending = getattr(self.cli, "_pending_gen_queue", None)
if pending:
    for block in pending:
        try:
            block.remove()
        except Exception:
            pass
    pending.clear()
```

`getattr` used defensively here because `self.cli` might not have the attribute if the agent was never initialized.

---

## 8. Edge Cases

### 8.1 Model generates args but user interrupts
If the user interrupts (ctrl+c) during Phase 1 (gen_args), pending blocks in `_pending_gen_queue` need cleanup. `watch_agent_running(False)` on the TUI side iterates `_pending_gen_queue`, removes blocks from DOM, and clears the queue. Blocks that were already re-keyed (Phase 2) are handled by `_active_streaming_blocks.clear()` (existing).

### 8.2 Multiple parallel tool calls
Each gen_start enqueues one block. Each tool_start dequeues one block (in call order). No key collisions — the queue is inherently ordered. See Section 3.3 for ordering guarantees.

### 8.3 Tool without gen_start callback (non-streaming mode)
When `tool_gen_callback` is None, gen_start never fires. `_pending_gen_queue` stays empty. At tool_start, `_pending_gen_queue.pop(0)` returns None → fallback path opens a new StreamingToolBlock directly via `call_from_thread`. This preserves existing behavior: tools still get animated headers, just starting from tool_start instead of gen_start.

### 8.4 Very fast tools (<100ms)
The block may open and close within a single frame. The user sees a brief flash of the header then the green-complete flash. This is acceptable — it's better than the current behavior where no animated display appears at all for non-streaming tools.

### 8.5 `_on_tool_complete` without preceding `_on_tool_start`
If the callback didn't fire (old code path, or tool was skipped), `_on_tool_start` never fired. `_on_tool_complete` calls `close_streaming_tool_block` which pops from `_active_streaming_blocks` — returns None, no-op. `_active_stream_tool_ids.discard()` is a no-op on missing key. `_stream_start_times.pop()` returns None — duration is empty string. No regression.

### 8.6 Background terminal
See Section 3.2. Flow:
1. gen_start fires → StreamingToolBlock opens, enqueued in `_pending_gen_queue`
2. tool_start fires → detects `background=True` → pops block from queue, calls `block.remove()` via `call_from_thread` → returns early. `_active_stream_tool_ids` and `_stream_start_times` are NOT populated.
3. tool_complete fires → `close_streaming_tool_block` returns None (id not in `_active_streaming_blocks`). `_active_stream_tool_ids.discard()` is no-op. No static preview is mounted ( `_was_streaming` is False, so existing terminal preview code doesn't trigger; diffs are unlikely for background tools but would mount if present — correct behavior).
All paths clean. No leak.

### 8.7 Queue length mismatch
If gen_start fires N times but tool_start fires M times (M ≠ N), the queue will underflow or leave stale entries. This shouldn't happen in practice (the agent loop guarantees matching counts), but defensively:
- `pop(0)` with empty queue → returns None → fallback path (new block created directly)
- `watch_agent_running(False)` clears any remaining queue entries + removes orphaned DOM widgets

### 8.8 Thread safety
- `_pending_gen_queue`: Written on agent thread (gen_start enqueues), read on agent thread (tool_start dequeues). Cleanup in `watch_agent_running(False)` runs on event loop AFTER agent has finished — no concurrent access possible.
- `_active_streaming_blocks`: Existing dict on HermesApp — written/read via `call_from_thread` from agent thread, read from event loop in `append_streaming_line`. Unchanged.
- DOM access: All DOM operations (`open_streaming_tool_block`, `block.remove()`) go through `call_from_thread`. The new `_open_gen_block` helper runs on the event loop inside `call_from_thread`. No direct DOM access from agent thread.

### 8.9 StreamingToolBlock `on_mount` starts timers immediately
When the block is created at gen_start, `on_mount()` starts `_render_timer` (60fps), `_spinner_timer` (0.25s), and `_duration_timer` (0.1s). These timers run for the entire gen→tool→complete lifecycle. This is correct — the timer should count from gen_start. No change needed to StreamingToolBlock's timer logic.

### 8.10 Queue race: gen_start fires, then interrupt before tool_start
The block is mounted in OutputPanel but never re-keyed. At interrupt (`watch_agent_running(False)`), the cleanup loop iterates `_pending_gen_queue`, calls `block.remove()` on each (synchronous DOM removal via event loop). The block is safely removed from the DOM. `_active_streaming_blocks.clear()` handles already-rekeyed blocks.

### 8.11 Callback always-fire: `_inline_diffs_enabled=False` in TUI mode
With callbacks always registered, `_on_tool_complete` fires even when `_inline_diffs_enabled=False`. The handler closes the StreamingToolBlock (good — prevents leaks) but skips static diff/preview mounting (gated on `self._inline_diffs_enabled`). Correct behavior: animated header-only display, no static supplements.

### 8.12 Callback always-fire: `streaming_enabled=False` in TUI mode
`_on_tool_gen_start` fires but only opens StreamingToolBlock (no ToolPendingLine). `_stream_delta` is still gated on `streaming_enabled` — actual token streaming doesn't activate. Correct: tool headers animate, response text doesn't stream (existing behavior when streaming is off).

---

## 9. Testing

### 9.1 New tests

| Test | What it verifies |
|---|---|
| `test_gen_start_enqueues_block` | `_on_tool_gen_start` creates StreamingToolBlock and appends to `_pending_gen_queue` |
| `test_tool_start_dequeues_and_rekeys` | `_on_tool_start` pops from queue, adds to `_active_streaming_blocks` with correct `tool_call_id` |
| `test_gen_start_label_update` | Label updates from tool name to command at tool_start |
| `test_concurrent_tools_queue_order` | Two parallel tool calls get separate blocks dequeued in correct order |
| `test_gen_cleanup_on_interrupt` | `watch_agent_running(False)` clears queue and removes pending blocks |
| `test_non_streaming_tool_shows_timer` | read_file shows animated header from gen_start to complete |
| `test_empty_body_suppressed` | Non-streaming tool (0 lines) has body `display: none` after complete |
| `test_background_terminal_no_block` | Background terminal pops-and-discards, no StreamingToolBlock in `_active_streaming_blocks` |
| `test_no_tool_pending_line` | Verify ToolPendingLine is not created anywhere |
| `test_queue_fallback_no_gen` | When gen_start didn't fire, tool_start creates block directly |
| `test_callback_always_fires_tui` | `_on_tool_start`/`_on_tool_complete` fire even when `_inline_diffs_enabled=False` |
| `test_no_leak_on_interrupt_mid_gen` | Interrupt during gen_start phase cleans up orphaned gen blocks |
| `test_pt_mode_no_change` | PT mode: gen_start closes reasoning box only, no visual widget changes |

### 9.2 Existing tests to update

- `tests/tui/test_streaming_tool_block.py`: existing lifecycle tests (update for queue-based key architecture, all-tools support)
- `tests/tui/test_tool_blocks.py`: ToolPendingLine tests (remove or rewrite)
- `tests/tui/test_turn_lifecycle.py`: cross-widget invariants (update for new flow — all tools now have StreamingToolBlocks)

---

## 10. Files to Modify

| File | Change |
|---|---|
| `cli.py` `_init_agent` (lines 3084-3087) | Remove callback gates — always register `tool_start_callback`, `tool_complete_callback`, `tool_gen_callback`. Keep `stream_delta_callback` gate unchanged. |
| `cli.py` `_on_tool_gen_start` | Replace ToolPendingLine creation with StreamingToolBlock open + enqueue via `call_from_thread`. Remove ToolPendingLine imports. |
| `cli.py` `_on_tool_start` | Remove streaming-tools gate (lines 6521-6526). Add self-gate for PT mode. Dequeue gen block, re-key, update label. Always populate `_stream_start_times`/`_active_stream_tool_ids`. Register streaming callback only for terminal/execute_code. Handle background terminal discard. |
| `cli.py` `_on_tool_complete` | Move `close_streaming_tool_block` outside `_was_streaming` gate (runs for ALL tools). Add self-gate for `inline_diffs` on static preview mounting. |
| `cli.py` `__init__` (~line 1610) | Add `self._pending_gen_queue: list = []`. Remove `getattr()` defensive patterns for `_stream_start_times`/`_active_stream_tool_ids`. |
| `cli.py` | Add `_update_block_label()` and `_build_tool_label()` helper methods. |
| `hermes_cli/tui/widgets.py` | Remove `ToolPendingLine` class (~lines 421-480). Remove from `MessagePanel.compose()`. Remove all `MessagePanel` methods referencing ToolPendingLine. |
| `hermes_cli/tui/tool_blocks.py` | `StreamingToolBlock.complete()`: add empty body suppression (`self._body.styles.display = "none"` when `_total_received == 0`). |
| `hermes_cli/tui/app.py` | Add `_open_gen_block()` helper method. Add `_pending_gen_queue` cleanup in `watch_agent_running(False)`. |
| `tests/tui/test_streaming_tool_block.py` | New gen_start→dequeue→rekey lifecycle tests. Empty body suppression test. |
| `tests/tui/test_tool_blocks.py` | Remove/update ToolPendingLine tests. |
| `tests/tui/test_turn_lifecycle.py` | Update cross-widget invariants for new flow. |

---

## 11. Success Criteria

- [ ] Every tool call shows a live timer from the moment the model starts generating arguments
- [ ] ToolPendingLine is fully removed (class, compose yield, all references)
- [ ] Non-streaming tools (read_file, write_file, patch, web_search) show animated headers
- [ ] Streaming tools (terminal, execute_code) continue to stream body content as before
- [ ] Green flash on completion still works for all tools
- [ ] Diffs/previews still mount as separate static ToolBlocks after completion
- [ ] No visual regression in browse mode, copy, collapse/expand, context menu
- [ ] Interrupt during gen_args cleans up pending blocks without errors
- [ ] Background terminal does not show a StreamingToolBlock
- [ ] Queue fallback works when gen_start didn't fire (non-streaming mode)
- [ ] Callbacks fire even when `_inline_diffs_enabled=False` / `streaming_enabled=False` (prevents leaks)
- [ ] PT mode (no TUI) has zero behavioral change
- [ ] All existing TUI tests pass (981 total)
