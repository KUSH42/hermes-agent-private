# Tool Block Subsystem Audit — 2026-05-16

**Reviewer:** fresh (no prior audit context)
**Concept doc:** `docs/concept.md` v3.6.1 (freeze lifted 2026-05-11; today 2026-05-16)
**Scope:** `tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/{tools,plan_sync,feedback}.py`, `body_renderers/__init__.py` (renderer registry — no separate `renderer_registry.py` file exists)

Concept anchor lines cited inline with section names.

---

## HIGH

### H-1 — PlanSyncBroker does not implement the concept's `ToolGroupState` contract
**Severity:** HIGH (contract gap)
**File:** `hermes_cli/tui/services/plan_sync.py:1-46`
**Problem:** Concept §"ToolGroup / PlanSyncBroker — the multi-block primitive" defines `PlanSyncBroker` as the cube↔cube broker that aggregates child PHASE values into a `ToolGroupState` (PENDING/RUNNING/DONE/ERR/CANCELLED), enforces ERR-sticky latching, debounces 30ms with a ≤5ms/100-children aggregation budget, rejects empty/nested `bind_children`, and owns the 50ms repaint budget for fan-out. The production `PlanSyncBroker` is a 45-line class that mirrors a single view's state into the `PlannedCall` row of the *plan panel*; it has no `bind_children`, no `ToolGroupState`, no debounce, no aggregation, no rejection of nesting, and no overflow tick. The actual group rollup lives in `tool_group.py::_recompute_group_state` (called synchronously from `ToolGroup.recompute_aggregate` per child) — there is no broker between them. The concept clause is stranded.
**Fix:** Either (a) update concept §ToolGroup/PlanSyncBroker to name `tool_group.ToolGroup` as the broker surface, document the synchronous (not debounced) tick, and explicitly remove the 30ms-debounce / ≤5ms aggregation budget rows; or (b) extract group rollup from `tool_group.py` into `services/plan_sync.py::PlanSyncBroker.tick(...)` with a debounced scheduler, `bind_children(p, children)`, empty/nested rejection, and a `ToolGroupState` enum import (already in `tool_group.py:138`). Option (a) is cheaper; option (b) is what the concept literally says.

### H-2 — Concept's COMPLETING phase is never entered by production code
**Severity:** HIGH (contract break)
**File:** `hermes_cli/tui/services/tools.py:1064` (`complete_tool_call`), `services/tools.py:1086` (`_terminalize_tool_view`)
**Problem:** Concept §"PHASE transition model" line 777, §"Worked example: happy path" event 5, and §"Cube reachability" all require `STREAMING → COMPLETING → {DONE, ERR, CANCEL}` and gate the classifier on COMPLETING entry. Production `complete_tool_call` computes `terminal_state = DONE | ERROR` and calls `_set_view_state(view, terminal_state)` directly — there is no intermediate `set_axis(view, "state", COMPLETING)`. The classifier (in `tool_panel/_completion.py`) runs at completion via `_set_axis(view, "kind", result)` but never triggers a PHASE transition through COMPLETING. PHASE→KIND coupling (concept §Coupling table line 492: "trigger only, not state read; KIND resolves once per block, gated by PHASE entering COMPLETING") is therefore unenforced by the actual axis.
**Fix:** Either remove COMPLETING from `ToolCallState` and rewrite the concept section to say "DONE/ERROR is gated; classifier runs inline at terminalization," or insert a `self._set_view_state(view, ToolCallState.COMPLETING)` before classifier dispatch in `complete_tool_call` and update the broker/UI to recognise it (today the `match new:` block in `plan_sync.py:35` has no case for COMPLETING — it would fall into the `pass` branch, which is correct, but `_TERMINAL_STATES` would have to stay frozen at {DONE, ERROR, CANCELLED, REMOVED}).

### H-3 — Stall threshold doc/code drift
**Severity:** HIGH (perception-budget violation)
**File:** `hermes_cli/tui/stall_level.py:10` (`STALL_SOFT_THRESHOLD_S = 5.0`), used at `tool_blocks/_streaming.py:1060` to decide stall-frozen pulse cadence
**Problem:** Concept §"Stall is motion-only" line 199 and §"Perception budgets" line 455 commit to "no chunks for ≥1.5s → motion-channel switches the pulse from active to frozen". The code has TWO thresholds: `MOTION_FREEZE_THRESHOLD_S = 1.5` (matches concept, used by `compute_motion_state`) and `STALL_SOFT_THRESHOLD_S = 5.0` (does not match concept, used by `_stall_level_for` and the actual stall-frozen gate in `_streaming.py:1060`). The user-visible "stalled?" pulse therefore fires at 5s, not 1.5s — a 3.5s regression versus the documented budget.
**Fix:** Either bring `_streaming.py:1060`'s pulse-freeze gate to `MOTION_FREEZE_THRESHOLD_S` (1.5s) and reserve `STALL_SOFT_THRESHOLD_S` for the microcopy escalation chip only, or update concept §perception-budgets to document the two-tier escalation (1.5s motion freeze + 5s/30s/90s microcopy chips) and add a row for each.

---

## MED

### M-1 — `streaming_kind_hint` axis name retained in `_AXIS_FIELDS` after removal
**Severity:** MED (dead-code at hot path; axis-bus contract surface)
**File:** `hermes_cli/tui/services/tools.py:98`
**Problem:** Spec 38 §A1 removed `streaming_kind_hint` from production (concept §SLR-3 / §Note on streaming KIND hint still documents it, lines 492–497). The string is still listed in `_AXIS_FIELDS` (the strict-mode guard for `set_axis`). With `HERMES_AXIS_BUS_STRICT=1`, this leaves a permitted axis name that no production code writes — confusing and a footgun if a future PR re-adds the field bypassing `set_axis`.
**Fix:** Remove `"streaming_kind_hint"` from `_AXIS_FIELDS` and drop the SLR-3 row from concept §Coupling table + §Redundant-signal table, since the feature is gone.

### M-2 — `ToolCallState` extends concept's PHASE enum with `PENDING` and `REMOVED`
**Severity:** MED (axis-vocabulary drift)
**File:** `hermes_cli/tui/services/tools.py:71-89`
**Problem:** Concept §"The frame at a glance" line 73 lists PHASE values as `GENERATED → STARTED → STREAMING → COMPLETING → {DONE, ERR, CANCEL}`. Production code adds `PENDING` (alloc-only) and `REMOVED` (preemption-archive sentinel) to the enum and puts both in `_TERMINAL_STATES`. Concept §Cube reachability (lines 510–528) does not mention either. Watchers and `_set_view_state` accept them silently; the concept's reachability matrix cannot describe a `(REMOVED, *, *)` cell.
**Fix:** Add a §Cube reachability row for `PENDING` (alloc-only; KIND unresolved; tier irrelevant) and `REMOVED` (post-preemption archive; subscribers receive no further events). Or, if these states are purely internal bookkeeping never published to subscribers, gate them out of `set_axis` and document them as "service-internal, not on the axis bus."

### M-3 — KIND vocabulary extends concept's set with browser_* kinds
**Severity:** MED (axis-vocabulary drift)
**File:** `hermes_cli/tui/body_renderers/__init__.py:74-76`, `body_renderers/browser_*.py`
**Problem:** Concept §"The frame at a glance" line 73 KIND values: `shell, code, json, diff, table, log, search, empty, binary, text`. Registry adds `BrowserNavigateRenderer`, `BrowserSnapshotRenderer`, `BrowserConsoleRenderer` — three new kinds with their own can_render. They render different content shapes than json/log and have a dedicated row priority (placed before `JsonRenderer` per the comment on line 102). The concept's redundant-signal table has no row for them.
**Fix:** Either fold these into existing KIND values (e.g. surface as `log`/`json` with a tool_name predicate inside the renderer's can_render so KIND vocabulary stays closed), or add `browser_navigate`, `browser_snapshot`, `browser_console` to the KIND vocabulary in §"The frame at a glance" and add corresponding rows in §Redundant-signal + §Body truncation contract. Current code chooses the second pattern but the concept does not.

### M-4 — Error category enum has 3 categories not in concept
**Severity:** MED (closed-vocabulary drift)
**File:** `hermes_cli/tui/services/error_taxonomy.py:8-18`
**Problem:** Concept §"Error category taxonomy" line 871 names `ENOENT`, `EACCES`, `ENETUNREACH`, `signal`, `usage`, `runtime`, `unknown`/`error`. Production enum adds `ENOTDIR`, `EINVAL`, and `TIMEOUT`. The clause says "Adding a category = appending to the regex/exit-class table + listing the recovery hints" — but the concept enumeration was not updated. Closed-vocabulary contract is violated.
**Fix:** Update concept §"Error category taxonomy" to list all 10 categories and their recovery-hint sets (concept doc edit is a bug-fix-class edit per freeze policy — freeze has lifted anyway).

### M-5 — Race-loser feedback (FC-2) not fired on preemption
**Severity:** MED (motion-channel contract gap)
**File:** `hermes_cli/tui/services/tools.py:934-944` (preemption path in `start_tool_call`)
**Problem:** Concept §"Preemption — a stale STREAMING block superseded" step 2 explicitly requires: "Race-loser feedback fires before the new block enters STARTED (FC-2)." Production preemption calls `_terminalize_tool_view(..., terminal_state=REMOVED, mark_plan=False, remove_visual=False, ...)` and then constructs a new view — no `feedback.flash(...)` call appears anywhere in this path. Grep across the entire `services/`, `tool_blocks/`, `tool_panel/` produces no caller that flashes on race-loser. Motion channel commitment is silently dropped.
**Fix:** Add a single `self.app.feedback.flash(channel=f"tool-header::{tool_call_id}", message="preempted", tone="preempt", priority=feedback.WARN)` call inside the preemption branch in `start_tool_call`, between the `_terminalize_tool_view(...)` call and the new view construction. Verify the existing per-block `tool-header::{id}` channel is registered before the call; if not, fall back to the app-level `hint-bar` channel.

### M-6 — No-op flash on `t`/`D` key contract not implemented
**Severity:** MED (key contract drift)
**File:** `hermes_cli/tui/tool_panel/_actions.py:935-936` (`_do_density_step` early return without flash), `tool_panel/_actions.py:1011-1015` (`action_cycle_kind` — no eligibility filter, no no-op flash)
**Problem:** Concept §"Block-level key contract" rows for `t` and `D` explicitly require: "flashes on no-op" (line 617, 619). Production `_do_density_step` returns silently when `new_tier == current` (line 935-936); `action_cycle_kind` cycles unconditionally without filtering ineligible kinds and without flashing when the eligibility set has only one entry. Users get no feedback when the key is rejected, exactly the case the contract names.
**Fix:** In `_do_density_step`, when `new_tier == current` call `self.app.feedback.flash("hint-bar", "density: no legal step", tone="info", priority=NORMAL, key=HINT_KEY_DENSITY_CHANGE)` before the early return. In `action_cycle_kind`, compute eligible kinds via the `BodyRenderer.accepts(...)` walk per concept §"Block-level key contract" `t` row; if `len(eligible) <= 1`, fire a no-op flash with `key=HINT_KEY_DENSITY_TOGGLE` or a new `HINT_KEY_KIND_NOOP`.

### M-7 — `retry_count` field is missing from `ToolCallViewState`
**Severity:** MED (concept clause M6 unimplemented)
**File:** `hermes_cli/tui/services/tools.py:102-141`
**Problem:** Concept §"Block-level key contract" `r` row (line 622) and v3.4 changelog M6 require a `retry_count` field on view-state with a `retry × N` chip and the rule that preemption-CANCELs do *not* increment. No such field exists on `ToolCallViewState`. No `retry × N` chip rendered. The clause is text without code.
**Fix:** Add `retry_count: int = 0` to `ToolCallViewState`, increment only inside `action_retry` (user-initiated; not in `_terminalize_tool_view`), and add a chip in `tool_blocks/_header.py::_render_v4` that renders `retry × {retry_count}` when `retry_count > 0`.

### M-8 — Group overflow chip / child_render_cap unimplemented
**Severity:** MED (concept clause unimplemented)
**File:** `hermes_cli/tui/tool_group.py` (no cap logic), `tool_panel/layout_resolver.py:45,48-50` (constants present but unused for group caps)
**Problem:** Concept §"Group overflow rule" line 848-857 specifies per-tier `child_render_cap` (HERO unbounded, DEFAULT 12, COMPACT 4, TRACE 0) with an overflow chip `…+N more children · N_err errors · N_running running`. ERR children promoted past the cap. Pressing Enter on the chip expands the group to HERO. The constants `GROUP_CAP_DEFAULT=12`, `GROUP_CAP_COMPACT=4`, `GROUP_CAP_TRACE=0` exist in `layout_resolver.py:48-50` but no caller consumes them — grep for `GROUP_CAP_DEFAULT` returns only the definition. `ToolGroup.recompute_aggregate` mounts every child. The overflow chip glyph + Enter expansion handler do not exist.
**Fix:** In `ToolGroup.compose` (or `GroupBody.mount`), read `parent_tier` from `_view_state.density` (or the resolver) and slice `children[:GROUP_CAP_{TIER}]` before mounting; promote ERR children to a separate slice that's always mounted; append a focusable `Static` overflow chip widget at the end with key handling `Enter → group.expand_to_hero()`. Add an `IL-` gate that asserts caps are applied per tier.

### M-9 — Skeleton concept-text uses `· · ·` but constant matches; gutter glyph drift
**Severity:** MED (glyph channel adherence)
**File:** `hermes_cli/tui/tool_blocks/_streaming.py:112`
**Problem:** Concept §"Pre-first-chunk skeleton" line 193 and §"Perception budgets" row "Pre-first-chunk placeholder visible" specify "kind icon + dim `· · ·` ellipsis + motion-channel pulse". Code uses `_SKELETON_GLYPH = "· · ·"` — matches. However the concept Appendix DSR-3 glyph table (line 999-1012) does not include `· · ·` as a named affordance; only `· U+00B7 GLYPH_BULLET meta separator`. The DSR gate (IL-glyph-1) appears tolerant via `il-glyph-exempt` markers, but the skeleton glyph is a stray literal not in `constants.py` or `_grammar.py` and has no exemption tag on the line that defines it.
**Fix:** Either add a `GLYPH_SKELETON = "· · ·"` constant in `constants.py` and import it in `_streaming.py`, or add an explicit `# il-glyph-exempt: skeleton ellipsis affordance, concept §SK-1` comment on the line.

### M-10 — HERO_MAX_LINES=8 contradicts concept's "HERO has no kind-defaulted clamp"
**Severity:** MED (resolver contract drift)
**File:** `hermes_cli/tui/tool_panel/layout_resolver.py:37`
**Problem:** Concept §"HERO body height contract" line 128: "HERO ignores DEFAULT's ~12-row limit"; HERO is bounded only by `viewport_rows − chrome_rows`. Production has `HERO_MAX_LINES: 8` (a *kind-defaulted* cap below DEFAULT's clamp), used as a HERO ineligibility ceiling. The semantics differ — the code treats >8 rows as "too tall for HERO" rather than "HERO is sized to viewport". This caps HERO promotion in a way the concept rejects.
**Fix:** Decide: if `HERO_MAX_LINES` is meant as the "HERO ineligibility ceiling" (block too tall is auto-DEFAULT), document it explicitly in concept §HERO eligibility precedence as a 4th rule between threshold and tie-break. Otherwise delete the constant and the resolver gate that uses it.

---

## LOW

### L-1 — `PlanSyncBroker` docstring claims it owns `mark_plan_*` idempotency but the guards are on the service, not the broker
**Severity:** LOW (doc drift)
**File:** `hermes_cli/tui/services/plan_sync.py:20`
**Problem:** Docstring says "Idempotency is enforced by each `mark_plan_*` guard (PENDING/RUNNING checks)." The guards live in `services/tools.py:720-748`, not in the broker. Minor confusion for readers reaching for the broker.
**Fix:** Reword to "Idempotency is enforced by each `mark_plan_*` method on `ToolRenderingService`."

### L-2 — `pick_renderer` docstring example mentions `RawTextRenderer` but no such class exists
**Severity:** LOW (concept-doc cosmetic)
**File:** `docs/concept.md:602-606`, §Failure modes
**Problem:** Concept §"Failure modes" line 602/604 references `RawTextRenderer`; v3.6 changelog TBC-2/TBC-3 (line 1036) says "the symbol `RawTextRenderer` refers to the existing `FallbackRenderer` class". The footnote is correct, but the body of §Failure modes still uses `RawTextRenderer` literally. New readers grep, find nothing, and have to reach the changelog.
**Fix:** Replace `RawTextRenderer` with `FallbackRenderer` throughout §Failure modes, §Confidence threshold, and the renderer dispatch contract. Drop the changelog footnote (or replace with a brief note that the old name was an alias removed for clarity).

### L-3 — `_STREAMING_TIER_RENDERERS` listed twice in `body_renderers/__init__.py`
**Severity:** LOW (DRY)
**File:** `hermes_cli/tui/body_renderers/__init__.py:113-127` (REGISTRY) and `:141-150` (`_STREAMING_TIER_RENDERERS`)
**Problem:** The 8 streaming-tier renderer classes are spelled out in two literal tuples a few lines apart. Adding a 9th means editing both; missing one silently breaks the O(1) lookup. The duplication is not load-bearing — the streaming subset is contiguous in REGISTRY.
**Fix:** Define `_STREAMING_TIER_RENDERERS` first as the canonical tuple, then build REGISTRY with `*_PHASE_C, *_STREAMING_TIER_RENDERERS`.

### L-4 — IL invariant gate map vs CLAUDE.md mention
**Severity:** LOW (test-surface inventory)
**File:** `tests/tui/test_invariants.py`
**Problem:** CLAUDE.md project rules list `IL-1..IL-13, ILFooter-1, ILChip-1, ILMSG-1, ILLP-1/2, ILRZ-1, ILEX-1, ILTOK-1` as the gate set. test_invariants.py contains all of those, plus IL-W1, IL-A1, IL-M1, IL-S1, IL-WRAP-1, IL-EX-2, IL-BR1/BR2, IL-EMO1, IL-TBF1/TBF2, IL-WARN1, IL-MSG-2 (line 2839, 2875, 2973, 3075, 3138, 3164, 3243). Gates beyond the CLAUDE.md list exist and pass — but they aren't enumerated in the "done-criteria" rule on line 49 of CLAUDE.md. Either CLAUDE.md is stale, or these are out-of-scope for tool block convergence.
**Fix:** Update CLAUDE.md tool block done-definition to say "gate list per `test_invariants.py`, not enumerated here" (one-line) — the file is the source of truth and is growing.

### L-5 — Plan sync match-statement falls through for COMPLETING without comment
**Severity:** LOW (cosmetic, but related to H-2)
**File:** `hermes_cli/tui/services/plan_sync.py:35-45`
**Problem:** `match new:` with no `case ToolCallState.COMPLETING` arm relies on the `case _: pass` fallthrough comment "GENERATED, COMPLETING, REMOVED: no plan update". If H-2 is fixed (COMPLETING actually fires), the broker silently dispatches no plan transition. Future readers will not notice.
**Fix:** Hoist COMPLETING into its own case with explicit pass-comment, so the next person who adds a "RUNNING-style" badge for COMPLETING does not need to re-read the concept.

---

## CONCEPT-DOC-DRIFT

These items belong in the concept's changelog (post-freeze) or as bug-fix edits:

- **CDD-1.** §SLR-3 "Streaming KIND hint" (lines 492-497, 1052) — Spec 38 §A1 removed the entire feature from production. Concept still documents it. (Pairs with M-1.)
- **CDD-2.** §PHASE values list (line 73) — does not include `PENDING` or `REMOVED`. (Pairs with M-2.)
- **CDD-3.** §KIND vocabulary (line 73) — missing `browser_navigate`, `browser_snapshot`, `browser_console`. (Pairs with M-3.)
- **CDD-4.** §Error category taxonomy (line 871) — missing `ENOTDIR`, `EINVAL`, `TIMEOUT`. (Pairs with M-4.)
- **CDD-5.** §Failure modes — `RawTextRenderer` should be `FallbackRenderer` after the v3.6 TBC-2/TBC-3 rename. (Pairs with L-2.)
- **CDD-6.** §"ToolGroup / PlanSyncBroker" — class named in concept is a 45-line plan-row mirror, not the rollup broker described. Either rename the concept surface (`tool_group.ToolGroup` is the de-facto broker today) or rebuild `PlanSyncBroker`. (Pairs with H-1.)
- **CDD-7.** §"Perception budgets" stall row (line 455) — concept says 1.5s, code splits into 1.5s motion freeze + 5/30/90s microcopy escalation. Add the two-tier table or align code to 1.5s. (Pairs with H-3.)
- **CDD-8.** §"Group overflow rule" (lines 848-857) — clause is unimplemented; either delete or fund implementation. (Pairs with M-8.)
- **CDD-9.** §"Preemption — a stale STREAMING block superseded" step 2 (FC-2) — race-loser flash not wired. (Pairs with M-5.)
- **CDD-10.** §"HERO body height contract" line 128 vs `HERO_MAX_LINES=8` — concept rejects kind-default clamps for HERO; code applies an 8-row ceiling. (Pairs with M-10.)
- **CDD-11.** §"Block-level key contract" `t` and `D` rows (lines 617, 619) — "flashes on no-op" unimplemented. (Pairs with M-6.)
- **CDD-12.** §"Block-level key contract" `r` row (line 622) + v3.4 changelog M6 — `retry_count` field not present on `ToolCallViewState`. (Pairs with M-7.)

---

## Totals

| Severity | Count |
|----------|-------|
| HIGH     | 3     |
| MED      | 10    |
| LOW      | 5     |
| CONCEPT-DOC-DRIFT | 12 (overlaps with HIGH/MED above) |

**Verdict:** NEEDS-WORK — convergence criterion (4) ("audit produces ≤3 MED + 0 HIGH") is failed by both legs (3 HIGH, 10 MED); the four-criterion gate cannot close until at least H-1, H-2, H-3 are resolved and MED count drops to ≤3.
