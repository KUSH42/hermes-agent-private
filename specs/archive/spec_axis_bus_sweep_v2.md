# Axis Bus Sweep v2 + Optional `__setattr__` Guard (SPEC-AXIS-V2)

**Status:** IMPLEMENTED
**Date:** 2026-05-13
**Branch base:** `feat/textual-migration`
**Addresses:** AXIS-BUS-1, AXIS-BUS-2, IL-GAP-1, DENSITY-REASON-NO-AXIS
**Priority:** P0 (concept v3.6 contract; freeze lifted 2026-05-11)
**Concept §:** Concurrency invariants ("set_axis is the choke-point"); PHASE transition model; Coupling table; User overrides
**Test files:** `tests/tui/test_axis_bus_sweep.py` (extend), `tests/tui/test_plan_sync.py` (extend), `tests/tui/test_invariants.py` (extend IL-1)
**Estimated tests:** 9

---

## Naming conventions in this spec

Two choke-points exist in `services/tools.py`:

- **`set_axis(view, axis, value)`** — module-level function (line 158). Single mutation entry point that fires `_AxisWatcher` callbacks. Used for any single-axis write.
- **`self._set_view_state(view, new_state)`** — method on `ToolRenderingService` (line 233). Wraps `set_axis` for state-axis writes, acquires `self._state_lock` (an `RLock`), applies SLR-3 hint-clearing, then calls `self._plan_broker.on_view_state`. All PHASE transitions must go through this method.

"Route through `_set_view_state`" means call `self._set_view_state(view, new_state)` where `self` is the `ToolRenderingService` instance. "Route through `set_axis`" means call the module-level `set_axis(view, axis, value)`.

---

## Summary

The 2026-05-02 audit's CD-1 ("ToolCallHeader bypasses set_axis on PHASE write") was closed by deleting the dead header. The pattern has re-emerged in `services/tools.py`, the module that owns the contract. Three writes mutate `view.*` directly, bypassing `_set_view_state` / `set_axis`:

| Site | Edge | Concept § violated |
|---|---|---|
| `services/tools.py:786-787` | STARTED → STREAMING | PHASE transition model; broker tick missing |
| `services/tools.py:942` | GENERATED → STARTED (adoption) | PHASE transition model; LL-5 adoption-flash hook skipped |
| `services/tools.py:171-190` | `user_kind_override` direct write + parent.parent header walk | User overrides; IL-1 sibling private reads |

`tool_panel/_core.py:431` `density_reason` is a fourth violator — written direct after `set_axis(density)`, so any watcher fired by `set_axis(density)` observes stale `density_reason` for one tick.

Because the same module owns the contract and violates it three different ways, the contract is leaky and inconvenient. This spec ports the writes through the bus AND adds an optional `__setattr__` guard on `ToolCallViewState` that rejects writes to AxisName fields from outside `set_axis` / `_set_view_state` (controlled by `HERMES_AXIS_BUS_STRICT=1`, default off in production, on in tests). This makes the next regression a test failure rather than a missed concept §refs.

---

## AXIS-V2-1 — Route STARTED → STREAMING through `_set_view_state`

### Problem

`hermes_cli/tui/services/tools.py:786-787`:
```python
if view.state is ToolCallState.STARTED:
    view.state = ToolCallState.STREAMING  # raw write — skips set_axis chain
```

Skips `_set_view_state` (lines 233-260), so:
- SLR-3 `streaming_kind_hint` clear path does not run.
- `PlanSyncBroker.on_view_state` does not fire — group state stays stale.
- All `_AxisWatcher` callbacks do not fire.

STARTED → STREAMING is the highest-frequency PHASE edge (every tool's first chunk). The choke-point exists in `_set_view_state` but is bypassed for that one edge.

### Threading context

`append_tool_output` (line 778) runs on the Textual event-loop thread. `_set_view_state` acquires `self._state_lock`, which is a `threading.RLock` — re-entrant from the same thread. The thread-local recursion guard (`_set_view_state_local`) prevents actual recursive calls to `_set_view_state` from watcher callbacks; it does not prevent the initial call from `append_tool_output`. Replacing the raw write with `self._set_view_state(...)` is therefore safe: same thread, no recursion from this call site.

### Fix

Replace line 787 with:
```python
self._set_view_state(view, ToolCallState.STREAMING)
```

`self` here is the `ToolRenderingService` instance (the class that owns `append_tool_output`).

### Tests (1)
- `tests/tui/test_axis_bus_sweep.py::TestAB4StartedToStreamingPublishes` — register a watcher for `axis="state"` on the view AND capture calls to `PlanSyncBroker.on_view_state`; deliver first chunk via `append_tool_output`; assert (a) watcher fires with `new=ToolCallState.STREAMING` and (b) broker's `on_view_state` is called with the correct old/new states.

---

## AXIS-V2-2 — Route GENERATED → STARTED adoption through `_set_view_state`

### Problem

`hermes_cli/tui/services/tools.py:942`:
```python
gen_view.state = ToolCallState.STARTED  # raw write
gen_view.parent_tool_call_id = parent_view.tool_call_id
gen_view.adopted_at = time.monotonic()
```

`gen_view` is a `ToolCallViewState` instance returned by `_pop_pending_gen_for`. PlanSyncBroker is silent on adoption; group state stays PENDING even when the first child actually started; LL-5 adoption-flash hook skipped.

### Fix

Move the state write to the end of the block, after the related fields are populated:
```python
gen_view.parent_tool_call_id = parent_view.tool_call_id
gen_view.adopted_at = time.monotonic()
self._set_view_state(gen_view, ToolCallState.STARTED)
```

`self` is the `ToolRenderingService` instance. Broker reads `parent_tool_call_id` from the view during its callback — populate ids first, then publish state.

### Broker→group state mapping

`PlanSyncBroker.on_view_state` infers `ToolGroupState` from child view states: any child in STARTED or later (non-PENDING, non-GENERATED) transitions the group from PENDING → RUNNING. The test can verify this by checking the group's state after adoption completes.

### Tests (1)
- `tests/tui/test_plan_sync.py::TestGroupAdoption` — construct a `ToolRenderingService` with a real `PlanSyncBroker` (not mocked, so group-state logic runs); set up a `gen_view` in GENERATED state with `parent_tool_call_id=None`; trigger adoption; assert (a) `gen_view.parent_tool_call_id` is set to the parent id before the broker callback fires (capture ordering by wrapping `on_view_state` via `unittest.mock.patch.object` as a spy), (b) broker's `on_view_state` is called with `old=GENERATED, new=STARTED`, and (c) the parent group's `ToolGroupState` transitions PENDING → RUNNING after adoption.

---

## AXIS-V2-3 — Bring `user_kind_override` onto the axis bus

### Problem

`hermes_cli/tui/services/tools.py:171-190` (`set_user_kind_override`):
```python
def set_user_kind_override(view, value, *, source_widget=None):
    if view.user_kind_override == value:
        return
    view.user_kind_override = value  # raw write
    if source_widget is None:
        return
    try:
        panel = getattr(source_widget, "parent", None)
        panel = getattr(panel, "parent", None) if panel is not None else None
        header = getattr(panel, "_block", None)
        header = getattr(header, "_header", None) if header is not None else None
        if header is not None:
            header.refresh()
    except Exception:
        logger.exception("set_user_kind_override: header refresh failed")
```

- Watchers cannot subscribe; consumers must poll.
- Parent-walk reach is exactly the cross-widget access concept §IL-1 forbids.
- 2026-05-02 audit's CD-4 / IL-GAP-1 stayed open through the freeze.
- The parent-walk block (lines 182-190) is a guarded header refresh with no other side effects beyond that one `.refresh()` call. Deleting it is safe because the axis-watcher mechanism replaces it.

### Fix

Add `"user_kind_override"` to the `AxisName` Literal at `services/tools.py:142`. Route through the module-level `set_axis`:

```python
AxisName = Literal["state", "density", "kind", "user_kind_override"]

def set_user_kind_override(view, value, *, source_widget=None):
    set_axis(view, "user_kind_override", value)
    # source_widget is accepted but ignored — header refresh now driven by axis watcher.
```

Keep the `source_widget` keyword parameter in the signature for backward compatibility (existing callers pass it). The body reduces to a single `set_axis` call; `source_widget` is silently ignored. Delete the equality check, raw write, and parent-walk block (lines 177-190). The equality-check early-exit is already handled by `set_axis` (which returns early when `old == value`).

Header subscribes as an `_AxisWatcher` in `attach_stream_axis_watcher`. **Important:** `_AxisWatcher` signature is `Callable[[ToolCallViewState, AxisName, Any, Any], None]` — four positional args: `(view, axis, old_value, new_value)`. The module-level `add_axis_watcher(view, watcher)` registers it. If the header is unmounted before the lambda fires, `.refresh()` on an unmounted widget is a no-op in Textual 8.x (not a crash); no guard is needed.

```python
def attach_stream_axis_watcher(view, header):
    # existing watchers for state/density/kind
    # NEW: override watcher refreshes header caption
    add_axis_watcher(view, lambda v, axis, old, new: header.refresh())
```

### Tests (2)
- `tests/tui/test_axis_bus_sweep.py::TestUserKindOverrideWatcher` — call `add_axis_watcher(view, watcher)` on a view; call `set_user_kind_override(view, new_kind)`; assert watcher was called with `axis="user_kind_override"` and the new value.
- `tests/tui/test_invariants.py::TestIL1SiblingPrivateReads` — extend with an AST gate that parses `services/tools.py` and asserts no node matches the pattern `Attribute(attr='refresh') where the value chain traverses two or more .parent accesses from a non-self base`. Concretely: scan for `getattr(...parent...parent..._header...).refresh()` or `ast.Attribute` chains where `_header` appears after two or more `parent` attribute accesses originating from a parameter other than `self`. The test fails if any such pattern is found.

---

## AXIS-V2-4 — Resolve `density_reason` ordering

### Problem

`hermes_cli/tui/tool_panel/_core.py:431`:
```python
set_axis(vs, "density", new_density)  # fires watchers — density_reason still stale
vs.density_reason = reason            # raw write AFTER set_axis
```

Watcher fired by `set_axis(density)` reads stale `vs.density_reason`. Note: `density_reason` is intentionally NOT in `_AXIS_FIELDS` (see AXIS-V2-5) — it is a dependent field whose value is meaningful only alongside `density`. Adding it to `_AXIS_FIELDS` would require a separate watcher event and is out of scope here. The ordering fix is sufficient.

### Fix

Two acceptable resolutions; pick **B**:

**A.** Add `"density_reason"` to AxisName, route through `set_axis`. Cleaner but adds a field whose only consumer is the caption-rendering header.

**B.** Reorder — write `density_reason` *before* `set_axis(density)`, with an explicit comment:
```python
# density_reason MUST be set before set_axis(density) so watchers see consistent pair.
# Future: if density_reason gains a second consumer, promote to set_axis (Resolution A).
vs.density_reason = reason
set_axis(vs, "density", new_density)
```

There is exactly one site in the codebase that writes `density_reason` (`tool_panel/_core.py:431`). Add the inline-rationale comment at that site.

The `density_reason` field is not in `_AXIS_FIELDS` (AXIS-V2-5), so the `__setattr__` guard will not fire on it. This is correct — `density_reason` is a satellite field, not an axis. If a future developer adds another write after `set_axis(density)`, the ordering will break again; the comment is the only guard.

### Tests (1)
- `tests/tui/test_axis_bus_sweep.py::TestDensityReasonPairedAtomic` — register a density watcher on a view; call `_publish_layout_axis` (or the equivalent path through `_apply_layout`); in the watcher callback, assert `view.density_reason` already matches the new tier's expected reason string (not the prior stale value).

---

## AXIS-V2-5 — Optional strict `__setattr__` guard

### Problem

The contract is policy-only. Three regressions in one module across one release cycle prove the policy is insufficient.

### Fix

`ToolCallViewState` is a `@dataclass`. Overriding `__setattr__` on a dataclass is safe, but note: the dataclass-generated `__init__` calls `object.__setattr__` directly (bypassing any `__setattr__` override), so the guard does NOT fire during `__init__`. This is correct — init-time field assignments are not axis bus violations.

Add to `services/tools.py`, as class-level attributes and a method override on `ToolCallViewState`:

```python
# Module-level (evaluated once at import):
_AXIS_FIELDS = frozenset({"state", "density", "kind", "user_kind_override"})
_AXIS_STRICT = _env.is_truthy_env("HERMES_AXIS_BUS_STRICT")  # default off

# On ToolCallViewState:
def __setattr__(self, name, value):
    if (
        _AXIS_STRICT
        and name in _AXIS_FIELDS
        and getattr(self, "_in_set_axis", False) is False
    ):
        raise RuntimeError(
            f"ToolCallViewState.{name} written outside set_axis/_set_view_state "
            f"(HERMES_AXIS_BUS_STRICT=1). Concept §Concurrency invariants."
        )
    super().__setattr__(name, value)
```

`_in_set_axis` is NOT in `_AXIS_FIELDS` — assigning `view._in_set_axis = True` does not trigger the guard (the guard only fires when `name in _AXIS_FIELDS`).

The module-level `set_axis` function sets `_in_set_axis` on the view for the duration of the write:

```python
def set_axis(view: "ToolCallViewState", axis: "AxisName", value: Any) -> None:
    """Single mutation entry point that fires watchers."""
    old = getattr(view, axis)
    if old == value:
        return
    view._in_set_axis = True
    try:
        setattr(view, axis, value)
    finally:
        view._in_set_axis = False
    for w in list(view._watchers):
        try:
            w(view, axis, old, value)
        except Exception:
            logger.exception("axis watcher failed (axis=%s); continuing", axis)
```

Because `_AXIS_STRICT` is a module-level constant evaluated at import time, tests that need strict mode must monkeypatch the module-level name — not the environment variable — using a pytest fixture:

```python
@pytest.fixture
def strict_axis(monkeypatch):
    import hermes_cli.tui.services.tools as _tools
    monkeypatch.setattr(_tools, "_AXIS_STRICT", True)
```

All AXIS-V2-5 tests must use this fixture. Tests that verify the default-off behaviour must NOT set `HERMES_AXIS_BUS_STRICT` in the ambient environment; instead, monkeypatch `_AXIS_STRICT` to `False` explicitly to be CI-safe.

### Tests (4)
- `test_axis_strict_blocks_raw_write_to_state` — with `strict_axis` fixture, write `view.state = ...` directly; assert `RuntimeError` raised.
- `test_axis_strict_allows_set_axis` — with `strict_axis` fixture, call `set_axis(view, "state", ...)` via the module-level function; assert no `RuntimeError`.
- `test_axis_strict_allows_set_view_state` — with `strict_axis` fixture, call `self._set_view_state(view, ...)` via a `ToolRenderingService` instance; assert no `RuntimeError`. (Works transitively: `_set_view_state` calls `set_axis`, which sets `_in_set_axis = True` before the `setattr`, so the guard sees the flag.)
- `test_axis_strict_disabled_by_default` — monkeypatch `_AXIS_STRICT = False` explicitly; write `view.state = ...` directly; assert no `RuntimeError` raised.

---

## Success criteria

1. All four sites use `_set_view_state` / `set_axis` / explicit ordering as specified.
2. Targeted tests pass: `tests/tui/test_axis_bus_sweep.py`, `tests/tui/test_plan_sync.py`, `tests/tui/test_invariants.py`.
3. With `_AXIS_STRICT = True` (monkeypatched in test fixtures, not env var), all targeted test files for the changed modules pass with no new failures.
4. Concept §"Concurrency invariants" no longer drifts from implementation; freeze can re-evaluate.

## Implementation order

1. **AXIS-V2-1** first — highest-frequency edge; safest mechanical change.
2. **AXIS-V2-4** second — reorder in `_core.py`; touches only ordering, no new API.
3. **AXIS-V2-2** third — adoption path; needs `_set_view_state` confirmed working (AXIS-V2-1).
4. **AXIS-V2-3** fourth — new AxisName + delete parent-walk; more surface area.
5. **AXIS-V2-5** last — the guard validates all prior fixes are clean; run with `strict_axis` fixture after all fixes land.

## Rejected alternatives

- **Replace `set_axis` with property setters.** Properties don't compose with multi-axis atomic writes (`_set_view_state` writes 2 fields: hint clear + state).
- **Delete `_set_view_state` and inline the broker call.** Hides the choke-point; defeats the design.
- **Override `__setattr__` via `__init_subclass__` or attrs/dataclasses `__post_init__`.** `ToolCallViewState` is a plain `@dataclass`; overriding `__setattr__` directly is simpler. Dataclass `__init__` uses `object.__setattr__` internally, so the override does not interfere with construction.
