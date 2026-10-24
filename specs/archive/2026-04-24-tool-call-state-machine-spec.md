# Tool Calls — Unified State Machine Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** Tool-call system design + UI/UX audit findings from 2026-04-24
**Test file:** `tests/tui/test_tool_call_state_machine.py`
**Estimated tests:** 29

---

## Summary

Introduce a single event-loop-owned tool-call state machine that owns every TUI
view of a tool call: generation placeholder, invocation args, live streaming
body, plan row, `/tools` overlay record, status phase, nesting, completion, and
cleanup. The current system has two lifecycle paths, one for generation-time
blocks and one for start-time blocks. That split makes real streamed calls
bypass metadata, nesting, phase, and args wiring that tests cover only through
direct service calls.

---

## SM-01 — Add a single tool-call lifecycle model

### Problem

`hermes_cli/tui/services/tools.py:146-156` opens generation-time blocks through
`open_gen_block()` without creating a `_ToolCallRecord`, setting `TOOL_EXEC`,
tracking `_open_tool_count`, assigning parent/child relationships, or storing
invocation args.

```python
def open_gen_block(self, tool_name: str) -> "Any | None":
    output = self._get_output_panel()
    if output is None:
        return None
    msg = output.current_message or output.new_message()
    block = msg.open_streaming_tool_block(label=get_display_name(tool_name), tool_name=tool_name)
    self.app._browse_total += 1
    if not output._user_scrolled_up:
        self.app.call_after_refresh(output.scroll_end, animate=False)
    return block
```

`cli.py:7278-7285` later rekeys that block directly on the CLI side, bypassing
the service method that does the missing work.

```python
block = self._pending_gen_queue.pop(0) if self._pending_gen_queue else None

if block is not None:
    tui._active_streaming_blocks[tool_call_id] = block
    self._update_block_label(block, function_name, function_args)
```

### Fix

Add a state model in `hermes_cli/tui/services/tools.py`. It is event-loop-only
and all TUI mutations go through `ToolRenderingService`.

```python
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

class ToolCallState(str, Enum):
    GENERATED = "generated"     # model is still generating tool args
    STARTED = "started"         # tool handler has started
    STREAMING = "streaming"     # output body is receiving lines
    COMPLETING = "completing"   # result parsing / diff merge in progress
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"
    REMOVED = "removed"

@dataclass
class ToolCallViewState:
    tool_call_id: str | None
    gen_index: int | None
    tool_name: str
    label: str
    args: dict[str, Any]
    state: ToolCallState
    block: Any | None
    panel: Any | None
    parent_tool_call_id: str | None
    category: str
    depth: int
    start_s: float
    dur_ms: int | None = None
    is_error: bool = False
    error_kind: str | None = None
    children: list[str] = field(default_factory=list)
```

Replace the split dictionaries with two indexes over the same records:

```python
self._tool_views_by_id: dict[str, ToolCallViewState] = {}
self._tool_views_by_gen_index: dict[int, ToolCallViewState] = {}
```

Indexing rules:
- `_tool_views_by_gen_index` stores **only** records created by `open_tool_generation()`.
  Records created directly by `start_tool_call()` (no prior gen-start) have
  `gen_index=None` and are **not** inserted into this dict.
- `_tool_views_by_id` stores **all** records once a `tool_call_id` is assigned.
  `GENERATED` records have no `tool_call_id` and are absent from this dict until adopted.
- Records that reach a terminal state (`DONE`, `ERROR`, `CANCELLED`) are **removed**
  from both active indexes but retained as immutable snapshots until the turn is
  cleared. `REMOVED` records are deleted entirely.

`ToolCallViewState.panel` stores the `ToolPanel` wrapper widget. It is mounted via
the parent `MessagePanel._mount_nonprose_block()`. Do not confuse with `MessagePanel`.

Keep `_turn_tool_calls` as a compatibility projection for existing overlay code
until the migration finishes. `current_turn_tool_calls()` must read from
`_tool_views_by_id`, not from generation-side ad hoc state.

### Behavior table

| Event | Existing view | Expected transition |
|-------|---------------|---------------------|
| `tool_gen_start(idx, name)` | none | create `GENERATED` record keyed by `idx` |
| `tool_start(id, name, args)` | generated record exists | attach `id`, args, parent, depth; transition to `STARTED` |
| `tool_start(id, name, args)` | no generated record | create record directly in `STARTED` |
| first output line | `STARTED` record | transition to `STREAMING` |
| `append_tool_output` on `STREAMING` | streaming record | append line; no state change |
| `append_tool_output` on terminal state | any terminal record | no-op (idempotent) |
| `append_tool_output` on unknown id | — | no-op (log warning) |
| tool complete success | any active record | enter `COMPLETING` (transient); perform diff/parse sync; exit to `DONE` |
| tool complete error | any active record | enter `COMPLETING` (transient); perform diff/parse sync; exit to `ERROR` |
| `complete_tool_call` on terminal state | terminal record | no-op (idempotent) |
| interrupt before start | `GENERATED` record | transition to `CANCELLED`; remove from active indexes; retain snapshot |
| interrupt in flight | `STARTED` or `STREAMING` record | transition to `CANCELLED`; remove from active indexes; retain snapshot |
| explicit remove | any non-terminal record | transition to `REMOVED`; remove panel; delete record entirely |

`COMPLETING` is a transient internal state. `complete_tool_call()` enters it,
performs all diff-merge and result-parsing work synchronously on the Textual event
loop, then exits to `DONE` or `ERROR` before returning. External callers never
observe `COMPLETING` as a stable resting state.

### Tests (7)

- `test_gen_start_creates_generated_record` — `open_tool_generation()` creates
  one record keyed by generation index and no `tool_call_id`.
- `test_start_adopts_generated_record` — `start_tool_call()` assigns
  `tool_call_id`, args, active block, and active panel to the existing record.
- `test_start_without_generation_creates_record` — non-streaming or provider
  paths that skip gen-start still produce a complete record.
- `test_current_turn_tool_calls_reads_state_machine` — overlay snapshot includes
  records created by the generation path.
- `test_state_machine_sets_tool_exec_phase_on_start` — start moves the app
  phase to `TOOL_EXEC`.
- `test_state_machine_reverts_phase_after_last_complete` — last terminal state
  returns phase to `REASONING` when agent is still running.
- `test_removed_state_deletes_active_indexes` — removed records disappear from
  active maps and cannot receive lines.

---

## SM-02 — Move generation/start lifecycle out of `cli.py`

### Problem

The CLI callback layer owns lifecycle details that belong to the TUI service:
pending gen queues, generated block selection, direct mutation of
`tui._active_streaming_blocks`, label updates, and patch de-duplication.

Concrete sites:

- `cli.py:7045-7078` opens generated blocks and stores them in CLI-owned queues.
- `cli.py:7182-7300` finds generated blocks, adopts them, and creates fallback
  blocks.
- `cli.py:7303-7318` tracks active stream IDs and callback tokens outside the
  state model.

### Fix

Add event methods on `ToolRenderingService`. The CLI callback layer only
forwards provider events with parsed data.

```python
def open_tool_generation(self, gen_index: int, tool_name: str) -> None: ...
# Returns None. Callers must not capture a block reference from this call.
# All subsequent block access goes through the state machine lookup.

def start_tool_call(
    self,
    tool_call_id: str,
    tool_name: str,
    args: dict[str, Any] | None,   # None and {} are both valid; treated as empty dict
) -> None: ...
# If a GENERATED record exists for a pending gen_index, adopts it (assigns
# tool_call_id, args, parent, depth) and transitions it to STARTED.
# Adopted records retain their original gen_index and stay indexed in
# _tool_views_by_gen_index; they are additionally inserted into _tool_views_by_id.
# If no GENERATED record exists, creates a new record directly in STARTED with
# gen_index=None (not inserted into _tool_views_by_gen_index).

def append_tool_output(self, tool_call_id: str, line: str) -> None: ...
# Transitions STARTED → STREAMING on first call. Appends line on subsequent
# calls while state is STREAMING. No-op (idempotent) on terminal state.
# No-op with warning log if tool_call_id is unknown. Ignores empty lines.

def complete_tool_call(
    self,
    tool_call_id: str,
    tool_name: str,
    args: dict[str, Any],
    raw_result: str,               # required; must be non-empty string
    *,
    is_error: bool,                # required; True → ERROR terminal, False → DONE
    summary: Any | None,           # optional UX affordance; None is valid
    diff_lines: list[str] | None = None,    # file-tool only; None for others
    header_stats: Any | None = None,        # file-tool only; None for others
    result_lines: list[str] | None = None,  # verbose preview; None suppresses
) -> None: ...
# Enters COMPLETING (transient), performs diff/parse sync, exits to DONE or ERROR.
# Idempotent: no-op if record is already in a terminal state.

def cancel_tool_call(self, tool_call_id: str | None = None, gen_index: int | None = None) -> None: ...
# Lookup order: tool_call_id takes precedence over gen_index.
# Raises ValueError if both are None.
# No-op with warning log if no matching record exists.
# Transitions matching record to CANCELLED, removes from active indexes, retains snapshot.
```

`HermesCLI._on_tool_gen_start()` becomes a thin adapter:

```python
tui.call_from_thread(tui.open_tool_generation, idx, tool_name)
# Do NOT capture a return value — the block is owned by the service.
```

`HermesCLI._on_tool_start()` becomes a thin adapter plus non-UI work:

```python
tui.call_from_thread(tui.start_tool_call, tool_call_id, function_name, dict(function_args))
```

Keep edit snapshot capture, terminal streaming callback registration, and voice
beep behavior in `cli.py`. Move all DOM creation, generated-block adoption,
record mutation, PlanPanel transitions, status phase, nesting, args display,
and active-block indexing into `ToolRenderingService`.

### Behavior table

| Current owner | New owner |
|---------------|-----------|
| `_pending_gen_queue` in `cli.py` | `_tool_views_by_gen_index` in service |
| direct `tui._active_streaming_blocks[id] = block` | `start_tool_call()` |
| `_update_block_label()` in `cli.py` | service helper used during adoption |
| PlanPanel `mark_plan_running()` call in `cli.py` | `start_tool_call()` |
| PlanPanel `mark_plan_done()` call in `cli.py` | `complete_tool_call()` |
| generation fallback widgets | service factory methods |

### Tests (5)

- `test_cli_gen_start_forwards_only` — `_on_tool_gen_start()` calls
  `open_tool_generation()` and does not mutate CLI generation queues.
- `test_cli_tool_start_forwards_only` — `_on_tool_start()` calls
  `start_tool_call()` for UI state and still captures edit snapshots.
- `test_generated_execute_code_adopted_by_service` — execute-code gen block is
  adopted into the record and receives finalized code.
- `test_generated_write_file_adopted_by_service` — write-file gen block is
  adopted and receives the final path.
- `test_regular_tool_adopted_by_service` — a generated generic block receives
  final label, args, panel, and active map entry.

---

## SM-03 — Wire invocation args into the actual panel and block

### Problem

`StreamingToolBlock` supports `tool_input`, and completion uses it to render
secondary args:

```python
def __init__(..., tool_input: "dict | None" = None, ...):
    self._tool_input = tool_input
```

`ToolPanel.set_tool_args()` exists:

```python
def set_tool_args(self, args: dict | None) -> None:
    self._tool_args = args
    header = getattr(self._block, "_header", None)
    if header is not None:
        header.refresh()
```

The real callback path creates or adopts blocks without passing args to either
object. Tests that instantiate `StreamingToolBlock(tool_input={...})` pass, but
real tool calls lose this UX affordance.

### Fix

When `start_tool_call()` adopts or creates a view:

1. Store a shallow copy of args on `ToolCallViewState.args`.
2. Set `block._tool_input = dict(args)` when the block has that attribute.
3. Call `panel.set_tool_args(dict(args))` when the panel exposes it.
4. Refresh the header after args are attached.

```python
args_copy = dict(args or {})
view.args = args_copy
if view.block is not None and hasattr(view.block, "_tool_input"):
    view.block._tool_input = args_copy
if view.panel is not None and hasattr(view.panel, "set_tool_args"):
    view.panel.set_tool_args(args_copy)
```

### Behavior table

| Tool | Args | Expected visible effect |
|------|------|-------------------------|
| `web_search` | `{"query": "AI", "num_results": 5}` | completed body shows secondary args row for `num_results` |
| `terminal` | `{"command": "pytest -q"}` | no secondary args row because command is primary |
| `read_file` | `{"path": "app.py"}` | no secondary args row; `path` is primary and already in the header chip/label via existing rendering |
| `skill_view` | `{"name": "tui-development"}` | compact header can show skill name |

### Tests (4)

- `test_start_sets_block_tool_input` — generated and fallback blocks receive a
  copy of args.
- `test_start_calls_panel_set_tool_args` — panel args are stored for renderer
  classification.
- `test_real_web_search_completion_renders_secondary_args` — no manual
  `StreamingToolBlock(tool_input=...)` setup is needed.
- `test_args_are_copied_not_shared` — mutating the original args after start
  does not alter the stored view state.

---

## SM-04 — Complete records as soon as each concurrent tool finishes

### Problem

`run_agent.py:6392-6401` waits for all concurrent futures before any UI
completion callback runs. `run_agent.py:6410-6473` then emits completion
callbacks in original order. Fast tools continue to display as running until
the slowest tool finishes.

```python
with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
    futures = []
    for i, (tc, name, args) in enumerate(parsed_calls):
        f = executor.submit(_run_tool, i, tc, name, args)
        futures.append(f)

    concurrent.futures.wait(futures)

for i, (tc, name, args) in enumerate(parsed_calls):
    ...
    self.tool_complete_callback(tc.id, name, args, function_result)
```

### Fix

Preserve ordered message append, but emit UI completion events as each future
finishes.

Implementation requirements:

- Keep `results[index]` as the ordered storage for final tool messages.
- Map each future to `(index, tool_call, function_name, function_args)`.
- Use `concurrent.futures.as_completed(futures)` to call
  `tool_progress_callback("tool.completed", ...)` and
  `tool_complete_callback(...)` immediately.
- Keep `messages.append(...)` in the original ordered post-processing loop.
- Do not call completion callbacks twice.

```python
future_meta = {
    executor.submit(_run_tool, i, tc, name, args): (i, tc, name, args)
    for i, (tc, name, args) in enumerate(parsed_calls)
}
# Pass future_meta (a dict) directly to as_completed — it iterates over dict keys
# (the futures). All futures in the dict were created in this scope so no
# untracked futures can appear.
for future in concurrent.futures.as_completed(future_meta):
    i, tc, name, args = future_meta[future]
    try:
        future.result()  # surface unhandled exceptions from _run_tool
    except Exception:
        pass  # _run_tool stores error in results[i]; is_error flag handles UX
    _, _, function_result, tool_duration, is_error = results[i]
    emit_completion_callbacks(tc.id, name, args, function_result, tool_duration, is_error)
```

Preconditions:
- `_run_tool` must always write `results[i]` (even on error) before returning or
  raising. If it can raise without writing, guard with a default before reading.
- `parsed_calls` must not be modified between dict construction and loop end.

### Behavior table

| Tool A duration | Tool B duration | UI completion order | Message append order |
|-----------------|-----------------|---------------------|----------------------|
| 50 ms | 500 ms | A then B | original model order |
| 500 ms | 50 ms | B then A | original model order |
| A raises | B succeeds | A error callback, B success callback | original model order |

### Tests (5)

- `test_concurrent_completion_callback_fires_when_future_finishes` — fast tool
  completion callback fires before slow tool returns.
- `test_concurrent_message_order_still_matches_tool_order` — final messages
  remain ordered by original tool-call order.
- `test_concurrent_completion_callback_not_duplicated` — each tool ID appears
  exactly once in completion callbacks.
- `test_concurrent_plan_rows_finish_independently` — PlanPanel state changes as
  each callback fires, not after the whole batch.
- `test_concurrent_error_tool_fires_error_callback_sibling_still_completes` —
  when tool A raises, A receives an error callback with `is_error=True` and tool B
  still receives its success callback; neither callback is skipped.

---

## SM-05 — Make completion and cancellation independent of preview mode

### Problem

`cli.py:7395-7399` returns early when `display.tool_progress == "off"`. The
PlanPanel done transition at `cli.py:7595-7604` is below that return, so plan
entries can remain `RUNNING`.

```python
if self.tool_progress_mode == "off":
    if tui is not None and _was_streaming:
        tui.call_from_thread(tui.close_streaming_tool_block, tool_call_id, _stream_duration, _is_tool_error, _summary)
    return
```

`ToolRenderingService.mark_plan_done()` also only transitions from `RUNNING`.
If the start callback was skipped, delayed, or raced with completion, the row
stays `PENDING`.

```python
if call.tool_call_id == tool_call_id and call.state == PlanState.RUNNING:
    items[i] = call.as_done(is_error=is_error)
```

### Fix

Completion state is mandatory; preview rendering is optional.

1. Move PlanPanel completion into `ToolRenderingService.complete_tool_call()`.
2. Run it regardless of `display.tool_progress`.
3. Allow `mark_plan_done()` to transition from both `PENDING` and `RUNNING`.
4. Add `cancel_plan_call()` for generated or skipped tools.

```python
if call.tool_call_id == tool_call_id and call.state in (PlanState.PENDING, PlanState.RUNNING):
    items[i] = call.as_done(is_error=is_error)
```

Preview-mode behavior remains:

- `off`: complete the header and state records, but do not mount body previews
  (no `result_lines` widget, no diff preview, no summary widget).
- `new`: show live headers and final summary chip only; skip code/read/terminal
  body content (no `result_lines` widget for those categories).
- `all`: show summary chip and result body for all tools; skip verbose
  read/terminal output beyond the default truncation threshold.
- `verbose`: show summary chip, result body, and full verbose output for
  code, read, and terminal tools (no truncation).

### Behavior table

| Mode | State completed | Plan done | Header completed | Preview body |
|------|-----------------|-----------|------------------|--------------|
| `off` | yes | yes | yes | none — no body widgets mounted |
| `new` | yes | yes | yes | summary chip only; no result_lines body |
| `all` | yes | yes | yes | summary chip + truncated result_lines body |
| `verbose` | yes | yes | yes | summary chip + full result_lines body |

### Tests (4)

- `test_tool_progress_off_still_marks_plan_done` — off mode cannot leave a
  running row.
- `test_mark_plan_done_accepts_pending` — pending row completes if start was
  skipped or delayed.
- `test_cancelled_generated_tool_marks_cancelled` — interrupt before start
  updates PlanPanel as cancelled.
- `test_preview_mode_does_not_change_state_machine_terminal_state` — all modes
  produce the same terminal state for the same result.

---

## SM-06 — Provide fallback widgets for write tools

### Problem

`cli.py:7254-7276` handles `write_file` and `create_file` only when a generated
`WriteFileBlock` already exists. If gen-start did not create a block, the code
still tracks the tool as active but no panel exists for completion.

```python
elif function_name in ("write_file", "create_file"):
    if tool_call_id in tui._active_streaming_blocks:
        return
    block = None
    ...
    if block is not None:
        ...
        tui._active_streaming_blocks[tool_call_id] = block
        if path:
            tui.call_from_thread(block.set_final_path, path)
    # Track tool (shared code below — no streaming callback for write_file)
```

### Fix

Move write-tool fallback creation into `ToolRenderingService.start_tool_call()`.
The fallback must mirror execute-code fallback semantics:

1. Determine `path` from args: key `"path"` for `write_file` and `create_file`;
   key `"path"` for `str_replace_editor` (the editor passes path as the first
   positional arg under key `"path"`; fall back to `""` if absent).
2. Create a `WriteFileBlock(path=path or "")`. Wrap it in `ToolPanel` with
   `category="file_tools"` (same as generated write-file blocks).
3. Set `panel._plan_tool_call_id = tool_call_id`.
4. Mount it through `MessagePanel._mount_nonprose_block()`.
5. Register the block and panel in the state machine record.
6. Attach args with SM-03.

This fallback applies to `write_file`, `create_file`, and
`str_replace_editor` when no generated block exists. Execute-code fallback
(`execute_code` / `run_code` tools) follows the same pattern with
`ExecuteCodeBlock` instead of `WriteFileBlock`; that path is pre-existing
behavior that SM-06 must not regress.

### Tests (4)

- `test_write_file_start_without_gen_creates_write_block` — fallback block is
  created and mounted.
- `test_create_file_start_without_gen_creates_write_block` — same for
  `create_file`.
- `test_str_replace_editor_start_without_gen_creates_write_block` — same for
  `str_replace_editor`.
- `test_write_fallback_sets_plan_tool_call_id` — browse and PlanPanel jumps can
  locate the panel.

---

## State transition reference

All transitions occur on the Textual event loop. Worker threads may only call
`App.call_from_thread(...)` with one of the public service methods.

```text
                 tool_gen_start
        +--------------------------------+
        |                                v
      [none] ----------------------> GENERATED ------+
        |                              |              | interrupt
        | tool_start                   | tool_start   v
        v                              v           CANCELLED
      STARTED <--------------------- STARTED
        |         (adopted from        |
        |          GENERATED)          | interrupt
        | append output                v
        v                           CANCELLED
      STREAMING
        |                              |
        |                              | interrupt
        | tool_complete                v
        v                           CANCELLED
      COMPLETING  (transient — never observed externally)
        |
        +---------- success ----------> DONE
        |
        +---------- failure ----------> ERROR

      any non-terminal state ---- remove ------> REMOVED
      (COMPLETING cannot be interrupted — it runs synchronously to completion)
```

Terminal states are `DONE`, `ERROR`, `CANCELLED`, and `REMOVED`. On reaching
a terminal state, the record is removed from all active indexes. `DONE`,
`ERROR`, and `CANCELLED` records are retained as immutable snapshots for
`current_turn_tool_calls()`. `REMOVED` records are deleted entirely.

---

## Implementation order

1. SM-01 first — the data model is the dependency for every later issue.
2. SM-02 second — move existing generation/start behavior onto the model before
   adding new semantics.
3. SM-03 third — args wiring depends on start adoption being centralized.
4. SM-05 fourth — completion semantics (idempotency, PlanPanel) must be correct
   before fallback blocks can be completed reliably.
5. SM-06 fifth — write fallback creation depends on the centralized start path
   (SM-02) and completion being idempotent (SM-05).
6. SM-04 last — concurrent callback timing becomes safe after completion is
   idempotent and state-owned.

---

## Test file layout

```python
# tests/tui/test_tool_call_state_machine.py

class TestStateModel: ...          # 7 tests  (SM-01)
class TestCliAdapters: ...         # 5 tests  (SM-02)
class TestArgsWiring: ...          # 4 tests  (SM-03)
class TestCompletionModes: ...     # 4 tests  (SM-05)
class TestWriteFallbacks: ...      # 4 tests  (SM-06)
class TestConcurrentCompletion: ...# 5 tests  (SM-04)
# Total: 29 tests
```

Use mounted `HermesApp.run_test()` only for DOM assertions that require
`MessagePanel`, `ToolPanel`, or `WriteFileBlock` to exist. Use lightweight fake
apps and service instances for pure state transitions. Do not run the full TUI
suite; run this file and any directly affected existing targeted files:

```bash
source venv/bin/activate
python -m pytest tests/tui/test_tool_call_state_machine.py -q
python -m pytest tests/tui/test_tool_output_integration.py tests/tui/test_tools_overlay.py tests/tui/test_plan_state_transitions.py -q
python -m pytest tests/run_agent/test_run_agent.py::TestConcurrentToolExecution -q
```
