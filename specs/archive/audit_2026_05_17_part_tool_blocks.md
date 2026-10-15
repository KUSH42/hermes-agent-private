# Tool Block Subsystem Audit — 2026-05-17

Concept version under audit: **v3.8** (header: "Active (freeze lifted 2026-05-11)", commit-bumped 2026-05-17 per changelog).
Scope: `tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/tools.py`, `services/plan_sync.py`, `services/feedback.py`, `services/tool_microcopy.py`, `services/tool_tips.py`, `streaming_microcopy.py`, `stall_level.py`, `tool_category.py`, `tool_group.py`, `tool_payload.py`, `tool_result_parse.py`, `write_file_block.py`, `widgets/bash_output_block.py`.

Methodology: read `docs/concept.md` head-to-tail, read every file in scope (full or by-symbol grep), ran `pytest tests/tui/test_invariants.py` (5 failing gates), cross-referenced concept clauses to code. No code modified.

---

## A. Convergence gate (CLAUDE.md done-criterion 1) — **RED**

### [HIGH] [TB-1] Invariant gate `test_invariants.py` is RED on five distinct gates
**File:** `tests/tui/test_invariants.py` (run output)
**Concept clause / project rule:** CLAUDE.md "Tool block subsystem — definition of done", criterion (1): "`tests/tui/test_invariants.py` is the authoritative gate list … must pass on every PR touching the six owner paths."
**Problem:** A clean run produces:
- `TestILEX3Gate::test_ilex3_runs_against_real_codebase_and_passes` — three offenders in `hermes_cli/tui/app.py:1030, 1348, 1352` (`_run_git_poll`, `_analyze_complexity`, `<lambda>`).
- `TestILSuperChain1::test_ilsuper_chain1_runs_against_real_codebase` — `widgets/plan_panel.py:211` (`_NowSection.on_unmount`) and `:600` (`PlanPanel.on_unmount`) missing `super()` call.
- `TestILFLASH1::test_ilring_1_commit_chokepoints_update_dup_ring` — `response_flow.py::_commit_to_log` does not call `_dup_body_ring.append` / `_record_committed_prose` / `_commit_with_ring`.
- `TestILSTREAM1::test_record_committed_prose_called_in_both_chokepoints` — `_commit_to_log` contains 0 calls to `self._commit_with_ring(...)` (expected exactly 1).
- `TestILSTREAM2::test_commit_methods_call_commit_with_ring` — same `_commit_to_log` missing `_commit_with_ring` call.
Most offenders are outside the six owner paths, but the gate is global and CLAUDE.md states convergence cannot be declared while it is red. The 14-day stable-clock that memory says restarted 2026-05-16 is therefore not actually running.
**Fix:** Either restore the missing `_commit_with_ring` / ring append in `response_flow.py::_commit_to_log`, restore `super().on_unmount()` in `plan_panel.py:211` and `:600`, add `il-ex3-exempt` tags (or fix the bare-except) at `app.py:1030, 1348, 1352`, or scope the gate explicitly to owner paths and lift the criterion-1 wording. Do *not* close convergence under green-criteria fiction.

---

## B. Concept drift — error taxonomy not on the axis bus

### [HIGH] [TB-2] `view.error_category` is read but **never written**; ER-2 chip always renders `"unknown"`
**File:** `hermes_cli/tui/services/tools.py:104, 141, 183` (axis-field declaration + dataclass slot + AxisName literal) and `hermes_cli/tui/tool_blocks/_header.py:631-638`.
**Concept clause:** §"Error recovery contract" → §"Error category taxonomy": "The header chip … is derived deterministically from a small, named enum … The taxonomy lives next to the rendering service so that recovery hints can branch on category." And §"Redundant-signal rule": `ERR` row requires `error border tint + ┃ heavy gutter + brief flash + "error: <category>"`.
**Problem:** `ToolCallViewState.error_category` is declared, registered in `_AXIS_FIELDS`, and exposed in the `AxisName` Literal. `_header.py::_error_category_text()` reads it and the on-axis-change watcher (`_header.py:228-233`) refreshes the remediation hint when it changes. **But repo-wide grep for any writer — `set_axis(.*error_category)` or `.error_category =` on any view-state — returns zero results.** The classifier lives in `services/error_taxonomy.py::classify_error` and is invoked at `tool_result_parse.py:163` from `inject_recovery_actions(summary)`, but the result is consumed only locally (to pick which recovery `Action` rows to inject); it is never published to the view-state. So every ERR header in production shows `ErrorCategory.UNKNOWN.value` ("unknown"), and the a11y string in the redundant-signal table degrades to a generic "error: unknown".
**Fix:** In `services/tools.py::complete_tool_call` (around the `is_error` branch that writes `view.stderr_tail`), call `classify_error(view.stderr_tail or "", exit_code)` and route the result through `set_axis(view, "error_category", cat)` before `_terminalize_tool_view`. Add a regression in `test_invariants.py` that asserts `services.tools` calls `set_axis(view, "error_category", ...)` somewhere in the error-completion path.

### [MED] [TB-3] Remediation hint resolution defaults silently — no logged drift signal
**File:** `tool_blocks/_header.py:254` (`_remediation_hint = _REMEDIATION_BY_CATEGORY.get(category)`).
**Problem:** Because `category` is always None (see TB-2), `_REMEDIATION_BY_CATEGORY.get(None)` returns None and the remediation chip silently never renders. There is no log/warning when the ER cell renders without a remediation hint, masking TB-2.
**Fix:** When `view.is_error` is True and `category is None`, emit `_log.warning("ER cell rendered without error_category (taxonomy not published)", ...)` once per panel.

---

## C. Resolver / DENSITY axis

### [MED] [TB-4] Module-level `_default_resolver` is process-wide state, but tracks `_last_decision`
**File:** `tool_panel/layout_resolver.py:336-342, 358-374, 523-531`.
**Concept clause:** §"DENSITY" implementation map: "Resolver: `tool_panel/layout_resolver.py::ToolBlockLayoutResolver` — single owner of `tier`, `collapsed`, `_DROP_ORDER_*`, drop-order trimming, footer visibility."
**Problem:** `default_resolver()` returns a process-wide singleton `ToolBlockLayoutResolver` instance. The class stores `_tier`, `_last_decision`, and a `_listeners` list as instance state. Callers in `sub_agent_panel.py:84` and `widgets/message_panel.py:140` invoke `default_resolver().trim_header_tail(...)`, which is pure — fine. But `_header.py:539-540` falls back to `default_resolver()` when `panel._resolver` is None, then ToolHeader continues to call `_resolver.trim_header_tail(...)` only — also pure. So today the singleton's mutable state is not corrupted. **However**, the singleton is callable; if any subscriber ever calls `default_resolver().resolve(...)` or `.subscribe(...)`, all blocks share `_listeners` / `_last_decision` and tier-change notifications leak across blocks. The class either should split pure helpers (`trim_header_tail`) onto a stateless module function or refuse `resolve`/`subscribe` on the singleton.
**Fix:** Either (a) move `trim_header_tail` to a module-level function so the singleton becomes unnecessary, or (b) raise from `ToolBlockLayoutResolver.resolve` / `.subscribe` when called on the `_default_resolver` instance (guard via an `is_singleton` flag set in `default_resolver()`).

### [MED] [TB-5] Pressure two-pass fixed-point is not implemented
**File:** `tool_panel/layout_resolver.py:_compute_tier` (single pass) and `_pressure_band` helper (line 311) defined but unused.
**Concept clause:** §"Pressure / tier fixed-point": "Resolution is a bounded two-pass per layout cycle: 1. Compute pressure using the *previous* cycle's tiers. 2. Run the resolver per block with that pressure value. 3. Recompute pressure with the new tiers. If the pressure band changed (e.g. crossed the 0.85 boundary), run **one** more resolver pass and stop."
**Problem:** `_compute_tier` runs once per resolve call with the pressure value passed in `LayoutInputs.pressure`. There is no orchestrator that recomputes pressure after the first pass, no band-crossing check, and `_pressure_band` is defined but never called. Today every resolver call is a single-pass — if a caller passes a stale pressure, the resolver cannot self-correct. The conservative "pin to the tighter tier" tie-break is also unimplemented.
**Fix:** Either delete `_pressure_band` (and the clause if it's truly aspirational) or add a `ToolPanel`-level orchestrator that wraps `resolve_full` in the documented two-pass with band-crossing detection. Mark the clause "Implemented in <file:line>" or flag it as drift-pending in the concept.

### [MED] [TB-6] User HERO override silently demotes; no flash
**File:** `tool_panel/layout_resolver.py:451-464`.
**Concept clause:** §"block-level key contract", D-key row: "pressure-forbidden tiers (HERO under `pressure ≥ 0.85` or `body_rows < HERO_MIN_BODY_ROWS`) flash + skip silently to next legal tier; flashes on no-op."
**Problem:** When `inp.user_override and inp.user_override_tier == DensityTier.HERO`, the resolver demotes to DEFAULT whenever (a) kind not in `_HERO_KINDS`, (b) `body_line_count == 0`, (c) `body_line_count > HERO_INELIGIBILITY_CEILING`, or (d) `pressure ≥ 0.85` and not focused. **No flash fires from inside the resolver** — the resolver only returns a tier. Whether the panel notices the user wanted HERO and got DEFAULT, then fires a `tone="info"` flash, is panel-side logic (`_apply_layout` in `_core.py:582-598` only flashes on `density_flash_text` differences). A user pressing `D` to reach HERO when their block is too short receives no feedback because both before and after are DEFAULT — no density change → no flash.
**Fix:** Either thread a `requested_tier != decided_tier` signal back through `LayoutDecision`, or have the D-cycle path itself precompute legality with `_is_hero_row_legal` and fire the flash before calling resolve.

### [LOW] [TB-7] `LayoutInputs.user_override_tier` not validated against legal tiers
**File:** `tool_panel/layout_resolver.py:465-467`.
**Problem:** When `user_override_tier` is any non-HERO value, the resolver assigns `base = inp.user_override_tier` with no validation that the tier is one of `DensityTier` members. A future caller passing a string by mistake would propagate through `LayoutDecision.tier`.
**Fix:** `assert isinstance(inp.user_override_tier, DensityTier)` or coerce.

---

## D. KIND axis / renderer registry

### [MED] [TB-8] Browser KIND constants are bare strings, not `ResultKind` enum members
**File:** `hermes_cli/tui/constants.py:81-83`, `body_renderers/base.py:20`, `body_renderers/browser_navigate.py:185-189` (and same in `browser_snapshot.py`, `browser_console.py`).
**Concept clause:** §"The frame at a glance" KIND row: `KIND: shell, code, json, diff, table, log, search, empty, binary, text, browser_navigate, browser_snapshot, browser_console`. v3.7 changelog: "KIND: browser_navigate, browser_snapshot, browser_console (B-3)."
**Problem:** `BodyRenderer.kind: ClassVar[ResultKind]` (base.py line 20), but `BrowserNavigateRenderer.kind = "browser_navigate"` (browser_navigate.py:186 via `_set_kind()`), pulling a bare string from `constants.py:81`. `ResultKind` enum has only TEXT/CODE/DIFF/SEARCH/LOG/JSON/TABLE/EMPTY. Several call sites then do `renderer_cls.kind.value` (e.g. `_streaming.py:1194`) — for browser renderers `kind.value` raises `AttributeError`. The whole "fold to RendererKind.PLAIN" path at `_streaming.py:1195-1200` swallows the exception and silently returns `RendererKind.PLAIN`, hiding the type drift.
**Fix:** Either extend `ResultKind` with `BROWSER_NAVIGATE`, `BROWSER_SNAPSHOT`, `BROWSER_CONSOLE` and rebind `KIND_BROWSER_*` constants to those members, or change the `BodyRenderer.kind` ClassVar typing to `ResultKind | str` and audit every `.value` access.

### [MED] [TB-9] `binary` KIND from concept is entirely missing
**File:** `tool_payload.py:14-22` (`ResultKind` enum), full grep of body_renderers/ for "binary".
**Concept clause:** §"Binary (kind=binary) — payload not safely renderable as text. Body is a one-line header chip … binary has no dedicated renderer — summarised via header chip only."
**Problem:** `ResultKind` enum has no `BINARY` member. There is no header-chip code that recognises a binary payload and suppresses the body. Today a binary payload reaches the classifier and is forced into TEXT/SHELL. The concept clause is therefore vapourware. Either the clause should be removed or a binary classifier path should be added.
**Fix:** Decide concept- or code-side. Recommend deleting the clause if no near-term plan exists; otherwise add `ResultKind.BINARY`, a `BinaryRenderer` whose `build_widget` returns the one-line chip, and a classifier hook.

### [MED] [TB-10] `_STREAMING_RENDERER_BY_CATEGORY` lookup uses category-only match; ignores `cls_result` and `payload` for streaming branch
**File:** `body_renderers/__init__.py:150-184, 229-245`.
**Concept clause:** §"Renderer dispatch contract" / §"Cube reachability" — streaming phase has KIND = `?` (unresolved), so dispatch by category is correct. But the prebuilt map is constructed by probing each renderer's `can_render` with a synthetic `_FakePayload` whose only attribute is `category` and an empty `_STREAMING_EMPTY_CLS`. **Any renderer whose `can_render` consults `cls_result.kind` non-trivially or any `payload` field other than `category` (e.g. `StreamingSearchRenderer.can_render` checks `cls_result.kind == ResultKind.JSON` to short-circuit — `streaming.py:528-529`) will be miscached.**
**Problem concretely:** `_STREAMING_RENDERER_BY_CATEGORY[SEARCH]` is `StreamingSearchRenderer` because the probe sees `_STREAMING_EMPTY_CLS.kind = TEXT`, not JSON. Once a search call arrives with a real `cls_result.kind == JSON` while still in STREAMING phase, the O(1) map returns `StreamingSearchRenderer` without re-running `can_render`. The early-return at `__init__.py:237-238` skips the JSON guard entirely.
**Fix:** Re-run `cls.can_render(cls_result, payload)` on the map hit before returning, instead of trusting the prebuilt match. Alternatively narrow the cache to only renderers whose `can_render` depends on `category` alone.

### [LOW] [TB-11] `pick_renderer` Phase-C SHELL short-circuit still bypassed by `user_kind_override`, but DOC comment misleads
**File:** `body_renderers/__init__.py:208-221, 247-284`.
**Problem:** The docstring says `KO-2: when user_kind_override is set and phase is post-streaming, … AND Rules 1–2 (SHELL / EMPTY short-circuits) are bypassed`. Implementation `__init__.py:250-284` does fully skip rule 1 / rule 2 inside the `if user_kind_override is not None` branch. But the *enclosing* SHELL short-circuit at `__init__.py:289-292` runs before the override branch only when `cls_result.kind != ResultKind.EMPTY`. The control flow is correct (override branch returns first at line 284), but the doc-stated `Rules 1–2 are bypassed` is misleading: they are *replaced* by FallbackRenderer when the override kind is TEXT/EMPTY (line 268). That subtle behaviour should be in the docstring so future maintainers don't "fix" it.
**Fix:** Clarify docstring or add a comment at line 268.

### [LOW] [TB-12] Phase-C `pick_renderer` returns `FallbackRenderer` silently when classifier confidence ≤ `KIND_MIN_CONFIDENCE`
**File:** `body_renderers/__init__.py:298-312`.
**Concept clause:** §"KIND" implementation map: "Confidence threshold: `KIND_MIN_CONFIDENCE` … Below threshold, `pick_renderer` falls to `FallbackRenderer` regardless of declared kind. Disclosure band 0.5–0.7: renderer surfaces `⚠ low-confidence: <kind>` caption via `_low_confidence_caption()`."
**Problem:** When `cls_result.confidence == KIND_MIN_CONFIDENCE` (== 0.5 exactly), `cls_result.confidence > _CONF["KIND_MIN_CONFIDENCE"]` is False, so Rule 3 is skipped and the function falls to FallbackRenderer with **no disclosure caption** (the disclosure stamping at line 304 is inside Rule 3). A 0.5-confidence diff result silently renders as fallback plaintext. The concept says "≤ this → fall to FallbackRenderer" but does not say the disclosure caption should drop at the same time. Either the disclosure band should be defined to include the lower bound, or the clause should be updated.
**Fix:** Either change `confidence > _CONF["KIND_MIN_CONFIDENCE"]` to `>=`, or in the fallback path stamp `_low_confidence_disclosed = True` so FallbackRenderer's `build_widget` (base.py:179-180) shows the caption.

---

## E. PHASE / state-machine / preemption

### [MED] [TB-13] `action_retry` increments `view.retry_count` directly + bogus no-op `set_axis`; does not implement preemption sequence
**File:** `tool_panel/_actions.py:380-393`.
**Concept clause:** §"block-level key contract" `r` row: "Same id: prior view-state collapses to CANCEL via the preemption path before the new GENERATED enters STARTED. … The new view-state's `retry_count: int` (default 0) increments on each `r`-initiated retry."
**Problem:** Two issues:
1. `set_axis(_view, "state", _view.state)` at line 385 is a deliberate no-op ("to validate view still live"). `set_axis` early-returns on `old == value` (`services/tools.py:202-203`), so this validates nothing. It is dead code that confuses readers and triggers a strict-mode pass through `_in_set_axis` guard.
2. `_view.retry_count += 1` mutates the *current* view-state. Concept requires a preemption sequence: the prior view-state transitions to CANCEL (via `_terminalize_tool_view`), a new view-state with `retry_of: prior` link inherits `retry_count = prior.retry_count + 1`. Implementation just bumps the field on the still-live view, then delegates to `_svc_commands.initiate_retry()`. Whether `initiate_retry` later opens a new view-state with the bumped count, or reuses the same one, is undocumented here.
**Fix:** (1) Drop the no-op `set_axis` call. (2) Move the retry-count increment into the preemption path in `services/tools.py::start_tool_call` (when `existing is not None and existing.retry_of`), so the count tracks the lineage rather than the still-live old view-state.

### [LOW] [TB-14] `_pop_pending_gen_for` FIFO walk does not enforce concept v3.6.1 ordering when `gen_index` is `None`
**File:** `services/tools.py:1135-1149`.
**Concept clause:** v3.6.1 footnote: "`_pop_pending_gen_for` prefers exact `gen_index` match before FIFO fallback. Multi-gen-block sequences for the same tool name are paired by index, not insertion order."
**Problem:** When `gen_index is None` (no index supplied — happens when the runtime emits start before the gen-args sequence completes), the function falls straight to the FIFO walk, which still works because Python dicts preserve insertion order. But the function does not document this contract on the call site and an accidental dict-comprehension rebuild of `_tool_views_by_gen_index` would silently break ordering.
**Fix:** Add an assertion / docstring sentence stating the insertion-order dependency.

### [LOW] [TB-15] `_TERMINAL_STATES` includes `REMOVED` but `_recompute_group_state` does not
**File:** `services/tools.py:90-95` vs `tool_group.py:180`.
**Concept clause:** §"ToolGroupState transition graph", "Terminal states are absorbing".
**Problem:** `_recompute_group_state` builds `terminal = {DONE, ERROR, CANCELLED}` (line 180) without REMOVED. A child preempted (transitioned to REMOVED via `_terminalize_tool_view(..., terminal_state=ToolCallState.REMOVED)` at `services/tools.py:1251-1259`) is therefore treated as *non-terminal* by the group rollup. If the group has 2 children, one DONE and one REMOVED, the rollup walks the non-terminal branch (lines 181-185), finds no STARTED/STREAMING/COMPLETING, and returns `ToolGroupState.PENDING` — wrong; the call was preempted and the group has no work in flight.
**Fix:** Either include REMOVED in the `terminal` set (treat as DONE-equivalent for rollup, or as CANCELLED-equivalent), or filter children with state == REMOVED out of `raw_states` before the union check.

### [LOW] [TB-16] `mark_plan_done` no-op fallback hides classifier-bypass mismatch
**File:** `services/tools.py:1387-1390`.
**Problem:** `complete_tool_call(tool_call_id)` early-returns by calling `self.mark_plan_done(tool_call_id, is_error=is_error, dur_ms=0)` when `_tool_views_by_id.get(tool_call_id)` is None. There is no log/warning; if a tool completion event ever arrives for an id whose view was already terminalized (e.g. CANCEL before COMPLETING), the plan row is silently retroactively marked DONE/ERROR with `dur_ms=0`. The concept §"View-state lookup contract" rule 4 says terminal events are no-ops "logged and dropped" — but the plan row gets re-marked, which is a side effect.
**Fix:** Only call `mark_plan_done` after checking `app.planned_calls` actually has that id in a non-terminal PlanState; otherwise log at warning and drop.

---

## F. ToolGroup / PlanSyncBroker

### [MED] [TB-17] `PlanSyncBroker.bind_children` blocks nested groups; concept allows single-level groups only — but the broker has the only enforcement
**File:** `services/plan_sync.py:82-91`.
**Concept clause:** §"Nesting depth": "Groups do not nest. A group's children are tool-call cubes, never other groups."
**Problem:** Enforcement only fires when callers register *both* parent and would-be-parent through `bind_children`. `tool_group.py::ToolGroup` (the actual hot-path container per v3.7 note) is constructed by Phase-2 grouping logic; it never consults `PlanSyncBroker.bind_children`. So a hand-built `ToolGroup` whose member is itself a `ToolGroup` mounted by some other code path bypasses the check entirely. Add the depth==1 check to `ToolGroup.compose` / mount where children are inspected.
**Fix:** Add an `assert not any(isinstance(c, ToolGroup) for c in body.children)` inside `ToolGroup.on_mount` (or just before `recompute_aggregate`).

### [MED] [TB-18] Group `_apply_overflow_cap` hides ERR-children-count from chip
**File:** `tool_group.py:771-779`.
**Concept clause:** §"Group overflow rule": chip pattern `…+N more children · N_err errors · N_running running`; "ERR children are always promoted past the cap (an error is never compacted away)".
**Problem:** Implementation sorts ERR children past the cap (line 749-757), then renders `GroupOverflowChip(err_count=0)` because "(hidden ERR count (0 — ERRs are always promoted))". That is correct for the *hidden* count but the concept's chip pattern wants `N_err errors` to be the **visible total** of ERR children in the group, not zero. As written, a group with 6 ERR children + 20 DONE at DEFAULT (cap=12) shows `…+8 more children · 0 errors · ?? running` — the user reading the chip cannot tell that the group has any errors. The errors are visible separately, but the chip explicitly enumerates the dimension.
**Fix:** Pass `err_count=len(err_panels)` instead of 0, or rename the chip kwarg to clarify it counts hidden-only.

### [LOW] [TB-19] `_recompute_group_state` returns `RUNNING` for COMPLETING children, but concept transition graph does not list COMPLETING
**File:** `tool_group.py:182-184`.
**Problem:** The function treats `COMPLETING` as RUNNING-equivalent. Concept §"ToolGroupState transition graph" lists child PHASE values as RUNNING/DONE/ERR/CANCEL/PENDING — COMPLETING was added in v3.7 but the group rollup row of the concept does not mention it. The treatment is fine but undocumented in the concept clause for the broker, which still says "Aggregation rules". Either the concept needs a sentence ("COMPLETING children are treated as RUNNING for rollup; the group does not enter DONE until all children finish COMPLETING") or the code needs a comment citing the implicit rule.
**Fix:** Cosmetic — add a comment near `tool_group.py:182` citing the concept.

---

## G. Streaming / live-tail / stall

### [LOW] [TB-20] Skeleton dismissal coupling: motion pulse unregistered inconsistently
**File:** `tool_blocks/_streaming.py:448-466` (`_dismiss_skeleton`) vs `:476-479` (`on_unmount`).
**Problem:** `_dismiss_skeleton` calls `_motion.unregister(_Ch.PULSE)` even when `_skeleton_widget` was never mounted (skeleton timer never fired). That is best-effort but races against `_maybe_mount_skeleton` (line 426) which also calls `_motion.register(_Ch.PULSE)` only conditionally. After `complete()` → `_dismiss_skeleton` runs, then `on_unmount` (line 478-479) calls `_motion.unregister(_Ch.PULSE)` again. Double-unregister relies on `motion.unregister` being idempotent.
**Fix:** Document the idempotency requirement on `Motion.unregister`, or gate the unregister on a `_pulse_registered` flag mirroring the register call.

### [LOW] [TB-21] `_update_microcopy` re-imports `streaming_microcopy` and `tool_microcopy` per-tick
**File:** `tool_blocks/_streaming.py:692-697, 776-777`.
**Problem:** Per-microcopy-tick lazy imports were introduced to break a circular-import chain (`streaming_microcopy → body_renderers → tool_blocks → _streaming → streaming_microcopy`) per `stall_level.py:1-5` and feedback memory `feedback_streaming_microcopy_circular_import.md`. But the imports happen *inside the per-tick body* of `_update_microcopy`, which runs at 20 Hz from `_tick_duration`. While Python caches the module after first import, the dict lookup + module-attr access per tick adds overhead and noise to per-block hot paths.
**Fix:** Move the imports inside the StreamingToolBlock module to module level once the circular chain is broken (stall_level extraction was step 1), or cache the bindings on `self._streaming_microcopy_fns` after first call.

### [MED] [TB-22] `_flush_pending` retries up to 32 ticks for body log mount; logs `_log.exception` with no exception in flight
**File:** `tool_blocks/_streaming.py:810-826`.
**Problem:** When `body.query_one(CopyableRichLog)` raises `NoMatches` after `_FLUSH_MAX_RETRIES=32` ticks, the code calls `logger.exception("body log never appeared after %d retries; …", …)`. `_log.exception` records "no exception in flight" with `exc_info=None` to logs — the file/line of the inner exception is lost. The NoMatches was raised inside the `try` block above and caught, so by the time exec reaches the log call there is no active exception. Should be `logger.error(...)` (the retries already documented the path) or capture the exc_info inside the except.
**Fix:** Change to `logger.error("body log never appeared after %d retries; marking block broken", self._flush_retry)` — drop `.exception`.

### [LOW] [TB-23] `is_stalled_zero_byte` uses `MOTION_FREEZE_THRESHOLD_S` but documents H-3 1.5 s in comments inconsistently
**File:** `tool_blocks/_streaming.py:1060-1068`.
**Concept clause:** Two thresholds — motion freeze 1.5 s, microcopy escalation 5 s.
**Problem:** Property gates on `MOTION_FREEZE_THRESHOLD_S` (1.5 s) per the comment "H-3: 1.5s per concept §455", but the property is used by `app.is_talking_while_dead` for the "turn warning banner" perception affordance (v3.6 changelog 2026-05-12). That logic implicitly assumes the property toggles ~1.5 s into a stall — but a block that never receives a chunk for 1.5 s is barely stalled by the §455 budget (the budget is the *first*-chunk one, 120 ms). For a fresh block whose `_last_line_time` is set to `_stream_started_at` in `on_mount`, the property goes True at start_time + 1.5 s regardless of any chunk arrival timing. That seems to be intent (zero-byte ≥ 1.5 s means definitely stalled), but does *not* match concept §"Stall is motion-only, not a PHASE node" which says motion freeze is at 1.5 s. Document or rename.
**Fix:** Rename the property to `is_motion_frozen_zero_byte` and add a one-line comment citing concept §455 vs §"Stall microcopy escalation".

---

## H. Header / chip drop / focus

### [LOW] [TB-24] ER cell pin chip count = 2 + optional remediation; concept says "exactly two chips at every tier"
**File:** `tool_blocks/_header.py:542-553`.
**Concept clause:** §"ERR override": "Header exactly two chips: error category + outcome (`ERR`); every other chip dropped at every tier (HERO included)."
**Problem:** Implementation appends a third `remediation` chip at line 550-553 when `self._remediation_hint` is non-empty. Concept v3.4 row M1 explicitly says "exactly two chips". The remediation chip is useful UX but the concept does not authorise it. Either the concept needs amending (post-freeze approval required per CLAUDE.md) or the third chip needs to drop to footer-level affordance.
**Fix:** Decide concept- or code-side; route remediation through `_collect_hints` if it should be footer-only.

### [LOW] [TB-25] Drop-order `kind` and `retry` chip-name strings shared with header tail segments
**File:** `tool_panel/layout_resolver.py:_DROP_ORDER_*` (lines 90-129) + `tool_blocks/_header.py:500, 510`.
**Problem:** Drop-order strings are stringly-typed; no validation that every drop-order name maps to a tail-segment name. Renaming a tail segment in `_header.py` (e.g. `"kind"` → `"kind_override"`) silently breaks tier trimming because `_trim_tail_segments` matches by string.
**Fix:** Replace with a `StrEnum` or define a module-level `_TAIL_SEGMENT_NAMES = frozenset({...})` and `assert seg_name in _TAIL_SEGMENT_NAMES` at append sites.

---

## I. Body renderers / sub-area

### [LOW] [TB-26] `BodyRenderer.summary_line` ignores `cls_result` and `density` kwargs
**File:** `body_renderers/base.py:103-117`.
**Problem:** Base implementation accepts `density` and `cls_result` kwargs but uses neither — it returns `f"({rows} rows)"`. Comment says "Subclasses may use density and cls_result; base is intentionally generic." That is fine, but per §"Body truncation contract" the COMPACT tier expects a *renderer-derived* summary that can encode the recognition signal (e.g. diff: "+12 −3", search: "47 hits in 8 files"). Most subclasses override; `EmptyStateRenderer` and `FallbackRenderer` do not — those produce `(0 rows)` and `(N rows)` respectively. The contract `BodyRenderer.summary_line(payload)` from concept §"Per-tier behavior contract" expects each renderer to define a meaningful single-line summary.
**Fix:** Add `summary_line` overrides to `EmptyStateRenderer` ("empty") and `FallbackRenderer` (size-based summary). Either that, or the concept needs an explicit "default summary" sentence.

### [LOW] [TB-27] `_priority_clamp` scores fallback list-comprehension is reversed for non-search renderers
**File:** `body_renderers/base.py:161-169`.
**Problem:** `scores = getattr(self, "_hit_scores", None) or list(range(len(rows) - 1, -1, -1))`. When a non-search renderer accidentally inherits `truncation_bias = "priority"` and has no `_hit_scores`, the fallback assigns score `len-1` to row 0 and score `0` to the last row, meaning rows are kept head-first — equivalent to head-bias. That is probably intentional ("priority defaults to first-N if scores unknown"), but it conflates with the head-bias renderer and produces an `…+N hits` chip whose wording lies — those are not "hits", they're just "rows".
**Fix:** Cosmetic — change the chip wording to `…+{suppressed} rows` when `_hit_scores` is None, or refuse to enter the priority path without scores.

---

## J. Concurrency / threading

### [LOW] [TB-28] `_set_view_state` holds `_state_lock` across `set_axis` watcher fan-out; documented as deadlock-prone but only one lock owner exists
**File:** `services/tools.py:328, 334-355`.
**Concept clause:** §"Concurrency invariants": "`set_axis` (PHASE/KIND/DENSITY publication): Textual event loop only. Workers must marshal via `App.call_from_thread`."
**Problem:** `_set_view_state` acquires `self._state_lock` (line 345) and then calls `set_axis(view, "state", new)` which synchronously fans out to `view._watchers` (services/tools.py:209-213). Each watcher runs while the lock is held. The comment THR2-10 at line 326-327 says "watcher callbacks fired from inside the lock must not trigger further state transitions — doing so causes deadlock." That guarantee is enforced only by `_set_view_state`'s top-level reentry guard (`_set_view_state_local.depth`), but **only that one entrypoint** is protected. A watcher that calls `set_axis` for a *different* axis (e.g. `set_axis(view, "kind", ...)`) bypasses the depth guard, mutates state under the lock, and fires more watchers — still safe because `set_axis` doesn't take the lock. But the lock + sync-watcher pattern is brittle and the concept explicitly requires event-loop-only mutation; holding any lock during render is suspect.
**Fix:** Move the lock acquisition to only protect `_tool_views_by_id` / `_tool_views_by_gen_index` index mutations, not the watcher fan-out. Watchers should run after `_state_lock.release()`.

### [LOW] [TB-29] `_CLASSIFIER_EXECUTOR` is a module-level singleton with no shutdown hook
**File:** `services/tools.py:30-36`.
**Problem:** `concurrent.futures.ThreadPoolExecutor(max_workers=6)` is module-level and never `.shutdown()`. In production this is fine (process lifetime matches executor); in tests this leaks threads across runs. The `_pool_starvation_count` is also a module-level mutable counter.
**Fix:** Register an `atexit.register(_CLASSIFIER_EXECUTOR.shutdown, wait=False)` and reset the counter to 0 in a test fixture.

---

## K. Test coverage / xfail / skip

### [MED] [TB-30] IL-7 hint-clear-before-state-write gate is fully skipped post Spec 38 A1, no replacement gate exists
**File:** `tests/tui/test_invariants.py:832-849`.
**Problem:** Three IL-7 tests `pytest.skip(...)` with reason "streaming_kind_hint axis fully removed; nothing to order". Per CLAUDE.md done-criterion (3): "No skipped or xfail-tagged tests on the owner paths' targeted-test list." `test_invariants.py` is listed for every owner path. Three permanent skips violate the criterion unless the gate is genuinely obsolete *and* deleted.
**Fix:** Delete the IL-7 tests outright if the invariant is truly retired; or add a replacement axis-write-ordering gate. A `pytest.skip` is not equivalent to deletion — it still shows as a skip in the test report which the done-criterion explicitly forbids.

---

## Notable strengths

- **Axis bus is the chokepoint.** `set_axis` + `_set_view_state` is genuinely the single mutation entrypoint for PHASE/KIND/DENSITY/user_kind_override; `_AXIS_FIELDS` strict mode (`HERMES_AXIS_BUS_STRICT=1`) lets reviewers verify drift instantly.
- **Renderer purity is enforced by IL-6 gates** — `tests/tui/test_invariants.py::TestIL6` (`test_renderers_no_view_state_reads`, `test_renderers_no_app_reads`) is green and catches the easy classes of leak.
- **HERO eligibility precedence rule 4 (ineligibility ceiling)** is implemented faithfully at `layout_resolver.py:451-464` with the `HERO_INELIGIBILITY_CEILING=8` threshold.
- **Per-block channel preferred for preemption flash** with `KeyError → hint-bar` fallback (`services/tools.py:1262-1284`) shows correct flash routing under race-with-channel-registration.
- **Stall escalation is single-source-of-truth** in `stall_level.py` (extracted to break the circular import) and consumed via `_stall_level_for` + `MotionState`; documented two-tier (motion 1.5 s, microcopy 5/30/90 s) matches concept §"Two thresholds exist by design".
- **`_recompute_group_state` ERR-sticky latching** via `if current_state in _TERMINAL_GROUP_STATES: return current_state` (tool_group.py:166-167) correctly implements concept §"ERR is sticky once latched".

---

Total findings: 30 (1 HIGH-convergence-gate + 1 HIGH-drift + 13 MED + 15 LOW).
The HIGH items (TB-1, TB-2) block convergence criterion (1) and the error-loud redundant-signal contract respectively. Address before re-starting the 14-day stable clock.
