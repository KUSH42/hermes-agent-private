# Tool Calls — System Audit Follow-Up Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Tool-call system design audit, state-machine gaps, and UI/UX
findings from the April 25, 2026 screenshot review.
**Test file:** `tests/tui/test_tool_call_system_audit_followup.py`
**Estimated tests:** 22

---

## Summary

Make the TUI tool-call state machine the authoritative lifecycle source for
tool panels, PlanPanel rows, status phase, nameplate motion, and approval
blocking states. The current code still lets several real callback paths mutate
legacy streaming structures directly, so visual state can disagree with the
state machine. This spec closes those gaps and sharpens the UI hierarchy so the
active blocker is clear.

---

## TCS-HIGH-01 — Route live output and completion through the state machine

### Problem

`ToolRenderingService` defines `append_tool_output()` and `complete_tool_call()`,
but normal CLI execution still uses the legacy streaming methods directly.
That makes `ToolCallState.STREAMING`, `COMPLETING`, `DONE`, and `ERROR`
advisory for real TUI runs.

Current output callback (inside `_on_tool_start`, terminal/execute_code branch):

```python
token = _set_cb(
    lambda line, _tid=tool_call_id: tui.call_from_thread(
        tui.append_streaming_line, _tid, line
    )
)
```

Current completion paths (inside `_on_tool_complete`):

```python
# off-mode path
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

```python
# streaming + file-tool diff path (was_streaming=True, diff present)
tui.call_from_thread(
    tui.close_streaming_tool_block_with_diff,
    tool_call_id,
    _stream_duration,
    _is_tool_error,
    display_lines,
    header_stats,
    _summary,
)

# non-streaming or no-diff streaming close
tui.call_from_thread(
    tui.close_streaming_tool_block,
    tool_call_id,
    _stream_duration,
    _is_tool_error,
    _summary,
    _result_lines,
)

# plan update — always at end
tui.call_from_thread(
    tui.mark_plan_done,
    tool_call_id,
    _is_tool_error,
    _dur_ms_plan,
)
```

The service path removes `_tool_views_by_id` records only in
`complete_tool_call()`:

```python
if view is not None:
    view.state = ToolCallState.ERROR if is_error else ToolCallState.DONE
    view.is_error = is_error
    self._tool_views_by_id.pop(tool_call_id, None)
```

The real callback path can leave an active state-machine view until turn reset.

### Fix

Update `cli._on_tool_start()` and `cli._on_tool_complete()` so the TUI state
machine is the only lifecycle path.

Required changes:

- Replace the terminal and execute-code streaming callback with
  `tui.append_tool_output`.
- Replace all direct calls to `close_streaming_tool_block`,
  `close_streaming_tool_block_with_diff`, and `mark_plan_done` in
  `_on_tool_complete()` with one call to `tui.complete_tool_call`. Remove the
  `_will_mount_preview` flag and the trailing `mark_plan_done` call; both are
  subsumed by `complete_tool_call`.
- **Carve-out: static child diff block.** When `_was_streaming=False` and diff
  text exists, the code calls `remove_streaming_tool_block` (if there was a
  block) then `mount_tool_block("diff", ...)`. This path mounts a child block
  and does not complete a streaming block. Keep `mount_tool_block` here but
  replace the trailing `mark_plan_done` with a single
  `tui.call_from_thread(tui.complete_tool_call, ...)` with
  `diff_lines=None` — `complete_tool_call` handles PlanPanel and view state
  even when no streaming block is present.
- Keep diff parsing, summary parsing, result-line extraction, and workspace
  tracking in `cli.py`.
- Add `duration: str | None = None` to `complete_tool_call()`. When supplied,
  it must override the inferred block duration (`_stream_started_at` path).
  `_stream_duration` is already a string such as `"1.2s"` or `"450ms"` and is
  passed verbatim.
- Make `complete_tool_call()` set `_turn_tool_calls[tool_call_id].dur_ms` and
  `.is_error` even when the block has already been removed.
- Preserve idempotency: a second completion for the same `tool_call_id` must not
  re-close widgets or alter terminal PlanPanel state.

Required completion call shape:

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

`display_lines`, `_result_lines`, and `header_stats` must be initialized to
`None` (or `[]` for `display_lines`) before the diff parsing block so that
every code path can call `complete_tool_call` with consistent keyword
arguments. The `_will_mount_preview` flag is removed; whether to pass
`diff_lines` is determined solely by whether `display_lines` is non-empty.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Terminal stdout line | Active started view exists | View moves `STARTED` to `STREAMING`; line appends. |
| Execute-code output line | Active started view exists | View moves `STARTED` to `STREAMING`; line appends. |
| Tool completion | View exists | View enters `COMPLETING`, then exits to `DONE` or `ERROR`; active index is cleared. |
| Tool completion | View missing | Plan row still moves to terminal state; no widget crash. |
| Duplicate completion | View already terminal or absent | No duplicate close and no duplicate PlanPanel mutation. |
| `tool_progress_mode == "off"` | Started view exists | No preview body is mounted; state and plan still complete. |

### Tests (5)

- `test_terminal_stream_callback_uses_append_tool_output` — `_on_tool_start`
  registers a callback that schedules `append_tool_output`, not
  `append_streaming_line`.
- `test_tool_complete_off_mode_uses_complete_tool_call_once` — off mode schedules
  `complete_tool_call` and never schedules direct close or direct plan done.
- `test_tool_complete_diff_mode_uses_complete_tool_call_once` — file diff path
  passes diff lines and header stats into `complete_tool_call`.
- `test_complete_tool_call_removes_started_view_after_real_callback_shape` —
  service completion removes `_tool_views_by_id`.
- `test_complete_tool_call_unknown_id_still_marks_plan_done` — missing view does
  not leave a pending or running PlanPanel row.

---

## TCS-HIGH-02 — Make remove and cancel share terminal cleanup

### Problem

`remove_streaming_tool_block()` removes a visual block but does not update the
state-machine record, open-tool counter, status phase, active tool name,
agent-stack entry, or PlanPanel state.

Current code (`remove_streaming_tool_block` in `ToolRenderingService`):

```python
def remove_streaming_tool_block(self, tool_call_id: str) -> None:
    block = self.app._active_streaming_blocks.pop(tool_call_id, None)
    if block is None:
        return
    self.app._streaming_tool_count = len(self.app._active_streaming_blocks)
    try:
        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        body_pane = block.parent
        tool_panel = body_pane.parent if body_pane is not None else None
        if isinstance(tool_panel, _TP):
            tool_panel.remove()
        else:
            block.remove()
    except Exception:
        pass
```

Patch de-duplication can trigger this after `start_tool_call()` increments
`_open_tool_count` (inside `_on_tool_start`, patch dedup block):

```python
if function_name == "patch":
    path = args_dict.get("path", "")
    if path:
        prev_id = self._pending_patch_paths.get(path)
        if prev_id and prev_id in self._active_stream_tool_ids:
            tui.call_from_thread(tui.remove_streaming_tool_block, tool_call_id)
```

`cancel_tool_call()` has a similar incomplete cleanup path (end of
`cancel_tool_call`, after view lookup):

```python
if view.tool_call_id:
    self.app._active_streaming_blocks.pop(view.tool_call_id, None)
    self.app._streaming_tool_count = len(self.app._active_streaming_blocks)

if view.block is not None:
    try:
        view.block.remove()
    except Exception:
        pass
```

This can leave `status_phase == TOOL_EXEC` and `_open_tool_count > 0` after the
visual block is gone.

Note also that `close_streaming_tool_block` and
`close_streaming_tool_block_with_diff` both unconditionally clear
`_active_tool_name = ""`, which is a bug: if multiple tools are open, clearing
unconditionally hides the still-active tool name. `_terminalize_tool_view` must
fix this with a conditional clear (see helper contract below).

### Fix

Add one internal terminal cleanup helper and route remove, cancel, and
completion through it.

Required helper contract:

```python
def _terminalize_tool_view(
    self,
    tool_call_id: str,
    *,
    terminal_state: ToolCallState,
    is_error: bool = False,
    mark_plan: bool = True,
    remove_visual: bool = False,
    delete_view: bool = False,
    dur_ms: int | None = None,
) -> ToolCallViewState | None:
    ...
```

The helper must:

- Pop `tool_call_id` from `_active_streaming_blocks` when present.
- Update `_streaming_tool_count`.
- Decrement `_open_tool_count` exactly once for views whose state is `STARTED`
  or `STREAMING` at entry (PENDING and GENERATING views never incremented the
  counter and must not decrement it).
- Remove `tool_call_id` from `_agent_stack` if present.
- Clear `_active_tool_name` only when `_active_tool_name` equals this tool's
  label or when `_open_tool_count` drops to zero after the decrement. Do not
  clear when other tools remain open. (Fixes the existing unconditional clear
  in `close_streaming_tool_block` / `close_streaming_tool_block_with_diff`.)
- Set `status_phase` to `REASONING` when `agent_running` is true and
  `_open_tool_count == 0` after decrement; set to `IDLE` when `agent_running`
  is false and `_open_tool_count == 0`; leave unchanged when tools remain.
- Mark PlanPanel `DONE`, `ERROR`, or `CANCELLED` when `mark_plan=True`.
  `CANCELLED` maps to `PlanState.CANCELLED`.
- Update `_turn_tool_calls[tool_call_id]` with terminal status and duration.
- Remove the visual panel (the containing `ToolPanel`/`ChildPanel`, not just
  the block) only when `remove_visual=True`. Swallow `Exception` from the DOM
  remove with `logger.debug(..., exc_info=True)`.
- Remove active indexes (`_tool_views_by_id`, `_tool_views_by_gen_index`) for
  terminal views. When `delete_view=True`, also discard the view from
  `_turn_tool_calls` so it does not remain as a snapshot.
- Return the view record before mutation so callers can log it; return `None`
  when no record exists. When `delete_view=True` the returned record has
  already been removed — callers must not re-store it.

Update `cancel_tool_call` to delegate terminal cleanup to
`_terminalize_tool_view` after the view lookup and idempotency check:

```python
# replace the manual block/stream cleanup in cancel_tool_call with:
self._terminalize_tool_view(
    view.tool_call_id or "",
    terminal_state=ToolCallState.CANCELLED,
    mark_plan=True,
    remove_visual=True,
)
```

Add `mark_plan_cancelled(tool_call_id)` to mirror `mark_plan_done()`. It must
accept both `PlanState.PENDING` and `PlanState.RUNNING` source states and
transition them to `PlanState.CANCELLED`.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Duplicate patch remove | Block was opened and counted | Block is removed, open count decrements, phase reverts if no tools remain. |
| Cancel generated tool | No `tool_call_id` yet | Generated block is removed and PlanPanel pending row can become cancelled when an ID is known. |
| Cancel started tool | Active block exists | Block removed, view terminalized, phase updates, PlanPanel shows cancelled. |
| Complete after remove | Block missing, view removed | No crash, no counter drift, no duplicate phase update. |
| Remove agent tool | Tool ID is in `_agent_stack` | Stack entry is removed. |

### Tests (5)

- `test_remove_streaming_tool_block_decrements_open_count` — duplicate patch
  removal cannot strand `_open_tool_count`.
- `test_remove_streaming_tool_block_reverts_phase_when_last_tool` — phase returns
  to `REASONING` while the agent is running.
- `test_cancel_started_tool_marks_plan_cancelled` — running plan row becomes
  `CANCELLED`.
- `test_cancel_started_tool_clears_active_maps_and_agent_stack` — active maps,
  stack, and active tool name are cleaned.
- `test_complete_after_remove_is_idempotent` — completion after explicit removal
  does not decrement counters twice.

---

## TCS-HIGH-03 — Backfill identity onto adopted generated blocks

### Problem

Generated blocks are mounted before a `tool_call_id` exists. When
`start_tool_call()` adopts the generated view, it stores the block in
`_active_streaming_blocks`, but it does not backfill panel identity.

Current code:

```python
# hermes_cli/tui/services/tools.py:681-692
if view is not None:
    view.tool_call_id = tool_call_id
    view.state = ToolCallState.STARTED
    view.parent_tool_call_id = parent_id
    view.depth = depth
    self._tool_views_by_id[tool_call_id] = view

    if view.block is not None:
        self.app._active_streaming_blocks[tool_call_id] = view.block
        self.app._streaming_tool_count = len(self.app._active_streaming_blocks)
```

Direct-start panels get `_plan_tool_call_id` in `MessagePanel`, but adopted
generated panels do not:

```python
# hermes_cli/tui/widgets/message_panel.py:600
panel._plan_tool_call_id = tool_call_id
```

As a result, PlanPanel jump-to-tool and late argument rendering can be missing
for the common generation-then-start path.

### Fix

When adopting a generated view, locate the mounted panel from the block and
store it in `view.panel`.

Required adoption steps, in order (insert **before** the existing
`self._wire_args(view, args_clean)` call so that `_wire_args` can propagate
args to the now-wired panel via `view.panel.set_tool_args()`):

1. Set `view.block._tool_call_id = tool_call_id` when the block supports
   dynamic attributes (`hasattr(view.block, "__dict__")` or similar guard).
2. Resolve `panel = getattr(view.block, "_tool_panel", None)`. If absent, walk
   `view.block.parent` up to the first `ToolPanel` or `ChildPanel` ancestor.
3. Set `view.panel = panel`.
4. When `panel` is not `None`:
   - Set `panel._plan_tool_call_id = tool_call_id`.
   - Update `panel.id` to `f"tool-{tool_call_id}"` only when no other widget
     with that ID is already mounted (`self.app.query(f"#tool-{tool_call_id}")`
     returns empty). Keep the existing ID otherwise.
5. After `_wire_args` runs, call `panel.refresh()` (if `panel` is not `None`)
   so updated args and invocation copy are visible immediately.

Ensure this path works for `StreamingToolBlock`, `ExecuteCodeBlock`, and
`WriteFileBlock`. The tool-specific finalization calls (`finalize_code`,
`set_final_path`) are already scheduled by the surrounding adopted-path code
and must not be duplicated here.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Generated `web_search` starts | Block already mounted | `view.panel` is set and PlanPanel jump finds the panel. |
| Generated `execute_code` starts | Code block mounted | `finalize_code()` still runs and panel identity is set. |
| Generated `write_file` starts | Path arrives in args | Final path, tool args, and panel identity are set. |
| Existing DOM ID collision | `tool-{id}` already exists | Adoption does not crash and keeps current panel ID. |

### Tests (4)

- `test_adopted_generated_block_sets_panel_plan_tool_call_id` — generated
  `web_search` block can be found by PlanPanel jump.
- `test_adopted_generated_block_sets_view_panel` — `view.panel` is not `None`
  after adoption.
- `test_adopted_execute_code_preserves_finalize_and_identity` — code finalization
  and panel ID backfill both occur.
- `test_adopted_write_file_sets_final_path_and_identity` — generated write block
  receives final path and panel identity.

---

## TCS-MED-01 — Fix nameplate error and motion timing

### Problem

The nameplate error hook calls a missing method, then swallows the exception.

Current code:

```python
# hermes_cli/tui/widgets/__init__.py:1072-1080
def _on_error_set(self, **_) -> None:
    try:
        self._pulse_stop()
        self.remove_class("--active", "--idle")
        self.add_class("--error")
        self.refresh()
    except Exception:
        pass
```

The class defines `_stop_timer()`, not `_pulse_stop()`:

```python
# hermes_cli/tui/widgets/__init__.py:1038-1041
def _stop_timer(self) -> None:
    if self._timer:
        self._timer.stop()
        self._timer = None
```

Recent timing changes also apply a five-second duration to all morphs:

```python
# hermes_cli/tui/widgets/__init__.py:981-1003
_DECRYPT_TICKS = 150  # 5s @ 30fps
...
ticks_base = max(1, int(round(150 * self._morph_speed)))
```

Startup decrypt can be five seconds, but every active/idle morph at five
seconds makes tool-state feedback lag behind actual work.

### Fix

Split startup decrypt timing from active morph timing and fix the error hook.

Required changes:

- Replace `_pulse_stop()` with `_stop_timer()` in `_on_error_set()`.
- Add `_MORPH_TICKS = 8` (≈ 267 ms at 30 fps, well under the 500 ms cap). Use
  this constant for all active/idle morph tick bases. Do not make it
  configurable.
- Keep `_DECRYPT_TICKS = 150` for startup decrypt only; all other tick
  computations must not reference `_DECRYPT_TICKS`.
- Stop the timer when the widget enters a static idle state (one where
  `_state == _NPState.IDLE` and the configured idle effect requires no
  per-frame rendering). Specifically: stop the timer when `_effects_enabled` is
  `False` or when the idle effect is `"static"` (check `self._idle_effect`
  attribute or equivalent idle-config predicate). The timer must only run at
  30 fps when an animated effect actually needs per-frame updates.
- Replace swallowed `except Exception: pass` in nameplate lifecycle methods with
  either `logger.debug(..., exc_info=True)` or a comment that explains why the
  swallow is safe.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Error hook fires | Nameplate mounted | Timer stops, `--error` class applies, and widget refreshes. |
| Error clears | Nameplate mounted | `--error` class is removed and idle animation resumes if configured. |
| Startup | Effects enabled | Decrypt can last about five seconds. |
| Tool starts | Nameplate transitions active | Morph completes in less than 500 ms. |
| Tool ends | Nameplate transitions idle | Morph completes in less than 500 ms. |

### Tests (3)

- `test_nameplate_error_set_uses_stop_timer` — error hook stops the timer and
  adds `--error`.
- `test_nameplate_morph_ticks_are_not_decrypt_ticks` — morph base duration is
  shorter than startup decrypt duration.
- `test_nameplate_idle_does_not_force_30fps_static_timer` — static idle state
  does not run an unnecessary 30 fps timer.

---

## TCS-MED-02 — Make approval and blocker states visually authoritative

### Problem

The screenshots from April 25, 2026 show approval and tool-execution states
competing for attention. The UI can show a patch block, "thinking," and
"waiting for approval" at the same time, with the approval request visually
subordinate to tool history. Users need the active blocker to be unmistakable.

The main competing surfaces are:

- Nameplate phase in `AssistantNameplate`.
- Tool headers and live blocks in `StreamingToolBlock` and `ToolPanel`.
- Status and input bars in `StatusBar` and `HermesInput`.
- Interrupt overlay state for approval, sudo, clarify, undo, and related
  blockers.

### Fix

Introduce one blocker-aware phase projection for UI surfaces. The state machine
continues to own tool lifecycle; the interrupt overlay owns blocker payloads.
The app exposes one derived reactive attribute `ui_phase: str` in
`HermesApp` (alongside the existing `status_phase`) that prioritizes blockers
over tool and reasoning animation.

**Interface:**

```python
# HermesApp (hermes_cli/tui/app.py or the app widget file)
ui_phase: reactive[str] = reactive("idle")  # projected phase for visual widgets
```

`ui_phase` is computed and updated by a single setter
`_update_ui_phase()` that must be called whenever `status_phase` changes or
whenever the interrupt overlay becomes visible or hidden. Priority (highest
first):

1. `"blocker"` — any interrupt overlay is visible (approval, sudo, clarify,
   secret, undo, new-session, merge-confirm).
2. `"tool_exec"` — `status_phase == Phase.TOOL_EXEC`.
3. `"reasoning"` — `status_phase == Phase.REASONING`.
4. `"streaming"` — `status_phase == Phase.STREAMING`.
5. `"idle"` — fallback.

`AssistantNameplate`, `StatusBar`, and `HermesInput` must react to `ui_phase`
for visual-only decisions (pulse, label text, phase color) instead of watching
`status_phase` directly. The state machine continues to write `status_phase`
and must not be changed.

Required behavior:

- When approval, sudo, clarify, secret, undo, new-session, or merge-confirm is
  active, `ui_phase` becomes `"blocker"`. The nameplate and status bar display
  the blocker label, not "thinking" or generic tool execution.
- Active tool panels must keep their widget-level state but stop pulsing while
  `ui_phase == "blocker"`. Add a `--blocker-active` CSS class to the app root
  when the blocker is active; tool panel TCSS rules suppress animation under
  that class.
- The approval overlay or prompt area must have the strongest visual emphasis
  on screen (no additional widgets needed — the existing interrupt overlay
  `z-index` already handles stacking).
- After the blocker resolves, call `_update_ui_phase()` so `ui_phase` reverts
  to the current `status_phase`-derived value.
- Do not add new decorative surfaces. Reuse the existing interrupt overlay,
  nameplate, status bar, and tool header classes.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Approval requested | Tool block is open | Nameplate/status show approval; tool pulse pauses. |
| Approval resolves accepted | Tool remains open | Phase returns to `TOOL_EXEC`. |
| Approval resolves accepted | No tools open, agent running | Phase returns to `REASONING`. |
| Approval cancelled | No tools open | Phase returns to `IDLE` or error state as appropriate. |
| Sudo prompt requested | Tool block is open | Sudo blocker has same priority as approval. |

### Tests (3)

- `test_approval_phase_preempts_tool_exec_visual_phase` — blocker phase wins over
  `TOOL_EXEC` for status and nameplate projection.
- `test_blocker_resolution_restores_tool_exec_when_tools_open` — resolving the
  blocker returns to tool execution if `_open_tool_count > 0`.
- `test_blocker_pauses_tool_header_pulse` — active tool pulse stops while a
  blocker overlay is visible.

---

## TCS-LOW-01 — Reduce default tool-card noise during active work

### Problem

The screenshot audit shows dense tool cards with repeated hotkeys, internal
status text, and low-signal phrases such as "0 lines written" and "stalled?"
visible during active work. This makes the tool surface feel like a debugger
instead of an activity timeline.

Relevant surfaces:

- `StreamingToolBlock` microcopy and completion headers.
- `ToolHeader` action tails and duration segments.
- Collapsed/expanded affordance rows in `ToolPanel`.
- `ToolTail` and omission controls.

### Fix

Define a default-density rule for active tool cards.

Required display contract:

- Active cards show tool name, primary argument, running state, elapsed time,
  and a **compact output preview**: at most 3 lines of streaming output,
  each truncated to 120 characters with `…`. This is the default visible
  preview body; additional output is accessible via expand.
- Hotkey rows are hidden unless the panel is focused, is the keyboard-browse
  cursor target (has the `--browsed` CSS class, set by `ToolPanel` when it
  becomes the active cursor in browse mode), or has been explicitly expanded
  by the user.
- Internal diagnostic text such as "stalled?" appears only after the stall
  threshold (existing `_stall_threshold_s` attribute or equivalent); before
  that threshold the card shows a neutral in-progress label.
- Empty-success labels such as "0 lines written" must collapse to a compact
  success state (show only the completion chip + duration) unless the user
  expands the panel.
- Completed cards reveal richer actions (copy, expand, hotkey row) only when
  focused or browsed.

### Behavior table

| Input | Condition | Expected |
|-------|-----------|----------|
| Running patch | No focus | Header plus compact primary argument; no hotkey row. |
| Running read | No output yet | Shows neutral in-progress state, not "stalled?" before threshold. |
| Completed no-output success | No focus | Compact success, no noisy "0 lines" body. |
| Focused card | Has actions | Hotkeys and action hints become visible. |

### Tests (2)

- `test_active_tool_card_hides_hotkey_row_until_focus` — active unfocused card
  does not render the action row.
- `test_empty_success_tool_card_uses_compact_success_state` — completed
  successful no-output tool does not render a noisy body by default.

---

## Implementation order

1. TCS-HIGH-01 first — it makes the state machine authoritative for the normal
   output and completion paths.
2. TCS-HIGH-02 second — it prevents counter and phase drift for remove and
   cancel paths that will still happen outside normal completion.
3. TCS-HIGH-03 third — it fixes identity and navigation for generated blocks
   after the authoritative lifecycle is in place.
4. TCS-MED-01 fourth — it fixes nameplate correctness and removes slow feedback
   that makes the state fixes hard to perceive.
5. TCS-MED-02 fifth — it projects the corrected lifecycle into a clearer blocker
   hierarchy.
6. TCS-LOW-01 last — it polishes default density after state and blocker
   semantics are stable.

---

## Test file layout

```python
# tests/tui/test_tool_call_system_audit_followup.py

class TestAuthoritativeLifecycle: ...  # 5 tests
class TestTerminalCleanup: ...         # 5 tests
class TestGeneratedBlockIdentity: ...  # 4 tests
class TestNameplateTiming: ...         # 3 tests
class TestBlockerPhaseProjection: ...  # 3 tests
class TestToolCardDensity: ...         # 2 tests
# Total: 22 tests
```

Use service-level fakes for lifecycle and cleanup tests. Use targeted mounted
widget tests only for blocker pulse behavior and tool-card visibility. Do not
run the full TUI suite; use the targeted file plus any existing focused tests
for changed modules.
