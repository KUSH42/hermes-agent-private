# Tool block — KIND override + view.kind plumbing spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-H1, TB-H2, TB-M1, TB-M2
**Test file:** `tests/tui/test_kind_override.py` (extend existing file)
**Estimated tests:** 17

---

## Summary

Restore the `t`/`T` user KIND override and the `view.kind` axis to live status. Today the override updates the chip via `KindOverrideChanged` but never reaches the renderer because the production write site (`StreamingToolBlock._do_cycle_kind`) bypasses `set_user_kind_override` and never writes `view.user_kind_override`. The matching `T`-binding handler on `ToolPanel` is missing entirely. Separately, `view.kind` is declared but never assigned, so density-driven re-dispatch reads `None`. Also fix the `_pop_pending_gen_for` FIFO fallback per concept v3.6.1 changelog.

**Architecture note — two `t`-key code paths.** After this spec is implemented, two paths handle `t`:
- **`StreamingToolBlock._do_cycle_kind`** — invoked while the block is the focused widget during STREAMING. Fixes in TB-H1 wire it to `set_user_kind_override` + `_maybe_swap_renderer`.
- **`ToolPanel.action_cycle_kind`** (from `_ToolPanelKindMixin`, TB-H2) — invoked via the `Binding("t", "cycle_kind", ...)` on `ToolPanel` at DONE/ERR/CANCEL phases when the block is in its final rendered state.

Both paths call the same helpers; they are not redundant. `StreamingToolBlock._do_cycle_kind` stays; do not delete it. If it previously had its own `action_cycle_kind` or `action_kind_revert` methods, remove those duplicates and let `ToolPanel` own the binding resolution instead.

---

## TB-H1 — `t` cycle writes chip-only, never view-state

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:971-1015` `_do_cycle_kind` writes `self._kind_override` (a `RendererKind` widget-local enum) and posts `KindOverrideChanged(...)` to refresh the `HintBar` chip. It does not call `set_user_kind_override(view, …)`. `view.user_kind_override` stays `None` for the lifetime of the block; `pick_renderer(..., user_kind_override=override)` in `tool_panel/_completion.py:330` always passes `None`. KO-2 logic in `body_renderers/__init__.py:224` therefore never fires.

### Fix

In `_do_cycle_kind` (and any helper that mutates `self._kind_override`):

1. Resolve `view = self._panel._view_state` via the existing parent-panel reference. If `self._panel` is `None` or `self._panel._view_state` is `None`, return early without mutation.
2. Map `RendererKind` (DIFF/CODE/PLAIN/...) → `ResultKind` via a single `_RENDERER_KIND_TO_RESULT_KIND` dict at module top.
3. Call `set_user_kind_override(view, mapped, source_widget=self)`.
4. Trigger `self._panel._maybe_swap_renderer(view.kind, view.payload)` so the body re-renders synchronously. `view.kind` is a `ClassificationResult | None`; `_maybe_swap_renderer` already handles a `None` kind by falling back to `FallbackRenderer` — no sentinel required here.

Widget-local `self._kind_override` may stay (chip-rendering convenience), but it must be a read-through mirror of `view.user_kind_override`, not the source of truth.

```python
_RENDERER_KIND_TO_RESULT_KIND: dict[RendererKind, ResultKind] = {
    RendererKind.DIFF: ResultKind.DIFF,
    RendererKind.CODE: ResultKind.CODE,
    RendererKind.PLAIN: ResultKind.PLAIN,
    RendererKind.JSON: ResultKind.JSON,
    RendererKind.MARKDOWN: ResultKind.MARKDOWN,
}
```

### Tests (6)

- `test_t_press_calls_set_user_kind_override` — assert `services.tools.set_user_kind_override` invoked with mapped `ResultKind`.
- `test_t_press_updates_view_user_kind_override` — assert `view.user_kind_override` reflects the cycle target.
- `test_t_press_triggers_swap_renderer` — assert `panel._maybe_swap_renderer` called with `view.kind` (the stored `ClassificationResult`) and `view.payload`.
- `test_T_revert_clears_view_override` — assert `view.user_kind_override is None` after revert.
- `test_kind_override_persists_across_density_change` — set override, force density tick; assert override survives and renderer respects it.
- `test_t_press_no_panel_returns_early` — call `_do_cycle_kind` with `_panel=None`; assert no exception raised and `set_user_kind_override` is never called.

---

## TB-H2 — Missing `action_kind_revert` on ToolPanel; dead helper

### Problem

`hermes_cli/tui/tool_panel/_core.py:196-197` declares:
```python
Binding("t", "cycle_kind", "Cycle output kind"),
Binding("T", "kind_revert", "Revert to auto-classified kind"),
```

Neither `action_cycle_kind` nor `action_kind_revert` is defined on `ToolPanel` or its mixins. The `T` keypress raises `ActionError` silently swallowed by Textual. The TBC-6 helper `set_user_kind_override` (`services/tools.py:171`) has zero callers in production; `tests/tui/test_concept_drift_fix.py::TestUserKindOverrideHelper` fails on master.

### Fix

Add `_ToolPanelKindMixin` to the **existing** `hermes_cli/tui/tool_panel/_actions.py` (the same module already used by the hint pipeline — do **not** create a new file). Append the class after `_collect_hints` / `_render_hints` / `_truncate_hints`:

```python
class _ToolPanelKindMixin:
    def action_cycle_kind(self) -> None:
        view = self._view_state
        if view is None:
            return
        # view.kind is ClassificationResult | None; extract the ResultKind from it
        current_kind: ResultKind | None = (
            view.user_kind_override
            or (view.kind.kind if view.kind is not None else None)
        )
        next_kind = _next_kind(current_kind)
        set_user_kind_override(view, next_kind, source_widget=self)
        self._maybe_swap_renderer(view.kind, view.payload)

    def action_kind_revert(self) -> None:
        view = self._view_state
        if view is None:
            return
        set_user_kind_override(view, None, source_widget=self)
        self._maybe_swap_renderer(view.kind, view.payload)
```

`_maybe_swap_renderer` receives `view.kind` (a `ClassificationResult | None`); it already handles a `None` kind by routing to `FallbackRenderer`.

Mix `_ToolPanelKindMixin` into `ToolPanel`; verify `StreamingToolBlock` has no duplicate `action_cycle_kind` / `action_kind_revert` definitions — remove any that exist (TB-H1 routes mutations through `_do_cycle_kind`, not through separate action methods).

### Tests (4)

- `test_action_cycle_kind_exists_on_tool_panel` — `hasattr(ToolPanel, "action_cycle_kind")` is `True`.
- `test_action_kind_revert_exists_on_tool_panel` — `hasattr(ToolPanel, "action_kind_revert")` is `True`.
- `test_action_kind_revert_calls_helper_with_none` — mock `set_user_kind_override`; call `action_kind_revert()`; assert it was invoked with `(view, None, source_widget=<panel_instance>)`.
- `test_user_kind_override_helper_is_called` — the previously-failing `tests/tui/test_concept_drift_fix.py::TestUserKindOverrideHelper` asserts `set_user_kind_override` is reachable and mutates `view.user_kind_override`; this test must pass after the mixin is mixed in (run it as a regression gate, do not duplicate its assertions).

---

## TB-M1 — `view.kind` never assigned

### Problem

`ToolCallViewState.kind` declared at `services/tools.py:112`. Read at `_completion.py:339` and `_header.py:498`. Never written via `set_axis(view, "kind", …)` or direct assignment. Result: `pick_renderer` re-invocations after the first classification pass receive a synthetic empty `ClassificationResult`.

### Fix

In `_completion.py::_maybe_swap_renderer`, after classification produces `cls_result`, call:
```python
set_axis(view, "kind", cls_result)
```
`_maybe_swap_renderer` runs on the Textual event loop (it is called from `ToolPanel` event handlers, not from a worker). Confirm this at the call site — if any call path reaches `_maybe_swap_renderer` from a worker thread, wrap with `self.app.call_from_thread` per the concurrency invariant in `docs/concept.md` §Concurrency invariants.

Add `"kind"` to the `set_axis` whitelist in `services/tools.py` if a whitelist exists there.

Update the header caption read in `_header.py:498` to read `view.kind` directly, guarding `None` inline:
```python
cls_result = view.kind or _STREAMING_EMPTY_CLS
```
`_STREAMING_EMPTY_CLS` is defined in `tool_blocks/_streaming.py` as an empty `ClassificationResult` with `kind=ResultKind.PLAIN`. If `_header.py` does not already import it, import it from `tool_blocks._streaming` or use `ClassificationResult.empty()` if that factory exists. No new accessor function is needed — direct attribute access is sufficient.

### Tests (4)

- `test_view_kind_assigned_after_classification` — `view.kind is not None` after first `_maybe_swap_renderer`.
- `test_density_re_dispatch_reads_view_kind` — change density, assert `pick_renderer` receives the originally-classified kind, not a synthetic.
- `test_header_caption_reads_view_kind` — caption uses view.kind value.
- `test_set_axis_kind_emits_event` — if `set_axis` posts a watcher event for "kind", assert it fires once.

---

## TB-M2 — `_pop_pending_gen_for` missing FIFO fallback

### Problem

`services/tools.py:816-829`. When `gen_index is not None` and the exact match misses, the function returns `None` — concept v3.6.1 changelog says FIFO fallback should kick in.

### Fix

Restructure the function so the exact-match branch falls through to the FIFO walk on miss (rather than `return None`). The existing FIFO walk is a `while`-loop over `self._pending_gen_queue` (a `deque`) that pops the leftmost entry whose `tool_name` matches the requested name parameter. The restructured function:

```python
def _pop_pending_gen_for(self, tool_name: str, gen_index: int | None = None):
    if gen_index is not None:
        match = self._pending_gen_by_index.pop(gen_index, None)
        if match is not None:
            return match
        # exact-match miss — fall through to FIFO walk per concept v3.6.1
    # FIFO walk: pop leftmost matching entry from self._pending_gen_queue
    for i, entry in enumerate(self._pending_gen_queue):
        if entry.tool_name == tool_name:
            del self._pending_gen_queue[i]
            return entry
    return None
```

The `_pending_gen_by_index` dict and `_pending_gen_queue` deque are the two existing indexes; this fix adds no new data structures.

### Tests (3)

- `test_pop_pending_gen_exact_match_wins` — exact `gen_index` returns the matching entry.
- `test_pop_pending_gen_mismatch_falls_back_fifo` — non-matching `gen_index` falls back to oldest pending.
- `test_pop_pending_gen_none_uses_fifo` — `gen_index=None` keeps current behaviour.

---

## Implementation order

1. **TB-M1** first — `view.kind` write site is a one-liner that other fixes need.
2. **TB-H1** — depends on M1 (M1 ensures `view.kind` is meaningful for `_maybe_swap_renderer`).
3. **TB-H2** — depends on H1 (mixin uses the same helper path).
4. **TB-M2** — independent, do last.

---

## Test file layout

```python
# tests/tui/test_kind_override.py  (extend existing file)

class TestViewKindAssignment: ...     # 4 tests
class TestCycleKindWritesViewState: ... # 6 tests
class TestToolPanelActions: ...       # 4 tests
class TestPopPendingGenFifoFallback: ... # 3 tests
# Total: 17 tests
```

Tests use `_make_view_state()` helper + minimal `StreamingToolBlock` stub. No full app run.
