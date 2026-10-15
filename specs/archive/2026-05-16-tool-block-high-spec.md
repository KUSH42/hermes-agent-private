# Tool Block Subsystem — HIGH-Severity Remediation Spec

**Status:** IMPLEMENTED — landed 2026-05-16 in commit 9be9edb5f (skin H + tool-block H-1..H-3); pre-existing invariant fixes in 98bd71382.
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** H-1, H-2, H-3 from `/home/xush/.hermes/audit_2026-05-16_tool_blocks.md`; folds in LOW items L-1 and L-5 that touch the same files.
**Test file:** `tests/tui/test_tool_block_high_remediation.py`
**Estimated tests:** ~22 (see breakdown in Test file layout)

---

## Summary

Close the three HIGH-severity findings from the 2026-05-16 tool block audit so
convergence criterion (4) ("audit produces ≤3 MED, 0 HIGH") can hold:

- **H-2** — wire the `COMPLETING` PHASE into `complete_tool_call` so the
  STREAMING → COMPLETING → {DONE, ERROR} transition actually happens at the
  axis bus, restoring the concept §"PHASE transition model" contract.
- **H-3** — fix the stall pulse-freeze gate so the motion channel freezes at
  1.5 s (concept §455) rather than 5 s. Reserve `STALL_SOFT_THRESHOLD_S = 5.0`
  for the microcopy-chip escalation only.
- **H-1** — bring `PlanSyncBroker` into line with concept §"ToolGroup /
  PlanSyncBroker". Implementation chooses **option (a)** from the audit:
  rename/clarify the broker's scope and migrate the group-rollup contract
  surface into `services/plan_sync.py` as a thin facade that delegates to
  `tool_group._recompute_group_state`, with an explicit `bind_children`
  registration entry point, debounced fan-out tick, and empty/nested rejection.
  This is the smallest code change that lets the concept clause stop being
  stranded without rewriting `tool_group.ToolGroup`.

LOW items folded in because they live in the touched files:
- **L-1** — `PlanSyncBroker` docstring (`plan_sync.py:20`) misattributes
  idempotency to the broker. Reworded as part of H-1.
- **L-5** — `match new:` in `plan_sync.py:35` lacks an explicit `COMPLETING`
  arm; once H-2 fires COMPLETING, this fallthrough becomes load-bearing.

Concept doc edits are **out of scope** — they belong to the separate
"v3.7 bump" spec the user has approved post-freeze. This spec does not edit
`docs/concept.md`.

Convergence implication: closing H-1/H-2/H-3 satisfies criterion (4)'s HIGH
leg (0 HIGH). MED leg (≤3) remains failing (10 MEDs); the follow-on MED-TB
spec will address those.

---

## H-2 — Wire `COMPLETING` PHASE through `complete_tool_call`

### Problem

`hermes_cli/tui/services/tools.py:1064` computes
`terminal_state = ToolCallState.ERROR if is_error else ToolCallState.DONE` and
then calls `_terminalize_tool_view(..., terminal_state=terminal_state, ...)`
at line 1086. `_terminalize_tool_view` at line 1132 calls
`_set_view_state(view, terminal_state)` directly. The intermediate
`COMPLETING` value defined in `ToolCallState` (line 77) is never written to
the axis bus from this path.

Concept §"PHASE transition model" (line 777) and §"Worked example: happy
path" event 5 require `STREAMING → COMPLETING → {DONE, ERR, CANCEL}`. The
classifier-trigger row in §Coupling (line 492) says KIND resolution is "gated
by PHASE entering COMPLETING" — today that gate is silent.

```python
# services/tools.py:1064 (current)
terminal_state = ToolCallState.ERROR if is_error else ToolCallState.DONE
# ... write to view (close_streaming_tool_block, stderr mirroring) ...
self._terminalize_tool_view(
    tool_call_id,
    terminal_state=terminal_state,
    ...
)
```

### Fix

Insert a single `_set_view_state(view, ToolCallState.COMPLETING)` call in
`complete_tool_call` **before** the close-streaming-block writes that
re-render the body, so the classifier dispatch (which currently runs inside
`close_streaming_tool_block` → renderer pick) observes `view.state ==
COMPLETING` and can branch on it.

`_terminalize_tool_view` continues to drive the final transition to
`{DONE, ERROR}`; the choke-point at `_set_view_state` (line 258) already
rejects no-op writes (`if old == new: return` at line 271), so the COMPLETING
→ COMPLETING case is naturally idempotent.

Also fold in **L-5**: replace the `case _: pass` arm in
`plan_sync.py:35` with an explicit `case ToolCallState.COMPLETING: pass` arm
and keep `case _: pass` for `GENERATED` / `PENDING` / `REMOVED`. The
`COMPLETING` arm carries a comment naming it "no plan transition — handled
on entry to DONE/ERROR by terminalize".

`_TERMINAL_STATES` (line 84) **must not** include `COMPLETING`. Verified.

```python
# services/tools.py — replacement region around line 1064
terminal_state = ToolCallState.ERROR if is_error else ToolCallState.DONE

# H-2: enter COMPLETING before classifier/body close runs, so KIND
# resolution is gated by PHASE per concept §"Coupling table" line 492.
self._set_view_state(view, ToolCallState.COMPLETING)

if diff_lines is not None:
    self.close_streaming_tool_block_with_diff(...)
else:
    self.close_streaming_tool_block(...)

# ... stderr mirror block ...

self._terminalize_tool_view(
    tool_call_id,
    terminal_state=terminal_state,
    ...
)
```

```python
# services/plan_sync.py — replace match _: pass arm
match new:
    case ToolCallState.STARTED | ToolCallState.STREAMING:
        self._svc.mark_plan_running(tid)
    case ToolCallState.DONE:
        self._svc.mark_plan_done(tid, is_error=False, dur_ms=view.dur_ms or 0)
    case ToolCallState.ERROR:
        self._svc.mark_plan_done(tid, is_error=True, dur_ms=view.dur_ms or 0)
    case ToolCallState.CANCELLED:
        self._svc.mark_plan_cancelled(tid)
    case ToolCallState.COMPLETING:
        pass  # L-5/H-2: no plan transition; DONE/ERROR is the next write.
    case _:
        pass  # GENERATED, PENDING, REMOVED: no plan update.
```

### Behavior table

| `complete_tool_call` argument | view.state before | Sequence of `_set_view_state` writes | view.state after `_terminalize_tool_view` | Plan transition fired |
|---|---|---|---|---|
| `is_error=False`, no diff | STREAMING | STREAMING → COMPLETING → DONE | DONE | `mark_plan_done(is_error=False)` once |
| `is_error=True`, no diff | STREAMING | STREAMING → COMPLETING → ERROR | ERROR | `mark_plan_done(is_error=True)` once |
| `is_error=False`, with diff | STREAMING | STREAMING → COMPLETING → DONE | DONE | `mark_plan_done(is_error=False)` once |
| Called with `view.state == COMPLETING` already (defensive replay) | COMPLETING | COMPLETING (no-op) → {DONE\|ERROR} | DONE / ERROR | one terminal `mark_plan_*` only |
| Called with `view.state == DONE` (terminal replay) | DONE | guarded by `_TERMINAL_STATES`; no-op | DONE | none |

### Tests (6)

- `test_completing_phase_entered_before_terminal_on_success` — assert the broker `on_view_state` callback receives a `new=COMPLETING` transition before the `new=DONE` transition; use a recording stub for the broker.
- `test_completing_phase_entered_before_terminal_on_error` — same but with `is_error=True`; expect COMPLETING then ERROR.
- `test_completing_is_idempotent_on_double_complete` — call `complete_tool_call` twice for the same tool_call_id; assert only one COMPLETING write and one terminal write (recursion guard + `old == new` short-circuit at `_set_view_state:271`).
- `test_plan_broker_completing_arm_is_noop` — drive `PlanSyncBroker.on_view_state(view, old=STREAMING, new=COMPLETING)`; assert no `mark_plan_*` is called on the service mock.
- `test_completing_not_in_terminal_states_frozenset` — pure invariant: `ToolCallState.COMPLETING not in _TERMINAL_STATES`.
- `test_completing_observed_by_watcher_before_done` — register a per-view watcher via `view._watchers.append(...)`; assert it sees `(view, "state", STREAMING, COMPLETING)` then `(view, "state", COMPLETING, DONE)`.

---

## H-3 — Stall pulse-freeze threshold

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:1060` reads
`STALL_SOFT_THRESHOLD_S` (5.0 s) to decide when the stalled-zero-byte pulse
freezes. Concept §"Stall is motion-only" line 199 and §"Perception budgets"
line 455 require 1.5 s for the motion-channel pulse freeze.
`MOTION_FREEZE_THRESHOLD_S = 1.5` (correct, used by `compute_motion_state`)
already exists in `stall_level.py:13` for this exact purpose.

```python
# tool_blocks/_streaming.py:1052-1061 (current)
@property
def is_stalled_zero_byte(self) -> bool:
    return (
        not self._completed
        and not self._abandoned
        and not self._is_unmounted
        and self._bytes_received == 0
        and self._last_line_time > 0.0
        and time.monotonic() - self._last_line_time > STALL_SOFT_THRESHOLD_S
    )
```

### Fix

Switch the gate constant to `MOTION_FREEZE_THRESHOLD_S` and update the
import. `STALL_SOFT_THRESHOLD_S` retains its current value (5.0) for the
microcopy chip escalation in `streaming_microcopy._stall_level_for`, which
must keep its meaning.

Update the import at `_streaming.py:31` to add `MOTION_FREEZE_THRESHOLD_S`
to the existing `stall_level` import line. Keep `STALL_SOFT_THRESHOLD_S` and
`_stall_level_for` imports — they remain used by microcopy paths in the same
module (verify via grep before deleting either).

```python
# tool_blocks/_streaming.py:31 — extend import (preserve all existing symbols)
from hermes_cli.tui.stall_level import (
    StallLevel, STALL_SOFT_THRESHOLD_S, MOTION_FREEZE_THRESHOLD_S, _stall_level_for,
    MotionState, compute_motion_state,  # already imported; keep unchanged
)

# tool_blocks/_streaming.py:1060 — replace constant
and time.monotonic() - self._last_line_time > MOTION_FREEZE_THRESHOLD_S
# H-3: motion channel freezes at 1.5s per concept §455.
# STALL_SOFT_THRESHOLD_S (5.0s) is microcopy-escalation only.
```

No change to `stall_level.py` itself — the two constants stay where they are
and keep their current values; only the **caller** is fixed.

### Behavior table

| `elapsed_since_last_line` | `is_stalled_zero_byte` before fix | `is_stalled_zero_byte` after fix | Microcopy chip level (unchanged) |
|---|---|---|---|
| 0.5 s | False | False | NONE |
| 1.4 s | False | False | NONE |
| 1.6 s | False | **True** | NONE |
| 3.0 s | False | True | NONE |
| 5.1 s | True | True | SOFT |
| 30.1 s | True | True | LIKELY |
| 90.1 s | True | True | DEAD |

### Tests (4)

- `test_is_stalled_zero_byte_false_below_1_5s` — set `_last_line_time = monotonic() - 1.0`; expect False.
- `test_is_stalled_zero_byte_true_at_1_5s_boundary` — set elapsed to 1.55 s; expect True.
- `test_is_stalled_zero_byte_still_true_above_5s` — elapsed 6 s; expect True (no regression at old threshold).
- `test_microcopy_soft_chip_still_fires_at_5s` — call `_stall_level_for(5.1)`; expect `StallLevel.SOFT` (escalation chip retains 5/30/90 s tiers — proves the two constants now have distinct meanings).

---

## H-1 — `PlanSyncBroker` contract gap

### Problem

`hermes_cli/tui/services/plan_sync.py:15-46` is a 45-line class that mirrors
`ToolCallViewState` transitions into the plan-panel `PlannedCall` row. It has
no `bind_children`, no `ToolGroupState` rollup, no debounce, no empty/nested
rejection. Concept §"ToolGroup / PlanSyncBroker — the multi-block primitive"
names this class as the cube↔cube broker that aggregates child PHASE values
into a `ToolGroupState`. The actual aggregation runs synchronously inside
`tool_group._recompute_group_state` (line 160) called from
`ToolGroup.recompute_aggregate` (line 538) per child — there is no broker
between them.

Additionally, `plan_sync.py:20` docstring claims "Idempotency is enforced by
each `mark_plan_*` guard (PENDING/RUNNING checks)" — those guards actually
live in `services/tools.py:720-748` (L-1).

### Fix

Choose **option (a)** from the audit: do not rewrite `tool_group.py`. Instead
add a thin facade in `plan_sync.py` that the concept clause can point at,
without changing the synchronous rollup contract that production already
relies on. The work is scoped so `tool_group.ToolGroup` keeps owning the
actual aggregation tick.

Add three pieces to `PlanSyncBroker`:

1. **Rename intent in docstring** — explicitly state the broker has two
   responsibilities now: (a) mirror per-view PHASE → plan-row (today's
   job), (b) expose a `bind_children` / `unbind_children` / `tick` surface
   that delegates to `tool_group._recompute_group_state`. Fix the
   L-1 wording: idempotency is enforced by `ToolRenderingService.mark_plan_*`
   guards, not the broker.

2. **`bind_children(parent_tool_call_id, children)`** — accepts the parent
   id and a list of child widgets/views (the same shape
   `ToolGroup.recompute_aggregate` reads). Validates:
   - `len(children) > 0` → else raise `ValueError("PlanSyncBroker.bind_children: empty children list")`.
   - none of the children have themselves been registered as a parent in
     `self._bound` → else raise `ValueError("PlanSyncBroker.bind_children: nested group rejected")`.
   - parent_id is non-empty → else `ValueError`.
   Stores into `self._bound: dict[str, list]` keyed by parent_id.

3. **`tick(parent_tool_call_id) -> ToolGroupState`** — synchronous facade
   over `tool_group._recompute_group_state(self._bound[parent_id], current_state=...)`.
   Caches the last result per parent_id in `self._last_group_state: dict[str, ToolGroupState]`
   and **passes the cached value through as `current_state`** so ERR-sticky
   latching (already implemented in `_recompute_group_state` via the
   `current_state in _TERMINAL_GROUP_STATES` early-return at line 166) is
   preserved.

4. **Debounce — explicitly out of scope.** The audit's option (a) is to
   document that the tick is synchronous and remove the 30 ms / ≤5 ms budget
   row from the concept (the **concept** edit happens in the v3.7 spec, not
   here). In this spec, `tick` is synchronous and named so; we add a
   comment at the call site noting "see v3.7 concept spec — debounce row is
   being removed in that pass, not added here."

5. **L-5 fold-in** — the explicit `case ToolCallState.COMPLETING: pass` arm
   is added as part of H-2; see that section.

6. `tool_group.ToolGroup.recompute_aggregate` is **not** modified. Existing
   callers continue to drive group rollup the way they do today. The new
   broker surface exists for concept reachability and for any future caller
   that wants a service-side group tick without holding a widget reference;
   no production caller is migrated in this spec.

```python
# services/plan_sync.py — full replacement
"""PG-1: PlanSyncBroker — mirrors view-state and exposes group-rollup facade.

Two responsibilities:
  1. on_view_state(view, old, new): mirror single-view PHASE transitions
     onto plan rows via ToolRenderingService.mark_plan_*.
  2. bind_children / unbind_children / tick: group rollup facade that
     delegates to tool_group._recompute_group_state.  Synchronous;
     ERR-sticky latching preserved via cached current_state.

Idempotency for (1) is enforced by ToolRenderingService.mark_plan_*
guards (PENDING/RUNNING checks in services/tools.py:720-748), not by
this broker.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from hermes_cli.tui.services.tools import ToolCallState, ToolCallViewState
from hermes_cli.tui.tool_group import (
    ToolGroupState,
    _recompute_group_state,
)

if TYPE_CHECKING:
    from hermes_cli.tui.services.tools import ToolRenderingService

_log = logging.getLogger(__name__)


class PlanSyncBroker:
    def __init__(self, svc: "ToolRenderingService") -> None:
        self._svc = svc
        self._bound: "dict[str, list]" = {}
        self._last_group_state: "dict[str, ToolGroupState]" = {}

    def on_view_state(
        self,
        view: ToolCallViewState,
        old: ToolCallState,
        new: ToolCallState,
    ) -> None:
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
            case ToolCallState.COMPLETING:
                pass  # H-2/L-5: classifier gate; no plan transition.
            case _:
                pass  # GENERATED, PENDING, REMOVED: no plan update.

    # ---- group rollup facade (concept §ToolGroup / PlanSyncBroker) ----

    def bind_children(self, parent_tool_call_id: str, children: list) -> None:
        """Register parent → children for group rollup.

        Raises ValueError on empty children, empty parent_id, or nested
        registration (a child already registered as a parent elsewhere).
        """
        if not parent_tool_call_id:
            raise ValueError("PlanSyncBroker.bind_children: empty parent_tool_call_id")
        if not children:
            raise ValueError("PlanSyncBroker.bind_children: empty children list")
        # Nesting check: no child may itself be a registered parent.
        for c in children:
            cid = getattr(getattr(c, "_view_state", None), "tool_call_id", None)
            if cid is not None and cid in self._bound:
                raise ValueError(
                    f"PlanSyncBroker.bind_children: nested group rejected — "
                    f"child {cid!r} is already registered as a parent "
                    f"(cross-group nesting not allowed)"
                )
        self._bound[parent_tool_call_id] = list(children)

    def unbind_children(self, parent_tool_call_id: str) -> None:
        self._bound.pop(parent_tool_call_id, None)
        self._last_group_state.pop(parent_tool_call_id, None)

    def tick(self, parent_tool_call_id: str) -> ToolGroupState:
        """Synchronous group-state recompute. ERR-sticky preserved via cache.

        Note: see v3.7 concept bump spec — debounce row in §"ToolGroup /
        PlanSyncBroker" is being removed there, not added here.
        """
        children = self._bound.get(parent_tool_call_id)
        if children is None:
            raise KeyError(
                f"PlanSyncBroker.tick: unbound parent {parent_tool_call_id!r}"
            )
        prev = self._last_group_state.get(parent_tool_call_id)
        new_state = _recompute_group_state(children, current_state=prev)
        self._last_group_state[parent_tool_call_id] = new_state
        return new_state
```

### Behavior table — broker rollup facade

| Call sequence | Expected outcome |
|---|---|
| `bind_children("p1", [c_running])` then `tick("p1")` | returns `RUNNING` |
| `bind_children("p1", [c_done, c_done])` then `tick("p1")` | returns `DONE` |
| `bind_children("p1", [c_err, c_done])` then `tick("p1")` | returns `ERR` |
| `tick` returns ERR, then children mutated so no ERR remains, `tick` again | returns ERR (sticky via cached `current_state`) |
| `bind_children("p1", [])` | raises `ValueError` |
| `bind_children("", [c])` | raises `ValueError` |
| `bind_children("p1", [c1])` then `bind_children("p2", [view_of_p1])` (nesting) | raises `ValueError` |
| `tick("unknown")` | raises `KeyError` |
| `unbind_children("p1")` then `tick("p1")` | raises `KeyError`; cache cleared |
| L-1 docstring grep | string "Idempotency is enforced by each `mark_plan_*` guard" absent; "ToolRenderingService.mark_plan_*" present |

### Tests (12)

Single-view path (regression guard for existing behaviour):
- `test_on_view_state_streaming_fires_mark_plan_running` — existing contract preserved.
- `test_on_view_state_done_fires_mark_plan_done_with_dur_ms` — existing contract preserved.
- `test_on_view_state_error_fires_mark_plan_done_is_error_true` — existing contract preserved.
- `test_on_view_state_cancelled_fires_mark_plan_cancelled` — existing contract preserved.

Group facade:
- `test_bind_children_rejects_empty_list` — `ValueError`.
- `test_bind_children_rejects_empty_parent_id` — `ValueError`.
- `test_bind_children_rejects_nested_registration` — child whose view_state.tool_call_id is already a registered parent → `ValueError`.
- `test_tick_returns_running_when_any_child_running` — uses fake child widgets with `_view_state.state = STREAMING`.
- `test_tick_returns_err_when_any_child_error` — fake children mix DONE + ERROR.
- `test_tick_err_sticky_after_children_mutate_to_clean` — set up ERR result, mutate children to all DONE, tick again, expect ERR (cache passthrough).
- `test_unbind_children_clears_cache_and_raises_on_next_tick` — `unbind_children` then `tick` → `KeyError`.
- `test_docstring_l1_correction` — `inspect.getsource(PlanSyncBroker)` no longer contains the misleading wording; contains "ToolRenderingService.mark_plan_*".

---

## Split decision

Total estimated tests: **6 (H-2) + 4 (H-3) + 12 (H-1) = 22**.

This is below the 30-test split threshold from the user instructions. Single
spec is acceptable. **No split required.**

If during implementation H-1 grows beyond 20 tests of its own (e.g. broker
debounce or async tick is added on review feedback), split into:
- **TB-H-A** — H-1 only (broker contract).
- **TB-H-B** — H-2 + H-3 (state machine + threshold).

H-1 is intentionally kept narrow (facade-only, no production migration of
`ToolGroup.recompute_aggregate`) to stay under the split threshold.

---

## Implementation order

1. **H-2 first** — smallest blast radius. Single `_set_view_state` insert in `complete_tool_call`, one explicit case arm in `plan_sync.py`. Other HIGHs depend on the broker test infrastructure that H-1 will extend, so do this in isolation before touching the broker.
2. **H-3 second** — pure constant swap + one import line change. Independent of H-1 and H-2 but cheaper to land after H-2 so the regression test set is already in place.
3. **H-1 last** — largest change. Adds a new public API surface to `PlanSyncBroker` without removing any existing behaviour, so H-2's broker test (`test_plan_broker_completing_arm_is_noop`) keeps passing. The existing on_view_state contract is preserved bit-for-bit.

After each step, run targeted tests (per project CLAUDE.md mapping):
- `tests/tui/test_tool_call_state_machine.py`
- `tests/tui/test_tool_call_lifecycle_regression.py`
- `tests/tui/test_invariants.py`
- `tests/tui/test_tool_block_high_remediation.py` (this spec's file)

Do **not** run the full TUI suite.

---

## Test file layout

```python
# tests/tui/test_tool_block_high_remediation.py

class TestH2CompletingPhase:                  # 6 tests
    def test_completing_phase_entered_before_terminal_on_success(self): ...
    def test_completing_phase_entered_before_terminal_on_error(self): ...
    def test_completing_is_idempotent_on_double_complete(self): ...
    def test_plan_broker_completing_arm_is_noop(self): ...
    def test_completing_not_in_terminal_states_frozenset(self): ...
    def test_completing_observed_by_watcher_before_done(self): ...

class TestH3StallThreshold:                   # 4 tests
    def test_is_stalled_zero_byte_false_below_1_5s(self): ...
    def test_is_stalled_zero_byte_true_at_1_5s_boundary(self): ...
    def test_is_stalled_zero_byte_still_true_above_5s(self): ...
    def test_microcopy_soft_chip_still_fires_at_5s(self): ...

class TestH1PlanSyncBrokerSingleView:         # 4 tests (regression)
    def test_on_view_state_streaming_fires_mark_plan_running(self): ...
    def test_on_view_state_done_fires_mark_plan_done_with_dur_ms(self): ...
    def test_on_view_state_error_fires_mark_plan_done_is_error_true(self): ...
    def test_on_view_state_cancelled_fires_mark_plan_cancelled(self): ...

class TestH1PlanSyncBrokerGroupFacade:        # 8 tests
    def test_bind_children_rejects_empty_list(self): ...
    def test_bind_children_rejects_empty_parent_id(self): ...
    def test_bind_children_rejects_nested_registration(self): ...
    def test_tick_returns_running_when_any_child_running(self): ...
    def test_tick_returns_err_when_any_child_error(self): ...
    def test_tick_err_sticky_after_children_mutate_to_clean(self): ...
    def test_unbind_children_clears_cache_and_raises_on_next_tick(self): ...
    def test_docstring_l1_correction(self): ...

# Total: 22 tests.
```

All tests use `types.SimpleNamespace` for view stubs and a recording mock for
`ToolRenderingService` (record `mark_plan_*` calls). No full app runs. No
mounted DOM. For H-2 watcher / lifecycle tests, build a real
`ToolCallViewState` dataclass instance and call `_set_view_state` on a
service constructed with a mock `app` (existing pattern in
`test_tool_call_state_machine.py`).

---

## Out of scope

- All concept-doc edits — deferred to v3.7 bump spec (user-approved separately).
- MED items M-1..M-10 — separate MED-TB spec.
- LOW items L-2 (concept-doc cosmetic), L-3 (DRY in `body_renderers/__init__.py`), L-4 (CLAUDE.md note) — not in touched files; deferred.
- Rewriting `tool_group.ToolGroup.recompute_aggregate` to call through the new broker — deliberately not done to keep H-1 inside the split threshold and to avoid touching live render paths.
- Adding a debounce / async tick to `PlanSyncBroker.tick` — concept's debounce row is being **deleted** by the v3.7 bump (option (a) of the audit), not implemented here.

---

## Convergence note

Closing H-1, H-2, H-3 brings the audit's HIGH count to **0**. Convergence
criterion (4) requires **0 HIGH and ≤3 MED simultaneously** — after this
spec lands, the gating leg becomes MED-count (currently 10). The MED-TB spec
must follow to fully close criterion (4). Criteria (1), (2), (3) are
unaffected by this spec; (2) (concept doc unchanged) is preserved because
this spec edits no concept text.
