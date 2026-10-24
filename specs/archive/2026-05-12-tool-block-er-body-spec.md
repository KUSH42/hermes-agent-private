# Tool block — ER body honest path spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-H3
**Test file:** `tests/tui/test_er_body_path.py`
**Estimated tests:** 9

---

## Summary

The ER (ERROR phase) body builder reads view-state fields (`view.stderr_tail`, `view.payload`) that no production code writes before the body-widget selection point. Every ERROR-state `pick_err_body_widget` call short-circuits to `EmptyOutputWidget`. The user sees stderr only because a separate path (`set_result_summary_v4` → `body.set_stderr_tail`) feeds a different widget tree — UX guarantee 6 (Errors are loud) holds only by accident when the ER block is in the non-density-triggered path. This spec wires `view.stderr_tail` (and `view.payload`) from `summary` before `_terminalize_tool_view` transitions the view to `ToolCallState.ERROR`, so the ER-3 body-selection path in `_apply_layout` sees real data.

---

## TB-H3 — `pick_err_body_widget` reads fields nothing writes before the ERROR transition

### Problem

`hermes_cli/tui/tool_panel/_core.py:73-79`:

```python
def pick_err_body_widget(view: "ToolCallViewState") -> Widget:
    """ER-3: select the body widget for an ERR row; never calls the renderer pipeline."""
    if getattr(view, "stderr_tail", None):
        return StderrTailWidget(view.stderr_tail)
    if getattr(view, "payload", None):
        return PayloadTailWidget(view.payload)
    return EmptyOutputWidget()
```

`view.stderr_tail` is initialised `()` (a `tuple[str, ...]`) and `view.payload` is `""`.
No code path writes either field before `pick_err_body_widget` is called:

- `grep -rn "view\.stderr_tail\s*=" hermes_cli/tui/` returns no hits.
- `grep -rn "view\.payload\s*=" hermes_cli/tui/` returns no hits.
- `set_result_summary` (`_completion.py:534-535`) calls `body.set_stderr_tail(summary.stderr_tail or None)` — that writes the `ToolBodyContainer`, not `ToolCallViewState.stderr_tail`.

`pick_err_body_widget` is called from `_apply_layout` (`_core.py:525`) when `_vs.state == ToolCallState.ERROR`.  `_terminalize_tool_view` transitions to `ERROR` via `_set_view_state`, which calls `set_axis(view, "state", ERROR)` and fires axis watchers.  `_apply_layout` is the density-change path, not a direct watcher of state; it is called whenever the resolver fires (including any density change after the ERROR transition).  Because `view.stderr_tail` is always `()` at that point, `pick_err_body_widget` always returns `EmptyOutputWidget()`.

Concept `docs/concept.md:423` (ER override row) documents: `Body | stderr evidence (set via set_stderr_tail, never collapsed)`.

Note: `ResultSummaryV4.stderr_tail` (defined at `hermes_cli/tui/tool_result_parse.py:92`) is typed `str`, not `tuple[str, ...]`.  `ToolCallViewState.stderr_tail` (defined at `hermes_cli/tui/services/tools.py:125`) is typed `tuple[str, ...]`.  The mirror must split the `str` into lines.

Note: `ResultSummaryV4` has no `payload_preview` field.  The `view.payload` field should be set from the raw `summary.stderr_tail` string itself when no split is desired, or left as `""` when `summary.stderr_tail` is empty.  There is no separate payload source in `ResultSummaryV4`.

### Fix

In `hermes_cli/tui/services/tools.py::complete_tool_call` (lines 1013–1066), immediately before the `_terminalize_tool_view` call (currently line 1057), add the mirror block:

```python
# TB-H3: mirror stderr evidence onto view before ERROR transition so
# pick_err_body_widget sees real data when _apply_layout fires.
if is_error and summary is not None:
    raw_tail: str = getattr(summary, "stderr_tail", "") or ""
    if raw_tail:
        view.stderr_tail = tuple(raw_tail.splitlines())
        view.payload = raw_tail
    # If raw_tail is empty, view.stderr_tail stays () and view.payload stays "".
    # pick_err_body_widget will return EmptyOutputWidget() — correct per concept fallback.
```

This block must appear **after** the `close_streaming_tool_block` / `close_streaming_tool_block_with_diff` call (lines 1047–1055) and **before** the `_terminalize_tool_view` call (line 1057).  Ordering is required because `_terminalize_tool_view` calls `_set_view_state(view, ERROR)`, which fires the axis-watcher chain; any subsequent density change that calls `_apply_layout` will check `view.state == ERROR` and call `pick_err_body_widget(view)`.  The fields must be populated before that can happen.

The mirror is one-way (`summary → view`).  The existing `body.set_stderr_tail()` call in `set_result_summary` (`_completion.py:534-535`) is unaffected and continues to own the `ToolBodyContainer` path; this fix adds the parallel write to `ToolCallViewState`.

### Behavior table

| `is_error` | `summary` | `summary.stderr_tail` | `view.stderr_tail` after mirror | `view.payload` after mirror | `pick_err_body_widget` result |
|---|---|---|---|---|---|
| False | (any) | (any) | `()` (unchanged) | `""` (unchanged) | not called (non-ERROR state) |
| True | None | — | `()` (unchanged) | `""` (unchanged) | `EmptyOutputWidget()` |
| True | non-None | non-empty str | `tuple(raw_tail.splitlines())` | `raw_tail` | `StderrTailWidget(view.stderr_tail)` |
| True | non-None | `""` | `()` (unchanged) | `""` (unchanged) | `EmptyOutputWidget()` |

### Tests (9)

Tests for `complete_tool_call` must pre-populate `svc._tool_views_by_id[tool_call_id] = view` (a `ToolCallViewState` instance) before calling, because `complete_tool_call` returns early when `view is None` (line 1029-1031).  All heavy side-effects (`close_streaming_tool_block`, `_terminalize_tool_view`) must be patched out to isolate the mirror block.

- `test_complete_tool_call_mirrors_stderr_tail_on_error` — pre-populate `_tool_views_by_id`; call `complete_tool_call` with `is_error=True` and `summary.stderr_tail="line1\nline2"`; assert `view.stderr_tail == ("line1", "line2")`.
- `test_complete_tool_call_mirrors_payload_on_error` — same setup; assert `view.payload == "line1\nline2"`.
- `test_complete_tool_call_no_mirror_on_success` — call `complete_tool_call` with `is_error=False`; assert `view.stderr_tail == ()` and `view.payload == ""`.
- `test_complete_tool_call_no_mirror_when_summary_none` — call with `is_error=True, summary=None`; assert `view.stderr_tail == ()`.
- `test_complete_tool_call_no_mirror_when_stderr_empty` — call with `is_error=True` and `summary.stderr_tail=""`; assert `view.stderr_tail == ()`.
- `test_pick_err_body_returns_stderr_tail_widget` — construct `view` with `stderr_tail=("fatal: not a repo",)`; assert `pick_err_body_widget(view)` is a `StderrTailWidget` instance.
- `test_pick_err_body_returns_payload_widget` — construct `view` with `stderr_tail=()` and `payload="some output"`; assert `pick_err_body_widget(view)` is a `PayloadTailWidget` instance.
- `test_pick_err_body_falls_through_to_empty` — construct `view` with `stderr_tail=()` and `payload=""`; assert `pick_err_body_widget(view)` is an `EmptyOutputWidget` instance.
- `test_set_result_summary_v4_body_stderr_tail_unaffected` — call `set_result_summary` on a fake panel; assert `body.set_stderr_tail` is still called with `summary.stderr_tail` (regression guard for the existing `ToolBodyContainer` path).

---

## Implementation order

1. Write `view.stderr_tail` and `view.payload` mirror in `complete_tool_call` (`services/tools.py`, before `_terminalize_tool_view`) — this is the only required production change.
2. No view-state field type changes needed: `ToolCallViewState.stderr_tail: tuple[str, ...]` and `.payload: str` already match the written values.
3. Verify regression: the existing `set_result_summary` → `body.set_stderr_tail()` path at `_completion.py:534-535` is unchanged; the two writes are parallel, not competing.

---

## Test file layout

```python
# tests/tui/test_er_body_path.py

class TestCompleteToolCallMirrorsErrorFields: ...  # 5 tests
class TestPickErrBodyDispatch: ...                 # 3 tests
class TestNonRegression: ...                       # 1 test
# Total: 9 tests
```

All tests use `types.SimpleNamespace` / targeted mocks. No full app runs required.
