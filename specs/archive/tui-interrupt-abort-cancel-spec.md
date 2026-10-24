# TUI Interrupt / Abort / Cancel — Fix Spec

## Motivation

Current interrupt path has three P0 bugs and one P1 timing gap.
This spec addresses all four without feature-gating — they are correctness fixes.

---

## Scope

Files touched:
- `hermes_cli/tui/app.py`
- `tests/tui/test_interrupt.py` (extend)
- `tests/tui/test_interrupt_cleanup.py` (new)

Out of scope:
- `hermes_cli/tui/widgets.py` — blink timer stop in `flush()` already correctly
  implemented (pre-verified; regression tests added below)
- Agent-side (`run_agent.py`) tests — separate pass
- Child agent join/wait — deferred (requires run_agent refactor)
- Trailing tool output drops — deferred (output queue carries plain text strings
  with no chunk type metadata; filtering requires infrastructure changes)
- Partial response recovery
- Interrupt metrics / plugin lifecycle events

---

## Pre-verified (no fix needed, regression tests added)

### P1-5 — LiveLineWidget blink timer on interrupt

`LiveLineWidget.flush()` already stops the blink timer inline before committing:

```python
if getattr(self, "_blink_timer", None) is not None:
    self._blink_timer.stop()
    self._blink_timer = None
```

No code change required. Regression tests added in `test_interrupt_cleanup.py`
(tests 4–5) to lock this behavior.

---

## Issues fixed

### P0-1 — Orphaned streaming block widgets after interrupt

**Root cause**: `watch_agent_running(False)` calls
`self._active_streaming_blocks.clear()` which drops the dict entries but never
calls `.remove()` on mounted widgets. Interrupted turns leave ghost widgets in
the DOM that accumulate across sessions.

**Fix** (`app.py § watch_agent_running`):

Before clearing the dict, iterate and explicitly remove each mounted widget:

```python
for block in self._active_streaming_blocks.values():
    if block.is_mounted:
        block.remove()
self._active_streaming_blocks.clear()
```

No change to the dict type or any other caller. `close_streaming_tool_block`
and `close_streaming_tool_block_with_diff` both use `.pop(tool_call_id, None)`
which removes the dict entry but does NOT call `.remove()` on the widget — the
widget stays in the DOM. The P0-1 fix is the first place `.remove()` is
explicitly called on streaming blocks during normal close as well as interrupt.

The `is_mounted` guard prevents calling `.remove()` on a block that was
registered in the dict but never mounted (e.g. creation race before the widget
was attached to the DOM).

---

### P0-2 — No explicit flush_live on interrupt

**Root cause**: `LiveLineWidget._buf` is only flushed at turn boundary via
`watch_agent_running(False) → output.flush_live()`. `interrupt()` is called
synchronously from `on_key()` on the event loop thread, but
`watch_agent_running(False)` is posted from the agent thread via
`call_from_thread`. Between the keypress and the watcher firing, the UI remains
frozen on the partial line.

**Fix** (`app.py § on_key`, both interrupt dispatch sites):

After calling `self.cli.agent.interrupt()`, immediately flush from the event
loop thread. There are two interrupt dispatch sites in `on_key()`:
- Ctrl+Shift+C path (around line 4002)
- Escape path (around line 4082)

Both get the same addition after `interrupt()`:

```python
self.cli.agent.interrupt()
try:
    output = self.query_one(OutputPanel)
    output.flush_live()
except NoMatches:
    pass
```

`flush_live()` is idempotent — calling it twice (once here, once in the watcher)
is safe. The watcher call is kept as the authoritative cleanup path.

---

### P0-3 — Interrupt feedback silently swallowed

**Root cause**: The `⚡ Interrupting...` write is wrapped in
`except NoMatches: pass` with no log at both interrupt dispatch sites (Ctrl+Shift+C
around line 4014, Escape around line 4093). If `OutputPanel` or `current_message`
is None, the user gets no visual confirmation and nothing in the log.

**Fix** (`app.py`, both feedback blocks):

Replace bare `except NoMatches: pass` with logged warnings:

```python
try:
    output = self.query_one(OutputPanel)
    msg = output.current_message
    if msg is not None:
        msg.response_log.write(Text.from_markup("[bold red]⚡ Interrupting...[/bold red]"))
except NoMatches:
    self.log.warning("interrupt feedback: OutputPanel not available")
except Exception as exc:
    self.log.warning(f"interrupt feedback failed: {exc}")
```

Apply identically to both sites. The structure is symmetric — same try/except
shape, same log messages.

---

## New and extended tests

### `tests/tui/test_interrupt.py` — extend existing (currently 13 tests)

Add after existing tests:

| # | Name | What it verifies |
|---|------|-----------------|
| 14 | `test_interrupt_flush_live_called_immediately` | After ctrl+shift+c, `output.flush_live()` is called on event loop thread before watcher fires |
| 15 | `test_escape_interrupt_flush_live_called_immediately` | Same for escape path |
| 16 | `test_interrupt_feedback_logged_when_no_output_panel` | `NoMatches` during feedback calls `app.log.warning`, does not raise |
| 17 | `test_ctrl_shift_c_feedback_message_written` | `⚡ Interrupting...` markup appears in `msg.response_log` |
| 18 | `test_escape_feedback_message_written` | Same for escape path |

### `tests/tui/test_interrupt_cleanup.py` — new file

| # | Name | What it verifies |
|---|------|-----------------|
| 1 | `test_streaming_blocks_removed_from_dom_on_interrupt` | After `watch_agent_running(False)`, `.remove()` was called on each mounted STB (verified via mock) |
| 2 | `test_streaming_blocks_dict_empty_after_interrupt` | `_active_streaming_blocks` is `{}` after `watch_agent_running(False)` |
| 3 | `test_unmounted_blocks_skipped_cleanly` | Blocks with `is_mounted == False` (never attached) are skipped; `.remove()` not called on them |
| 4 | `test_flush_live_stops_blink_timer` | (regression) After `LiveLineWidget.flush()`, `_blink_timer` is None |
| 5 | `test_blink_timer_none_after_watch_agent_running_false` | (regression) `watch_agent_running(False)` leaves blink timer cleared |
| 6 | `test_cleanup_idempotent_double_call` | Calling `watch_agent_running(False)` twice does not raise |

---

## Non-goals

- Rewriting interrupt signal plumbing in `run_agent.py`
- Child agent join/wait
- Trailing tool chunk filtering (requires chunk type metadata in output queue)
- Any new UI affordance (progress indicator, cancellation dialog)
- Config flags — all fixes unconditional
