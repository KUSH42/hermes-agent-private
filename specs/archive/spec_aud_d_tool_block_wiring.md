# Tool Block Subsystem — Production Wiring Spec

**Status:** IMPLEMENTED  
**Date:** 2026-05-18  
**Branch base:** `feat/textual-migration`  
**Addresses:** H-TB-1, H-TB-3, H-TB-4, M-TB-3, M-TB-4  
**Test file:** `tests/tui/test_aud_d_tool_block_wiring.py`  
**Estimated tests:** 20  

---

## Summary

The tool block subsystem's state-machine infrastructure is tested in isolation but partially disconnected from production paths. `set_block_state` is never called from production code — the settled-state perception budget and adoption flash are therefore dead in shipping. The PlanSyncBroker rollup facade (`bind_children`/`tick`) has zero production callers. The `"↩ replaced"` flash uses `getattr(panel,'id',None)` which produces `"tool-header::None"` — an unregistered channel — silently dropping the flash (H-TB-3). Two medium issues are bundled: `error_category` is typed `Any | None` instead of `ErrorCategory | None`, and `user_kind_override` is lost on retry/preemption.

Note: H-TB-2 (ResultKind enum missing browser_*/BINARY/SHELL) touches `tool_payload.py`, body_renderers routing, and the concept doc — that is a separate, larger spec post-freeze-lift.

---

## H-TB-1 — `set_block_state` never called from production — settled state unwired

### Problem

`tool_blocks/_streaming.py:983-1038`: `StreamingToolBlock.set_block_state()` is the sole caller of `_arm_settled_timer()` and `_was_generated`. Zero production callers invoke it. Consequence: settled timer never arms, LL-5 adoption flash never fires, feedback's settled-suppression is unreachable.

`ToolRenderingService._set_view_state` (`services/tools.py:357-377`) calls `set_axis(view, "state", new)` to advance PHASE but never forwards this to `view.block.set_block_state`.

### Fix

In `_set_view_state`, after `set_axis`:

```python
# services/tools.py, _set_view_state (~line 370):
set_axis(view, "state", new)

# Forward to block settled-state machinery
block = getattr(view, "block", None)
if block is not None and hasattr(block, "set_block_state"):
    try:
        block.set_block_state(new)
    except Exception:
        _log.warning(
            "set_block_state failed for view %s → %s",
            view.tool_call_id, new, exc_info=True,
        )
```

The secondary `attach_stream_axis_watcher` clause is dropped. `_set_view_state` is the only mutator of `view.state` in production — forwarding from there covers all paths. No header-level wiring is needed.

### Tests (4)

- `test_set_view_state_calls_set_block_state` — mock `block.set_block_state`; call `_set_view_state(view, DONE)`; assert `set_block_state(DONE)` called
- `test_set_view_state_no_block_is_safe` — view with no `.block` attribute; assert no exception
- `test_settled_timer_arms_on_done_transition` — via `_set_view_state(view, DONE)`; assert `_arm_settled_timer` eventually called
- `test_set_block_state_exception_logged_at_warning` — `set_block_state` raises; assert WARNING logged; no propagation

---

## H-TB-3 — `"↩ replaced"` flash uses wrong channel id

### Problem

`services/tools.py:1277`: the `"↩ replaced"` flash uses `getattr(panel, 'id', None)` to build the channel name, which produces `"tool-header::None"` whenever `panel.id` is not set. The channel `"tool-header::None"` is never registered, so the flash is silently dropped.

### Fix

Replace `getattr(panel, 'id', None)` with the canonical `tool_call_id` variable already in scope:

```python
# services/tools.py, "↩ replaced" flash (~line 1277):
# Before:
self.app.feedback.flash(f"tool-header::{getattr(panel, 'id', None)}", ...)
# After:
self.app.feedback.flash(f"tool-header::{tool_call_id}", ...)
```

### Tests (3)

- `test_replaced_flash_uses_tool_call_id_channel` — assert channel is `f"tool-header::{tool_call_id}"`, not `getattr(panel,'id',None)`
- `test_replaced_flash_tolerates_missing_channel` — channel not in registry; assert no exception propagates
- `test_replaced_flash_fires_before_termination` — assert flash fires before `_terminalize_tool_view` in call sequence

---

## H-TB-4 — `PlanSyncBroker.bind_children` dead code — rollup facade never wired

### Problem

`services/plan_sync.py:73-112`: `bind_children`/`unbind_children`/`tick` have zero production callers. The group rollup facade is wired to nothing. `tool_group._recompute_group_state` is the actual owner. This is documented v3.7 drift that the freeze deferred.

### Fix

Delete the dead facade methods and update the minimal doc reference:

```python
# services/plan_sync.py — remove:
#   bind_children (lines 73-89)
#   unbind_children (lines 91-101)
#   tick (lines 103-112)
```

Update any docstring/comment that claims `PlanSyncBroker` owns group rollup to say "group rollup is owned by `tool_group._recompute_group_state`; the broker owns per-view plan-state mirroring only."

If the concept freeze is still in force (through 2026-05-11 — note: freeze has already lifted as of today, 2026-05-18), add a v3.7 changelog entry to `docs/concept.md` clarifying ownership. **Post-freeze this is approved.**

### Tests (4)

- `test_plan_sync_broker_has_no_bind_children` — `assert not hasattr(PlanSyncBroker, 'bind_children')` (deletion confirmed)
- `test_plan_sync_broker_on_view_state_still_works` — `on_view_state(DONE)` correctly marks plan row (surviving functionality)
- `test_recompute_group_state_is_canonical_rollup_owner` — `ToolGroup._recompute_group_state` called on child PHASE changes (integration)
- `test_bind_children_absent_from_hermes_cli` — AST import-walk: collect all names imported from `plan_sync` across `hermes_cli/`; assert `bind_children`, `unbind_children`, and `tick` are not in the set

---

## M-TB-3 — `error_category` typed `Any | None` — unconstrained parallel vocabulary

### Problem

`services/tools.py:149`: `ToolCallViewState.error_category` is typed `Any | None` but is always set via `set_axis` to `ErrorCategory` instances. The type is unenforced.

Note: `error_kind: str | None` (line 135) appears at 8+ callsites (`services/tools.py:135, 244, 296, 299, 308, 818, 1093, 1366`) and on `_ToolCallRecord`. It is NOT renamed — renaming would require migrating all those sites and their tests. It is a separate, free-form MCP error string field and remains `error_kind`.

### Fix

Change only the type annotation of `error_category` on `tool_call_view_state.py` (currently inlined in `services/tools.py:149`):

```python
# services/tools.py, ToolCallViewState (~line 149):
# Before:
error_category: "Any | None" = None
# After:
error_category: "ErrorCategory | None" = None
```

Add an unconditional import (no `TYPE_CHECKING` guard — `error_taxonomy.py` imports only `re` and `enum`, so there is no circular-import risk):

```python
from hermes_cli.tui.services.error_taxonomy import ErrorCategory
```

Add an invariant in `test_invariants.py`: walk `set_axis(view, "error_category", ...)` call sites and assert the value is always an `ErrorCategory` instance or `None`.

### Tests (3)

- `test_error_category_accepts_error_category_instance` — `set_axis(view, "error_category", ErrorCategory.TIMEOUT)` → no error
- `test_error_category_annotation_is_error_category_or_none` — runtime check: `get_type_hints(ToolCallViewState)["error_category"] == Optional[ErrorCategory]`
- `test_axis_setter_invariant_error_category_type` — AST sweep: all `set_axis(..., "error_category", ...)` callers pass `ErrorCategory | None`

---

## M-TB-4 — `user_kind_override` lost on retry/preemption

### Problem

`services/tools.py:1264-1320`: when a tool call is preempted, `start_tool_call` constructs a fresh `ToolCallViewState` with `user_kind_override=None` (default). The prior view's override is in `history_by_id` but not copied to the new view. A user's `t` override on attempt 1 is silently lost on attempt 2.

### Fix

`start_tool_call` has **two** branches that produce a live view. The override-copy must apply in **both**:

1. **gen_view adoption** (line ~1331): `gen_view` is adopted from `_pending_gen`; `view = gen_view` at line 1371.
2. **Fresh construction** (line ~1381): `view = ToolCallViewState(...)` when no gen block exists.

Add a helper called from both branches, after the view is assigned but before `_wire_args`:

```python
def _copy_user_overrides(src: ToolCallViewState | None, dst: ToolCallViewState) -> None:
    """Re-apply user overrides from a prior view (preemption or gen_view adoption)."""
    if src is None:
        return
    prior_kind = getattr(src, "user_kind_override", None)
    prior_collapse = getattr(src, "user_collapse_override", False)
    if prior_kind is not None:
        set_axis(dst, "user_kind_override", prior_kind)
    if prior_collapse:  # bool, no None state — False means no override
        dst.user_collapse_override = prior_collapse  # not in _AXIS_FIELDS
```

Call site (after both branches set `view`, before `_wire_args`):

```python
_copy_user_overrides(existing, view)   # existing is None on first attempt
```

### Tests (6)

- `test_user_kind_override_preserved_on_preemption` — set override on view; preempt (fresh-construction path); assert new view carries the override
- `test_user_kind_override_preserved_on_gen_view_adoption` — set override on existing view; gen_view adoption path; assert `gen_view` carries the override after `_copy_user_overrides`
- `test_user_collapse_override_preserved_on_preemption` — same for collapse override (fresh path)
- `test_no_override_on_first_attempt` — `existing=None`; assert `user_kind_override=None` on new view
- `test_override_preserved_across_multiple_preemptions` — preempt twice; override survives both iterations
- `test_override_not_inherited_from_different_tool_call` — override from tool A does not leak to tool B

---

## Implementation order

1. **H-TB-3** first — replace `getattr(panel,'id',None)` with `tool_call_id`; zero semantic change to state machine
2. **M-TB-3** — type `error_category`; enables type checking to catch M-TB-3 callers automatically
3. **H-TB-1** — wire `set_block_state` from `_set_view_state`; depends on M-TB-3 for clean type contract
4. **M-TB-4** — user override preservation; depends on H-TB-1 (needs clean view construction path)
5. **H-TB-4** — delete dead broker facade; independent; last to avoid breaking any tests that reference the methods

---

## Test file layout

```python
# tests/tui/test_aud_d_tool_block_wiring.py

class TestSetBlockStateWiring:     # 4 tests  (H-TB-1)
class TestPreemptionFlashOrdering: # 3 tests  (H-TB-3)
class TestBrokerFacadeDeletion:    # 4 tests  (H-TB-4)
class TestErrorCategoryTyping:     # 3 tests  (M-TB-3)
class TestUserOverridePreservation:# 6 tests  (M-TB-4)
# Total: 20 tests
```

Tests use `MagicMock(spec=ToolCallViewState)` for view stubs; `_FakeFeedback` defined inline in the test file (copy the class from `tests/tui/test_da_h_fixes.py` — do not import from `tests/tui/fixtures/`) for flash assertions. No DOM mount required.
