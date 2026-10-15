# Tool Call — Plan / Group Sync Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit M5, M6 (plan ↔ tool desync; ToolGroup aggregate stale mid-stream)
**Test file:** `tests/tui/test_plan_group_sync.py`
**Estimated tests:** 22

---

## Summary

Two state machines run in parallel without coordination:

1. **ToolCallViewState** (services/tools.py) — owns view phase, kind, density.
2. **PlannedCall** (in `app.planned_calls` list, displayed by PlanPanel) —
   owns plan-row state.

Their transitions are coordinated by explicit calls (`mark_plan_running`,
`mark_plan_done`, `mark_plan_cancelled`) at specific tools-service sites,
not via a single broker. Result:

- A GENERATED-then-cancelled tool stays PENDING in the plan forever.
- Plan can show DONE while the panel still streams (no atomic transition).
- ToolGroup aggregate counters (`+/-`, errs, duration) are stale mid-stream
  because they only recompute on result arrival.

This spec introduces a **PlanSyncBroker** that listens to view-state
transitions and updates the plan deterministically; and an **incremental
ToolGroup aggregate** that updates per-line, not per-result.

---

## PG-1 — `PlanSyncBroker` listens to view-state transitions

### Problem

`services/tools.py` has state-mutation sites that separately call `mark_plan_*`:

| Site | Line(s) | Mechanism | Plan call |
|------|---------|-----------|-----------|
| `_terminalize_tool_view` | 715 | `set_axis(view, "state", terminal_state)` | `mark_plan_done` (696), `mark_plan_cancelled` (698) |
| start adoption path | 973 | `view.state = ToolCallState.STARTED` (direct assignment) | `mark_plan_running` (1105) |
| fresh-start path | 1091 | `state=ToolCallState.STARTED` in `ToolCallViewState(...)` constructor — **cannot migrate to `_set_view_state`** | `mark_plan_running` (1105) |
| `append_tool_output` | 1178 | `set_axis(view, "state", ToolCallState.STREAMING)` | — (none) |
| `append_tool_output` | 1213 | `set_axis(view, "state", ToolCallState.COMPLETING)` | — (none) |

Lines 973 and 1091 bypass the axis-bus. A GENERATED → CANCELLED path (adopted
view cancelled before any start) never calls `mark_plan_cancelled`, so the plan
row stays PENDING.

Line 1091 is inside a constructor call (`ToolCallViewState(..., state=STARTED, ...)`) so
`_set_view_state` cannot be used there — requires a post-construction broker fire instead.

### Fix

**Step A — introduce `_set_view_state` wrapper** in `ToolRenderingService`:

```python
def _set_view_state(self, view: ToolCallViewState,
                    new: ToolCallState) -> None:
    """Single choke-point for all view state changes."""
    old = view.state
    if old == new:
        return
    set_axis(view, "state", new)
    if self._plan_broker is not None:
        self._plan_broker.on_view_state(view, old, new)
```

PG-2 wraps this body with `threading.RLock` for atomicity.

**Step B — migrate four assignable sites** to `_set_view_state`:

- `tools.py:715` — replace `set_axis(view, "state", terminal_state)` with
  `self._set_view_state(view, terminal_state)` (inside `_terminalize_tool_view`).
- `tools.py:973` — replace `view.state = ToolCallState.STARTED` with
  `self._set_view_state(view, ToolCallState.STARTED)` (adoption path; view was GENERATED).
- `tools.py:1178` — replace `set_axis(view, "state", ToolCallState.STREAMING)` with
  `self._set_view_state(view, ToolCallState.STREAMING)`.
- `tools.py:1213` — replace `set_axis(view, "state", ToolCallState.COMPLETING)` with
  `self._set_view_state(view, ToolCallState.COMPLETING)`.

**Step C — fresh-start constructor site (tools.py ~1091).**

Line 1091 is `state=ToolCallState.STARTED` inside `ToolCallViewState(...)`. Construct
with the existing kwarg, then immediately fire the broker manually:

```python
view = ToolCallViewState(..., state=ToolCallState.STARTED, ...)
self._tool_views_by_id[tool_call_id] = view
# Broker: first transition for fresh-start view (no prior GENERATED state).
if self._plan_broker is not None:
    self._plan_broker.on_view_state(view, ToolCallState.GENERATED, ToolCallState.STARTED)
```

**Step D — add `PlanSyncBroker`** in new module
`hermes_cli/tui/services/plan_sync.py`:

```python
from __future__ import annotations
import logging
from typing import TYPE_CHECKING
from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState

if TYPE_CHECKING:
    from hermes_cli.tui.services.tools import ToolRenderingService

_log = logging.getLogger(__name__)

class PlanSyncBroker:
    """Mirrors view-state transitions to plan-row state."""
    def __init__(self, svc: "ToolRenderingService") -> None:
        self._svc = svc

    def on_view_state(self, view: ToolCallViewState, old: ToolCallState,
                      new: ToolCallState) -> None:
        tid = view.tool_call_id
        if not tid:
            return
        match new:
            case ToolCallState.STARTED | ToolCallState.STREAMING:
                self._svc.mark_plan_running(tid)
            case ToolCallState.DONE:
                self._svc.mark_plan_done(tid, is_error=False, dur_ms=view.dur_ms or 0)
            case ToolCallState.ERROR:
                self._svc.mark_plan_done(tid, is_error=True, dur_ms=view.dur_ms or 0)
            case ToolCallState.CANCELLED:
                self._svc.mark_plan_cancelled(tid)
            case _:
                pass   # GENERATED, COMPLETING, REMOVED: no plan update
```

**Step E — wire broker into `ToolRenderingService.__init__`**:

```python
self._plan_broker: PlanSyncBroker | None = PlanSyncBroker(self)
```

**Step F — delete explicit plan calls** from these sites (now handled by broker):

- `_terminalize_tool_view` lines 696–698 (`mark_plan_done` / `mark_plan_cancelled`).
- `start_tool_call` line 1105 (`mark_plan_running`; covers both adoption and fresh-start paths).
- `complete_tool_call` line 1253 (`mark_plan_done`).

### Tests (8)

- `test_started_transitions_plan_running` — broker receives STARTED; assert `mark_plan_running` called with tool_call_id.
- `test_done_transitions_plan_done` — broker receives DONE with `view.dur_ms=500`; assert `mark_plan_done(id, is_error=False, dur_ms=500)`.
- `test_error_transitions_plan_error` — broker receives ERROR; assert `mark_plan_done(id, is_error=True, dur_ms=...)`.
- `test_cancelled_transitions_plan_cancelled` — broker receives CANCELLED; assert `mark_plan_cancelled(id)`.
- `test_generated_then_cancelled_transitions_plan_cancelled` — view in GENERATED state; `_set_view_state(view, CANCELLED)`; assert `mark_plan_cancelled` called (regression — currently fails because `.state=` assignments bypass broker).
- `test_streaming_does_not_double_mark_running` — view goes STARTED → STREAMING via two `_set_view_state` calls; assert `mark_plan_running` called exactly once (STREAMING fires broker which calls `mark_plan_running`; existing guard in `mark_plan_running` makes it idempotent — assert call count ≤ 2 and plan row still RUNNING, not toggled).
- `test_no_explicit_mark_plan_calls_in_tools_service` — AST walk `services/tools.py`; assert zero `Call` nodes with func name in `{"mark_plan_running", "mark_plan_done", "mark_plan_cancelled"}` outside the method definitions for those three functions and outside `_set_view_state`.
- `test_broker_dispatch_is_idempotent` — call `_set_view_state(view, DONE)` twice; assert the second call is a no-op (view.state already equals DONE so `old == new`, early-return fires before broker); assert `mark_plan_done` called exactly once.

---

## PG-2 — Plan transition atomic with view state

### Problem

Even after PG-1 is wired, there is a window between `set_axis` firing Textual
reactive watchers and the broker call, so PlanPanel can observe view `DONE`
while plan row is still `RUNNING`. Also, concurrent worker threads calling
`_set_view_state` on different views can interleave.

### Fix

Wrap `_set_view_state` with `threading.RLock`. Use `RLock` (not `Lock`):
`mark_plan_*` mutates `app.planned_calls` (a Textual reactive attribute). Textual
schedules watcher callbacks via `call_later` on the event-loop thread — they
never execute synchronously inside the lock, so no re-entry occurs. `RLock` is
the correct defensive choice regardless.

Add to `ToolRenderingService.__init__`:

```python
self._state_lock = threading.RLock()
```

Update `_set_view_state` body (introduced in PG-1) to:

```python
def _set_view_state(self, view: ToolCallViewState,
                    new: ToolCallState) -> None:
    with self._state_lock:
        old = view.state
        if old == new:
            return
        set_axis(view, "state", new)
        if self._plan_broker is not None:
            self._plan_broker.on_view_state(view, old, new)
    # Reactive watchers fire after lock releases — plan and view
    # are already consistent at this point.
```

### Tests (4)

- `test_no_intermediate_state_visible_to_plan_panel` — mock `mark_plan_done` to capture `view.state` at the moment it is called; assert captured state equals `DONE` (i.e., `set_axis` and broker fire in the same critical section, so view is already DONE when plan is updated).
- `test_plan_panel_observes_atomic_transition` — same mock pattern for `mark_plan_running`; assert view.state equals `STARTED` (not some prior state) when `mark_plan_running` is called.
- `test_concurrent_state_writes_serialized` — view starts at GENERATED. Thread A calls `_set_view_state(view, STARTED)`, thread B calls `_set_view_state(view, DONE)`; use a `threading.Event` to guarantee thread A enters the lock first. Assert: final `view.state == DONE`; `mark_plan_done` called exactly once; `mark_plan_running` called exactly once. (Test must enforce ordering — the spec does not guarantee any natural ordering between arbitrary STARTED and DONE races.)
- `test_view_done_implies_plan_done` — property-style test (parameterized over 20 random orderings): whenever `view.state == DONE`, plan row for that id must also be DONE.

---

## PG-3 — ToolGroup incremental aggregate

### Problem

`tool_group.py:371–447`. `recompute_aggregate()` runs only when a child's
`ToolPanel.Completed` event fires (line 464). During streaming, group header
shows stale counts (e.g., `0 err` while a child is streaming error lines).

### Fix

**Imports to add to `tool_group.py`** (PG-3 needs `ToolCallState`; PG-4 also needs `StrEnum` — add all here):

```python
from enum import StrEnum
from hermes_cli.tui.services.tools import ToolCallState
```

**Error counting — streaming heuristic.**

Add module-level constant to `tool_group.py`:

```python
_STREAMING_ERR_RE = re.compile(
    r"^(Error|error|Traceback \(most recent call last\)|FATAL|Exception)[:( ]"
)
```

Add `_line_err_count: int = 0` to `StreamingToolBlock` in
`tool_blocks/_streaming.py`: incremented in `append_line` when the raw line
matches `_STREAMING_ERR_RE` (import the constant from `tool_group` or duplicate
it); reset to `0` inside `complete()`.

`StreamingToolBlock.append_line` (at `tool_blocks/_streaming.py:220`) posts a
new message after appending the line:

```python
self.post_message(ToolGroup.StreamingLineAppended(raw))
```

(Import `ToolGroup` inside the method or at module level with a TYPE_CHECKING
guard to avoid a circular import.)

New message type on `ToolGroup` (defined before the class body uses it):

```python
class StreamingLineAppended(Message):
    def __init__(self, line: str) -> None:
        super().__init__()
        self.line = line
```

Add two plain-int counters to `ToolGroup`:

```python
_streaming_err_count: int = 0  # sum across currently-streaming children
_terminal_err_count: int = 0   # count of children that completed as ERROR
```

`ToolGroup.on_tool_group_streaming_line_appended`:

```python
def on_tool_group_streaming_line_appended(
        self, event: "ToolGroup.StreamingLineAppended") -> None:
    event.stop()
    if _STREAMING_ERR_RE.match(event.line):
        block = event.control           # the StreamingToolBlock that posted
        block._line_err_count += 1
        self._streaming_err_count += 1
        self._refresh_header_counts()
```

Modify `on_tool_panel_completed` to reconcile streaming → terminal on child
completion:

```python
def on_tool_panel_completed(self, event: object) -> None:
    try:
        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        if not isinstance(event, _TP.Completed):
            return
        event.stop()
        # Reconcile per-child streaming error count
        panel = event.control
        block = getattr(panel, "_block", None)
        child_errs = getattr(block, "_line_err_count", 0)
        self._streaming_err_count = max(0, self._streaming_err_count - child_errs)
        vs = getattr(panel, "_view_state", None)
        if vs is not None and vs.state == ToolCallState.ERROR:
            self._terminal_err_count += 1
        self.recompute_aggregate()   # handles diff/duration/summary_text
    except Exception:
        _log.exception("toolgroup: on_tool_panel_completed failed")
```

**`_refresh_header_counts()`** — partial header update using cached kwargs:

`ToolGroup` stores `_last_header_kwargs: dict` (initialized to `{}`). At the
end of `recompute_aggregate`, before calling `self._header.update(...)`, save the
full kwargs dict to `self._last_header_kwargs`. Then:

```python
def _refresh_header_counts(self) -> None:
    if not self._last_header_kwargs or self._header is None:
        return
    merged = {
        **self._last_header_kwargs,
        "error_count": self._streaming_err_count + self._terminal_err_count,
        "diff_add": self._running_diff_add,
        "diff_del": self._running_diff_del,
    }
    self._header.update(**merged)
```

**Diff stats — incremental.**

DiffRenderer posts `ToolGroup.DiffStatUpdate(add: int, del_: int)` after
parsing each diff-hunk line (lines starting with `+` or `-` but not `+++`/`---`).

Add to `ToolGroup`:

```python
class DiffStatUpdate(Message):
    def __init__(self, add: int, del_: int) -> None:
        super().__init__()
        self.add = add
        self.del_ = del_

_running_diff_add: int = 0
_running_diff_del: int = 0
```

`ToolGroup.on_tool_group_diff_stat_update` increments both counters and calls
`_refresh_header_counts()`. On `recompute_aggregate` (result arrival), the
terminal diff values from `_result_summary_v4` chips replace the running totals
(authoritative at terminal); also reset `_running_diff_add = 0`,
`_running_diff_del = 0` at that point.

**Duration:** unchanged (correctly computed at terminal).

### Tests (6)

- `test_streaming_error_increments_group_count` — post `StreamingLineAppended("Error: boom")` to group; assert `_streaming_err_count == 1` and header `error_count == 1`.
- `test_terminal_error_replaces_streaming_count` — post 3 error lines from a mock block with `_line_err_count=3`, then fire `ToolPanel.Completed` with view state ERROR; assert `_streaming_err_count == 0`, `_terminal_err_count == 1`, header `error_count == 1` (not 4).
- `test_diff_stats_increment_per_line` — post 3 `DiffStatUpdate(add=1, del_=0)` messages; assert `_running_diff_add == 3`.
- `test_diff_stats_finalize_on_complete` — running totals are 5/2; `recompute_aggregate` finds chips `+10/-3`; assert header shows `+10/-3` and `_running_diff_add == 0`.
- `test_group_header_shows_live_counts` — mid-stream (no Completed event yet); mock `_last_header_kwargs` with baseline; assert `_refresh_header_counts` calls `_header.update` with merged `error_count`.
- `test_no_double_count_on_terminal` — child streams 2 error lines (block._line_err_count=2), then completes as ERROR; assert final `_streaming_err_count == 0`, `_terminal_err_count == 1`, header `error_count == 1`.

---

## PG-4 — Group terminal-state convergence

### Problem

A `ToolGroup`'s terminal state is implicit — derived by polling child states.
No explicit group-level "DONE" or "ERROR" state. Plan row for a group can
render stale because it polls children after the fact.

### Fix

Add `ToolGroupState` to `tool_group.py` (top of file, before `ToolGroup`):

```python
class ToolGroupState(StrEnum):
    PENDING   = "pending"
    RUNNING   = "running"
    DONE      = "done"       # all children DONE
    PARTIAL   = "partial"    # mix of DONE and ERROR children
    ERROR     = "error"      # any child ERROR, none DONE yet
    CANCELLED = "cancelled"  # all children CANCELLED
```

Add `_group_state: ToolGroupState = ToolGroupState.PENDING` field on
`ToolGroup`.

Module-level helper `_recompute_group_state(children: list[ToolPanel]) -> ToolGroupState`:

```python
def _recompute_group_state(children: list) -> ToolGroupState:
    # Collect ToolCallState values from each child's _view_state
    raw_states = [
        getattr(getattr(c, "_view_state", None), "state", None)
        for c in children
    ]
    states = {s for s in raw_states if s is not None}
    if not states:
        return ToolGroupState.PENDING
    terminal = {ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED}
    if not states <= terminal:
        if any(s in (ToolCallState.STARTED, ToolCallState.STREAMING,
                     ToolCallState.COMPLETING) for s in states):
            return ToolGroupState.RUNNING
        return ToolGroupState.PENDING
    done = ToolCallState.DONE in states
    err  = ToolCallState.ERROR in states
    canc = ToolCallState.CANCELLED in states
    if canc and not done and not err:
        return ToolGroupState.CANCELLED
    if err and done:
        return ToolGroupState.PARTIAL
    if err:
        return ToolGroupState.ERROR
    return ToolGroupState.DONE
```

Called from `on_tool_panel_completed` (already triggered on child terminal).
`on_tool_panel_completed` already exists and is modified in PG-3; extend the
PG-3 version to build `children` and update `_group_state`:

```python
def on_tool_panel_completed(self, event: object) -> None:
    try:
        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        if not isinstance(event, _TP.Completed):
            return
        event.stop()
        # Reconcile streaming error count (PG-3)
        panel = event.control
        block = getattr(panel, "_block", None)
        child_errs = getattr(block, "_line_err_count", 0)
        self._streaming_err_count = max(0, self._streaming_err_count - child_errs)
        vs = getattr(panel, "_view_state", None)
        if vs is not None and vs.state == ToolCallState.ERROR:
            self._terminal_err_count += 1
        # Build children once for both recompute and group-state
        children = ([c for c in self._body.children if isinstance(c, _TP)]
                    if self._body is not None else [])
        self.recompute_aggregate()
        self._group_state = _recompute_group_state(children)  # PG-4
    except Exception:
        _log.exception("toolgroup: on_tool_panel_completed failed")
```

(Not triggered from PlanSyncBroker — broker handles individual tool views, not
group widgets; `on_tool_panel_completed` fires at the same time and is the
correct trigger.)

Group header terminal glyph (add to `SkinColors.default()` under new keys):

| `ToolGroupState` | glyph | `SkinColors` key |
|---|---|---|
| `DONE` | `✓` | `group_done` |
| `PARTIAL` | `~` | `group_partial` |
| `ERROR` | `✗` | `group_error` |
| `CANCELLED` | `-` | `group_cancelled` |

Note: `~` (U+007E, tilde) for PARTIAL avoids `±` (U+00B1) which falls outside
the ASCII-safe glyph range already used in SkinColors vocabulary.

### Tests (4)

- `test_all_children_done_group_done` — all children have `_view_state.state == DONE`; call `_recompute_group_state`; assert returns `ToolGroupState.DONE`.
- `test_one_child_error_group_error` — one child ERROR, none DONE; assert returns `ToolGroupState.ERROR`.
- `test_mix_done_error_group_partial` — one child DONE, one ERROR; assert returns `ToolGroupState.PARTIAL`.
- `test_all_cancelled_group_cancelled` — all children CANCELLED; assert returns `ToolGroupState.CANCELLED`.

---

## Implementation order

1. **PG-1** — introduce `_set_view_state`, add `PlanSyncBroker`, migrate four
   assignable state-mutation sites, add post-construction broker fire for
   fresh-start path, delete explicit `mark_plan_*` call sites.
2. **PG-2** — add `threading.RLock` wrapper to `_set_view_state`.
3. **PG-3** — streaming error counter + incremental diff stats.
4. **PG-4** — `ToolGroupState` enum + `_recompute_group_state`.

---

## Test file layout

```python
# tests/tui/test_plan_group_sync.py

class TestPG1Broker: ...           # 8 tests
class TestPG2Atomicity: ...        # 4 tests
class TestPG3IncrementalAgg: ...   # 6 tests
class TestPG4GroupTerminal: ...    # 4 tests
# Total: 22 tests
```

---

## Risk

PG-1 changes the contract of `mark_plan_*` (deletes call sites). Existing
tests that asserted call-site behaviour need migration to assert broker
dispatch instead.

PG-2 uses `RLock` (not `Lock`) because `mark_plan_*` mutates a Textual reactive
attribute whose watchers run via `call_later` on the event-loop thread, not
synchronously inside the lock. Re-entrant deadlock from within the lock is not
possible, but `RLock` is the correct defensive choice.

PG-3's streaming error regex is a heuristic; it may produce false positives on
tool output that starts with "Error" in non-error context. This is acceptable:
the counter is advisory only (shown in the header) and overwritten by the
authoritative `_result_summary_v4.is_error` at terminal.

PG-3 imports `ToolGroup` from `StreamingToolBlock.append_line`. Guard with
`TYPE_CHECKING` or a local import to avoid circular-import issues between
`tool_blocks/_streaming.py` and `tool_group.py`.
