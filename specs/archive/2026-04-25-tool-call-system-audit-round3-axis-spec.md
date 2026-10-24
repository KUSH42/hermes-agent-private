# Tool Calls — Audit Round 3, Spec A: Axis-Bus Holes

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** R3 audit Cat. 1 (HIGH-1A / HIGH-1B / HIGH-1C) — see
`/home/xush/.hermes/2026-04-25-tool-call-system-audit-round3.md`
**Test file:** `tests/tui/test_tool_call_axis_bus_round3.py`
**Estimated tests:** 9

---

## Summary

After AXIS-1..5 (`project_axis_bus_view_state`, commit `8171e79ca`) every
`ToolCallViewState` mutation is supposed to flow through `set_axis(view, axis,
value)` so the in-process watcher list (collapse mirror, density tier,
plan-row sync, future skin observers) fires exactly once per transition. R3
audit found three remaining direct-write sites in `services/tools.py`. The
worst (HIGH-1A) is on the *most common* state change in the system —
`STARTED → STREAMING` on first output line — so most real tool calls miss the
axis bus entirely.

This spec routes all three through the bus:

1. **R3-AXIS-01 (HIGH-1A)** — `append_tool_output` first-output transition.
2. **R3-AXIS-02 (HIGH-1B)** — `_cancel_first_pending_gen` GENERATED→CANCELLED,
   plus the bare-except block-removal in the same path. Routed through the
   existing `_terminalize_tool_view` helper (R2-HIGH-01).
3. **R3-AXIS-03 (HIGH-1C)** — `complete_tool_call` post-close terminal write.
   Helper now also writes `view.is_error`; the redundant direct write is
   deleted.

No public API change. No CLI / provider change. Watchers gain visibility into
~80% of state transitions they currently miss.

---

## R3-AXIS-01 — `append_tool_output` STARTED→STREAMING bypass

### Problem

`hermes_cli/tui/services/tools.py:1136-1152`:

```python
def append_tool_output(self, tool_call_id: str, line: str) -> None:
    ...
    if view.state in (ToolCallState.DONE, ToolCallState.ERROR,
                      ToolCallState.CANCELLED, ToolCallState.REMOVED):
        return
    if view.state == ToolCallState.STARTED:
        view.state = ToolCallState.STREAMING   # ← direct attribute write
    self.append_streaming_line(tool_call_id, line)
```

Direct `view.state = …` skips `set_axis`, so any axis watcher registered for
the `state` axis never sees the STARTED→STREAMING edge. This is the *primary*
state change for any tool that emits output, fired once per call.

### Fix

Replace direct assignment with axis-bus call. Import `set_axis` is already in
scope at module top.

```python
if view.state == ToolCallState.STARTED:
    set_axis(view, "state", ToolCallState.STREAMING)
self.append_streaming_line(tool_call_id, line)
```

No other change. `set_axis` is a no-op when `old == value`, so re-entry is
safe.

### Behavior table

| view.state at entry | After fix | Watcher fires? |
|---------------------|-----------|----------------|
| GENERATED           | unchanged (no STARTED branch hit; falls through to `append_streaming_line`) | no |
| STARTED             | STREAMING | **yes** (was: no) |
| STREAMING           | unchanged | no (same-value short-circuit) |
| COMPLETING          | unchanged | no |
| terminal (DONE/ERROR/CANCELLED/REMOVED) | early return | no |

### Tests (3)

- `test_append_tool_output_started_to_streaming_fires_axis_watcher` — register
  watcher via `add_axis_watcher`; call `append_tool_output` on a view in
  STARTED with one line; assert watcher saw exactly one call with
  `(view, "state", STARTED, STREAMING)`.
- `test_append_tool_output_already_streaming_no_watcher` — view in STREAMING;
  watcher receives no calls (same-value short-circuit).
- `test_append_tool_output_terminal_no_state_change` — view in DONE; method
  early-returns; watcher receives no calls; `view.state` still DONE.

---

## R3-AXIS-02 — `_cancel_first_pending_gen` direct CANCELLED + bare-except

### Problem

`hermes_cli/tui/services/tools.py:791-803`:

```python
def _cancel_first_pending_gen(self, tool_name: str) -> None:
    """Cancel the oldest GENERATED record for tool_name (e.g. background terminal)."""
    for gen_idx in sorted(self._tool_views_by_gen_index):
        v = self._tool_views_by_gen_index[gen_idx]
        if v.state == ToolCallState.GENERATED and v.tool_name == tool_name:
            v.state = ToolCallState.CANCELLED          # ← direct write
            del self._tool_views_by_gen_index[gen_idx]
            if v.block is not None:
                try:
                    v.block.remove()
                except Exception:                      # ← also Cat. 6 bare-except
                    pass
            return
```

Two issues:

1. Direct `v.state = ToolCallState.CANCELLED` bypasses both `set_axis` and the
   `_terminalize_tool_view` helper introduced by R2-HIGH-01 as the single
   terminal cleanup writer.
2. `block.remove()` is wrapped in `except Exception: pass` with no log — the
   project rule (`.claude/CLAUDE.md`, "Exception handling") requires re-raise
   / log+exc_info / explanatory comment.

### Fix

Route the entire path through `_terminalize_tool_view`. GENERATED never
incremented `_open_tool_count` (Step 3 only runs for `STARTED / STREAMING /
COMPLETING`), so the helper's existing guards cover this case correctly.

```python
def _cancel_first_pending_gen(self, tool_name: str) -> None:
    """Cancel the oldest GENERATED record for tool_name (e.g. background terminal)."""
    for gen_idx in sorted(self._tool_views_by_gen_index):
        v = self._tool_views_by_gen_index[gen_idx]
        if v.state == ToolCallState.GENERATED and v.tool_name == tool_name:
            self._terminalize_tool_view(
                tool_call_id=v.tool_call_id,
                terminal_state=ToolCallState.CANCELLED,
                is_error=False,
                mark_plan=False,
                remove_visual=True,
                delete_view=False,
                view=v,
                gen_index=gen_idx,
            )
            return
```

Notes:

- `mark_plan=False` — a GENERATED view never produced a plan-active row;
  marking cancelled would be a no-op or worse (Plan row may not exist).
  Preserves prior behavior.
- `remove_visual=True` — replaces the prior bare-except `block.remove()`.
  The helper logs at debug level on failure (Step 10).
- `tool_call_id=v.tool_call_id` — None for pre-`start_tool_call` views; the
  helper handles None by falling back to `view`/`gen_index`.
- `gen_index=gen_idx` is passed for resolution only; the helper's Step 11
  pops via `view.gen_index` (line 714-715), which equals `gen_idx` for any
  view stored in `_tool_views_by_gen_index` (insertion-site invariant at
  `open_tool_generation` line ~852).

### Behavior table

| State | Block present? | After fix |
|-------|----------------|-----------|
| GENERATED, matching tool_name | yes | helper runs Steps 1–11 (Step 12 skipped because `delete_view=False`); `set_axis(state=CANCELLED)` fires; block removed; gen-index entry popped |
| GENERATED, matching tool_name | no  | helper runs; visual-remove step 10 is a no-op (`view.block is None`) |
| no match in dict | n/a | early return; no helper call |

### Tests (4)

- `test_cancel_first_pending_gen_routes_through_helper` — patch
  `_terminalize_tool_view`; call with one GENERATED view; assert helper called
  with `terminal_state=CANCELLED`, `view=<that view>`, `gen_index=<idx>`,
  `remove_visual=True`, `mark_plan=False`.
- `test_cancel_first_pending_gen_fires_axis_watcher` — register watcher; call
  on real (non-mocked) helper; assert one watcher call
  `(view, "state", GENERATED, CANCELLED)`.
- `test_cancel_first_pending_gen_no_match_no_helper_call` — only non-matching
  view in dict; helper not called; original entry untouched.
- `test_cancel_first_pending_gen_block_remove_failure_logged` — wire
  `view.block = Mock(remove=Mock(side_effect=RuntimeError("boom")))` and
  `_panel_for_block` to return None so Step 10 reaches `view.block.remove()`;
  call `caplog.set_level(logging.DEBUG, logger="hermes_cli.tui.services.tools")`
  *before* invoking `_cancel_first_pending_gen` (pytest's `caplog` defaults to
  WARNING and silently drops DEBUG records otherwise); assert `caplog.records`
  contains an entry with `levelname == "DEBUG"`, message
  `"terminalize visual remove failed"`, and non-None `exc_info`; assert no
  exception propagates and the view is popped from `_tool_views_by_gen_index`.

---

## R3-AXIS-03 — `complete_tool_call` redundant terminal write

### Problem

`hermes_cli/tui/services/tools.py:1232-1238`:

```python
# Update view state to terminal
if view is not None:
    view.state = ToolCallState.ERROR if is_error else ToolCallState.DONE
    view.is_error = is_error
    # Remove from active indexes but retain as immutable snapshot
    self._tool_views_by_id.pop(tool_call_id, None)
    # Note: we do NOT re-insert — snapshot is accessible via _turn_tool_calls
```

By this point `close_streaming_tool_block` (line 1219) — or the diff variant —
has already called `_terminalize_tool_view`, which already:

- wrote `view.state` via `set_axis` (Step 9, line 698),
- popped `_tool_views_by_id[tool_call_id]` (Step 11, line 713),
- updated `rec.is_error` on the `_ToolCallRecord` snapshot (Step 8).

Three of the four lines above are redundant. `view.is_error = is_error` is
the *only* load-bearing write — the helper updates `rec.is_error` on the
record but does not touch the view-state mirror.

R2 spec acknowledged the same-value direct write as harmless (`set_axis`
short-circuits when old == new). Acknowledged but ugly: two writers for the
same field, only one of which is the documented contract.

### Fix

Extend `_terminalize_tool_view` Step 9 to also write `view.is_error` whenever
the helper sets a terminal state:

```python
# Step 9: write terminal state via axis bus (fires watchers exactly once)
if view is not None:
    view.is_error = is_error          # ← new: mirror onto view
    set_axis(view, "state", terminal_state)
```

Then delete the entire redundant block from `complete_tool_call`:

```python
# Update view state to terminal
if view is not None:
    view.state = ToolCallState.ERROR if is_error else ToolCallState.DONE
    view.is_error = is_error
    # Remove from active indexes but retain as immutable snapshot
    self._tool_views_by_id.pop(tool_call_id, None)
```

Replaced with: nothing. The helper already did it.

Notes:

- `view.is_error` is a plain attribute — not on the axis bus, no watcher.
  Direct assignment is fine and matches the helper's existing direct write
  to `rec.is_error`.
- Setting `view.is_error` *before* `set_axis(state)` is intentional: any
  watcher reading `view.is_error` during the state-change callback now sees
  the terminal value, not the in-flight value.

### Behavior table

| Path | Before | After |
|------|--------|-------|
| `close_streaming_tool_block(is_error=False)` → `complete_tool_call` exit | helper writes state via bus; complete writes again same-value (no-op) + writes is_error | helper writes is_error then state via bus; complete is silent |
| `close_streaming_tool_block_with_diff(is_error=True)` → `complete_tool_call` exit | same | same; helper sets `view.is_error=True` |
| `complete_tool_call` with `view=None` (unknown id) | both `if view is not None:` blocks at 1185 + 1233 skipped; close_streaming_tool_block + mark_plan_done still run; no helper call | unchanged (deletion only removes lines inside the skipped 1233 block) |
| `complete_tool_call` with view already terminal | early return at line 1182 | unchanged |
| `_terminalize_tool_view` called from `remove_streaming_tool_block` (REMOVED) | was: helper Step 9 only sets state; `view.is_error` never set | new: helper sets `view.is_error=False` (default) and state |

The last row is intentional — REMOVED is not an error path; `is_error=False`
is the documented default.

### Tests (2)

- `test_terminalize_helper_writes_view_is_error` — call helper with
  `terminal_state=ERROR, is_error=True, view=<v>`; assert `v.is_error is True`
  and `v.state is ERROR`; assert `set_axis` watcher saw exactly one
  state-axis call.
- `test_complete_tool_call_no_redundant_writes` — patch `set_axis` to record
  every call; run full `complete_tool_call` happy path on a view in STARTED
  with one streaming line; assert `set_axis` invoked exactly **three** times:
  `(state, COMPLETING)` at line 1186, `(kind, …)` from
  `_stamp_kind_on_completing` line 1334, `(state, DONE)` from helper Step 9.
  Filter by `axis=='state'` and assert exactly two state-axis calls
  (COMPLETING then DONE), confirming the deleted block adds no fourth write.
  The test must seed `view.kind = None` and supply `result_lines=["x"]` so
  the classifier produces a real `kind` (not the early-return at line 1317);
  alternatively pre-stamp `view.kind` to a sentinel to skip the classifier
  call and assert exactly two `set_axis` calls — pick the first variant so
  the assertion exercises the realistic path.

---

## Implementation order

1. **R3-AXIS-03 first** — extend helper Step 9 with `view.is_error = is_error`
   *before* `set_axis(state)`. Without this change the deletion in
   `complete_tool_call` would drop the only write to `view.is_error`. Verify
   `test_terminalize_helper_writes_view_is_error` passes.
2. **R3-AXIS-03 cleanup** — delete the redundant block in `complete_tool_call`
   (lines 1232-1238). Run `test_complete_tool_call_no_redundant_writes`.
3. **R3-AXIS-01** — one-line change in `append_tool_output`. Cheap and
   independent of #1/#2.
4. **R3-AXIS-02** — rewrite `_cancel_first_pending_gen` body to delegate to
   the helper. Largest code change but no dependency on the other three.

Steps 1 and 2 must land in the same commit (the helper change makes the
deletion safe; the deletion validates the helper change).

---

## Test file layout

```python
# tests/tui/test_tool_call_axis_bus_round3.py

class TestR3Axis01AppendToolOutput: ...       # 3 tests
class TestR3Axis02CancelFirstPendingGen: ...  # 4 tests
class TestR3Axis03CompleteToolCall: ...       # 2 tests
# Total: 9 tests
```

All tests construct a single `ToolCallViewState` directly (no full app run),
register watchers via `add_axis_watcher`, and either call
`_terminalize_tool_view` directly with `view=` and `gen_index=` overrides, or
drive `append_tool_output` / `_cancel_first_pending_gen` /
`complete_tool_call` against a `ToolCallService` constructed with a minimal
`SimpleNamespace` app stub (matching the pattern in
`test_tool_call_system_audit_round2.py`).

---

## Out of scope

- R3 Cat. 4 (nested density propagation) — separate spec **R3-NESTED**.
- R3 Cat. 6 (bare-except sweep beyond the one removed in R3-AXIS-02) —
  separate spec **R3-VOCAB** bundles vocab leaks + the remaining ~17
  bare-excepts in `services/tools.py`.
- R3 Cat. 8 (KIND-cycle keybind) — separate spec **R3-AFFORDANCE**.
- Header `_DROP_ORDER` per-tier policy (R3 Cat. 2A, LOW) — deferred; folds
  naturally into a future Move 2 of the resolver work.

---

## Risks

- **Step 1/2 ordering** — if the helper change ships without the
  `complete_tool_call` deletion, the helper writes `view.is_error` and then
  `complete_tool_call` overwrites it with the same value (still harmless).
  If the deletion ships *first*, `view.is_error` is unset for one commit
  window. Land both in one commit.
- **Watcher count assertion in `test_complete_tool_call_no_redundant_writes`** —
  asserts exactly two `set_axis` calls. If a future spec adds another axis
  transition inside `close_streaming_tool_block` (e.g. KIND-stamp moves out
  of `_stamp_kind_on_completing`) the count rises. Assertion is intentional;
  adjust deliberately when adding new axis writes.
- **`mark_plan=False` in R3-AXIS-02** — the prior code never marked the plan
  cancelled, so behavior is preserved. If product later wants a Plan row to
  reflect "background tool cancelled before start", revisit then.

---

## Implementation notes (2026-04-25)

- Branched from `feat/tcs-audit-round2` rather than the spec's
  `feat/textual-migration` base because `_terminalize_tool_view` (R2-HIGH-01)
  is an R2 helper that hadn't been merged to `feat/textual-migration` yet.
  R3 sits on R2 logically; the base branch swap reflects that dependency.
- `test_complete_tool_call_no_redundant_writes` uses the **second**
  variant from the test plan (pre-stamp `view.kind`) — the recording
  wrapper short-circuits set_axis side effects only after `if old == value:
  return`, but the wrapper itself records every call regardless. Counting by
  `axis == 'state'` filters out the kind-axis call, so the variant choice is
  immaterial for the count assertion.
- Four pre-existing tests in
  `tests/tui/test_tool_call_state_machine.py`,
  `tests/tui/test_tool_call_lifecycle_regression.py`,
  `tests/tui/test_view_state_axis_bus.py` patched
  `close_streaming_tool_block` to isolate `complete_tool_call`. After
  R3-AXIS-03 the view-removal contract belongs to the helper invoked from
  inside close, so those tests now run real close with `_get_output_panel`
  patched to None. No production behavior changed; only the test isolation
  level shifted.
- Branch: `feat/r3-axis-bus`. 9 new R3 tests + 4 retargeted existing tests.
  All pass.
