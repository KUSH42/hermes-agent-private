# TUI Spec 33 — Tool blocks V: canonical kind cycle + post-mount_static state hygiene + dead-axis sweep

**Date:** 2026-05-15
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-15-tui-deep-audit-v5.md` (tool-blocks slice TB5-1..18; cross-slice themes 1, 5, 6)
**Slice findings:** `/home/xush/.hermes/audit-v5-2026-05-15/tool_blocks.md`
**Severity:** HIGH (TB5-1..6); MED (TB5-7..14); LOW (TB5-15..18)
**Test file:** `tests/tui/test_tool_blocks_v.py`
**Estimated tests:** ~30 + 2 new invariant classes (ILCYCLE-1, ILDEAD-AXIS-1)

---

## Summary

Three classes of issue survived Specs 21/27:

1. **Kind cycle has three independent definitions** (TB5-1) — mid-stream cycle, post-stream cycle, and the hint label use different sequences. Sym-break of the v4 theme-4 shape.
2. **`_block` lifecycle leaks through unexpected post-`mount_static` paths** (TB5-2/3/6/13) — every `getattr(parent._block, ...)` site needs an "is-replaced" check the v4 fix didn't generalise.
3. **Dead axes / dead kwargs / placeholder enum mappings** (TB5-7/9/18) — state that exists only as residual; no producer, no completeness gate.

This spec:
1. Lands a single canonical `RENDERER_KIND_CYCLE` tuple, removes the three duplicates.
2. Replaces every `parent._block.<attr>` read post-mount_static with a `_block_alive(parent)` guard helper.
3. Sweeps dead axes / kwargs / enum-map holes.
4. Adds **ILCYCLE-1** (only one kind-cycle definition allowed) and **ILDEAD-AXIS-1** (every view-axis field has ≥1 non-None writer detectable via AST).

---

## TB5-1 [HIGH] Kind-cycle has no canonical definition — implicit from enum order

### Problem

The cycle is derived implicitly from `list(RendererKind)` enumeration order inside `_do_cycle_kind()` at `_streaming.py:1087`. There is no explicit tuple — any new `RendererKind` variant silently inserts itself at the enum's declaration position, and the hint-label generator in `_shared.py` cannot share the same derivation without importing the helper. The cycle is effectively single-definition today but has no guard preventing silent divergence.

### Fix

```python
# body_renderers/__init__.py (alongside RendererKind enum)
# Cycle order: DIFF → CODE → PLAIN → JSON → TABLE → LOG → (repeat)
RENDERER_KIND_CYCLE: tuple[RendererKind, ...] = (
    RendererKind.DIFF, RendererKind.CODE, RendererKind.PLAIN,
    RendererKind.JSON, RendererKind.TABLE, RendererKind.LOG,
)
```

`_do_cycle_kind()` replaces `list(RendererKind)` with `list(RENDERER_KIND_CYCLE)`. The hint-label generator and any other callers import and iterate this tuple.

### Invariant gate — ILCYCLE-1

AST walk asserts only `body_renderers/__init__.py` defines a sequence literal whose contents are `RendererKind.*` members. Any other module containing a list/tuple of ≥3 `RendererKind` members is a violation.

### Tests (4)

- `test_tb5_1_cycle_single_source` — assert `RENDERER_KIND_CYCLE` is the only definition (via AST gate).
- `test_tb5_1_mid_stream_uses_canonical` — patch cycle, observe mid-stream advance.
- `test_tb5_1_post_stream_uses_canonical` — same, post-stream.
- `test_tb5_1_hint_label_uses_canonical` — same, hint generator.

---

## TB5-2 [HIGH] `FooterPane._render_footer` reads stale `_block._completed`

### Problem

After `BodyPane.mount_static` replaces the streaming block with a static one, `parent._block` is the new static widget. But `FooterPane._render_footer` re-reads `parent._block._completed` post-replacement, which on the new static block is `False` until `complete()` runs.

### Fix

Introduce `_block_alive(parent) -> bool` helper at `tool_panel/_helpers.py`:

```python
def _block_alive(parent) -> bool:
    b = getattr(parent, "_block", None)
    return b is not None and not getattr(b, "_replaced", False) and getattr(b, "_completed", False)
```

`mount_static` sets `_replaced = True` on the old block before reassigning `parent._block`. Every post-mount_static `parent._block.*` read goes through `_block_alive` or an explicit None check.

### Tests (4)

- `test_tb5_2_footer_post_mount_static` — call `mount_static`; assert footer chips reflect new block, not stale.
- `test_tb5_2_block_alive_helper` — direct unit test.
- 2 more across the other affected sites (TB5-6, TB5-13 use same helper).

---

## TB5-3 [HIGH] `BodyPane.mount_static` posts `BlockRemoved` with wrong tool_call_id

### Problem

`mount_static` posts `BlockRemoved(tool_call_id=self._old_block.tool_call_id)` — but for slow-renderer registry eviction the panel's id (which is keyed by panel) is what `on_block_removed` expects. Wrong entry pruned; the streaming block's entry leaks while a sibling entry is wrongly evicted.

### Fix

`BlockRemoved` carries `tool_call_id` semantically — the value is correct but the name misleads: the panel is keyed by its `tool_call_id`, so `BlockRemoved(tool_call_id=self.parent.tool_call_id)` is actually the right call. The actual bug is that `mount_static` currently passes `self._old_block.tool_call_id` (the OLD streaming-block's id) instead of `self.parent.tool_call_id` (the PANEL's id, which is the registry key). Fix: change the argument to `self.parent.tool_call_id`; keep the field name `tool_call_id` unchanged.

### Tests (3)

---

## TB5-4 [HIGH] `_apply_layout` density write but no view-state re-attach (TBM-5 replay drop)

### Problem

`_apply_layout` writes the density axis; if `_lookup_view_state` returns None at this point (view-state attaches later in mount order), the CSS density class is set but never reconciled when the view-state arrives. Replay path drops the class.

### Fix

After every `_apply_layout`, schedule `_replay_pending_layout` via `call_after_refresh` if `view_state is None`.

### Tests (3)

---

## TB5-5 [HIGH] `complete()` `_dismiss_skeleton` before `_stop_all_managed`

### Problem

`StreamingToolBlock.complete()` current order at `_streaming.py:513-515`:
```python
self._dismiss_skeleton()   # line 513 — iterates managed timers, may post messages
self._stop_all_managed()   # line 515 — traverses managed-timer list
```
`_dismiss_skeleton` calls `_deregister_timer` which may post messages that re-enter managed-timer iteration; `_stop_all_managed`'s subsequent traversal then operates on a mutated list.

### Fix

Swap: call `_stop_all_managed()` FIRST, then `_dismiss_skeleton()`. Add an explicit comment: "_stop_all_managed must precede any code that posts messages or schedules timers."

### Tests (2)

---

## TB5-6 [HIGH] Deferred `view.kind` writes not guarded against replaced `_block`

### Problem

`StreamingToolBlock` contains asynchronous or deferred paths that write `view.kind`. After `mount_static` sets `_replaced = True` on the old block, any pending deferred `view.kind` write still fires. Find all `view.kind =` assignment sites in `_streaming.py` that are inside a `call_after_refresh`, `set_timer`, `work` worker, or debounce callback and guard them.

### Fix

For each deferred `view.kind` write site in `StreamingToolBlock`, guard with:
```python
if getattr(self, "_replaced", False): return
```
The full `_block_alive` helper is for external callers (footers, etc.); internally on the block itself, check `self._replaced` directly. `mount_static` sets `self._replaced = True` on the OLD block before reassigning `parent._block`.

### Tests (2)

---

## TB5-7..14 [MED] dead axis / lifecycle / replay corruption

### TB5-7 — `streaming_kind_hint` axis is dead

Only writer is a `view.streaming_kind_hint = None` clear. Remove the axis from `_AXIS_FIELDS` and from `ToolCallViewState` in `services/tools.py`. ILDEAD-AXIS-1 will then enforce.

### TB5-8 — `_dismiss_skeleton` deregister gated on not-None — one-shot leak

When the skeleton timer is a one-shot that already fired, `_skeleton_pulse_timer` is `None`. Current code guards `if timer is not None: deregister`, so the registry entry leaks. Fix: always call `_deregister_timer("skeleton_pulse")` by name; the registry handles "not present" gracefully.

### TB5-9 — `set_user_kind_override` `source_widget` kwarg dead

Documented "ignored"; every caller still passes it (confirmed callers at `_streaming.py:1109` and `_streaming.py:1224`). Remove the kwarg from `services/tools.py:207`, update both callers to stop passing it. Add `_no_dead_kwarg_in_callers` AST gate as part of ILDEAD-AXIS-1. No backward-compat concern — `set_user_kind_override` is internal to this package.

### TB5-10 — `ChildPanel._collapsed_strip` allocated but never yielded

Inherited `_refresh_collapsed_strip` has a guard; `action_*` paths don't. Either yield it from `compose()` or stop allocating.

### TB5-11 — `_swap_renderer` no-ToolBlock fallback path doesn't re-sync `parent._block`

Reassigns `self._block = new_widget` but never updates `parent._block`. Fix: emit a `BlockSwapped(panel_id, new_block)` event the panel listens to.

### TB5-12 — `_do_kind_revert` skips body re-render when `view.kind is None`

Auto-revert to `None` (= default) leaves the explicit-renderer body in place. Fix: re-render with default renderer when `view.kind` transitions to None in `_do_kind_revert` (`_streaming.py:1211`).

### TB5-13 — `mount_static` calls `complete(is_error=True)` on doomed block

Current `_footer.py:233`: `_old_block.complete(duration="", is_error=True)` fires the flash/media path on a block being replaced. Fix: add `is_replaced: bool = False` parameter to `complete()` signature in `_streaming.py:505`. When `is_replaced=True`, run cleanup (timers, state) but skip flash and media path. Call sites: `_footer.py:233` → change to `complete(duration="", is_replaced=True)`. All other `complete()` calls remain unchanged.

### TB5-14 — `_pulse_paused` never cleared in `_pulse_stop` (theme #3 redux)

Add `self._pulse_paused = False` at the end of `_pulse_stop`.

---

## TB5-15..18 [LOW]

### TB5-15 — `_render_compact_body` "(no output)" sentinel collision

Use `None` return from `summary_line` as the sentinel; reserve "(no output)" for legitimate empty.

### TB5-16 — AGENT secondary-args duplicates `header_label_v4` primary

Skip any key already used by `spec.primary_arg`.

### TB5-17 — `_AGENT_MAX_CELLS=40` clamp on wide terminals

`cap = min(_AGENT_MAX_CELLS, available)` — but invert: `min(available, _AGENT_MAX_CELLS) if available <= _AGENT_MAX_CELLS else available`. Actually simpler: drop the constant clamp on wide terminals.

### TB5-18 — `_RENDERER_KIND_TO_RESULT_KIND` lacks completeness gate

Add a test-level completeness assertion (NOT a module-import assert — assert at import time is fragile in test isolation). In `test_tool_blocks_v.py` extend ILCYCLE-1 gate: `assert set(_RENDERER_KIND_TO_RESULT_KIND.keys()) == set(RendererKind)`. Map lives at `_streaming.py:59`.

---

## Files Changed

**Modified**
- `hermes_cli/tui/body_renderers/__init__.py` — add `RENDERER_KIND_CYCLE` tuple
- `hermes_cli/tui/tool_blocks/_streaming.py` — TB5-1 cycle, TB5-5 order fix, TB5-6 guard, TB5-9 kwarg removal, TB5-11 event, TB5-12 _do_kind_revert re-render, TB5-13 is_replaced, TB5-14 _pulse_paused, TB5-15 sentinel, TB5-16 skip dupe, TB5-17 clamp, TB5-18 map gate (in tests)
- `hermes_cli/tui/tool_blocks/_shared.py` — TB5-1 hint label import
- `hermes_cli/tui/tool_panel/_footer.py` — TB5-2 _block_alive guard in `mount_static`, TB5-3 BlockRemoved field rename, TB5-4 _replay_pending_layout
- `hermes_cli/tui/tool_panel/_core.py` — TB5-3 `on_block_removed` updated field, TB5-8 skeleton deregister-by-name
- `hermes_cli/tui/tool_panel/_completion.py` — TB5-11 `_swap_renderer` emit BlockSwapped
- `hermes_cli/tui/tool_panel/_child.py` — TB5-10 _collapsed_strip allocation fix
- `hermes_cli/tui/services/tools.py` — TB5-7 remove `streaming_kind_hint` from `_AXIS_FIELDS` + `ToolCallViewState`, TB5-9 kwarg removal from callers

**New**
- `hermes_cli/tui/tool_panel/_helpers.py` — `_block_alive()` helper
- `tests/tui/test_tool_blocks_v.py`

---

## Invariant gate — ILDEAD-AXIS-1

`tests/tui/test_invariants.py::TestILDEADAXIS1`. For every field in `_AXIS_FIELDS`, walk all `.py` under `hermes_cli/tui/` and assert at least one `Assign` node where target is `view.<field>` and value is **not** `None`. Fields with only `None` writers are flagged as dead axes.

---

## Implementation order

1. ILCYCLE-1 + TB5-1 first — clean foundation for cycle work.
2. `_block_alive` helper + TB5-2/3/6/13 — they share infrastructure.
3. TB5-4/5 — independent.
4. ILDEAD-AXIS-1 + TB5-7/9 — gate then sweep.
5. TB5-8/10/11/12/14 — independent MEDs.
6. TB5-15..18 — polish.

## Convergence criterion

ILCYCLE-1 and ILDEAD-AXIS-1 green. Any new RendererKind variant must trigger the completeness gate.
