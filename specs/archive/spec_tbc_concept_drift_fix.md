# Tool Block — Concept v3.6 Drift Fix (SPEC-TBC)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** CD-1, CD-2, CD-3, CD-4, CD-5, IL-GAP-1, DEAD-1
**Test file:** `tests/tui/test_concept_drift_fix.py` + extension to `tests/tui/test_invariants.py`
**Estimated tests:** 28 (26 in `test_concept_drift_fix.py` + 2 IL extension in `test_invariants.py`)
**Concept doc:** `docs/concept.md` v3.6 (FROZEN through 2026-05-11). All edits below qualify as **bug-fix-class** under the freeze policy: typo, broken cross-reference, factual correction. No new clauses, no version bump.

---

## Summary

The 2026-05-02 deep audit found 6 HIGH-severity drift items between code and `docs/concept.md` v3.6. Closing them flips convergence criterion 4 (≤3 MED, 0 HIGH) green, which is the operational stop signal for the convergence plan. Every fix below is either (a) a code change to bring the implementation in line with an existing concept clause, or (b) a typo/cross-reference fix in the doc. None bumps v3.6 or adds new contract surface.

---

## TBC-1 — Delete dead `ToolCallHeader` (CD-1, DEAD-1)

### Problem

`hermes_cli/tui/tool_blocks/_header.py:1013-1114` defines `ToolCallHeader` (102 LOC). The class is **not imported, instantiated, or exported** from `tool_blocks/__init__.py` anywhere in the codebase. It contains a direct `self._view.state = new_state` write at line 1065 that bypasses `set_axis`, `_set_view_state`, AND `PlanSyncBroker` — a concrete violation of `concept.md` §"Concurrency invariants" if it were ever wired up.

### Fix

1. Delete the class body. **Preserve `_CHIP_CANCELLED` and `_CHIP_FINALIZING`** — verified 2026-05-02 with `rg _CHIP_CANCELLED hermes_cli/ tests/`: both constants are consumed by the live header at `hermes_cli/tui/tool_blocks/_header.py:1104` (`_CHIP_FINALIZING`) and `:1108` (`_CHIP_CANCELLED`), and are referenced by the chip-ordering invariant gate at `tests/tui/test_invariants.py:653-654`. Do not remove them. Update `tool_blocks/__init__.py` if it re-exports `ToolCallHeader`.
2. **Migrate or delete dependent test modules.** Three test files import `ToolCallHeader` and bind methods on it:
   - `tests/tui/test_lifecycle_legibility.py:57, 71-73`
   - `tests/tui/test_tool_canonical_liveness.py:52, 63-65`
   - `tests/tui/test_fact_canonicalization.py:28`
   For each: if the test exercises behavior owned by the live header (in `tool_panel/_header_widget.py` or wherever the live class lives), retarget the import to the live header class and re-verify the assertions still hold. If the test only made sense against the dead class, delete it. Either action lands in the same PR as the deletion to keep `tests/tui/` green.

### Tests (3)

- `test_toolcall_header_class_is_removed` — `from hermes_cli.tui.tool_blocks import _header; assert not hasattr(_header, 'ToolCallHeader')`.
- `test_no_imports_of_toolcall_header_remain` — AST/grep test asserts no remaining import statements name it (covers the three migrated test modules above). **Exclusion (mirrors L2 grep-scope note in TBC-5):** explicitly exclude string-literal occurrences of `"ToolCallHeader"` at `tests/tui/test_keystroke_log.py:270, 271, 327, 407` — those are keystroke-log event labels, not import statements or class references, and stay as-is. The gate scopes to `import` / `from ... import` statements only.
- `test_dependent_tests_pass_after_migration` — verification gate that the three retargeted/deleted test files still pass under `pytest -x`.

---

## TBC-2 — `_swap_renderer` falls back to `RawTextRenderer` on `build_widget` failure (CD-2)

### Problem

`hermes_cli/tui/tool_panel/_completion.py:244-248` catches `build_widget()` exception, logs it, then **abandons the swap** with the comment "keeping original body". Concept v3.6 §Renderer dispatch / Failure modes mandates: *"Renderer raises during render() → Caught, logged with `exc_info=True`, fallback to `RawTextRenderer`; block tagged so it does not retry every density change"*. User sees stale streaming body for a classified failure.

> **Naming note.** The frozen concept doc uses the symbol `RawTextRenderer`. The code today only has `FallbackRenderer` (`hermes_cli/tui/body_renderers/fallback.py:12`) which fills the same role. This spec uses the concept-doc name `RawTextRenderer` everywhere; TBC-7 lands a concept-doc bug-fix changelog entry that aliases the two names so the typo does not become permanent drift. If the implementer keeps the code symbol `FallbackRenderer`, that is acceptable as long as the concept-doc changelog records the alias.

### Fix

```python
except Exception:
    _log.exception("_swap_renderer: build_widget failed for %r; falling back to RawTextRenderer",
                   type(renderer).__name__)
    view_state.failed_renderer_classes.add(type(renderer))  # per-block tag — see below
    fallback = RawTextRenderer(payload, ClassificationResult(kind=ResultKind.TEXT, confidence=0.0), app=self.app)
    # CRITICAL: reassign the body-pane renderer pointer to the fallback BEFORE
    # mounting the new body. Line 243 of _completion.py wrote
    # `self._body_pane._renderer = renderer` (the failed renderer) before the
    # try block; without this reassign, subsequent apply_density() calls would
    # re-invoke build_widget() on the failed renderer and re-fail.
    self._body_pane._renderer = fallback  # type: ignore[attr-defined]
    new_body = fallback.build_widget(density=density)
    # ... continue swap with new_body ...
```

(Verified ctor: `BodyRenderer.__init__(payload=None, cls_result=None, *, app=None, decision=None)` — the `app=self.app` kwarg matches the existing live instantiation at `_completion.py:240`. Verified `build_widget(density=None, clamp_rows=None)` at `body_renderers/base.py:165` — `payload` is held on the instance, not passed positionally. Verified `ClassificationResult.kind` uses `ResultKind`, not `RendererKind`, at `services/tools.py:101`.)

The `failed_renderer_classes` set is a **per-block** field on `ToolCallViewState` (or panel bookkeeping keyed by view-state id), not a class-level set on `ToolPanel`. Concept §"Failure modes" reads "Block tagged" — per-block scope. On density-change re-render, `pick_renderer` is consulted but candidates whose class is in the failed set are skipped, returning `RawTextRenderer` directly.

### Behavior table

| Renderer state | Density change | Result |
|---|---|---|
| Healthy | Yes | New renderer dispatched normally |
| Failed once on this block | Yes | `RawTextRenderer` returned without retry |
| Failed once on this block | None (initial) | `RawTextRenderer` mounted, fallback caption visible |
| Failed on block A, fresh block B | Yes | Block B dispatches normally — tag is per-block |

### Tests (4)

- `test_swap_renderer_mounts_raw_text_on_build_widget_exception`
- `test_swap_renderer_logs_with_exc_info_on_failure`
- `test_block_tagged_after_failure_skips_renderer_on_density_change`
- `test_raw_text_renderer_caption_shows_classification_failure`

---

## TBC-3 — Wire slow-renderer 250 ms soft + 2 s hard-deadline contract (CD-3)

### Problem

`hermes_cli/tui/tool_panel/_footer.py:267-293` (`_mount_body_with_deadline`) runs the renderer **synchronously on the event loop** and only logs a post-hoc warning when elapsed > `_SLOW_DEADLINE_S`. The placeholder + worker + swap path (`_start_slow_render` / `_render_in_worker` / `_slow_kill`) **exists at `_footer.py:295-333` but is never invoked** from the first-build flow. A 600 ms renderer freezes the event loop on first paint — exactly what concept v3.6 §dispatch failure-modes is meant to prevent: *"Soft deadline: panel mounts a placeholder widget … at 250 ms, schedules the slow render in a worker, swaps in result via call_from_thread. Hard deadline at 2s: cancel the worker, fall back to RawTextRenderer, log at warning."*

The 2 s hard-deadline cancel/fallback logic is implemented in `_slow_kill` (`_footer.py:303-317`, calls `self.app.workers.cancel_group(self, "slow-render")` and mounts `FallbackRenderer`), but is unreachable because the soft-deadline timer that would arm it is never started. Wiring TBC-3 also activates the hard-deadline path.

### Fix

Two-phase strategy, with **per-block** scope (concept §"Failure modes" reads "Block tagged"). Bookkeeping lives **on the panel**, not on `ToolCallViewState` — keeping a `set[type]` on view state is borderline freeze surface (new contract field on a frozen-doc-referenced type). Panel-side bookkeeping is plain housekeeping and does not extend any documented surface:

1. **Per-block slow-tag.** Add `_slow_renderer_classes_by_block: dict[str, set[type]]` on `ToolPanel` (keyed by tool block id / view-state id, whichever the panel already uses to look up blocks). After a renderer's first build on this block crosses `_SLOW_DEADLINE_S`, insert its class into the set for that block id. Entries are evicted when the block is unmounted (hook into the existing block-eviction path).
2. **Reroute on tagged classes.** Before invoking the renderer in `_mount_body_with_deadline`, look up the current block's tag set on the panel: if tagged, dispatch directly to `_start_slow_render` (placeholder mount → `_render_in_worker` → `call_from_thread` swap). Untagged renderers run synchronously the first time; on overrun, they are tagged for the next density-change render on this block.
3. **Hard-deadline coverage.** `_start_slow_render` already arms `self._hard_timer = self.set_timer(_HARD_DEADLINE_S, self._slow_kill)` at `_footer.py:301`. Verify wiring is intact end-to-end on the worker dispatch path: when `_slow_kill` fires, `self.app.workers.cancel_group(self, "slow-render")` cancels the in-flight `_render_in_worker` worker, `_log.warning("renderer %s hard-deadline 2s exceeded; falling back", ...)` is emitted, and the `FallbackRenderer` (alias of `RawTextRenderer`, see TBC-7) is built and swapped in via `_swap_in_real_widget`. No code change is required to `_slow_kill` itself; the new tests below assert the contract on the now-reachable path.

This is the minimum that closes the contract. (A pre-emptive yield-point during the first paint requires architectural change — out of bug-fix scope.)

### Behavior table

| Renderer history (this block) | Initial build path | Re-render path |
|---|---|---|
| No prior overrun on this block | Synchronous | Tag on overrun, then worker |
| Tagged slow on this block | Placeholder + worker + swap | Placeholder + worker + swap |
| Tagged on block A, fresh block B | Block B runs synchronously first time | Tag on overrun, then worker |

### Tests (6)

- `test_initial_build_runs_synchronously_when_untagged`
- `test_overrun_tags_renderer_class_as_slow_on_this_block` — assert tag lands in `panel._slow_renderer_classes_by_block[block_id]`, not on view state.
- `test_tagged_renderer_routes_to_worker_on_next_build_same_block`
- `test_worker_swap_uses_call_from_thread`
- `test_hard_deadline_cancels_worker` — assert `_slow_kill` invokes `app.workers.cancel_group(panel, "slow-render")` after 2 s on the worker path. **Methodology note:** `_render_in_worker` already wraps `build_widget()` in try/except + fallback (`_footer.py:325-332`), so an exception-raising slow renderer would short-circuit through the worker's own fallback before `_slow_kill` fires. To exercise the hard-deadline branch specifically, the slow renderer must **block without raising** — use a `time.sleep(2.5)` inside `build_widget()` so the worker is still running when the 2 s timer expires and `cancel_group` is the only path that ends it.
- `test_hard_deadline_falls_back_to_raw_text` — assert post-cancel widget is `FallbackRenderer`/`RawTextRenderer` build output and that `_log.warning` recorded the hard-deadline message. **Same methodology:** use `time.sleep(2.5)` to force the hard-deadline path, not an exception.

---

## TBC-4 — Fix `_auto_renderer_kind` and `_best_kind_icon` non-existent attribute reads (CD-4)

### Problem

Two sibling sites in `hermes_cli/tui/tool_blocks/_streaming.py` read a non-existent `self._view` attribute:

- `_streaming.py:907-927` (`_auto_renderer_kind`): `view = getattr(self, "_view", None)` — silently returns `RendererKind.PLAIN` for every call. `action_kind_revert` therefore always flashes "kind: auto (plain)" regardless of the actual classifier verdict — **lying to the user**, in violation of concept v3.6 §user authority on KIND.
- `_streaming.py:349-361` (`_best_kind_icon`): `view = getattr(self, "_view", None)` — silently returns the header icon (or `▸`) without ever consulting `streaming_kind_hint`. The skeleton-row glyph never reflects the in-flight classifier hint.

`_view` does not exist on `StreamingToolBlock`. The canonical view-state lives on the panel; `StreamingToolBlock` has no panel reference field today, so it must be reached the same way the existing code does — via `self.parent.parent` (verified at `_streaming.py:246`, where `_is_first_in_turn` walks `panel = self.parent.parent`).

Additionally, in `_auto_renderer_kind`, line 917 passes `view.args` (a `dict`) where `pick_renderer` expects a `ToolPayload`. The correct construction already exists at `_actions.py:1175-1182` (verified 2026-05-02 — six-arg `ToolPayload(tool_name=..., category=..., args=..., input_display=None, output_raw=..., line_count=...)`); reuse that pattern in-line. **Do not** add a new field to `ToolCallViewState` — the existing `view.payload: str = ""` field at `services/tools.py:120` is the raw stderr fallback, a `str`, and is unrelated to renderer dispatch.

**Type confusion.** `pick_renderer(...)` returns `type[BodyRenderer]`, whose `kind` ClassVar is typed `ResultKind` (`body_renderers/base.py:19`), **not** `RendererKind`. `RendererKind` is the user-cycle enum on `body_renderers/__init__.py:26-33` with members `DIFF`, `CODE`, `PLAIN`. `ResultKind` is the classifier verdict enum on `tool_payload.py` (members include `TEXT`, `DIFF`, `CODE`, `JSON`, `TABLE`, `LOG`, `EMPTY`, etc.). The naive `return pick_renderer(...).kind` therefore returns a `ResultKind`, which `action_kind_revert` then surfaces as `auto_kind.value.lower()` — wrong type, and for any classifier verdict outside the {DIFF, CODE} subset there is no corresponding `RendererKind`.

### Fix

Both sites use the same parent-walk lookup pattern that already exists at `_streaming.py:246`. No new field, no new mount-time wiring — minimal blast radius.

**Site 1 — `_auto_renderer_kind` (`_streaming.py:907-927`).** Map `ResultKind → RendererKind` by enum-value match with `RendererKind.PLAIN` as the catch-all. Build the `ToolPayload` ad-hoc, mirroring `_actions.py:1175-1182`:

```python
def _auto_renderer_kind(self) -> RendererKind:
    try:
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.tool_payload import ToolPayload
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier

        # Parent-walk to panel — mirrors existing pattern at _streaming.py:246.
        panel = getattr(self, "parent", None)
        panel = getattr(panel, "parent", None) if panel is not None else None
        view = getattr(panel, "_view_state", None) if panel is not None else None
        if view is None or view.kind is None:
            return RendererKind.PLAIN

        # Build ad-hoc ToolPayload — copy of _actions.py:1175-1182 construction.
        # NOTE: do NOT use view.payload — that is the raw stderr fallback str
        # (services/tools.py:120), not a ToolPayload.
        output_raw = self.copy_content()  # type: ignore[attr-defined]
        payload = ToolPayload(
            tool_name=self._tool_name,                  # type: ignore[attr-defined]
            category=self._category,                    # type: ignore[attr-defined]
            args=self._tool_args or {},                 # type: ignore[attr-defined]
            input_display=None,
            output_raw=output_raw,
            line_count=self._body_line_count(),         # type: ignore[attr-defined]
        )

        renderer_cls = pick_renderer(
            view.kind, payload,
            phase=view.state, density=view.density,
            user_kind_override=None,
        )
        # renderer_cls.kind is ResultKind (body_renderers/base.py:19), not RendererKind.
        # Convert by .value match; RendererKind has only DIFF/CODE/PLAIN, so any other
        # ResultKind (TEXT, JSON, TABLE, LOG, EMPTY, …) folds to PLAIN.
        result_value = renderer_cls.kind.value
        for rk in RendererKind:
            if rk.value == result_value:
                return rk
    except Exception:
        logger.debug("_auto_renderer_kind failed", exc_info=True)
    return RendererKind.PLAIN
```

**Site 2 — `_best_kind_icon` (`_streaming.py:349-361`).** Replace `getattr(self, "_view", None)` with the same parent-walk:

```python
def _best_kind_icon(self) -> str:
    panel = getattr(self, "parent", None)
    panel = getattr(panel, "parent", None) if panel is not None else None
    view = getattr(panel, "_view_state", None) if panel is not None else None
    hint = getattr(view, "streaming_kind_hint", None) if view is not None else None
    if hint is not None:
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        ToolHeader._build_kind_hint_maps()
        glyph = ToolHeader._KIND_HINT_ICON.get(hint)
        if glyph:
            return glyph
    header_icon = getattr(self._header, "_tool_icon", "") or ""
    if header_icon:
        return header_icon
    return "▸"
```

No new contract surface; no edits to `ToolCallViewState`; no panel-side accessor required — the helper consumes already-kept state via the existing parent-walk convention.

### Tests (6)

- `test_auto_renderer_kind_resolves_via_parent_walk_to_panel_view_state`
- `test_auto_renderer_kind_returns_plain_when_panel_missing`
- `test_auto_renderer_kind_builds_tool_payload_not_args_dict` — asserts the `ToolPayload` is constructed (not `view.args` passed raw); verify via mocked `pick_renderer` capturing the second positional arg's type.
- `test_action_kind_revert_caption_reflects_real_classifier_verdict`
- `test_action_kind_revert_caption_renders_for_non_renderer_kind_verdicts` — sanity row for the non-{PLAIN,CODE,DIFF} mapping path. `action_kind_revert` calls `auto_kind.value.lower()` on the resolver result; for a classifier verdict of `ResultKind.JSON` the caption must read "auto (json)" (and analogously "auto (table)" for `TABLE`). Asserts the caption string is well-formed for the JSON case specifically — confirms the lower() formatting is sensible across the wider `ResultKind` set, even though `_auto_renderer_kind` folds those values to `RendererKind.PLAIN` for dispatch.
- `test_auto_renderer_kind_maps_result_kind_to_renderer_kind` — table-drive: `ResultKind.DIFF→RendererKind.DIFF`, `ResultKind.CODE→RendererKind.CODE`, `ResultKind.TEXT→RendererKind.PLAIN`, `ResultKind.JSON→RendererKind.PLAIN`, `ResultKind.TABLE→RendererKind.PLAIN`, `ResultKind.LOG→RendererKind.PLAIN`, `ResultKind.EMPTY→RendererKind.PLAIN`. Asserts return type `isinstance(rk, RendererKind)` for every row.
- `test_best_kind_icon_resolves_streaming_kind_hint_via_parent_walk` — mounts a panel with `_view_state.streaming_kind_hint = ResultKind.DIFF`, asserts `_best_kind_icon()` returns the diff glyph (not header icon, not `▸`).

---

## TBC-5 — Reconcile block-level copy key: `c` vs `y` (CD-5)

### Problem

Concept v3.6 §"Block-level key contract" table row reads: *"c | copy block content (kind-aware)"*. Implementation binds `y` (`hermes_cli/tui/tool_panel/_core.py:171`) and the hint pipeline shows "y copy" (`hermes_cli/tui/tool_panel/_actions.py:916`). Canonical mocks, perception-budget examples, and the key-contract table all use `[c]opy`.

(Verified 2026-05-02: `_actions.py:1140` is the body of `OmissionBar._do_expand_one()` and is unrelated to the copy hint; the only microcopy site to retouch is `_actions.py:916`.)

This is a **bug-fix-class edit** allowed under freeze (typo / factual correction).

### Fix

**Code path:** rebind `y → c` in the live block-level BINDINGS table at `hermes_cli/tui/tool_panel/_core.py:171` (the dead `tool_blocks/_header.py:ToolCallHeader` is being removed in TBC-1 and is not the source of truth — there is no `tool_blocks/_block.py` BINDINGS site to edit). Keep the action name `action_copy_body` unchanged; only the key character on the `Binding(...)` row changes.

Update **all** displayed-key microcopy sites — the action-name → key map in `tool_panel/_footer.py` is keyed by action name, so it is unaffected, but every literal `("y", "copy")` row in displayed-affordance maps must be rebound to `("c", "copy")`:

- `tool_panel/_actions.py:916` — `"y copy"` → `"c copy"`.
- `tool_panel/_footer.py:90-96` — `_HEADER_AFFORDANCES_BY_CATEGORY` (built by `_build_collapsed_actions_map()`). Six entries reference `("y", "copy")`; rebind every one to `("c", "copy")`:
  - line 90 — `ToolCategory.SHELL`
  - line 91 — `ToolCategory.FILE`
  - line 92 — `ToolCategory.SEARCH`
  - line 93 — `ToolCategory.WEB`
  - line 94 — `ToolCategory.CODE`
  - line 96 — `ToolCategory.MCP`
  (`ToolCategory.AGENT` at line 95 has no copy entry — leave untouched.)

**Concept doc path:** add a changelog entry to `docs/concept.md` noting the bug-fix reconciliation.

### Tests (2)

- `test_block_level_copy_binding_is_c` — `BINDINGS` table on the live ToolPanel class (`tool_panel/_core.py`) contains `("c", "copy_body", ...)`, not `("y", ...)`.
- `test_hint_pipeline_renders_c_copy_label`

> **Grep scope note (L2):** When sweeping for `y copy` / `"y"` references, do **not** widen the test to flag string literals such as `"ToolCallHeader"` at `tests/tui/test_keystroke_log.py:270, 271, 327, 407` — those strings label keystroke-log events, not widget classes, and stay as-is. The grep gate scopes to import statements and `Binding(...)` rows.

---

## TBC-6 — Pair `user_kind_override` writes with a header refresh (IL-GAP-1)

### Problem

Concept v3.6 §user overrides: *"recorded on `ToolCallViewState` … resolver reads them as inputs"*. IL-7 only checks `set_axis` ordering for `streaming_kind_hint` vs `state` — it does **not** check that `user_kind_override` changes pair with a header refresh. Today `_actions.py:1172, 1315` writes `view.user_kind_override = ...` directly without notifying any subscriber, so the header's "as `<kind>`" caption can lag until something else triggers a refresh.

### Fix — direct header refresh, no pub/sub

`AxisName` is currently `Literal["state", "kind", "density", "streaming_kind_hint"]` (`services/tools.py:144`). Adding a fifth value would expand the axis-bus contract — that is a **new contract surface** and is rejected under the v3.6 freeze. A pub/sub `_user_override_subscribers` list on view state is also a new contract surface (a registration API on a frozen-doc-referenced type). The freeze-compliant fix is a single helper that performs the write **and** the header refresh inline via parent-walk lookup:

1. Add a helper in `hermes_cli/tui/services/tools.py` next to `set_axis()` — `ToolCallViewState` itself lives in `services/tools.py` (the field at `services/tools.py:101` is typed `user_kind_override: "ResultKind | None"`, so the helper must use `ResultKind`, not `RendererKind`):

   ```python
   def set_user_kind_override(
       view: "ToolCallViewState",
       value: "ResultKind | None",
       *,
       source_widget: "object | None" = None,
   ) -> None:
       """Single write site for user_kind_override. Refreshes the live header
       directly via parent-walk from the calling widget — no pub/sub list, no
       new view-state field, no new axis."""
       if view.user_kind_override == value:
           return
       view.user_kind_override = value
       if source_widget is None:
           return
       # Find the live header via parent-walk from the source widget. Mirrors
       # the existing parent-walk pattern at _streaming.py:246.
       try:
           panel = getattr(source_widget, "parent", None)
           panel = getattr(panel, "parent", None) if panel is not None else None
           header = getattr(panel, "_header_widget", None) if panel is not None else None
           if header is not None:
               header.refresh()
       except Exception:
           _log.exception("set_user_kind_override: header refresh failed")
   ```

   (The exact attribute name for the live header on the panel — `_header_widget`, `_header`, etc. — is whatever `tool_panel/_core.py` already uses; verify and substitute during implementation. No new attribute is added.)

2. Replace the two direct writes at `_actions.py:1172, 1315` with `set_user_kind_override(view, ..., source_widget=self)`. (Verified both sites assign a `ResultKind` value or `None` — at `:1172` the `kind` arg is the user-cycled `ResultKind`; at `:1315` the value is `None`. The helper signature matches.)

No change to `AxisName`; no subscriber list on view state; no new axis-bus contract; no new clause. This is a **bug-fix-class edit** because it makes the existing user-overrides clause realisable in code without expanding the axis taxonomy or adding a registration API.

### Tests (4)

- `test_set_user_kind_override_writes_value_and_refreshes_header`
- `test_set_user_kind_override_no_op_when_value_unchanged` — asserts neither write nor header.refresh() fires when old == new.
- `test_action_kind_revert_uses_set_user_kind_override_helper`
- `test_il_7_extension_user_override_writes_paired_with_helper` — IL-7 invariant extension that asserts every `view.user_kind_override = ...` write is routed through `set_user_kind_override`. (Static AST grep over `tool_panel/` and `tool_blocks/`; allow only the helper itself to do the assignment.)

---

## TBC-7 — Concept doc bug-fix changelog entries

### Problem

Several drift items above require small concept doc patches: cross-reference fixes and changelog entries that close the gap.

### Fix

In `docs/concept.md`, append a v3.6 changelog block dated 2026-05-02 with these line items (no clause body changes).

> **Aliasing decision (M1).** This spec keeps the concept doc symbol `RawTextRenderer` and adds a changelog footnote labeling the `RawTextRenderer ≡ FallbackRenderer` mapping as a factual correction. Reviewer-confirmed bug-fix-class per project freeze rules; cleaner long-term resolution (rename code to `RawTextRenderer`) deferred to v3.7.

```
- 2026-05-02 (bug-fix): block-level copy key reconciliation — code rebound to `c` to
  match canonical key-contract table; microcopy updated. Action name
  `action_copy_body` unchanged. (TBC-5)
- 2026-05-02 (bug-fix): user_kind_override writes routed through a single
  set_user_kind_override helper that fires a header refresh, satisfying the
  user-overrides clause without expanding the AxisName taxonomy. (TBC-6)
- 2026-05-02 (bug-fix / factual correction): the symbol `RawTextRenderer` used
  in §Failure modes and §Confidence threshold refers to the existing
  `FallbackRenderer` class (`hermes_cli/tui/body_renderers/fallback.py`); the
  two names denote the same renderer. RawTextRenderer is mounted on
  build_widget exception, and the slow-renderer 250 ms tag is per-block and
  triggers worker dispatch on subsequent renders of the same block.
  (TBC-2, TBC-3)
```

### Tests (1)

- `test_concept_doc_changelog_present_for_2026_05_02` — grep test on `docs/concept.md`.

---

## Implementation order

1. **TBC-1** first — pure deletion, eliminates a concept-violator and 102 LOC. Lowest risk.
2. **TBC-5** — small rebinding + microcopy edit.
3. **TBC-4** — bug fix on broken read; user-visible win.
4. **TBC-6** — axis-bus extension; depends on no others.
5. **TBC-2** — FallbackRenderer wiring; standalone.
6. **TBC-3** — slow-renderer worker dispatch; biggest scope, save for last.
7. **TBC-7** — concept doc changelog. Land with the last code patch.

---

## Test file layout

```python
# tests/tui/test_concept_drift_fix.py

class TestToolCallHeaderDeleted: ...            # 3 (incl. dependent-test migration gate)
class TestSwapRendererRawTextFallback: ...      # 4
class TestSlowRendererWorkerDispatch: ...       # 6 (panel-side bookkeeping + 2 hard-deadline)
class TestAutoRendererKindResolves: ...         # 6 (incl. ResultKind→RendererKind mapping + best_kind_icon)
class TestCopyKeyBinding: ...                   # 2
class TestUserKindOverrideHelper: ...           # 4 (helper + direct header.refresh + AST invariant)
class TestConceptDocChangelog: ...              # 1
# Total: 26

# tests/tui/test_invariants.py (extension to IL-7)
class TestUserOverrideHelperInvariant: ...      # 2 (no direct view.user_kind_override = writes outside helper)
# Total: 2

# Grand total: 28
```

All tests use `_FakeToolPanel` / `_FakeViewState` / `Pilot`-mounted single panels — no full app runs.

---

## Convergence impact

After this spec lands and tests pass:

- Criterion 1 (invariant gates green): still passing.
- Criterion 2 (concept doc unchanged): still passing — only changelog entries added.
- Criterion 3 (targeted tests green per PR): expected to pass.
- Criterion 4 (≤3 MED, 0 HIGH): **flips green** if a fresh re-audit confirms HIGH count drops to 0.

The 11 MEDs identified in the audit are addressed in **SPEC-TBM** (Tool Block MED Cleanup) — landing TBC + TBM together is what closes the convergence plan.
