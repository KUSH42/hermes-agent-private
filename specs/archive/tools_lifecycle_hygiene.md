# Tools Service — Lifecycle Hygiene Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** Convergence plan Step 3B — `services/tools.py` lifecycle scaffolding (H6/H7/H8/H9/M17/M19/M21/L13)
**Test file:** `tests/tui/test_tools_lifecycle_hygiene.py`
**Estimated tests:** 29 (breakdown: H6×5 + H7×4 + H8×4 + H9×3 + M17×3 + M19×3 + M21×3 + L13×4)
**Owners:** `services/tools.py`, `services/plan_sync.py`

---

## Summary

Eight scaffolding fixes to the tools-service lifecycle that audit rounds keep flagging because no targeted gate locks the behavior in. Each item is grounded against current source on `feat/textual-migration` (HEAD: `38b3103fb`); IDs come from the convergence-plan framing, not from a previous audit ID system. Concurrency tests are required for H6/H8 because both surface only under preempt-and-retry sequences single-threaded tests miss.

Together these close out scaffolding (Step 3B) so the four-criterion done gate can begin its 14-day countdown.

---

## H6 — Pending-gen pop order: FIFO → LIFO

### Problem

`_pop_pending_gen_for` (`services/tools.py:925-941`) iterates pending gen records in **ascending** `gen_index` order — i.e. oldest-first (FIFO). When the provider's stream interleaves multiple `gen-start` events before the first `start_tool_call`, FIFO adopts the **earliest** generation, not the one whose adoption boundary the provider just emitted. The newest generation is the one whose args have just been completed, so LIFO matches provider semantics.

```python
# current — services/tools.py:930
for gen_idx in sorted(self._tool_views_by_gen_index):
    v = self._tool_views_by_gen_index[gen_idx]
    if v.state == ToolCallState.GENERATED and v.tool_name == tool_name:
        del self._tool_views_by_gen_index[gen_idx]
        return v
```

Symptoms in the wild: when two `terminal` tool calls are generated back-to-back (e.g. `ls` then `pwd`), adoption of the second `start_tool_call` claims the `ls` block instead of the `pwd` block, so the user sees the second tool's spinner replace the wrong block.

### Fix

Use `reverse=True` on both passes. Same-tool match remains preferred (first pass); fallback to any GENERATED uses the same LIFO ordering (second pass).

```python
def _pop_pending_gen_for(self, tool_name: str) -> "ToolCallViewState | None":
    # NOTE: _cancel_first_pending_gen (line ~943) intentionally stays FIFO
    # (oldest-first) for background-terminal cleanup. Do NOT flip that method
    # when updating this one.
    if not self._tool_views_by_gen_index:
        return None
    # First pass: match by tool_name, newest first (LIFO)
    for gen_idx in sorted(self._tool_views_by_gen_index, reverse=True):
        v = self._tool_views_by_gen_index[gen_idx]
        if v.state == ToolCallState.GENERATED and v.tool_name == tool_name:
            del self._tool_views_by_gen_index[gen_idx]
            return v
    # Second pass: any GENERATED, newest first
    for gen_idx in sorted(self._tool_views_by_gen_index, reverse=True):
        v = self._tool_views_by_gen_index[gen_idx]
        if v.state == ToolCallState.GENERATED:
            del self._tool_views_by_gen_index[gen_idx]
            return v
    return None
```

`_cancel_first_pending_gen` (line ~943) intentionally cancels the **oldest** pending gen (background-terminal cleanup); leave it unchanged. The cross-reference comment added to `_pop_pending_gen_for` guards this invariant.

### Tests (5)

- `test_pop_pending_gen_lifo_same_tool` — open two `terminal` gens (gen_index 0, 1); `start_tool_call("terminal")` adopts gen_index 1; gen_index 0 stays in map.
- `test_pop_pending_gen_lifo_fallback_pass` — two gens different tools (gen_index 0 = `read_file`, gen_index 1 = `write_file`); `start_tool_call("execute_code")` adopts gen_index 1 (highest = newest) via second-pass fallback; gen_index 0 stays in map.
- `test_pop_pending_gen_skips_non_generated` — gen 0 in STARTED, gen 1 in GENERATED; pop returns gen 1.
- `test_cancel_first_pending_gen_remains_fifo` — two `terminal` gens (0, 1); `_cancel_first_pending_gen("terminal")` cancels gen 0 (oldest), leaves gen 1.
- `test_pop_pending_gen_empty_map_returns_none` — regression guard.

---

## H7 — Adoption does not clear `view.gen_index`

### Problem

When `start_tool_call` adopts a GENERATED record (`services/tools.py:1107-1206`), the view is popped from `_tool_views_by_gen_index` inside `_pop_pending_gen_for`, but `view.gen_index` is **left set**. Later, `_terminalize_tool_view` (line 869) reads `view.gen_index` and re-pops the map. Today this is a no-op pop because the key was already removed — but if any code path **re-uses** the gen_index for a fresh GENERATED record between adoption and terminalization, terminate of the adopted view will incorrectly evict the new one.

```python
# services/tools.py:1105
view = self._pop_pending_gen_for(tool_name)   # pops map; view.gen_index still set
if view is not None:
    view.tool_call_id = tool_call_id
    self._set_view_state(view, ToolCallState.STARTED)
    # view.gen_index is now lying — view is no longer indexed by it
    ...
```

```python
# services/tools.py:869 — terminalize Step 11
if view is not None and view.gen_index is not None:
    self._tool_views_by_gen_index.pop(view.gen_index, None)  # pop or evict-other?
```

### Fix

Clear `view.gen_index` immediately after adoption — that field's invariant is "view is currently indexed in `_tool_views_by_gen_index`". Once adopted, the view is indexed by `tool_call_id`, not `gen_index`, so the field must be `None`.

```python
# services/tools.py adopted path, after line 1115
self._tool_views_by_id[tool_call_id] = view
view.gen_index = None  # H7: invariant — gen_index is set iff view ∈ _tool_views_by_gen_index
```

Update Step 11 of `_terminalize_tool_view` to add a clarifying comment (the existing pop-or-noop is already safe; the comment documents why):

```python
# services/tools.py:867
if view is not None and view.gen_index is not None:
    # H7: adopted views have gen_index=None after adoption; this branch
    # fires only for never-adopted GENERATED records cancelled directly.
    self._tool_views_by_gen_index.pop(view.gen_index, None)
```

### Tests (4)

- `test_adoption_clears_view_gen_index` — open gen, start_tool_call adopts, assert `view.gen_index is None`.
- `test_terminalize_adopted_view_does_not_evict_other_gen` — adopt gen 0; open new gen 1; terminate adopted view (now id-based); gen 1 still in map.
- `test_terminalize_unadopted_view_pops_gen_index` — open gen 0, cancel directly via `_cancel_first_pending_gen`; gen_index removed from map.
- `test_invariant_view_gen_index_iff_in_map` — meta-test: walk all `_tool_views_by_id.values()`; assert `gen_index is None` for every entry.

---

## H8 — Read sites do not hold `_state_lock`

### Problem

`_state_lock` (RLock, `services/tools.py:236`) wraps writes inside `_set_view_state` only. All read sites — `_tool_views_by_id.get(...)`, `_tool_views_by_gen_index.get(...)`, `_turn_tool_calls.values()` snapshots — are **unlocked**.

The official threading model is "event-loop only via call_from_thread", so reads should be safe. But one path breaks that contract today:

1. `current_turn_tool_calls()` (line 1495) returns a list comprehension over `_turn_tool_calls.values()`. The `/tools` overlay calls this from `@work(thread=True)` workers (see `tool_overlays.py` reload paths), so `dict.values()` iteration can race with event-loop mutations and raise `RuntimeError: dictionary changed size during iteration`.

### Fix

Move the snapshot and any cross-thread reads under `_state_lock`. Add a single helper for safe snapshots; document the contract on the lock.

```python
# services/tools.py — add after _set_view_state
def _snapshot_turn_tool_calls(self) -> "list[_ToolCallRecord]":
    """Return an immutable list of records. Safe to call from worker threads."""
    with self._state_lock:
        return list(self._turn_tool_calls.values())

def current_turn_tool_calls(self) -> list[dict]:
    snap = self._snapshot_turn_tool_calls()
    return [
        {
            "tool_call_id": r.tool_call_id,
            ...
        }
        for r in snap
    ]
```

Update the inline comment on `_state_lock` (plain assignment at line 236, no docstring slot):

```python
# Held during: any mutation of _tool_views_by_id, _tool_views_by_gen_index,
# _turn_tool_calls, or any view-state field. Worker threads MUST acquire
# this lock before reading these maps. Event-loop code does NOT need to hold
# the lock for reads (the event loop is sequential; no concurrent mutation is
# possible from the same thread). RLock allows re-entrant acquisition from
# within _set_view_state callbacks on the event-loop side.
self._state_lock = threading.RLock()
```

### Tests (4)

- `test_snapshot_returns_independent_list` — snapshot then mutate `_turn_tool_calls`; snapshot unchanged.
- `test_snapshot_under_concurrent_writes` — start a worker thread that loops `start_tool_call` / `complete_tool_call` for 200 iterations; main thread loops `current_turn_tool_calls()` for 200 iterations; assert no `RuntimeError: dictionary changed size during iteration` and no record in any snapshot has `tool_call_id=None`.
- `test_state_lock_is_rlock` — type assertion (regression guard against accidental conversion to plain `Lock`).
- `test_set_view_state_re_enters_under_existing_hold` — acquire lock manually, call `_set_view_state` from same thread, assert it returns without deadlock.

---

## H9 — `_stamp_kind_on_completing` runs after the COMPLETING transition fires

### Problem

`complete_tool_call` (`services/tools.py:1402-1405`):

```python
self._set_view_state(view, ToolCallState.COMPLETING)   # fires watchers with kind=None
self._stamp_kind_on_completing(view, result_lines)     # writes kind AFTER
```

Subscribers that watch the `state` axis and read `kind` from the same view see `kind=None` on the COMPLETING notification. The header's KIND-axis watcher specifically swaps the icon at COMPLETING (concept §KIND, redundant signals row R5); today it sees `None` and falls back to the streaming hint.

### Fix

Stamp kind **before** the state transition. The classifier doesn't depend on view.state being COMPLETING — only on `result_lines`.

```python
# services/tools.py:1402
if view is not None:
    # H9: stamp kind BEFORE COMPLETING transition so phase-axis watchers
    # see the final kind on first notification.
    self._stamp_kind_on_completing(view, result_lines)
    self._set_view_state(view, ToolCallState.COMPLETING)
```

### Tests (3)

- `test_kind_stamped_before_completing_state_write` — install a state-axis watcher; trigger `complete_tool_call`; on first watcher fire (state=COMPLETING), `view.kind is not None`.
- `test_kind_classifier_failure_does_not_block_state_write` — classifier raises; view.state still transitions to COMPLETING (logged debug).
- `test_complete_tool_call_idempotent_when_already_terminal` — call twice; classifier called at most once.

---

## M17 — `append_tool_output` reads `view.state` twice across `_set_view_state`

### Problem

`services/tools.py:1308-1324`:

```python
view = self._tool_views_by_id.get(tool_call_id)
if view is None: return
if view.state in _TERMINAL_STATES: return
if view.state == ToolCallState.STARTED:
    self._set_view_state(view, ToolCallState.STREAMING)
    self._register_header_hint_watcher(view)
if self._live_block_for_streaming(tool_call_id) is None:
    return
self.append_streaming_line(tool_call_id, line)
```

In a single-threaded event loop, `view.state` cannot change between reads under normal flow. However, the pattern — reading the same attribute twice across a `_set_view_state` call — is brittle: any future watcher that feeds a line back into `append_tool_output` would cause a stale second read. Capturing state once closes this class of re-entry risk preemptively.

### Fix

Resolve view + state once, then branch deterministically. No semantic change for the common path; closes the re-entry surprise.

```python
def append_tool_output(self, tool_call_id: str, line: str) -> None:
    if not line:
        return
    view = self._tool_views_by_id.get(tool_call_id)
    if view is None:
        logger.warning("append_tool_output: unknown tool_call_id=%s", tool_call_id)
        return
    state = view.state  # M17: single read; branch deterministically
    if state in _TERMINAL_STATES:
        return
    if state == ToolCallState.STARTED:
        self._set_view_state(view, ToolCallState.STREAMING)
        self._register_header_hint_watcher(view)
    if self._live_block_for_streaming(tool_call_id) is None:
        logger.debug("append_tool_output: block gone post-axis for id=%s", tool_call_id)
        return
    self.append_streaming_line(tool_call_id, line)
    self._run_sniff_buffer(view, line)
```

### Tests (3)

- `test_append_tool_output_state_read_once` — patch `_set_view_state` to mutate `view.state` synchronously to DONE; assert `append_streaming_line` is still called (because we captured STARTED before the watcher fired) and no second transition is attempted.
- `test_append_tool_output_terminal_state_skips_immediately` — view in DONE; call returns without touching block.
- `test_append_tool_output_streaming_state_skips_transition` — view already in STREAMING; no `_set_view_state` call.

---

## M19 — DOM-id query/set is not atomic

### Problem

`start_tool_call` adopted path (`services/tools.py:1178-1189`):

```python
if view.panel is not None:
    new_id = f"tool-{tool_call_id}"
    current_id = getattr(view.panel, "id", None)
    if current_id != new_id:
        try:
            existing = self.app.query(f"#{new_id}")
            if not list(existing):
                view.panel.id = new_id   # gap between query and set
            else:
                logger.debug("DOM id %s already present; keeping panel id=%s", new_id, current_id)
```

Single-threaded so technically not a race, but `self.app.query(...)` triggers a tree walk that can fire `on_mount` / mutation watchers, and a watcher could mount another widget with the same id between the `list(existing)` materialization and the `view.panel.id = new_id` assignment.

### Fix

Attempt the assignment directly and catch `Exception` on collision (Textual raises an internal exception if the id is already in the DOM — exact type may vary; implementer should verify with `widget.id = <duplicate>` in the active Textual version). Log and keep the current id.

```python
if view.panel is not None:
    new_id = f"tool-{tool_call_id}"
    current_id = getattr(view.panel, "id", None)
    if current_id != new_id:
        try:
            view.panel.id = new_id
        except Exception:
            # M19: id collision raced past the pre-check; keep current id.
            logger.debug(
                "M19: id %s collision during adoption; keeping panel id=%s",
                new_id, current_id, exc_info=True,
            )
```

The pre-query block can be removed entirely; assignment-with-recovery is simpler and atomically correct.

### Tests (3)

- `test_dom_id_assignment_handles_collision` — pre-mount a widget with id `tool-abc`; adopt a view targeting that id; assert no exception and `panel.id` keeps its prior value.
- `test_dom_id_assigned_on_clean_adoption` — no collision; panel.id == `tool-{id}`.
- `test_dom_id_unchanged_when_already_correct` — view.panel.id already matches; no assignment attempted.

---

## M21 — `open_tool_generation` hardcodes `depth=0`

### Problem

`open_tool_generation` (`services/tools.py:975-1013`) creates a GENERATED view with `depth=0` regardless of `_agent_stack` parent context:

```python
view = ToolCallViewState(
    ...
    depth=0,            # M21: ignores agent stack
    start_s=...,
)
```

When the streamed gen happens inside a sub-agent (parent already on `_agent_stack`), the depth on the GENERATED view is wrong; the visual block renders at the top level rather than nested. Adoption later fixes this (`view.depth = depth` line 1113), but during the gen window (200ms+) the user sees a depth-0 block flicker into nesting.

### Fix

Use `_compute_parent_depth` with a synthetic id since the real `tool_call_id` is unknown at gen time. Caveat: `_compute_parent_depth` reads `_explicit_parent_map` keyed by tool_call_id — pass `None` for that side, fall through to `_agent_stack[-1]`.

`_compute_parent_depth` is typed `tool_call_id: str` and additionally pops from `_explicit_parent_map` — a side effect we must not trigger when `tool_call_id` is unknown. Inline the stack-only portion of its logic instead (no map lookup, no pop):

```python
def open_tool_generation(self, gen_index: int, tool_name: str) -> None:
    cat = self._make_view_category(tool_name)
    now = _time.monotonic()
    turn_start = getattr(self.app, "_turn_start_monotonic", None) or now

    # M21: derive depth from agent stack at gen-open time.
    # tool_call_id is unknown; parent comes from _agent_stack only.
    parent_id, depth = (None, 0)
    if self._agent_stack:
        parent_id = self._agent_stack[-1]
        parent_rec = self._turn_tool_calls.get(parent_id)
        depth = min((parent_rec.depth + 1) if parent_rec else 0, 3)

    view = ToolCallViewState(
        tool_call_id=None,
        gen_index=gen_index,
        tool_name=tool_name,
        label=get_display_name(tool_name),
        args={},
        state=ToolCallState.GENERATED,
        block=None,
        panel=None,
        parent_tool_call_id=parent_id,
        category=cat,
        depth=depth,
        start_s=round(now - turn_start, 4),
    )
```

Adoption path remains authoritative — when `start_tool_call` arrives with the real `tool_call_id`, it re-runs `_compute_parent_depth` and updates `view.depth = depth` (line 1113), correcting any racy gap.

### Tests (3)

- `test_open_tool_generation_depth_zero_no_agent_stack` — no agent stack, depth=0.
- `test_open_tool_generation_depth_inherits_agent_stack` — push agent_stack=["parent-id"]; turn_tool_calls includes parent at depth=2; new gen has depth=3.
- `test_open_tool_generation_depth_clamped_to_three` — push parent at depth=3; new gen has depth=3 (not 4).

---

## L13 — Adoption applies args twice when buffered deltas were drained at gen-open

### Problem

In `open_tool_generation` (line 1016), `_drain_gen_arg_deltas` applies all buffered deltas via `block.feed_delta(delta)`. The block's internal state now reflects the accumulated args.

Then `start_tool_call` adoption path at line 1192 calls `_wire_args(view, args_clean)` with the **completed** args dict. `_wire_args` writes args onto `view.args` and calls `block.set_args(...)` (or equivalent), overwriting the rendered state from `feed_delta`.

If `feed_delta` had side effects beyond render — e.g. progress counters, partial-JSON parser state — those side effects survive the `_wire_args` overwrite, leading to stale progress bars or off-by-one byte counts.

### Fix

When adoption happens, reset block render state before applying clean args. Add a `block.reset_partial_state()` hook, optional, called only on adopted blocks.

```python
# services/tools.py adopted path, before line 1192 _wire_args call
# L13: clear any partial-stream state captured during gen so _wire_args
# starts from a clean slate. Called unconditionally for all adoptions;
# no-op for blocks without buffered state (default ToolBlock.reset_partial_state).
if view.block is not None and hasattr(view.block, "reset_partial_state"):
    try:
        view.block.reset_partial_state()
    except Exception:
        logger.debug("L13: reset_partial_state failed", exc_info=True)
self._wire_args(view, args_clean)
```

Add `reset_partial_state()` as a no-op base method on `ToolBlock` (`tool_blocks/_block.py:72`), the common base for all block widgets. Override in `WriteFileBlock` to reset `_written_bytes` / `_total_bytes` / partial-json buffer; leave other block subclasses using the no-op default unless they accumulate similar state.

### Tests (4)

- `test_adoption_resets_partial_state_when_hook_present` — mock block with `reset_partial_state`; adopt; hook called once before `_wire_args`.
- `test_adoption_skips_reset_when_hook_missing` — block without hook; no exception.
- `test_write_file_block_reset_clears_progress_counter` — feed two partial deltas, then adopt; counter is 0 (or matches new args).
- `test_reset_partial_state_failure_does_not_block_wire_args` — hook raises; `_wire_args` still runs.

---

## Implementation order

1. **H8** first — lock contract is foundational; H7's invariant assert relies on consistent reads.
2. **H7** — adoption clears `gen_index`; required before H6's LIFO change so terminate-other-gen test is meaningful.
3. **H6** — pop-order flip; isolated change.
4. **H9** — single-line reorder; independent.
5. **M17** — local refactor; no dependency.
6. **M19** — same.
7. **M21** — same; depends on `_compute_parent_depth` semantics already settled.
8. **L13** — last; opt-in hook with no-op default makes it safest to land alone.

Each issue ships a green-test commit; final commit closes plan checkboxes.

---

## Test file layout

```python
# tests/tui/test_tools_lifecycle_hygiene.py

class TestH6PopPendingGenLIFO: ...     # 5 tests
class TestH7AdoptionClearsGenIndex: ... # 4 tests
class TestH8StateLockReadCoverage: ...  # 4 tests   (1 concurrency, 3 single-thread)
class TestH9KindBeforeCompleting: ...   # 3 tests
class TestM17AppendStateReadOnce: ...   # 3 tests
class TestM19DomIdAssignment: ...       # 3 tests
class TestM21OpenGenDepth: ...          # 3 tests
class TestL13ResetPartialState: ...     # 4 tests
# Total: 29 tests (3 under budget; H6 reads-side may add 1-2 if M21 cap surfaces interplay)
```

All tests use real `ToolService` against a minimal `App` test harness (no full pilot; lifecycle methods are pure Python apart from DOM mutations exercised in M19's panel test).

The H8 concurrency test runs a 200-iteration writer/reader pair with `threading.Thread` — bound to ~50ms wall, well under the targeted-suite budget. No `pytest-asyncio` required.

---

## Acceptance

- 29 tests green in <2s targeted run.
- `tests/tui/test_invariants.py` (IL-1..IL-8) remains 25/25 green.
- `tests/tui/test_axis_bus_sweep.py` (AB-1..AB-3) remains 9/9 green.
- `services/tools.py` line count delta: ≤ +60 (lock helper + reset hook + comments).
- No new `# noqa: bare-except` annotations.
- Convergence-plan Step 3B checkboxes all checked; status moves to APPROVED → IMPLEMENTED on merge with memory project entry.

After merge, Step 5's four-criterion countdown begins (assuming Step 6 has also landed — see plan).
