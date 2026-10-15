# Tool Blocks — TB-H2 view-state `live_by_id` / `history_by_id` split

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** TB-H2 (audit `audit_2026-05-03_tool_blocks.md`); concept `docs/concept.md` v3.6 §"View-state lookup contract" (routing rules 1–5, preemption sequence rule 2 steps a–d)
**Test file:** `tests/tui/test_tool_call_state_machine.py` (extend; new `TestViewStateHistory` class)
**Estimated tests:** 9
**Convergence:** Closes 1 of 4 P0 HIGHs blocking tool-block convergence DoD criterion 4.

---

## Summary

The concept defines a two-index view-state contract — `live_by_id` (at most one non-terminal entry per id) and `history_by_id` (append-only, preserves prior terminal view-states for scrollback / `c` copy / a11y replay). The implementation has only `_tool_views_by_id` and `pop()`'s on terminal entry, so preempted/retried view-states are unreachable from the service. This spec adds a bounded history index, routes terminal-entry through it, and exposes a single read-side helper so callers stop reaching into private dicts.

No concept-doc edits required. The contract surface already exists in v3.6.

---

## TB-H2 — Add `_tool_views_history_by_id`; route terminal-entry through it

### Problem

`hermes_cli/tui/services/tools.py:280-281` declares one index:

```python
# SM-01: unified state-machine indexes
self._tool_views_by_id: "dict[str, ToolCallViewState]" = {}
self._tool_views_by_gen_index: "dict[int, ToolCallViewState]" = {}
```

`_terminalize_tool_view` at line ~1042 pop()s the view from the live index without preserving it:

```python
# Step 11: pop view from index maps
if tool_call_id:
    self._tool_views_by_id.pop(tool_call_id, None)
if view is not None and view.gen_index is not None:
    self._tool_views_by_gen_index.pop(view.gen_index, None)
```

The preemption path (`docs/concept.md` v3.6 §"View-state lookup contract", routing rule 2 — "Preemption sequence") requires moving the prior view into `history_by_id[X]` before deleting from `live_by_id[X]`. Today the prior view is silently dropped, so:

- a11y replay of completed tool calls cannot reach the prior state machine snapshot;
- `c` copy on a scrollback block whose service entry was popped has nothing to read from the service;
- a retry (`r`) loop that quickly preempts loses the history of attempts.

The widget bound to the prior view-state object continues to render fine (`docs/concept.md` v3.6 §"View-state lookup contract" routing rule 5 — "Widgets resolve once" — holds: the object is still alive via the widget reference) but the *service-level index* is wrong.

### Fix

Four coordinated changes in `services/tools.py`:

1. **Add the history index** in `__init__` (after line 281):

   ```python
   # TB-H2: append-only history per concept §View-state lookup contract.
   # Bounded at HISTORY_CAP_PER_ID to prevent runaway growth on tight retry loops.
   self._tool_views_history_by_id: "dict[str, list[ToolCallViewState]]" = {}
   ```

   Add the cap as a class constant near the top of `ToolRenderingService`:

   ```python
   _HISTORY_CAP_PER_ID: int = 10  # cap per tool-call id; prevents unbounded growth on rapid retry loops
   ```

2. **Route terminal-entry through history.** Edit `_terminalize_tool_view` around line 1040–1046. The entire block must execute under `_state_lock` (the same `RLock` already held for the existing index mutations at this call-site). The history append **must precede** the live-index pop so the view object is still reachable via `view` when copied:

   ```python
   # Step 11: pop view from index maps; preserve to history first (TB-H2).
   # The history append precedes the live-pop to satisfy docs/concept.md
   # §"View-state lookup contract" preemption rule 2 step (b): "move prior
   # into history_by_id[X]" before step (c): "del live_by_id[X]".
   # Routing (b) inside _terminalize_tool_view is intentional: the concept's
   # steps (a)→(b)→(c) map to: (a) entering this helper with CANCEL state,
   # (b) the append block below, (c) the pop below — the ordering invariant
   # is satisfied within one atomic helper call under _state_lock.
   #
   # _state_lock strategy (RLock, re-entrant): wrap the entire step-11 block.
   # If the caller already holds _state_lock, re-entrant acquisition is safe.
   with self._state_lock:
       if tool_call_id and view is not None:
           hist = self._tool_views_history_by_id.setdefault(tool_call_id, [])
           hist.append(view)
           # Bound memory: drop oldest entries beyond cap.
           if len(hist) > self._HISTORY_CAP_PER_ID:
               del hist[: len(hist) - self._HISTORY_CAP_PER_ID]
       if tool_call_id:
           self._tool_views_by_id.pop(tool_call_id, None)
       if view is not None and view.gen_index is not None:
           # H7: adopted views have gen_index=None after adoption; this branch
           # fires only for never-adopted GENERATED records cancelled directly.
           self._tool_views_by_gen_index.pop(view.gen_index, None)
   ```

3. **Public read helpers** so callers don't reach into private dicts. Add to `ToolRenderingService`:

   ```python
   def live_by_id(self, tool_call_id: str) -> "ToolCallViewState | None":
       """Return the current non-terminal view-state for `tool_call_id`, or None
       if the call is terminal or unknown. See concept §View-state lookup contract."""
       return self._tool_views_by_id.get(tool_call_id)

   def history_by_id(self, tool_call_id: str) -> "list[ToolCallViewState]":
       """Return prior terminal view-states for `tool_call_id` (chronological order,
       most recent last). Capped at _HISTORY_CAP_PER_ID entries; oldest are evicted
       when the cap is exceeded. Returns [] if no history exists.
       See docs/concept.md §"View-state lookup contract" routing rule 2."""
       return list(self._tool_views_history_by_id.get(tool_call_id, ()))
   ```

   Returning a copy from `history_by_id` prevents callers mutating the internal list.

4. **Hook the preemption path.** Find the `_set_view_state` (or equivalent) site that handles a fresh `tool_invoked{id=X}` while a non-terminal `_tool_views_by_id[X]` already exists — per `docs/concept.md` v3.6 §"View-state lookup contract" routing rule 2 ("Preemption sequence"), steps (a)–(d). The preempted prior view-state must reach `_terminalize_tool_view` (with terminal state CANCEL) so the new step-11 path in Fix step 2 above lands it in history. **Verify** in implementation that the existing preemption path calls `_terminalize_tool_view`; if it pops `_tool_views_by_id` directly without going through that helper, route it through the helper. (If the existing code already calls `_terminalize_tool_view`, no edit needed here — the indirection in Fix step 2 picks it up automatically.)

### Behavior table

All terminal states (DONE, ERR, CANCEL) route through `_terminalize_tool_view`, so all three land in history. The `delete_view` parameter only gates step 12 (`_turn_tool_calls.pop`); history append at step 11 fires unconditionally whenever `tool_call_id` and `view` are both non-None.

| Sequence | Live index after | History index after |
|---|---|---|
| `tool_invoked{id=X}` only | `{X: vs0}` | `{}` |
| `tool_invoked{X}` → DONE | `{}` | `{X: [vs0]}` |
| `tool_invoked{X}` → ERR | `{}` | `{X: [vs0]}` |
| `tool_invoked{X}` → preempt by new `tool_invoked{X}` (vs0 CANCEL, vs1 enters) | `{X: vs1}` | `{X: [vs0]}` |
| `vs1` then DONE | `{}` | `{X: [vs0, vs1]}` |
| 11 retries on same id (each terminates before next) | `{}` | `{X: [vs1..vs10]}` (vs0 evicted; cap=10 keeps the 10 newest) |
| Lookup on unknown id | `live_by_id("Y") → None`; `history_by_id("Y") → []` | unchanged |

### Tests (9)

In `tests/tui/test_tool_call_state_machine.py` add a new class `TestViewStateHistory`:

- `test_history_empty_for_unknown_id` — fresh service: `service.history_by_id("Z") == []`
- `test_history_appends_on_terminal_entry` — invoke + DONE → history has 1 entry, live is empty
- `test_history_preserves_view_state_object_identity` — capture the `ToolCallViewState` object returned by the factory/service before termination; after `_terminalize_tool_view`, assert `service.history_by_id(id)[0] is captured_vs` (same Python object, not equal — identity check ensures the service did not copy or replace the object, so `c` copy always reads the same body buffer)
- `test_history_capped_at_ten_per_id` — 12 sequential terminal entries on same id → history len == 10, oldest dropped
- `test_history_distinct_ids_do_not_share_buffer` — id A and id B do not interfere
- `test_preemption_moves_prior_to_history_then_replaces_live` — invoke{X}=vs0, then invoke{X} again to trigger preemption; assert `service.live_by_id("X") is vs1` and `service.history_by_id("X") == [vs0]` (identity check on vs1, equality check on list containing vs0)
- `test_history_returns_copy_not_internal_list` — mutating the returned list does not affect subsequent calls; assert `service.history_by_id(id)` returns a different list object and that appending to the returned list leaves the next call's return unchanged
- `test_live_by_id_returns_none_on_terminal_call` — invoke + DONE → `service.live_by_id(X) is None`
- `test_a11y_replay_can_walk_history` — small integration: invoke{X}=vs0 + DONE, then invoke{X}=vs1 + DONE; assert `history = service.history_by_id("X"); len(history) == 2 and history[0] is vs0 and history[1] is vs1` (chronological order, oldest first)

All tests use the existing `_FakeApp` / `_FakeView` patterns from the file (read first to confirm naming). No mounted DOM required.

---

## Implementation order

1. Add `_HISTORY_CAP_PER_ID` constant + `_tool_views_history_by_id` field.
2. Add `live_by_id` / `history_by_id` public helpers (no behavior change yet).
3. Edit `_terminalize_tool_view` step 11 to append-then-pop.
4. Verify preemption path goes through `_terminalize_tool_view`; route it if not.
5. Add `TestViewStateHistory` (9 tests).
6. Targeted run: `pytest tests/tui/test_tool_call_state_machine.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_invariants.py`.

---

## Test file layout

```python
# tests/tui/test_tool_call_state_machine.py (extend)

class TestViewStateHistory:    # 9 tests above
    ...
```

Total: **9 tests** in one new class.

---

## Risk / rollback

- **Memory:** cap at 10 view-states per id × ~50 distinct ids in a long session ≈ 500 view-state objects. Each holds a body buffer; in pathological cases (large diffs) this is non-trivial. The cap is intentionally conservative; if memory pressure surfaces in benchmarking, the cap is a single constant to tune.
- **Index invariants:** the `_state_lock` (RLock at line 293) covers writes to the existing dicts. The Fix step 2 code snippet wraps the history-index mutations in `with self._state_lock:` (with the caveat about re-entrant acquisition documented there); `setdefault` + `append` + slice are not atomic without it. Worker threads must hold `_state_lock` for both reads and writes of the new dict — same rule as the existing indexes. The `live_by_id` and `history_by_id` public helpers are read-only; they do not hold the lock (same pattern as existing event-loop-side reads — the event loop is sequential, concurrent writes come only from worker threads which hold the lock).
- **Rollback:** single-file patch on `services/tools.py` plus test deletion. No persisted state involved.

---

## Out of scope

- TB-MED-4 `retry_count` chip — needs the new history index but is a header-render change. File separate spec when this lands.
- a11y replay tooling that *uses* `history_by_id` — building the tooling is a separate effort; this spec only ensures the data is there.
