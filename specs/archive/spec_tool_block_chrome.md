# Tool Block — Chrome (Left Rail Visibility) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** L-RAIL-1 (audit `2026-05-19-screenshot-audit.md`)
**Test file:** `tests/tui/test_tool_block_chrome.py`
**Estimated tests:** ~5

Note: M-TB-2 (internal scrollbar) is dropped from this spec. `ToolBodyContainer CopyableRichLog` already has `overflow-y: hidden` in `hermes.tcss` (line 658). The `CopyableRichLog` does not scroll internally — the parent `OutputPanel` is the single scroll container. There is no scrollbar to fix.

---

## Summary

`ToolPanel.on_mount` in `tool_panel/_core.py` (line 315) unconditionally calls `self.add_class("tool-panel--accent")`, applying a `border-left: vkey $accent` rail via `hermes.tcss`. For tool calls that are not part of a plan (not in `app.planned_calls`), this left rail reads as decoration with no associated plan content. This spec gates the class on whether the tool call has a corresponding plan entry.

Plan entries are tracked in `app.planned_calls` (a list of `PlannedCall` objects, each with a `tool_call_id`). The gate is per-tool-call, not per-turn (the architecture has no turn-level grouping — `ToolCallViewState` has no `turn_id` field).

---

## L-RAIL-1 — Left accent rail drawn on plan-less tool calls

### Problem

```python
# tool_panel/_core.py:315
def on_mount(self) -> None:
    ...
    self.add_class("tool-panel--accent")   # unconditional — always shows rail
```

`hermes.tcss`:
```tcss
ToolPanel.tool-panel--accent { border-left: vkey $accent 30%; }
ToolPanel.category-file.tool-panel--accent { border-left: vkey $accent 80%; }
/* ... all categories have a colored border-left ... */
```

Tool calls not in `app.planned_calls` get the rail anyway.

### Fix

**Step 1:** Add a query helper to `ToolRenderingService` (or access `app.planned_calls` directly):

```python
# services/tools.py (on ToolRenderingService)
def has_plan_entry_for(self, tool_call_id: str) -> bool:
    """Return True if tool_call_id is present in the current planned_calls batch."""
    return any(c.tool_call_id == tool_call_id for c in self.app.planned_calls)
```

**Step 2:** Remove the unconditional `add_class("tool-panel--accent")` from `ToolPanel.on_mount`. The class is added from two sites instead:

(a) In `ToolRenderingService` (`services/tools.py`), at the point where the panel is created or registered for a specific `tool_call_id`, gate `add_class` on the plan query. The service knows the `tool_call_id` at panel-creation time — use it directly rather than reading `_view_state` (which is aspirationally "wired after mount" per comment on `_core.py:267` but is NOT currently assigned anywhere):

```python
# services/tools.py — at panel creation / registration for tool_call_id:
# L-RAIL-1: gate accent rail on plan presence
if self.has_plan_entry_for(tool_call_id):
    try:
        panel.add_class("tool-panel--accent")
    except Exception:
        _log.debug("L-RAIL-1: add_class failed for %r", tool_call_id, exc_info=True)
# Do NOT unconditionally add the class here
```

There are 5 `ToolPanel` creation sites. Two have `tool_call_id` at creation time and can be gated immediately:
- `services/tools.py:716` (`open_streaming_tool_block`) — already sets `panel._plan_tool_call_id = tool_call_id`; add the plan check here.
- `services/tools.py:1441` (`_create_write_fallback`) — same, already sets `_plan_tool_call_id`.

Three sites (`tools.py:831`, `tools.py:851`, `message_panel.py:644`) do NOT have `tool_call_id` at creation time and must rely on the reactive watcher (Step 2b) only. Do NOT gate these at creation.

For the two gated sites, set `panel._tool_call_id = tool_call_id` (or reuse the existing `_plan_tool_call_id`) and conditionally add the class.

(b) When a plan batch arrives mid-turn (`planned_calls` reactive updates), add the class retroactively. The panel needs a `_tool_call_id` attribute set by the service at creation time:

```python
# services/tools.py — at the two creation sites that have tool_call_id (lines 716, 1441):
panel._tool_call_id = tool_call_id   # or reuse panel._plan_tool_call_id already set there

# tool_panel/_core.py — in on_mount:
self.watch(self.app, "planned_calls", self._on_planned_calls_changed)

def _on_planned_calls_changed(self, planned_calls: list) -> None:
    tid = getattr(self, "_tool_call_id", None)
    if tid and any(c.tool_call_id == tid for c in planned_calls):
        self.add_class("tool-panel--accent")
```

Note: `_view_state` is NOT used in this watcher because it is never assigned. `_tool_call_id` is the lightweight identifier stored at creation time.

### Behavior table

| `tool_call_id` in `app.planned_calls` | `tool-panel--accent` class |
|---|---|
| No | absent |
| Yes (at mount) | added immediately in `on_mount` |
| Yes (arrives later in batch) | added when `planned_calls` reactive updates |
| Never planned | absent throughout |

### Tests (5)

- `test_rail_absent_when_not_in_plan` — tool_call_id not in `planned_calls`; assert `tool-panel--accent` not in panel classes.
- `test_rail_present_when_in_plan` — tool_call_id in `planned_calls` at mount; assert class present.
- `test_rail_added_when_plan_arrives_late` — mount with empty plan; add plan entry; assert class added via reactive watch.
- `test_has_plan_entry_for_returns_false_when_empty` — `has_plan_entry_for(tid)` with empty `planned_calls`; assert False.
- `test_has_plan_entry_for_returns_true_when_present` — add plan entry; assert True.

---

## Implementation order

1. Add `has_plan_entry_for(tool_call_id)` to `ToolRenderingService` in `services/tools.py`.
2. At `services/tools.py:716` and `services/tools.py:1441` (the two creation sites that have `tool_call_id`): gate `add_class("tool-panel--accent")` using `has_plan_entry_for`. Reuse the existing `panel._plan_tool_call_id` (already set at both sites) as the identifier.
3. Remove the unconditional `add_class("tool-panel--accent")` from `ToolPanel.on_mount` (`_core.py:316`).
4. Add `_on_planned_calls_changed` watcher in `ToolPanel.on_mount` to handle: (a) creation sites 831/851/644 where `tool_call_id` is absent at creation, and (b) plan batches that arrive after mount for already-created panels. Use `panel._plan_tool_call_id` in the watcher (falls back to `None` via getattr if not set).
5. Update `test_tool_panel_accent_contract.py` to reflect the gated behaviour.
6. Write 5 new tests.

---

## Test file layout

```python
# tests/tui/test_tool_block_chrome.py

class TestPlanRailVisibility: ...    # 3 tests (L-RAIL-1 gating)
class TestPlanEntryAPI: ...          # 2 tests (has_plan_entry_for)
# Total: 5 tests
```
