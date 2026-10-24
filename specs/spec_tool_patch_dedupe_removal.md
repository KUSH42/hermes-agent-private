# Tool blocks — Patch Dedupe Removal and Terminal Cleanup Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** partial <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** PDD-1 (dead dedupe that can strand a token-less second `patch` call), PDD-2 (orphaned remove path), PDD-3 (release sequence missing from the re-added `_terminalize_tool_view`, commits `b87c8140590` and `862b4143323`), PDD-4 (open-call count stored three times), PDD-5 (unused `_terminalize_tool_view` parameters)
**Test file:** `tests/tui/test_tool_patch_dedupe_removal.py`
**Estimated tests:** 14 new; 14 existing tests deleted (PDD-2: 5 in `test_tool_call_system_audit_followup.py` and `test_tool_call_system_audit_round2.py`; PDD-3: 2 in `test_audit1_phase_legibility.py`; PDD-4: 4 in `test_audit1_phase_legibility.py` and 3 in `test_tool_ux_pass7_d.py`), plus one deleted assertion line in `test_tool_generation_pairing.py`; fixture migrations listed in PDD-1, PDD-3, PDD-4, PDD-5
**Concept:** `docs/concept.md` v3.11 — "Independent tool blocks", UX guarantee 8 (placement stability), PHASE axis. No concept edit is needed for this spec. The preemption CANCEL/REMOVED drift was corrected at `98f24b02da4` and `156680aaf1e` (the retry row and the PHASE transition model rule).
**Implementer:** a fresh session on Sonnet, high effort (user decision 2026-10-15).
**Depends on:** none. GPR is IMPLEMENTED (`9e072d3ec3b`); SLI and ORD do not cite the code this spec deletes. `spec_tool_blocked_slot_identity.md` (APPROVED) extends `cancel_tool_call` and adds an app forwarder near `app.py:2097-2117`; PDD-3 changes the terminal effect of that cancel path but not its signature. Whichever spec lands second re-greps line numbers.

Review log:

Status IMPLEMENTED 2026-10-15 (commits `45d7a6882b8`, `445695f140e`, `84b26abccbf`, `422872cf44c`, `e8758f757a0`; acceptance partial: headless tests only, tmux live checks not run). Spec drift found: `test_axis_bus_sweep.py::test_terminalize_writes_is_error_before_state` does not pass after PDD-5 (view stub has no `attempt`; pre-existing). Earlier: APPROVED 2026-10-15 at pass 9: 0 HIGH, 0 MEDIUM, 3 LOW (all fixed). Approval
follows the user's rule of 2026-10-15 (approve when no HIGH or MEDIUM remains),
which is looser than the AGENTS.md zero-issue rule; the 3 LOW were fixed after
the pass and have no re-review. At approval, implementation was not started and acceptance was
unverified.


- Pass 1 (2026-10-15): 2 HIGH, 8 MEDIUM, 3 LOW. All 13 fixed. HIGH: PDD-4
  step 3 named PDD-2's deletion of line 1274 although PDD-4 lands first; PDD-3
  tests seeded only the map while `_open_tool_count` was still a counter.
  Test count is now 15 new and 14 deleted.
- Pass 2 (2026-10-15): 0 HIGH, 8 MEDIUM, 9 LOW, and 1 out-of-scope doc item.
  All fixed. Main change: the dedupe removal only strands the second call when
  its start has no attempt token; with a token the ingress drops the removal
  as stale (verified in `stream_ingress.py:457-461`). PDD-1 Problem, Summary,
  and the live check now say so. D1=A is unchanged.
- Pass 3 (2026-10-15): 1 HIGH, 3 MEDIUM, 6 LOW. All fixed. HIGH: the
  "targeted tests stay at baseline per commit" claim failed for
  `test_tool_block_med_spec.py` stubs at the PDD-3 commit; PDD-3 now lists the
  stub fix. Test count is now 14 new: the PDD-1 completion test could not fail
  before the fix, so its assertion moved into the PDD-1 regression test.
  Rollback must run in reverse commit order.
- Pass 4 (2026-10-15): 1 HIGH, 3 MEDIUM, 7 LOW. All fixed. HIGH: the Pilot
  placement assertion compared a block's `parent` children with a panel; it
  now compares panels. `b87c8140590` deleted the helper and `862b4143323`
  re-added it; the attribution is corrected. `docs/concept.md:639` and `:791`
  still said CANCEL; fixed outside the loop at `156680aaf1e`.
- Pass 5 (2026-10-15): 1 HIGH, 3 MEDIUM, 7 LOW. All fixed. HIGH: the PDD-3
  stub rule covered one stub shape; `test_apv_f_reasoning_routing.py` and
  `test_custom_renderer_hardening.py` also break at the PDD-3 commit. The rule
  is now a table of three shapes. The PDD-4 turn-end test now seeds through the
  real mount path so it fails before the fix.
- Pass 6 (2026-10-15): 0 HIGH, 3 MEDIUM, 7 LOW. All fixed. Main changes: Pilot
  tests settle after every `produce`; service-stub tests import the round2
  helpers; the PDD-4 implicit-count rule has a runnable command; the closing
  step adds the vulture sweep.
- Pass 7 (2026-10-15): 0 HIGH, 1 MEDIUM, 6 LOW. Five LOW and the MEDIUM fixed.
  Rejected: finding 3 (`_stream_lines_emitted` seed missing): `cli.py:12908`
  reads it with `getattr(self, ..., None)` and creates it when absent. Main
  change: the PDD-4 implicit-count rule now covers files in and outside the
  migration list.
- Pass 8 (2026-10-15): 0 HIGH, 2 MEDIUM, 3 LOW. All fixed. The
  `test_feedback_contract.py` claim was wrong (it also omits `is_error` and
  `view`, so it stays failing after PDD-5). The PDD-4 migration now has one
  precedence rule: factory writes first, then inline writes. The stale
  `preemption-CANCELs` phrase in `docs/concept.md` was fixed at `48b66cafe4a`.
- Pass 9 (2026-10-15): 0 HIGH, 0 MEDIUM, 3 LOW. All fixed: the map-seed grep
  reference, the property placement, and the `test_aud3_al_fixes.py:324`
  comment edit moved into the Fix list.

---

## Decision D1 (decided by the user 2026-10-15: option A)

**D1. What does a second `patch` call on a file show while an earlier `patch` call on the same file is still open?**

| Option | Result | Status |
|---|---|---|
| A. Delete the dedupe | Each `patch` call keeps its own block, PHASE, plan row, and diff | **Chosen by the user 2026-10-15** |
| B. Keep the dedupe, finish the hidden call | No block for the second call; archive and plan row complete | Rejected: with a streaming provider the user already saw the block during argument generation, so the block still disappears (guarantee 8). The second diff stays invisible |
| C. Merge the second diff into the first block | One block carries two calls | Rejected: breaks per-call PHASE and "Independent tool blocks"; needs a new contract surface and concept approval |

Reason for A: `docs/concept.md` "Independent tool blocks" treats each call as
its own top-level block. GPR-1 limits block removal to calls that never
started. Option A is also the smallest change. The dedupe was added in
`1b0a291b3e9` (2026-04-18). Its commit body states the reason: "second+ STBs
silently removed; their diff still mounts and attaches to first patch via
Rule 1 (10s window)". That reason belongs to the old design, where a later
diff attached to the first block. Under v3.11 each call owns its block and
diff, so the reason no longer holds, and two blocks are the intended display.
`835b6e239ae` (2026-04-24, SM-01..SM-06) only moved the code.

Do not reopen D1.

---

## Summary

`cli.py` asks the TUI to remove the block of a second `patch` call when an
earlier `patch` call on the same path is still open. For a start without an
attempt token, the removal event also closes the call's attempt in the stream
ingress, so the second call's completion is dropped: the block's view stays
STARTED, its plan row stays running, and its diff is never shown. Code reading
finds no production route to a token-less start. For a start with a token,
the ingress drops the removal as stale and the dedupe does nothing. This
spec deletes the dedupe (PDD-1) and the remove path that then has no caller
(PDD-2). It also restores the terminal cleanup that cancel and preemption lost
when commit `b87c8140590` deleted the helper and commit `862b4143323` re-added
it without the sequence (PDD-3): today a cancelled
call keeps its entry in `_active_streaming_blocks` and its open-tool unit,
so the status phase can stay `TOOL_EXEC`. PDD-4 makes
`_active_streaming_blocks` the only owner of the open-call count, and PDD-5
deletes two parameters that `_terminalize_tool_view` ignores.

---

## PDD-1 — Delete the CLI `patch` dedupe

### Problem

`cli.py:12792-12800` (`HermesCLI._on_tool_start`):

```python
        # Patch deduplication — suppress second+ STBs for the same file
        if function_name == "patch":
            path = args_dict.get("path", "")
            if path:
                prev_id = self._pending_patch_paths.get(path)
                if prev_id and prev_id in self._active_stream_tool_ids:
                    tui.call_from_thread(tui.remove_streaming_tool_block, tool_call_id)
                else:
                    self._pending_patch_paths[path] = tool_call_id
```

The call runs after `tui.start_tool_call` (`cli.py:12778`), so the second
block is already mounted. The remove call passes no `attempt` keyword, so the
ingress event has `event.attempt is None` (`stream_ingress.py:204`; the
event's `source_id` is the call ID). `producer_call_from_thread`
(`services/transcript.py:1665-1671`) routes the remove through the ingress.
The result depends on the attempt token of the second call's start. Effects,
from code reading (not run):

- **Start without a token** (`attempt=None`). Code reading finds no
  production route to it: `agent/tool_executor.py:207-211` and `:685-686`
  give `None` only to calls whose start callback is skipped. The case is
  reachable in the CLI tests and by any caller that omits `attempt`.
  `StreamIngress._valid_attempt` (`stream_ingress.py:457-461`) accepts the
  remove event and pops the attempt key. Then:
  1. The second block disappears. With a streaming provider the user saw it
     during argument generation.
  2. The later `complete_tool_call` for the same call fails
     `current != (event.attempt, True)` (line 458-459) and is dropped at
     line 542. The view stays STARTED, the plan row stays running, and the
     open-tool unit is not released by completion.
  3. The second call's diff is never shown.
- **Start with a token** (every call that `agent/tool_executor.py:208,685`
  starts with `new_attempt_token()`). The key holds `(token, True)`, so
  `current != (None, True)` and `_valid_attempt` returns False at line 458-459.
  The ingress drops the remove event as stale, and the block stays. The
  dedupe is then a silent no-op, and `_pending_patch_paths` still tracks the
  path.

In both cases the dedupe is wrong: it either strands the second call or does
nothing while pretending to deduplicate. In production it is most likely the
second case, so PDD-1 mainly removes misleading dead behavior and the stranded-call
risk; it fixes no confirmed live defect. Both cases support D1=A. The
visible defect, if any, exists only for token-less starts.

Related state: `cli.py:3065-3066` declares `_pending_patch_paths`;
`cli.py:12898-12902` (`_on_tool_complete_body`) clears it.

### Fix

Delete these lines in `cli.py`, with no replacement:

- `3065-3066`: the `# Deduplication: ...` comment and the
  `self._pending_patch_paths` declaration.
- `12792-12800`: the dedupe block shown above.
- `12898-12902`: the `# Clean up patch deduplication tracker` comment (line
  12898) and the `if function_name == "patch":` block (lines 12899-12902)
  that deletes the path entry.

Delete the stale test stubs that set `_pending_patch_paths` (13 sites,
`grep -rn _pending_patch_paths tests/` on 2026-10-15):
`test_tool_generation_pairing.py:115,514`;
`test_tool_call_lifecycle_regression.py:110,180,218,252,617,764`;
`test_term_completion_fallback.py:113`; `test_transcript_capture.py:470` and
the `_pending_patch_paths={}` keyword argument at line 398;
`test_streaming_callback_registry.py:319`; and
`test_tool_call_state_machine.py:260`. Update both copies of `gotchas.md`: `skills/tui-development/references/gotchas.md`
in the hermes-agent repo and
`~/.claude/skills/tui-development/references/gotchas.md` (the bullet
"Consecutive patch deduplication", line 71 in both): replace it with "Each
`patch` call keeps its own block; there is no per-path dedupe."
Leave
`docs/reports/2026-10-08-tool-rendering-stage-4-identity-inventory.md` and
`docs/reports/assets/2026-10-08-tool-rendering-stage-1/probe.py:58`
unchanged; they record a past code state.

### Behavior table

| Input | Condition | Expected |
|---|---|---|
| `patch` A on `x.py` starts, then `patch` B on `x.py` starts | A still open | Two blocks; no remove event |
| B completes before A | both open | B's block shows B's diff; A unchanged |
| A completes, then B | both open | Each block completes with its own diff |
| `patch` B on `y.py` | A open on `x.py` | Unchanged: two blocks |

Rows 3 and 4 follow from the deletion: no per-path state remains, so a call
never sees another call's path. Rows 1 and 2 carry the test assertions
(acceptance bullets 1 and 2); no separate test covers rows 3 and 4.

### Acceptance criteria

- Precondition: `HermesCLI` instance from the `_cli` helper
  (`test_tool_generation_pairing.py:93-122`), whose `MagicMock` app records
  each `call_from_thread` call on `tui.calls`. Action: `_on_tool_start` for
  `patch` calls `call-a` and `call-b` with `{"path": "synthetic.py"}`.
  Result: `start_tool_call` runs for both IDs; `remove_streaming_tool_block`
  is never named. Failure: any remove call. Verification: pytest, this
  spec's test file.
- Precondition: both starts above, `agent.display.extract_edit_diff`
  monkeypatched to return a synthetic diff, `tool_progress_mode = "compact"` (any value but `"off"`;
  for `"off"`, `cli.py:13016-13030` calls
  `complete_tool_call` without `diff_lines` and returns), `_pending_edit_snapshots` seeded
  for the call ID, and the call ID in `_active_stream_tool_ids` (pattern:
  `tests/tui/test_tool_generation_pairing.py:505-525`). Action:
  `_on_tool_complete_body` for `call-b`. Result: `complete_tool_call` runs
  once for `call-b` with non-empty `diff_lines`. Failure: no call, or empty
  diff. Verification: pytest.
- `grep -rn "_pending_patch_paths" cli.py hermes_cli/ tests/ --exclude=test_tool_patch_dedupe_removal.py`
  returns no lines. This spec's test file names the token on purpose (the
  source check in `test_pdd_1_cli_has_no_patch_path_tracker`).
- Live check (unverified until run): two `patch` calls on one file in one
  response through the tmux harness (`~/.hermes/tui-e2e-harness/README.md`), fake
  server. Run it before and after PDD-1 and record both: code reading predicts
  no visible change for token-bearing starts (see Problem). Result: two blocks, both DONE, each with its own diff; plan rows
  both done. Record terminal type, size, and OS in `~/.hermes/HANDOVER.md`.

### Tests (2)

- `test_regression_pdd_1_second_patch_on_same_path_keeps_block` — two
  `_on_tool_start` calls for `patch` on one path start both calls and never
  call `remove_streaming_tool_block`; then `_on_tool_complete_body` for the
  second call (diff stubbed as in acceptance bullet 2) calls
  `complete_tool_call` once for that call with non-empty `diff_lines`. The
  test builds the CLI with the helper at `test_tool_generation_pairing.py:93-122`
  (it records `call_from_thread` calls on `tui.calls`; read them with
  `_calls(tui, "remove_streaming_tool_block")`, which must be `[]`). The PDD-1
  commit deletes that helper's `_pending_patch_paths` stub (line 115), so the
  test sets `inst._pending_patch_paths = {}` itself, with a comment that it
  lets the pre-fix code reach the remove call; the token check excludes this
  file. Before the fix the remove assertion fails (a recorded remove call);
  after it the test passes. For the completion step, replace
  `tui.call_from_thread.side_effect` with a callable that runs the callback,
  as in `test_tool_generation_pairing.py:505-525`. Import `_cli` and `_calls`
  from `tests.tui.test_tool_generation_pairing`. Why: the second block is the only
  display of the second edit; removing it loses the edit from view and
  strands its lifecycle.
- `test_pdd_1_cli_has_no_patch_path_tracker` — `cli.py` source contains no
  `_pending_patch_paths` token. Why: a per-path tracker is the mechanism that
  merged distinct calls; this pins its removal.

---

## PDD-2 — Delete the orphaned remove path

### Problem

After PDD-1, `remove_streaming_tool_block` has no production caller (grep
2026-10-15: `cli.py:12798` is the only call). The method
(`services/tools.py:1269-1284`) pops the active block and removes the panel
but skips the view state, the open-tool count, the phase, and the plan row.
For a token-less start its ingress kind closes the attempt (PDD-1). Dead code with these
effects can be re-wired by mistake.

### Fix

Delete, with no replacement:

- `hermes_cli/tui/services/tools.py:1269-1284`:
  `ToolRenderingService.remove_streaming_tool_block`.
- `hermes_cli/tui/app.py:2113-2114`: the `HermesApp` wrapper.
- `hermes_cli/tui/services/stream_ingress.py`: the
  `'remove_streaming_tool_block'` entry in `STREAM_CALLBACKS` (line 30) and
  in the kind tuples at lines 199, 446, and 460.
- `stream_ingress.py:496-497`: replace

  ```python
        elif kind in ('cancel_tool_call', 'remove_streaming_tool_block'):
            history.tool_terminal(args[0], event.attempt, 'CANCELLED' if kind == 'cancel_tool_call' else 'REMOVED')
  ```

  with

  ```python
        elif kind == 'cancel_tool_call':
            history.tool_terminal(args[0], event.attempt, 'CANCELLED')
  ```

- `tests/tui/test_invariants.py:8789`: the
  `"services/tools.py::ToolRenderingService.remove_streaming_tool_block"`
  entry in `_GRP3_ALLOWED`.
- `tests/tui/test_tool_generation_pairing.py:522`:
  `tui.remove_streaming_tool_block.assert_not_called()` (asserts on a
  `MagicMock` attribute that no longer exists in production).
- Tests that drive the deleted method:
  `test_tool_call_system_audit_followup.py::TestTerminalCleanup::`
  `test_remove_streaming_tool_block_decrements_open_count`,
  `test_remove_streaming_tool_block_reverts_phase_when_last_tool`,
  `test_complete_after_remove_is_idempotent`; and
  `test_tool_call_system_audit_round2.py::TestTerminalCleanupHelper::`
  `test_remove_streaming_tool_block_decrements_open_count_and_phase`,
  `test_close_idempotent_after_remove`. Also update two stale texts:
  `test_tool_call_system_audit_followup.py:5` (`TestTerminalCleanup ... (5 tests)`
  becomes `(2 tests)`) and the `TestTerminalCleanupHelper` docstring in
  `test_tool_call_system_audit_round2.py:115` (drop `remove_streaming_tool_block`
  from the list). PDD-3
  `test_pdd_3_complete_after_cancel_does_not_double_release` replaces the
  idempotency coverage with cancel-then-complete.

Keep `ToolCallState.REMOVED`. Preemption in `start_tool_call`
(`services/tools.py:1846-1856`) still writes it, and
`_terminalize_tool_view` still archives it through `_capture_history`.

### Acceptance criteria

- Precondition: PDD-1 applied. Action: import `ToolRenderingService`,
  `HermesApp`, and `STREAM_CALLBACKS`. Result: no
  `remove_streaming_tool_block` attribute or entry. Failure: any is present.
  Verification: pytest.
- Action: run `tests/tui/test_invariants.py`. Result: no new failure
  relative to the baseline. Verification: targeted pytest run.

### Tests (2)

- `test_pdd_2_remove_streaming_tool_block_is_deleted` — neither
  `ToolRenderingService` nor `HermesApp` has the attribute. Why: the method
  bypassed terminal cleanup; with no caller it must not stay available.
- `test_pdd_2_ingress_has_no_remove_kind` — `STREAM_CALLBACKS` lacks the
  name and `stream_ingress.py` source does not contain it. Why: the ingress
  kind closed attempts and dropped later completions.

---

## PDD-3 — Restore the active-block release on cancel and preemption

### Problem

Commit `c22d349592a` (R2-HIGH-01) gave `_terminalize_tool_view` a release
sequence: pop `_active_streaming_blocks`, recount `_streaming_tool_count`,
decrement `_open_tool_count` for in-flight states, clear `_active_tool_name`
by owner, and update `status_phase`. Commit `b87c8140590` (2026-05-09)
deleted the helper (`git show b87c8140590^1:hermes_cli/tui/services/tools.py`
has it; the commit itself has none). Commit `862b4143323` (SM-01..SM-06, a
descendant) re-added it with the `remove_visual` and `delete_view` flags and
without the release sequence. The current helper (`services/tools.py:2122-2162`)
only flashes, captures, sets the state, and moves the view to history.

Effects (code reading; the failing tests below confirm the service level):

- `cancel_tool_call(tool_call_id=...)` (`services/tools.py:2108-2120`)
  leaves the block in `_active_streaming_blocks` and does not release the
  open-tool unit. When the last open call is cancelled, `status_phase`
  stays `TOOL_EXEC`.
- Preemption (`services/tools.py:1846-1856`) leaves the old unit counted;
  the new block's mount (`services/tools.py:1812-1814`, `1895-1903`, or
  `open_streaming_tool_block` at `1058-1079`) adds another, so `_open_tool_count` drifts up by one per preemption.
- `close_streaming_tool_block` (`services/tools.py:1168`) clears
  `_active_tool_name` unconditionally, even when another call owns it.
  `close_streaming_tool_block_with_diff` (`services/tools.py:1240-1247`)
  never clears it. The two close methods duplicate the decrement and phase
  code.

Baseline 2026-10-15 (`-p no:randomly`): 9 of 12 tests fail in
`test_tool_call_system_audit_followup.py::TestTerminalCleanup` and
`test_tool_call_system_audit_round2.py::TestTerminalCleanupHelper`.

Pairing fact: every `_open_tool_count += 1` (`services/tools.py:1079`,
`1814`, `1903`) follows a write of `_active_streaming_blocks[tool_call_id]`
(`1058`, `1812`, `1895`). A successful pop of that entry is therefore the one
correct release point. Completion calls `close_streaming_tool_block*` (which
pops) before `_terminalize_tool_view` (`services/tools.py:2087`), so a
pop-keyed release cannot run twice.

### Fix

1. Add one method to `ToolRenderingService`, next to
   `_terminalize_tool_view`. It is the single owner of the release rule:

   ```python
    def _release_active_block(self, tool_call_id: str) -> "Any | None":
        """Pop the call's active block and release its open-tool unit. Event-loop only.

        Each _open_tool_count increment follows a write of
        _active_streaming_blocks[tool_call_id], so a successful pop is the
        only release point. Returns the popped block, or None.
        """
        block = self.app._active_streaming_blocks.pop(tool_call_id, None)
        if block is None:
            return None
        self.app._streaming_tool_count = len(self.app._active_streaming_blocks)
        self._open_tool_count = max(0, self._open_tool_count - 1)
        view = self._tool_views_by_id.get(tool_call_id)
        tool_name = view.tool_name if view is not None else getattr(block, "_tool_name", "")
        if self._open_tool_count == 0 or self.app._active_tool_name == tool_name:
            self.app._active_tool_name = ""
        if self._open_tool_count == 0:
            from hermes_cli.tui.agent_phase import Phase as _Phase
            if getattr(self.app, "agent_running", False):
                self.app.status_phase = _Phase.REASONING
            else:
                self.app.status_phase = _Phase.IDLE
        return block
   ```

2. `_terminalize_tool_view`: call `self._release_active_block(tool_call_id)`
   as the first statement after the `dur_ms` assignment, before
   `_capture_history`. The view is still in `_tool_views_by_id` there, so the
   owner check uses `view.tool_name`.
3. `close_streaming_tool_block`: replace the pop, the `if block is None:
   return`, and the recount at lines 1124-1127 with

   ```python
        block = self._release_active_block(tool_call_id)
        if block is None:
            return
   ```

   and delete lines 1168-1176 (`self.app._active_tool_name = ""`, the
   decrement, and the phase block). Keep `update_anim_hint()` at its current
   position.
4. `close_streaming_tool_block_with_diff`: same replacement at lines
   1209-1212, and delete lines 1240-1247 (the decrement and phase block).

Order change, stated: in both close methods the phase update moves from after
`block.complete()` to before it. All statements run in one synchronous
event-loop call, so no frame paints between them (inference; Textual paints
only between message-loop iterations).

Known limit, unchanged by this spec: `_active_tool_name` is keyed by tool
name, so closing one of two open calls with the same name clears it. The same
limit existed in `c22d349592a`.

### Behavior table

| Path | Before release | After |
|---|---|---|
| cancel, last open call, agent running | block active, count 1 | block popped, count 0, phase REASONING, view CANCELLED, block stays mounted |
| cancel, other call B owns `_active_tool_name` | count 2 | count 1, `_active_tool_name` unchanged |
| preemption of live view X | X's old block active, count 1 | old unit released (count 0 clears `_active_tool_name` and sets REASONING or IDLE inside one synchronous call); new mount adds one; count 1; phase `TOOL_EXEC` again; `_active_tool_name` is `""` after preemption on the adoption path (`1895-1903`) and the write fallback (`1812-1814`), because only `open_streaming_tool_block` (`1060`) sets it |
| complete after cancel | block already popped, view archived | `complete_tool_call` drops the late event at the archived-view guard (`services/tools.py:1987-1990`); if it reached `close_streaming_tool_block`, that returns early; count unchanged |
| normal complete, A and B open | count 2 | count 1 exactly; `_terminalize_tool_view` releases nothing |
| close A, B owns `_active_tool_name` | `"read_file"` | unchanged |

### Acceptance criteria

- Precondition: stub from `_make_service(agent_running=True)` and `_make_view`,
  imported from `tests.tui.test_tool_call_system_audit_round2` (lines 47 and
  66; do not copy them; they supply `_tool_views_by_id`,
  `_tool_views_history_by_id`, `_plan_broker`, `_state_lock`, and
  `_turn_tool_calls`, which the late-complete test needs), one STREAMING view with its
  block in `_active_streaming_blocks`, `_open_tool_count == 1`. Action:
  `cancel_tool_call(tool_call_id=...)`. Result: the table's first row.
  Failure: any listed value differs. Verification: pytest.
- Precondition: archive-display Pilot fixture
  `tests/tui/test_tool_generation_pairing.py::ctx`. Action: `start_tool_call`
  for one ID with attempt `a1`, then again with attempt `a2`. Result:
  `_open_tool_count == 1`; `_active_streaming_blocks[id]` is the second
  block; the first block is still mounted above it (guarantee 8 exception b).
  Method: after the first start, hold `first = ctx.app._active_streaming_blocks[id]`
  and `p1 = first._tool_panel` (`hermes_cli/tui/widgets/message_panel.py:778-784` sets
  `block._tool_panel` and mounts the panel). After the second start, hold
  `second = ctx.app._active_streaming_blocks[id]` and `p2 = second._tool_panel`.
  Assert `second is not first`, `p1.is_attached`, and
  `p1.parent.children.index(p1) < p1.parent.children.index(p2)`. Compare the
  panels, not the blocks: a block's parent is its panel's body pane.
  Failure: count 2, or the first block moved or unmounted. Verification:
  pytest with Pilot.
- Previously failing tests pass:
  `test_tool_call_system_audit_followup.py::TestTerminalCleanup::test_cancel_started_tool_clears_active_maps`,
  `test_tool_call_system_audit_round2.py::TestTerminalCleanupHelper::test_cancel_clears_active_maps`,
  `test_tool_call_system_audit_round2.py::TestTerminalCleanupHelper::test_close_with_other_tools_open_keeps_active_tool_name`, and
  `test_tool_call_system_audit_round2.py::TestTerminalCleanupHelper::test_cancel_started_tool_marks_plan_cancelled_and_decrements` after the
  fixture fix below. Verification: single-test runs.
- Live check (unverified until run): in the tmux harness, press `c` on the
  running plan row (`PlanSyncBroker.request_cancel`, called from `plan_panel.py:264`;
  it is the only production caller of `cancel_tool_call(tool_call_id=...)`,
  at `plan_sync.py:87`); the status bar leaves the tool
  phase after the last open call is cancelled. A Ctrl+C turn interrupt does
  not use this path. Preemption has no live trigger in the fake server; its
  coverage is the Pilot test.

Fixture fix: `TestTerminalCleanupHelper::test_cancel_started_tool_marks_plan_cancelled_and_decrements`
sets `_open_tool_count = 1` with no active block. Production never has that
state (pairing fact above). Add
`svc.app._active_streaming_blocks["tid-1"] = view.block` before the cancel.

Stub fixes in the PDD-3 commit: `_release_active_block` calls
`self.app._active_streaming_blocks.pop(...)`, then reads
`self._tool_views_by_id` and `self._open_tool_count`. Any stub that calls a
close, cancel, or terminalize method can break. After you make the PDD-3
change and before you commit it, run the targeted test files (list under
"Implementation order") and fix each new failure with the matching rule
below. Known cases (read from the test files, not run):

| Stub shape | Example | Failure | Fix |
|---|---|---|---|
| `svc.app = MagicMock()`, no `_active_streaming_blocks` dict | `test_tool_block_med_spec.py::TestM5PreemptionRaceLoserFlash::_terminalize` (lines 236-253; `test_preemption_fires_race_loser_flash`, `test_non_preemption_terminalize_does_not_flash`) | `pop` returns a non-`None` mock; the helper reads a missing `_open_tool_count` | add `svc.app._active_streaming_blocks = {}` so `pop` returns `None` and the helper returns early |
| real `_active_streaming_blocks` dict with a seeded block, no `_tool_views_by_id` | `test_apv_f_reasoning_routing.py::_make_service_with_msg` (lines 44-58; both `TestApvF2CloseToolBoundary` tests) | `AttributeError` on `self._tool_views_by_id` | add `svc._tool_views_by_id = {}` (the helper then uses `getattr(block, "_tool_name", "")`) |
| `svc = MagicMock()` with the real method called unbound | `test_custom_renderer_hardening.py` (lines 68-110, 160-166; calls `ToolRenderingService.close_streaming_tool_block(svc, ...)` and `close_streaming_tool_block_with_diff(svc, ...)`) | `svc._release_active_block(...)` returns a `MagicMock`, not the test's block, so the renderer assertions miss the real block | bind the real helper: `svc._release_active_block = ToolRenderingService._release_active_block.__get__(svc)`, and set `svc._tool_views_by_id = {}` |

Another stub with the same shapes gets the same fix. List every stub you
change in `~/.hermes/HANDOVER.md`. A new failure with a different cause: stop
and report it there. Do not change `_release_active_block` to suit a stub.

Source-text tests that PDD-3 breaks: `test_audit1_phase_legibility.py::TestToolExecPhase::`
`test_phase_reasoning_after_last_tool_closes` and
`test_close_with_diff_also_decrements_count` assert that the close methods'
source names the count and `REASONING`. After PDD-3 that code lives in
`_release_active_block`. Delete both tests in the PDD-3 commit; this
section's behavior tests replace them.

Left failing, out of scope:
`TestTerminalCleanupHelper::test_cancel_via_gen_index_only_pops_gen_map`
asserts `view.block.remove()`. GPR-1 moved generation-only removal to
`_discard_generation`, which removes through `detach_live_shell` in a worker.
The test is stale against GPR; its owner is the GPR test set.

### Tests (6)

- `test_regression_pdd_3_cancel_releases_active_block_and_phase` — first
  table row. Why: a cancelled call that stays counted keeps the status bar in
  the tool phase after the work stopped.
- `test_pdd_3_close_with_diff_releases_active_block_and_tool_name` — two
  open calls A (`patch`) and B (`read_file`), `agent_running=True`, B owns
  `_active_tool_name`;
  `close_streaming_tool_block_with_diff` for A leaves count 1, B's block
  active, and `_active_tool_name == "read_file"`. Then the same close for B
  leaves count 0, `_active_tool_name == ""`, and phase `REASONING`. Why: every
  patch and diff completion uses this method, and PDD-3 step 4 changes it to
  clear the tool name, which it never did before.
- `test_regression_pdd_3_preemption_counts_one_open_call` — Pilot; second
  start for one ID leaves count 1 and keeps the first block in place. Why:
  count drift per preemption makes the phase never return to reasoning.
- `test_pdd_3_cancel_keeps_other_owner_active_tool_name` — second table row.
  A and B use distinct `tool_name` values (the known limit above applies to
  same-name calls). Why: the status bar must keep naming the call that still runs.
- `test_pdd_3_complete_after_cancel_does_not_double_release` — A and B
  open, cancel A, late `complete_tool_call` for A; count 1 and B's block
  still active. Why: a late completion must not release B's unit.
- `test_pdd_3_complete_releases_once_through_close_and_terminalize` — A and
  B open, complete A; count 1. This is a guard: it passes before and after
  PDD-3 and fails if a later change releases twice. Why: completion runs both close and
  terminalize; a second release would undercount and end the tool phase while
  B runs.

---

## PDD-4 — One owner for the open-call count

### Problem

The number of open calls is stored three times (rule 15 duplicate):

| Copy | Writers | Production readers |
|---|---|---|
| `app._active_streaming_blocks` (`app.py:507`) | mount sites `services/tools.py:1058,1812,1895`; pops in the close methods and (after PDD-3) `_release_active_block`; `lifecycle_hooks.py:263` clear at turn end | `app.py:1909`; `.get` lookups at `services/tools.py:744,1097,1930,2009`; every pop |
| `ToolRenderingService._open_tool_count` (`services/tools.py:501`) | `+= 1` at `1079,1814,1903`; decrements in the close methods; `lifecycle_hooks.py:226` reset at turn start | phase decisions in `services/tools.py` only |
| `HermesApp._streaming_tool_count` reactive (`app.py:376`, `repaint=False`) | recount after each mount and pop (`services/tools.py:1059,1127,1212,1274,1813,1896`); `lifecycle_hooks.py:264` | none (grep 2026-10-15: no reader, no watcher) |

The copies already diverge: turn end (`on_turn_end_any` →
`lc_clear_streaming_blocks`, `lifecycle_hooks.py:358`) clears the blocks,
but `_open_tool_count` returns to 0 only at the next turn start
(`on_turn_start` → `lc_reset_turn_state`, line 352). PDD-3's cancel defect
was the same kind of drift.

### Fix

Owner: `app._active_streaming_blocks`. One entry is one open call.

1. `services/tools.py`: delete the `self._open_tool_count: int = 0` line
   (501, inside `__init__`) and add this read-only property to
   `ToolRenderingService` between the end of `__init__` and `_set_view_state`:

   ```python
    @property
    def _open_tool_count(self) -> int:
        """Open calls: one per entry in app._active_streaming_blocks (the owner)."""
        return len(self.app._active_streaming_blocks)
   ```

2. Delete the three `self._open_tool_count += 1` lines (1079, 1814, 1903)
   and change the comment above the first (1078) from
   `# A1: increment open tool count and set TOOL_EXEC phase` to
   `# A1: set TOOL_EXEC phase` (the phase statement stays). Re-grep the line numbers at this commit (see
   "Implementation order").
3. Delete every `self.app._streaming_tool_count = len(self.app._active_streaming_blocks)`
   line in `services/tools.py`. Before PDD-3 the sites are 1059, 1127, 1212,
   1274, 1813, and 1896 (grep 2026-10-15). PDD-3 replaces 1127 and 1212 with
   the `_release_active_block` call, whose own recount step 4 below removes.
   Line 1274 sits inside `remove_streaming_tool_block`: PDD-4 deletes that
   line, and PDD-2 later deletes the whole method. Run
   `grep -n _streaming_tool_count hermes_cli/tui/services/tools.py` at
   implementation time and delete every hit; the acceptance grep below
   requires no lines in `hermes_cli/`.
4. `_release_active_block` (PDD-3) becomes:

   ```python
    def _release_active_block(self, tool_call_id: str) -> "Any | None":
        """Pop the call's active block and update the tool name and phase. Event-loop only.

        The popped entry is the open-call unit (_open_tool_count reads the
        map). Returns the popped block, or None.
        """
        block = self.app._active_streaming_blocks.pop(tool_call_id, None)
        if block is None:
            return None
        view = self._tool_views_by_id.get(tool_call_id)
        tool_name = view.tool_name if view is not None else getattr(block, "_tool_name", "")
        if self._open_tool_count == 0 or self.app._active_tool_name == tool_name:
            self.app._active_tool_name = ""
        if self._open_tool_count == 0:
            from hermes_cli.tui.agent_phase import Phase as _Phase
            if getattr(self.app, "agent_running", False):
                self.app.status_phase = _Phase.REASONING
            else:
                self.app.status_phase = _Phase.IDLE
        return block
   ```

5. `app.py:375-376`: delete the `# D5: count of currently-streaming tool blocks ...`
   comment and the `_streaming_tool_count` reactive declaration.
6. `lifecycle_hooks.py`: delete `app._svc_tools._open_tool_count = 0`
   (226) and `app._streaming_tool_count = 0` (264).

Test migration (no new behavior; required because assignment to a
read-only property raises `AttributeError`):

- `_open_tool_count` writes: `grep -rn "_open_tool_count\s*=[^=]" tests/`
  lists 51 sites in 25 files on 2026-10-15. Classify each site, then apply
  its rule; the factory rule has precedence for a write in a helper:
  - **Factory write** (a helper or fixture that builds the service, before
    per-test seeding), `X._open_tool_count = N`: if the callers seed their
    own entries (for example `test_apv_f_reasoning_routing.py:56` writes 1,
    and each test seeds one block at lines 79 and 89), delete the line and add
    nothing, because the callers' seeds carry the count. If the callers assert
    on the count and seed nothing, make the factory seed N synthetic entries
    (`X.app._active_streaming_blocks[f"open-{i}"] = MagicMock()`).
  - **Inline write** (in a test body), `X._open_tool_count = N` with m entries
    already seeded: if m equals N, delete the line; if N is 0 and m is 0,
    delete the line; if m < N, add N − m synthetic entries. After migration
    the seeded entry count must equal N. If m > N, keep the seeded entries,
    delete the line, and list the test in `~/.hermes/HANDOVER.md`.
- Expression sites that read or change the count, for example the fake close
  callback at `test_tool_call_state_machine.py:190`
  (`svc._open_tool_count = max(0, svc._open_tool_count - 1)`): replace the
  line with `svc.app._active_streaming_blocks.pop("tid-rev", None)` (use the
  call ID the test seeded), because the callback stands in for the pop that
  `close_streaming_tool_block` performs. The following read
  `if svc._open_tool_count == 0:` then reads the map-backed property. The
  write `svc._open_tool_count = 1` at line 184 follows the map seed at line
  183, so it is a plain N-write: delete it.
- A test that seeds two or more `_active_streaming_blocks` entries and never
  assigns `_open_tool_count` now sees the count equal the map size instead of
  0. This applies to files in and outside the 30-file migration list: a
  migrated factory that writes `_open_tool_count = 0` can still seed blocks
  per test. Find every file that seeds the map with
  `grep -rlE "_active_streaming_blocks(\[|\s*=)" tests/` (on 2026-10-15 this
  returns 11 files outside the migration list: `test_aud_c_core_services`,
  `test_exception_discipline_pass`, `test_guardrail_banner`,
  `test_interrupt_cleanup`, `test_invariants`, `test_scroll_integration`,
  `test_streaming_tool_block`, `test_subagent_nesting`,
  `test_tool_hallucination_warning`, `test_tool_output_integration`, and
  `test_transcript_capture`). Add every returned file to the targeted list
  and record its baseline before the PDD-3 change. If an assertion depends
  on the old count 0, change the seeded entries to match the expected count.
  List the test in `~/.hermes/HANDOVER.md` only when more than one assertion
  depends on count 0.
- Each migrated test must pass, or keep its baseline failure.
- Delete in `test_audit1_phase_legibility.py::TestToolExecPhase`:
  `test_open_tool_count_increments_on_open` (pins the deleted `+= 1`),
  `test_phase_tool_exec_on_tool_mount` (asserts the open method's source
  names the count), `test_phase_stays_tool_exec_with_two_open` and
  `test_phase_reasoning_when_last_tool_closes` (both run a local copy of the
  phase rule and decrement the count by hand, so they cannot fail on a
  production change). Keep `test_open_tool_count_initialized_to_zero`; it
  must pass. `TestAgentRunningPhase::test_open_tool_count_reset_on_turn_start`
  fails at baseline; leave it.
- `_streaming_tool_count` writes: `grep -rn "_streaming_tool_count\s*=[^=]" tests/`
  lists 30 sites on 2026-10-15. Delete each line.
- Delete `test_tool_ux_pass7_d.py::TestD5StreamingToolCount` (3 tests): one
  pins the deleted reactive; two compute `len()` of a local dict and cannot
  fail.
- `test_aud3_al_fixes.py::test_lc_clear_streaming_blocks_resets_count`
  (M-AL-12): delete the `app._streaming_tool_count = 3` seed and replace
  `assert app._streaming_tool_count == 0` with
  `assert app._active_streaming_blocks == {}`. Also change the comment at
  line 324 to `# M-AL-12: lc_clear_streaming_blocks clears the active blocks`.

### Acceptance criteria

- Precondition: service stub with two seeded active blocks. Action: read
  `_open_tool_count`, then `close_streaming_tool_block` for one. Result: 2,
  then 1. Assigning `_open_tool_count` raises `AttributeError`. Failure: any
  other value or no error. Verification: pytest.
- Precondition: Pilot fixture `ctx` (as in PDD-3). Action:
  `await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "terminal",
  {"command": "printf synthetic"}, 0, attempt="a1")`, assert the call ID is
  in `ctx.app._active_streaming_blocks`, then
  `ctx.app._svc_lifecycle.lc_clear_streaming_blocks()`. Result:
  `ctx.svc._open_tool_count == 0` before any turn start. Failure: 1 (before
  PDD-4 the real mount path incremented the plain counter and the clear left
  it). Verification: pytest with Pilot.
- `grep -rn "_streaming_tool_count" hermes_cli/ tests/ --exclude=test_tool_patch_dedupe_removal.py`
  returns no lines, and
  `grep -rn "_open_tool_count\s*[-+]\?=[^=]" hermes_cli/ tests/ --exclude=test_tool_patch_dedupe_removal.py`
  returns no lines. This spec's test file names both on purpose (the
  `hasattr` check and the `AttributeError` check). Verification: shell, output recorded in
  `~/.hermes/HANDOVER.md`.

### Tests (3)

- `test_pdd_4_open_count_reads_active_blocks` — first criterion. Why: a
  second writable count is how cancel and preemption drifted; the map is
  the only owner.
- `test_pdd_4_turn_end_clear_zeroes_open_count` — second criterion. Why:
  between turn end and the next turn start the old count stayed above 0 for
  blocks that no longer exist.
- `test_pdd_4_streaming_tool_count_reactive_deleted` —
  `not hasattr(HermesApp, "_streaming_tool_count")`. Why: the reactive had
  no reader; a write-only copy can only drift.

---

## PDD-5 — Delete the unused `_terminalize_tool_view` parameters

### Problem

`_terminalize_tool_view` (`services/tools.py:2122-2132`) accepts
`remove_visual` and `delete_view` and ignores both since commit
`862b4143323`. A caller that passes `remove_visual=True` gets no removal and
no error.

### Fix

1. Delete the `remove_visual: bool,` and `delete_view: bool,` parameters.
2. Delete the `remove_visual=False,` and `delete_view=False,` arguments at
   the three production calls (`services/tools.py:1849-1856`,
   `2087-2095`, `2113-2120`).
3. Delete the same arguments at the test call sites:
   `test_aud3_tb_fixes.py:396-397,485-486`; `test_tool_block_med_spec.py:251`
   (keep `view=view`); `test_tool_call_state_machine.py:1094-1095,1113-1114,`
   `1134-1135,1157-1158,1199-1200,1223-1224,1240-1241,1251-1252`; and
   `test_tool_call_axis_bus_round3.py:288-289`.

Leave `test_tool_call_axis_bus_round3.py:185-186`. They sit in
`TestR3Axis02CancelFirstPendingGen`, whose 4 tests fail at baseline because
`_cancel_first_pending_gen` no longer exists.
`TestR3Axis03CompleteToolCall::test_terminalize_helper_writes_view_is_error`
also fails at baseline (it passes the removed `mark_plan` argument) and
keeps failing after step 3. All 5 are pre-existing failures, out of scope.

### Acceptance criteria

- Action: `inspect.signature(ToolRenderingService._terminalize_tool_view)`.
  Result: no `remove_visual` or `delete_view` parameter. Verification:
  pytest.
- `grep -rn "remove_visual\|delete_view" hermes_cli/` returns no lines;
  `grep -rn "remove_visual\|delete_view" tests/ --exclude=test_tool_patch_dedupe_removal.py`
  returns only `test_tool_call_axis_bus_round3.py:185-186`. This spec's test
  file names both flags on purpose (the signature check).

### Tests (1)

- `test_pdd_5_terminalize_has_no_visual_flags` — the signature check. Why:
  the flags promised removal the helper never performs, so a caller could
  leave a block mounted while believing it removed it.

---

## Implementation order

1. PDD-3 first. It is independent of the CLI and fixes cancel and
   preemption on its own. Commit alone so it can be rolled back alone.
2. PDD-4 next, in its own commit. It edits PDD-3's helper and migrates
   30 test files mechanically (25 files write `_open_tool_count`, 29 write
   `_streaming_tool_count`, 30 in the union); a separate commit keeps the
   migration reviewable and revertible without losing PDD-3.
3. PDD-5 next, in its own commit. It is a signature cleanup with no
   behavior change.
4. PDD-1 next. It implements decision D1 and removes the dead dedupe and its
   stranded-call risk.
5. PDD-2 last. The remove method has no caller only after PDD-1. PDD-1 and
   PDD-2 land in separate commits, in that order.

Closing step: before you set `IMPLEMENTED`, add a dated changelog entry to
`~/.claude/skills/tui-development/SKILL.md` (project `.claude/CLAUDE.md`,
"Skill and memory hygiene"): the new `_release_active_block`, the map-backed
`_open_tool_count`, and any stub gotchas hit.

Line numbers: every line number in this spec (source files in `hermes_cli/`
and `cli.py`, and test files) refers to the source at commit `98f24b02da4`
(unchanged through `156680aaf1e`). Earlier commits
in this order shift them. At each commit, re-grep the symbol (for example
`grep -n remove_visual`, `grep -n _pending_patch_paths`) before you delete a
line.

Tests per commit: each commit adds only its own test class from
`tests/tui/test_tool_patch_dedupe_removal.py` (PDD-3 commit: `TestPdd3...`;
PDD-4: `TestPdd4...`; and so on). Every commit must leave the targeted test
files at their baseline. Do not write the whole test file at once.

Targeted tests (project `.claude/CLAUDE.md` mapping for `services/tools.py`):
`test_tool_call_state_machine.py`, `test_tool_call_lifecycle_regression.py`,
`test_invariants.py`, plus `test_tool_call_system_audit_followup.py`,
`test_tool_call_system_audit_round2.py`, `test_tool_generation_pairing.py`,
`test_stream_ingress.py`, `test_audit1_phase_legibility.py`,
`test_tool_ux_pass7_d.py`, `test_aud3_al_fixes.py`, `test_aud3_tb_fixes.py`,
`test_tool_block_med_spec.py`, `test_tool_call_axis_bus_round3.py`, `test_axis_bus_sweep.py`,
`test_feedback_contract.py`, every file PDD-4's migration edits, every file
the map-seed grep in PDD-4 ("Test migration", the `comm`-free
`grep -rlE "_active_streaming_blocks(\[|\s*=)" tests/`) returns, and this spec's file. List the migration
files with `grep -rlE "_open_tool_count\s*=[^=]|_streaming_tool_count\s*=[^=]" tests/`
(30 files on 2026-10-15). Record the baseline of every listed file before the
PDD-3 change. If a commit causes a new failure that the PDD-3 stub rule does
not explain, stop, report it in `~/.hermes/HANDOVER.md`, and do not edit
`_release_active_block` to hide it. A baseline failure that starts to pass is
allowed; list it in `~/.hermes/HANDOVER.md`. Expected cases: by reading,
`test_axis_bus_sweep.py:101` calls `_terminalize_tool_view` without
`remove_visual` and `delete_view`, so it fails at baseline and passes after
PDD-5; `test_feedback_contract.py:222-305` (six calls through the binding at line
202) also omits `is_error` and `view`, which have no defaults, so those tests
fail at baseline and still fail after PDD-5 with a different `TypeError`
message; that is pre-existing and out of scope. The `remove_streaming_tool_block` count tests may pass after PDD-4,
before PDD-2 deletes them. Run the baseline once before the first
change. Run `ruff check --select=F841,F821,F811 hermes_cli/tui/` at each commit, and
`vulture hermes_cli/tui/ --min-confidence 80` once before you set `IMPLEMENTED`
(project `.claude/CLAUDE.md`, dead-code sweep; triage high-confidence hits).

Split check: the spec touches `cli.py`, `services/tools.py`,
`services/stream_ingress.py`, `services/lifecycle_hooks.py`, and `app.py`.
The ingress change follows from PDD-1 and the lifecycle and app changes
follow from PDD-4; each is a deletion, not independent work. Estimated new
tests: 14 (under the 35-test limit). All five issues sit in one subsystem,
the tool-call lifecycle. PDD-3 and PDD-4 are the risky phases. They cannot
roll back independently of later commits, so the AGENTS.md
"independent rollback" criterion is met only in stack order. No split,
because each issue gets its own commit, each commit leaves the targeted tests
at baseline (see "Implementation order"), and PDD-4 is a mechanical deletion.
The user may still ask for a split. Rollback runs in reverse commit order: PDD-2,
PDD-1, PDD-5, PDD-4, then PDD-3. PDD-4 can be reverted, without reverting
PDD-3, only after PDD-2 is reverted (PDD-2 deletes `services/tools.py:1274`, which
PDD-4 also edits); revert in the full reverse order to keep it simple. PDD-3 cannot be reverted while PDD-4 stays, because PDD-4 rewrites
`_release_active_block`.

---

## Earlier findings

- Concept drift (CANCEL vs REMOVED for preemption): fixed in
  `docs/concept.md` at `98f24b02da4` and `156680aaf1e`.
- Open-call count stored three times: PDD-4.
- Unused `_terminalize_tool_view` parameters: PDD-5.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`.

---

## Test file layout

```python
# tests/tui/test_tool_patch_dedupe_removal.py

class TestPdd1PatchDedupe: ...        # 2 tests
class TestPdd2RemovePathDeleted: ...  # 2 tests
class TestPdd3ActiveBlockRelease: ... # 6 tests (1 Pilot)
class TestPdd4OpenCountOwner: ...     # 3 tests (1 Pilot)
class TestPdd5TerminalizeSignature: ... # 1 test
# Total: 14 tests
```

PDD-1 and PDD-2 tests use `HermesCLI.__new__` with a `MagicMock` app and
source or import checks. PDD-3 and PDD-4 use service stubs except the
PDD-3 preemption test and the PDD-4 turn-end test, which need the mounted
Pilot fixture. At the PDD-3 commit
`_open_tool_count` is still a plain counter, so each PDD-3 service-stub test
seeds both `_active_streaming_blocks` and `_open_tool_count` (equal values).
The PDD-4 commit deletes every `_open_tool_count` seed in the PDD-3
service-stub tests of this spec's test file; the seeded map entries then
carry the count. The assignment inside `test_pdd_4_open_count_reads_active_blocks`
that expects `AttributeError` stays.

Each Pilot test follows every `produce` with `await settle(ctx)` before the
next `produce` and before any assertion: `produce` only enqueues the event on
the stream ingress (`stream_ingress.py:220-246`), and the existing tests settle
after every produce. Import `settle` from
`tests.tui.test_transcript_panel_integration` (line 28).

The Pilot tests import the fixture and helpers instead of copying them:
`from tests.tui.test_tool_generation_pairing import ctx` (the
`pytest_asyncio` fixture at line 36; importing it into the module namespace
makes pytest collect it) and `until` (line 54). Preemption test setup: call
`produce(ctx, ctx.app.start_tool_call, ...)` twice for one `tool_call_id`,
with attempts `a1` and `a2`. Do not call `ctx.svc.start_tool_call` directly:
it bypasses the ingress. Use the call pattern of
`test_tool_generation_pairing.py:208-209`:
`await produce(ctx, ctx.app.start_tool_call, "synthetic-call", "terminal",
{"command": "printf synthetic"}, 0, attempt="a1")`, with `produce` imported
from `tests.tui.test_transcript_panel_integration` (line 42). No existing test
covers preemption count or placement (`test_m_st_6_single_flash_on_preempt` and
`test_preemption_fires_race_loser_flash` cover only the flash).
