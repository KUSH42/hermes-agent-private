# tool_blocks — Stall Group-Clear Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** AUD-NEWS-H2 (audit_2026-05-09_browser_news_session.md)
**Test file:** `tests/tui/test_stall_group_clear.py`
**Estimated tests:** 14

---

## Summary

A streaming tool that never receives a terminal complete signal stays `⚠ stalled?` indefinitely, even after sibling tools in the same group complete and the group as a whole has clearly terminated. Observed in screenshot 2026-05-09 18-16-01.png: a `Matrix` group's `search` child shows `0 lines · 84s ⚠ stalled?` while `nav` and `click` siblings both say "completed 1m ago." This spec adds an **abandoned** state: when the group transitions to terminal and a child has not reached `_completed` after a 2-second grace, that child is reclassified as abandoned, the stall warning is dropped, and microcopy renders muted "no result" instead of `⚠ stalled?`.

---

## STALL-GC-H1 — Group-terminal abandonment for non-completed children

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:584-588`:

```python
stalled = (
    not self._completed
    and self._last_line_time > 0.0
    and (time.monotonic() - self._last_line_time) > 5.0
)
```

Stalled is purely per-tool. There is no signal from group state that says "your group has terminated; stop displaying live-stream warnings."

### Fix

**Part A — `StreamingToolBlock` (`hermes_cli/tui/tool_blocks/_streaming.py`)**

Add `_abandoned: bool = False` in `__init__` near the other lifecycle flags (alongside `_completed`, ~line 161).

Add `_mark_abandoned()` method to `StreamingToolBlock`:

```python
def _mark_abandoned(self) -> None:
    """Reclassify this block as abandoned after group-terminal grace expires.

    Called by ToolGroup._sweep_abandoned_children (STALL-GC-H2). Idempotent.
    """
    if self._abandoned:
        return
    self._abandoned = True
    # Stop the pulse timer completely (mirrors complete() at line 430).
    self._header._pulse_stop()
    self._header._stall_glyph_active = False
    # Microcopy: muted "no result" with optional category suffix.
    try:
        from hermes_cli.tui.tool_category import spec_for
        spec = spec_for(self._tool_name or "")
        cat = spec.category.value  # e.g. "search", "web", "unknown"
        # ToolCategory.UNKNOWN.value == "unknown" — omit suffix for UNKNOWN.
        if cat and cat != "unknown":
            self._body.set_microcopy(f"no result · {cat}")
        else:
            self._body.set_microcopy("no result")
    except Exception:  # il-ex-1-exempt: spec_for optional; "no result" is a safe fallback
        self._body.set_microcopy("no result")
    self._microcopy_shown = True
```

Update the `stalled` calc (~line 584) to gate on abandonment:

```python
stalled = (
    not self._completed
    and not self._abandoned
    and self._last_line_time > 0.0
    and (time.monotonic() - self._last_line_time) > 5.0
)
```

**Part B — `ToolGroup` (`hermes_cli/tui/tool_group.py`)**

Add two tracking fields to `ToolGroup.__init__` near `_group_state` (~line 474):

```python
# STALL-GC: monotonic timestamp when _group_state first entered a terminal state.
# 0.0 means not yet terminal.
self._group_terminal_at: float = 0.0
# STALL-GC: True once _sweep_abandoned_children has run for this group.
self._group_swept: bool = False
```

In `ToolGroup.on_tool_panel_completed`, immediately after the `_recompute_group_state` call (~line 874), add:

```python
# STALL-GC-H1/H2: record first terminal transition; schedule abandonment sweep.
if self._group_state in _TERMINAL_GROUP_STATES and self._group_terminal_at == 0.0:
    self._group_terminal_at = time.monotonic()
    self.set_timer(2.0, self._sweep_abandoned_children)
```

`time` is already imported at the top of `tool_group.py` (line 29).

### Behavior table

| Group state | Child `_completed` | Child stalled (>5s no line) | Time since group-terminal | Result |
|---|---|---|---|---|
| RUNNING | no | no | n/a | live, no badge |
| RUNNING | no | yes | n/a | `⚠ stalled?` |
| RUNNING | yes | no | n/a | normal terminal child |
| terminal (DONE / ERR / CANCELLED) | yes | n/a | any | normal terminal child, unaffected |
| terminal | no | yes | < 2s grace | still `⚠ stalled?` (sweep not yet fired) |
| terminal | no | yes | ≥ 2s grace | abandoned: muted `no result · search` |
| terminal | no | no (slow but had recent line) | ≥ 2s grace | abandoned (group is done; child is treated as lost) |

Note: "terminal" states are `DONE`, `ERR`, and `CANCELLED` — the only three values in `_TERMINAL_GROUP_STATES` (defined in `tool_group.py:254-258`). There is no `WARN` or `MIXED` state in `ToolGroupState`.

### Tests (9)

All in `class TestAbandonment`. Test `_mark_abandoned` and the stalled-calc gate directly on `StreamingToolBlock` fakes; no running Textual app required.

- `test_mark_abandoned_sets_flag` — call `block._mark_abandoned()`; assert `block._abandoned is True`.
- `test_abandoned_microcopy_search` — mock `spec_for` returning `ToolCategory.SEARCH`; assert `_body.set_microcopy` called with `"no result · search"`.
- `test_abandoned_microcopy_unknown_category` — `spec_for` returns `ToolCategory.UNKNOWN`; assert `_body.set_microcopy` called with `"no result"` (no suffix).
- `test_abandoned_microcopy_on_import_error` — `spec_for` raises `ImportError`; assert microcopy is `"no result"`.
- `test_abandoned_drops_stall_glyph` — after `_mark_abandoned()`: `block._header._stall_glyph_active is False`.
- `test_abandoned_calls_pulse_stop` — patch `block._header._pulse_stop`; assert called exactly once.
- `test_mark_abandoned_idempotent` — call `_mark_abandoned()` twice; assert `_pulse_stop` called exactly once (second call returns early on `_abandoned` guard).
- `test_stalled_calc_gated_by_abandoned` — set `block._abandoned = True`, `block._stream_started_at = now - 20.0`, `block._last_line_time = now - 10.0`; call `block._update_microcopy()`; assert stall text is NOT passed to `_body.set_microcopy` (the `not self._abandoned` guard makes `stalled = False`).
- `test_multiple_children_abandoned` — call `_mark_abandoned()` on 3 separate block instances; assert all have `_abandoned = True` and correct microcopy text.

---

## STALL-GC-H2 — Group state recompute hook timing

### Problem

The group-terminal transition is triggered inline by `on_tool_panel_completed` (an event fired when a child tool panel emits `Completed`). If the non-completed child is already silent (no further lines arriving), no subsequent event fires to re-evaluate after the 2-second grace expires. Without a dedicated one-shot timer, an abandoned-but-quiet group is never cleared.

### Fix

Add `_sweep_abandoned_children` to `ToolGroup` in `hermes_cli/tui/tool_group.py`. The timer is scheduled in `on_tool_panel_completed` (see H1 Part B) via `self.set_timer(2.0, self._sweep_abandoned_children)` — consistent with how `tool_group.py` uses `set_timer` for other deferred work (e.g., line 1245).

```python
def _sweep_abandoned_children(self) -> None:
    """Fire 2s after group-terminal: mark non-completed children as abandoned.

    STALL-GC-H2: scheduled by on_tool_panel_completed. Idempotent via _group_swept.
    """
    if self._group_swept:
        return
    self._group_swept = True
    try:
        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        if self._body is None:
            return
        for child in list(self._body.children):
            if not isinstance(child, _TP):
                continue
            block = getattr(child, "_block", None)
            if block is None:
                continue
            if getattr(block, "_completed", True):
                continue  # already completed normally
            block._mark_abandoned()
    except Exception:
        _log.exception(
            "ToolGroup._sweep_abandoned_children failed (group_id=%s)", self._group_id
        )
```

**Location**: add after `on_tool_panel_completed` (~line 887). `_log` is already defined at module top (`tool_group.py:50`). `_TP` is imported lazily (consistent with the rest of the file) to avoid circular imports.

### Tests (5)

All in `class TestAbandonmentSweep`. Patch `StreamingToolBlock._mark_abandoned` and `ToolGroup._body` to avoid requiring a full Textual app.

- `test_sweep_marks_non_completed_child` — build a `ToolGroup` stub with one non-completed block; call `_sweep_abandoned_children()`; assert `block._mark_abandoned` called once and `group._group_swept is True`.
- `test_sweep_idempotent` — call `_sweep_abandoned_children()` twice; assert `_mark_abandoned` called exactly once (`_group_swept` gates second call).
- `test_sweep_skips_completed_child` — child block has `_completed = True`; call sweep; assert `_mark_abandoned` NOT called.
- `test_sweep_skips_if_body_is_none` — `group._body = None`; call sweep; assert no exception raised and `_group_swept is True`.
- `test_sweep_does_not_fire_for_running_group` — group `_group_state == ToolGroupState.RUNNING`; verify `set_timer` is NOT called in `on_tool_panel_completed` when group remains non-terminal.

---

## Implementation order

1. **STALL-GC-H1 Part A** — add `_abandoned` flag and `_mark_abandoned()` to `StreamingToolBlock`; update the `stalled` calc. Self-contained; can be tested immediately.
2. **STALL-GC-H1 Part B + STALL-GC-H2** — add `_group_terminal_at` / `_group_swept` to `ToolGroup.__init__`; add the transition guard + `set_timer` call in `on_tool_panel_completed`; implement `_sweep_abandoned_children`. Depends on Part A (`_mark_abandoned` must exist).

---

## Test file layout

```python
# tests/tui/test_stall_group_clear.py

class TestAbandonment:           # 9 tests  — H1
class TestAbandonmentSweep:      # 5 tests  — H2
# Total: 14 tests
```
