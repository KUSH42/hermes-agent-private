# Tool Calls - Lifecycle Regression Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** April 25, 2026 tool-call visualization audit: real callback
lifecycle bypasses the state machine, streamed output skips `STREAMING`, panel
args are not wired, and renderer failures are silently swallowed.
**Test file:** `tests/tui/test_tool_call_lifecycle_regression.py`
**Estimated tests:** 15

---

## Summary

Make the real TUI callback path use `ToolRenderingService` as the only
tool-call lifecycle owner. The current code has a state machine, but the
streaming callback still calls `append_streaming_line()` directly instead of
`append_tool_output()`, which bypasses the `STARTED → STREAMING` transition.
The single-`complete_tool_call` terminal path (TCL-HIGH-02) and basic panel
back-reference wiring (TCL-MED-01 core) were completed in the previous
SM-hardening spec; the remaining gaps are the streaming callback target
(TCL-HIGH-01), the `_panel_for_block` helper with parent traversal
(TCL-MED-01 helper), a `_will_mount_preview` cleanup in
`_on_tool_complete` (TCL-HIGH-02 remainder), and bare renderer-exception
swallows (TCL-MED-02).

---

## TCL-HIGH-01 - Route live output through `append_tool_output`

### Problem

`ToolRenderingService.append_tool_output()` is the only method that transitions
a view from `STARTED` to `STREAMING`, but `_on_tool_start()` registers live
terminal and execute-code output against `append_streaming_line()`.

Current code in `cli.py:7147-7150` (inside `_on_tool_start`):

```python
token = _set_cb(
    lambda line, _tid=tool_call_id: tui.call_from_thread(
        tui.append_streaming_line, _tid, line
    )
)
```

That appends text but leaves `ToolCallViewState.state == STARTED` for live
output. The state machine becomes advisory for real runs.

### Fix

Replace the streaming callback target with `append_tool_output()`.

```python
token = _set_cb(
    lambda line, _tid=tool_call_id: tui.call_from_thread(
        tui.append_tool_output, _tid, line
    )
)
```

Keep `append_streaming_line()` as a lower-level service helper. Only direct
tests and internal service methods may call it.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Terminal stdout line | Started view exists | View moves from `STARTED` to `STREAMING`; line appends. |
| Execute-code stdout line | Started view exists | View moves from `STARTED` to `STREAMING`; line appends. |
| Output line | Unknown tool ID | Warning logged; no crash. |
| Output line | Terminal state | No-op; no duplicate body append. |

### Tests (3)

- `test_terminal_stream_callback_uses_append_tool_output` - `_on_tool_start()`
  schedules `append_tool_output`, not `append_streaming_line`.
- `test_append_tool_output_transitions_started_to_streaming` - a started view
  becomes `STREAMING` after the first output line.
- `test_append_tool_output_terminal_state_noops` - completed views ignore later
  output.

---

## TCL-HIGH-02 - Remove `_will_mount_preview` from completion path

### Background (already done in SM-MED-01)

The previous SM-hardening spec (SM-MED-01) completed the single-terminal-path
refactor. Both the off-mode path and the normal close path in
`_on_tool_complete` now call `complete_tool_call()` exclusively — no direct
calls to `close_streaming_tool_block()`, `close_streaming_tool_block_with_diff()`,
or `mark_plan_done()` remain. The `duration:` keyword, the required
pre-initializations (`display_lines`, `_result_lines`, `header_stats`), and
the callback shape are all in place as of `feat/textual-migration`.

### Remaining problem

`_on_tool_complete` still carries `_will_mount_preview` (set to `True` when
`display_lines` is non-empty, used at `cli.py:7412` to gate the search/web
`_result_lines` computation). After the SM-MED-01 refactor, `_diff_display_lines`
is already captured from `display_lines` before the verbose block overwrites it,
so `bool(_diff_display_lines)` is always equivalent to the old
`_will_mount_preview` check.

Current gating at `cli.py:7412`:

```python
if _was_streaming and not _will_mount_preview:
```

### Fix

Replace `_will_mount_preview` with `bool(_diff_display_lines)`:

1. Remove the `_will_mount_preview = False` initialisation (currently at ~`cli.py:7248`).
2. Remove the `_will_mount_preview = True` assignment inside the diff block
   (~`cli.py:7289`).
3. Change the search/web gate at ~`cli.py:7412` to:

```python
if _was_streaming and not _diff_display_lines:
```

No functional change for callers; this is a dead-variable removal that
eliminates a confusing intermediate flag.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Tool completion | Active view exists | View enters `COMPLETING`, closes, leaves `_tool_views_by_id`. |
| Tool completion | No active view exists | Plan row moves from pending or running to done. |
| Search/web completion | Result arrives as one JSON blob | Result lines append before close through `complete_tool_call()`. |
| File diff completion | Streaming file block exists | Diff merges into the existing block through `complete_tool_call()`. |
| Duplicate completion | Same tool ID completes twice | Second call does not close widgets or mutate terminal plan state again. |

### Tests (5)

- `test_cli_completion_off_mode_uses_complete_tool_call_once` - off mode
  schedules only `complete_tool_call` for TUI lifecycle (regression guard).
- `test_cli_completion_diff_mode_passes_diff_to_complete_tool_call` - file diff
  path passes `diff_lines`, `header_stats`, `summary`, and `duration`
  (regression guard).
- `test_cli_completion_search_web_passes_result_lines` - search/web JSON blobs
  are passed as `result_lines` when no diff is present.
- `test_complete_tool_call_removes_active_view_and_records_turn_metadata` -
  service completion removes the active view and updates `_turn_tool_calls`.
- `test_complete_tool_call_unknown_id_marks_plan_done` - a missing view does
  not leave a plan row pending or running.

---

## TCL-MED-01 - Add `_panel_for_block` helper with parent traversal

### Background (already done in SM-MED-01)

The previous SM-hardening spec (SM-MED-01) wired the basic `_tool_panel` attr
lookup into every code path:

- `open_tool_generation()`: `view.panel = getattr(block, "_tool_panel", None)`
- Adopted path in `start_tool_call()` (lines 806–807): re-checks
  `view.panel` after ID assignment.
- Direct-start path: `panel = getattr(block, "_tool_panel", None)` (no longer
  explicitly `None`).
- `_create_write_fallback()`: returns the constructed `ToolPanel` directly.

### Remaining problem

The `_tool_panel` attr is only set when the block was created directly inside a
`ToolPanel`. Blocks created via `open_gen_block()`, `open_execute_code_block()`,
or `open_write_file_block()` and later adopted may not carry `_tool_panel` if
the panel wrapper was added after block creation. When the attr is absent,
`view.panel` remains `None`, and `_wire_args()` skips the `set_tool_args()` call,
leaving the classifier payload without query, path, command, and URL context.

A `_panel_for_block()` helper that walks the DOM parent chain provides a
reliable fallback for these cases.

### Fix

Add a helper on `ToolRenderingService`:

```python
def _panel_for_block(self, block: Any | None) -> Any | None:
    ...
```

The helper must:

- Return `getattr(block, "_tool_panel", None)` when present.
- Otherwise check `block.parent`, then `block.parent.parent`, returning the
  first widget whose class name is one of `ToolPanel`, `ChildPanel`, or
  `SubAgentPanel` (check `type(w).__name__` to avoid hard imports).
- Return `None` without logging if the block is not mounted yet (i.e.,
  `block.parent` is `None`).

Use this helper in place of the bare `getattr(block, "_tool_panel", None)` call:

- At the end of `open_tool_generation()` after `view.block = block`.
- In the adopted path in `start_tool_call()` before `_wire_args(view, args)`.
- In the direct-start path after `open_streaming_tool_block()`.
- In `_create_write_fallback()` before returning (the constructed `ToolPanel`
  already becomes `panel`, so this is a no-op that keeps the call-site
  consistent).

After `_wire_args()`, both `view.block._tool_input` and
`view.panel._tool_args` must contain copies of the original args when a panel
is discoverable.

### Behavior table

| Tool path | Expected panel state |
|-----------|----------------------|
| Generated web/search block | `view.panel` points to the mounted `ToolPanel`. |
| Direct-start web/search block | `view.panel` points to the mounted `ToolPanel`. |
| Child tool under subagent | `view.panel` points to the `ChildPanel` wrapper (found via `block.parent` or `block.parent.parent`, whichever is a `ChildPanel`). |
| Write fallback | `view.panel._plan_tool_call_id == tool_call_id` and args are set. |

### Tests (4)

- `test_generated_tool_start_sets_panel_tool_args` - adopted generated block
  wires args into `ToolPanel`.
- `test_direct_start_sets_panel_tool_args` - no-generation path wires args into
  `ToolPanel`.
- `test_panel_for_block_traverses_parent_chain` - mock block with no
  `_tool_panel` attr but whose `.parent` is a mock `ToolPanel`; helper returns
  the parent. Requires no real DOM — plain mock objects suffice.
- `test_panel_for_block_handles_unmounted_block_without_warning` - helper
  returns `None` for an unmounted block and does not log noise.

---

## TCL-MED-02 - Replace swallowed renderer exceptions with debug logs

### Problem

The tool panel classifier and renderer swap hide failures behind broad
swallows. In `tool_panel/_completion.py` (~lines 192 and 218):

```python
try:
    ...
except Exception:
    pass
```

The renderer is visibly broken in screenshots, but these paths suppress the
diagnostic information needed to identify which renderer or payload failed.
This also violates the project rule that every `except` block must re-raise,
log with `exc_info=True`, or include an explicit swallow comment.

### Fix

Add a module logger to `hermes_cli/tui/tool_panel/_completion.py`:

```python
import logging

logger = logging.getLogger(__name__)
```

Replace broad swallows in classifier and renderer swap paths with debug logs:

```python
except Exception:
    logger.debug("Tool output classification failed", exc_info=True)
```

```python
except Exception:
    logger.debug(
        "Tool body renderer swap failed for renderer=%r kind=%r",
        new_renderer_cls,
        getattr(cls_result, "kind", None),
        exc_info=True,
    )
```

Do not make renderer failure user-visible in this spec. The fallback remains
the existing body.

### Tests (3)

- `test_classifier_exception_logs_debug_exc_info` - forced classifier failure
  logs one debug record with exception info.
- `test_renderer_swap_exception_logs_debug_exc_info` - forced renderer failure
  logs the renderer class and has exception info.
- `test_renderer_swap_failure_keeps_old_block` - existing fallback behavior is
  preserved after logging is added.

---

## Implementation order

1. TCL-MED-02 first - logging makes later renderer and state failures visible.
2. TCL-MED-01 second - `_panel_for_block` helper must be in place before
   completion builds classifier payloads that depend on wired args.
3. TCL-HIGH-01 third - live output must enter the state machine before
   completion can enforce terminal transitions.
4. TCL-HIGH-02 last - dead-variable cleanup (`_will_mount_preview`) once the
   other paths are correct; its regression tests guard against re-introducing
   the split paths.

---

## Test file layout

```python
# tests/tui/test_tool_call_lifecycle_regression.py

class TestLiveOutputLifecycle: ...      # 3 tests  (TCL-HIGH-01)
class TestCompletionLifecycle: ...      # 5 tests  (TCL-HIGH-02 regression + new)
class TestPanelArgumentWiring: ...      # 4 tests  (TCL-MED-01)
class TestRendererExceptionLogging: ... # 3 tests  (TCL-MED-02)
# Total: 15 tests
```

Use lightweight service fixtures and targeted `HermesCLI.__new__()` mocks.
Use mounted Textual app tests only for the panel lookup cases that require a
real DOM.
