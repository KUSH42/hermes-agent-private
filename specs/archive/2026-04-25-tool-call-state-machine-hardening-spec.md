# Tool Calls — State Machine Hardening Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool-call audit findings: real completion bypasses state machine, generation-argument delta race, missing panel argument wiring.
**Test file:** `tests/tui/test_tool_call_state_machine.py`
**Estimated tests:** 12

---

## Summary

Make `ToolRenderingService` the single owner of the TUI tool-call lifecycle.
Real CLI callbacks must enter the service for generation, argument deltas, start,
stream output, and completion. This removes split state between `cli.py` and
`services/tools.py`, prevents leaked active view records, and ensures renderers
and copy actions receive invocation arguments.

---

## SM-HIGH-01 — Route real completion through the state machine

### Problem

`ToolRenderingService.complete_tool_call()` defines the terminal state
transition, but the real TUI callback path does not call it. `cli._on_tool_complete`
calls `close_streaming_tool_block()` or `close_streaming_tool_block_with_diff()`
directly, then separately calls `mark_plan_done()`.

Current code:

```python
# cli.py:7250-7265
if self.tool_progress_mode == "off":
    if tui is not None and _was_streaming:
        tui.call_from_thread(
            tui.close_streaming_tool_block,
            tool_call_id,
            _stream_duration,
            _is_tool_error,
            _summary,
        )
    if tui is not None:
        tui.call_from_thread(
            tui.mark_plan_done,
            tool_call_id,
            _is_tool_error,
            _dur_ms_off,
        )
    return
```

The same split happens in the normal path at `cli.py:7317-7321`,
`cli.py:7459`, and `cli.py:7470`. As a result, `_tool_views_by_id` can retain
completed records after real tool completion. Tests exercise
`complete_tool_call()` directly, but the production path bypasses it.

### Fix

Move all terminal TUI completion calls through `tui.complete_tool_call()`.
`cli._on_tool_complete()` remains responsible for parsing diffs, result lines,
summary data, workspace tracking, and non-TUI prompt-toolkit printing. It must
not call `close_streaming_tool_block*()` or `mark_plan_done()` directly.

**Variable pre-initialization required.** Before the diff try-block in
`_on_tool_complete`, initialize:

```python
display_lines: list[str] = []
_result_lines: list[str] | None = None
header_stats = None
_will_mount_preview = False
```

This ensures all variables referenced in the `complete_tool_call` call are
defined regardless of which code path runs.

**Non-streaming static diff exception.** The path at cli.py:7322–7338
(`_will_mount_preview=True` but not a streaming file tool) calls
`tui.remove_streaming_tool_block(tool_call_id)` then `tui.mount_tool_block("diff", ...)`.
Keep `remove_streaming_tool_block` in place for that path; `complete_tool_call`'s
internal `close_streaming_tool_block` will be a no-op (block already removed)
and plan marking will still fire.

Required call pattern for all paths that reach TUI:

```python
tui.call_from_thread(
    tui.complete_tool_call,
    tool_call_id,
    function_name,
    function_args if isinstance(function_args, dict) else {},
    function_result,
    is_error=_is_tool_error,
    summary=_summary,
    diff_lines=display_lines if display_lines else None,
    header_stats=header_stats,
    result_lines=_result_lines,
    duration=_stream_duration,
)
```

(`display_lines` is the local variable populated by `render_captured_diff_preview`;
`_result_lines` is computed inside `if _was_streaming and not _will_mount_preview:`
before this call.)

Add an optional `duration: str | None = None` keyword to
`ToolRenderingService.complete_tool_call()`. When supplied, use it instead of
inferring duration from the block. This preserves the CLI’s existing duration
based on `_stream_start_times`.

`complete_tool_call()` must:

- Set the view state to `COMPLETING` when a view exists.
- Close the streaming block or merge the diff.
- Mark the plan entry done or error.
- Set `_turn_tool_calls[tool_call_id].dur_ms` and `.is_error`.
- Remove the view from `_tool_views_by_id`.
- Remain idempotent for duplicate completions.
- Still mark the plan done for unknown IDs, because a start callback can be
  skipped or delayed.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| `tool_progress_mode == "off"` | Started view exists | View removed, plan marked done, streaming block closed without preview. |
| Diff result | Streaming file tool with active block | Diff lines merge into the streaming block, view removed, plan marked done. |
| Diff result | Non-streaming or non-file: static child diff | `remove_streaming_tool_block` fires first (block removed from active map); `complete_tool_call`'s internal close is a no-op; plan marked done. |
| Search or web result | No live output callback | Result lines append before close, view removed, plan marked done. |
| Duplicate completion | View already terminal or absent | No duplicate close, plan remains terminal. |
| Unknown completion | No view exists | Plan row can still move from pending or running to done. |

### Tests (5)

- `test_cli_completion_uses_complete_tool_call_off_mode` — `_on_tool_complete`
  schedules `complete_tool_call` and does not schedule `close_streaming_tool_block`
  or `mark_plan_done`.
- `test_cli_completion_uses_complete_tool_call_diff_mode` — file diff path passes
  `diff_lines`, `header_stats`, `summary`, `duration`, and `is_error`.
- `test_cli_completion_uses_complete_tool_call_result_lines` — search/web result
  path passes `result_lines` for blob-style output.
- `test_complete_tool_call_removes_real_started_view` — service start plus
  completion removes `_tool_views_by_id[tool_call_id]`.
- `test_complete_tool_call_unknown_id_marks_plan_done` — unknown completion still
  updates a pending plan entry.

---

## SM-HIGH-02 — Buffer generation-argument deltas in the service

### Problem

`cli._on_tool_gen_start()` schedules state creation onto the Textual event loop,
but `_on_tool_gen_args_delta()` immediately reads the service’s private
`_tool_views_by_gen_index` from the agent thread. If an argument delta arrives
before the event loop runs `open_tool_generation()`, that delta is dropped.

Current code:

```python
# cli.py:7047
tui.call_from_thread(tui.open_tool_generation, idx, tool_name)

# cli.py:7055-7060
svc = getattr(tui, "_svc_tools", None)
view = svc._tool_views_by_gen_index.get(idx) if svc is not None else None
block = view.block if view is not None else None
if block is None:
    return
tui.call_from_thread(block.feed_delta, delta)
```

This also violates the service boundary: the CLI reads service internals from a
non-event-loop thread.

### Fix

Add `ToolRenderingService.append_generation_args_delta()` and expose it through
`HermesApp`. The CLI must only schedule this method with `call_from_thread`;
it must not read `_tool_views_by_gen_index`.

New service fields:

```python
self._pending_gen_arg_deltas: dict[int, list[tuple[str, str]]] = {}
# keyed by gen_index; each entry is (delta, accumulated)
# tool_name is not stored — available from the view at drain time
```

New service method:

```python
def append_generation_args_delta(
    self,
    gen_index: int,
    tool_name: str,
    delta: str,
    accumulated: str,
) -> None:
    ...
```

Rules:

- If the generated view exists and has a block, apply the delta immediately.
- If the view does not exist yet, buffer `(delta, accumulated)` under
  `gen_index`.
- At the end of `open_tool_generation()`, drain buffered deltas for that index
  in order.
- For `execute_code`, call `block.feed_delta(delta)` when available.
- For `write_file`, `create_file`, and `str_replace_editor`, update progress
  from `accumulated` after feeding the delta when the block supports
  `update_progress()`.
- For tools without a gen block, keep the method a no-op after draining; do not
  log noisy warnings.
- On `start_tool_call()`, drop any buffered deltas for the adopted `gen_index`
  after draining. This prevents stale deltas from applying to a future tool that
  reuses the same provider slot.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Arg delta before gen view | Event loop has not created view | Delta buffered and later applied. |
| Arg delta after gen view | Block exists | Delta applies immediately. |
| Skill tool delta | No generated block by design | Delta drains with no warning and no crash. |
| Start follows generation | Buffer still has entries | Entries are drained or discarded; no stale carryover. |

### Tests (4)

- `test_gen_args_delta_before_generation_is_buffered_then_drained` — schedules
  delta first, opens generation second, and asserts `feed_delta()` receives it.
- `test_gen_args_delta_after_generation_applies_immediately` — direct path calls
  `feed_delta()` without buffering.
- `test_write_generation_delta_updates_progress_after_buffer_drain` — buffered
  write delta calls `update_progress(written, total)`.
- `test_cli_gen_args_delta_does_not_read_service_internals` — `_on_tool_gen_args_delta`
  schedules `append_generation_args_delta` through `call_from_thread`.

---

## SM-MED-01 — Wire tool panels into view state for invocation args

### Problem

`_wire_args()` can populate `view.block._tool_input` and
`view.panel.set_tool_args()`, but most generated and direct-start paths leave
`view.panel` as `None`.

Current code:

```python
# services/tools.py:191-201
block = msg.open_streaming_tool_block(...)
return block

# services/tools.py:689-692
if view.block is not None:
    self.app._active_streaming_blocks[tool_call_id] = view.block

# services/tools.py:756-759
self.open_streaming_tool_block(tool_call_id, label, tool_name=tool_name)
block = self.app._active_streaming_blocks.get(tool_call_id)
panel = None
```

`message_panel.open_streaming_tool_block()` stores the panel on
`block._tool_panel`, but the service does not copy it into the view. That leaves
`ToolPanel._tool_args` unset, which weakens renderer classification,
copy-invocation, grouped summaries, and context actions.

### Fix

Whenever the service receives or creates a block, immediately capture its panel:

```python
panel = getattr(block, "_tool_panel", None) if block is not None else None
view.panel = panel
```

Apply this in:

- `open_tool_generation()` after `view.block = block`. This covers all
  generated-block paths including `execute_code` and `write_file`/`create_file`
  because `open_execute_code_block()` and `open_write_file_block()` both return
  the block to `open_tool_generation()`; no changes to those methods are needed.
- The adopted path in `start_tool_call()` before `_wire_args()` (view has a block
  but view.panel is still `None` from the gen phase).
- The direct-start path after `block = self.app._active_streaming_blocks.get(tool_call_id)`,
  replacing the hardcoded `panel = None`.

Also set `panel._plan_tool_call_id = tool_call_id` in adopted generated paths
when the panel has that attribute. Direct top-level streaming already sets this
in `message_panel.py`, but generated blocks are opened before the ID is known.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Generated web search | Start adopts block | `view.panel._tool_args == args`. |
| Generated write file | Start adopts block | `panel._plan_tool_call_id == tool_call_id`. |
| Direct start | No gen record | `view.panel` points at `block._tool_panel`. |
| Child/subagent panel | Panel type is not `ToolPanel` | No crash; args wire only if `set_tool_args()` exists. |

### Tests (3)

- `test_generated_tool_wires_panel_args_from_block_backref` — generated block with
  `_tool_panel` receives `set_tool_args(args)`.
- `test_generated_panel_receives_plan_tool_call_id_on_adopt` — adopted top-level
  panel gets `_plan_tool_call_id`.
- `test_direct_start_captures_block_panel_for_args` — direct-start path stores
  `view.panel` from `block._tool_panel`.

---

## Implementation order

1. SM-HIGH-02 first — it removes cross-thread service peeking before more
   lifecycle methods move into the service.
2. SM-MED-01 second — `_wire_args()` needs `view.panel` populated to call
   `set_tool_args()`, which enables renderer classification and copy-invocation
   downstream. `complete_tool_call()` does not read `view.panel` directly.
3. SM-HIGH-01 last — once deltas and args are correctly owned by the service,
   route all terminal transitions through `complete_tool_call()`.

---

## Test file layout

```python
# tests/tui/test_tool_call_state_machine.py

class TestGenerationArgsDeltaBuffering: ...  # 4 tests
class TestPanelArgWiring: ...                # 3 tests
class TestProductionCompletionRouting: ...   # 5 tests
# Total: 12 tests
```

Prefer service-level tests with lightweight fake apps for state transitions.
Use one or two CLI adapter tests with a fake `_hermes_app` to verify callback
routing. Do not run the full TUI suite for this spec; use this test file plus
the existing targeted tool-panel tests that cover affected widgets.
