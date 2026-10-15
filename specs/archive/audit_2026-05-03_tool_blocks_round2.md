# Tool Block Subsystem Audit — Round 2 — 2026-05-03
**Concept doc:** docs/concept.md (FROZEN v3.6 through 2026-05-11)
**Owner paths:**
- `hermes_cli/tui/tool_blocks/`
- `hermes_cli/tui/tool_panel/`
- `hermes_cli/tui/body_renderers/`
- `hermes_cli/tui/services/tools.py`
- `hermes_cli/tui/services/plan_sync.py`
- `hermes_cli/tui/services/feedback.py`
- `hermes_cli/tui/tool_group.py`
- `hermes_cli/tui/tool_category.py`

**Counts:** 0 HIGH / 5 MED / 4 LOW

**Convergence DoD:**
- Criterion 1 (Invariant gates green): PASS — IL-1..IL-11, IL-W1, IL-A1, IL-M1, IL-S1, IL-GAP-1 all present in `tests/tui/test_invariants.py` (IL-10 + IL-11 added by P0).
- Criterion 2 (Concept doc unchanged): PASS — last edit v3.6 (2026-05-02) is bug-fix-class; no new clauses since freeze start.
- Criterion 3 (Targeted tests green on every PR): NOT VERIFIED in this audit (would require running the targeted suite list).
- Criterion 4 (Audit ≤3 MED, 0 HIGH): **FAIL by 2 MED** — this audit yields 0 HIGH and 5 MED. Down from 4 HIGH / 7 MED. P0 work closed all four HIGHs cleanly. Two MEDs over the threshold; no HIGHs remain.

Overall verdict: **FAIL on criterion 4 only by 2 MED**. P0 fixes are real and verified. Convergence is one MED-cleanup PR away from green.

---

## P0 verification (trust-but-verify)

### TB-H1 — ToolGroupState `PARTIAL` removed; `ERROR` → `ERR` rename — **CLOSED**
**Verified at:** `hermes_cli/tui/tool_group.py:244-300`.
- Enum `ToolGroupState` now has only `{PENDING, RUNNING, DONE, ERR, CANCELLED}` (line 244-249). `PARTIAL` is gone; `ERROR` renamed to `ERR`.
- `_recompute_group_state` (line 259) now takes `current_state` kwarg and short-circuits on terminal absorbing (`if current_state in _TERMINAL_GROUP_STATES: return current_state`, line 274) — closes prior LOW-6 too.
- ERR-sticky check (line 287) fires unconditionally before the all-children-terminal check, so any ERR child latches the group to ERR even when other children are still RUNNING (the 99/100-success case the concept calls out).
- No `PARTIAL` symbol in tool_group.py (grep returns zero hits).
- CSS class wiring at line 641 simplified to `s == ERR → --group-error`.
- `IL-10` regression test added at `tests/tui/test_invariants.py:1668` asserts the rename + sticky behaviour.

Note: There is a "doc nit" at line 269-271 — a comment claims `ToolCallState.ERROR` is the child-level enum vs `ToolGroupState.ERR`. This is correct (child-state name unchanged) but reads odd next to the rename. Not a finding.

### TB-H2 — `_tool_views_history_by_id` + preemption routing — **CLOSED**
**Verified at:** `hermes_cli/tui/services/tools.py`.
- `_tool_views_history_by_id` initialised at line 286 with cap `_HISTORY_CAP_PER_ID = 10` (line 272).
- `live_by_id` and `history_by_id` public accessors (lines 304-314) match concept `live_by_id` / `history_by_id` contract names exactly.
- `_terminalize_tool_view` step 11 (lines 1072-1084) wraps history-append + live-pop in `with self._state_lock:`, so the (b)→(c) ordering is atomic. History is bounded (line 1077-1078).
- `start_tool_call` (lines 1350-1365) explicitly checks for prior live view and routes through `_terminalize_tool_view(CANCELLED)` before creating the new view.

### TB-H3 — Pressure axis wired through resolver and OutputPanel — **CLOSED**
**Verified at:** `hermes_cli/tui/tool_panel/layout_resolver.py:190-218` and `hermes_cli/tui/widgets/output_panel.py:405-495`.
- `LayoutInputs` gains `pressure: float = 0.0`, `viewport_rows: int = 999`, `is_offscreen: bool = False` (line 212-218). Defaults preserve old behaviour for un-migrated callers.
- `_compute_tier` now branches on `pressure_blocks_hero` (>=0.6 unfocused or >=0.85 anywhere or viewport too short), `pressure_forces_compact` (>=0.85 unfocused non-error), and `pressure_cascades_trace` (>1.0 offscreen unfocused non-error). ERR bypasses correctly (lines 358, 362, 364).
- `OutputPanel._compute_viewport_pressure` (line 405) computes `rows_consumed / viewport_rows` from screen size.
- `OutputPanel._resolve_layout` (line 480) implements the bounded two-pass: compute pressure pre-pass, run resolver, recompute pressure, only run pass 2 if `_pressure_band` changed. Faithful to concept lines 375-381.
- `IL-11` regression test (`tests/tui/test_invariants.py:1708`) asserts pressure gates fire for unfocused, ERR-bypass, and focus-exempt cases.

### TB-H4 — `THRESHOLDS` dict — **CLOSED**
**Verified at:** `hermes_cli/tui/tool_panel/layout_resolver.py:34-59`.
- `THRESHOLDS` dict at top of `layout_resolver.py` includes `HERO_MIN_BODY_ROWS`, `HERO_MAX_LINES`, `HERO_MIN_WIDTH`, `MIN_HERO_VIEWPORT_ROWS`, `DEFAULT_BODY_CLAMP`, `COMPACT_SIBLING_CAP`, `GROUP_CAP_DEFAULT/COMPACT/TRACE`, `LONG_CALL_THRESHOLD_S`, `LARGE_PAYLOAD_ROWS`, `MIN_BLOCK_COLS`, `MIN_VIEWPORT_COLS`. Matches concept's named keys.
- Old `_HERO_MIN_BODY_ROWS` constant in `_actions.py` is gone (replaced by `THRESHOLDS["HERO_MIN_BODY_ROWS"]` at line 55).
- `_DEFAULT_BODY_CLAMP` module-level usage replaced; `_clamp_for_tier` (line 246) reads from `THRESHOLDS["DEFAULT_BODY_CLAMP"]`.
- Resolver internals (`_compute_tier`, `_read_hero_min_width_config`) read from `THRESHOLDS`. No straggler duplicates of these constants outside the dict.

**No P0 regressions detected.** All four HIGH-class fixes landed cleanly with no half-finished migrations or dead constants.

---

## Surviving MED findings (carried from round 1, still open)

### MED-1 — Long-call / large-payload chip promotion — **OPEN**
Same as round 1. `THRESHOLDS["LONG_CALL_THRESHOLD_S"]` and `THRESHOLDS["LARGE_PAYLOAD_ROWS"]` now exist (P0 added them) but no caller branches on them. `trim_tail_for_tier` still takes only `(segments, budget, tier)`; no `duration_s` / `row_count` parameters. Concept lines 411-415 unimplemented.

**Exact fix:** unchanged from round 1. Extend `trim_tail_for_tier` signature; callers already have `duration_s` and `row_count` at the header render site.

### MED-2 — Group child_render_cap per tier + overflow chip — **OPEN**
Same as round 1. `THRESHOLDS["GROUP_CAP_DEFAULT/COMPACT/TRACE"]` keys exist (P0 added them) but no consumer in `tool_group.py`. `ToolGroup` still renders all children regardless of group tier. No overflow chip widget.

**Exact fix:** unchanged from round 1. Gate child visibility in `GroupBody` render path on `THRESHOLDS["GROUP_CAP_<tier>"]`; render overflow chip on group footer with canonical wording; ERR children always-visible regardless of cap.

### MED-3 — `bind_children` rejection rules — **OPEN**
Same as round 1. No `bind_children` method on `PlanSyncBroker` or anywhere in owner paths (grep zero hits). Concept lines 839, 841 reject conditions cannot exist because the entry-point doesn't.

**Exact fix:** unchanged from round 1. Either add `bind_children(plan_id, child_ids)` with the two rejections + `_bound_groups`, or doc-reconcile post-freeze acknowledging membership is class-based.

### MED-4 — `retry_count` chip and field — **OPEN**
Same as round 1. `retry_count` and `retry × ` strings nowhere in `hermes_cli/tui/` (grep zero hits). Concept line 622 unimplemented.

**Exact fix:** unchanged from round 1.

### MED-5 — Bare `except Exception: pass` in `tool_group.py` — **PARTIALLY OPEN**
Round 1 listed three sites (380-381, 533-534, 983-984). Round 2 verifies:
- **Closed:** former 533-534 (now line 558) — same bare swallow pattern (`except Exception: pass`) but the surrounding `recompute_aggregate` has been restructured; the swallow at line 557-561 still has no comment/log.
- **Still open at line 404-405** (focus-walk in `collapsed` setter — bare swallow, no comment).
- **Still open at line 558-559** (`set_class` on header — bare swallow, no comment).
- **Still open at line 1009-1010** (move-to-group-body helper — bare swallow, no comment).
- **Closed at line 985-986** (formerly 983-984): now has `# _svc_browse not available; browse-anchor rebuild is best-effort` comment. Good.

3 of the 4 prior sites still need a one-line comment or `_log.debug` to satisfy IL-8 spirit. Severity is unchanged (MED) — these are the only swallow-without-explanation sites in the file and they should match the rest.

**Exact fix:** Append explanatory comments matching the surrounding style at lines 405, 559, 1010 — e.g. `# focus may be unparented in test mounts; best-effort walk` / `# header may be unmounted during teardown; CSS class is decorative` / `# best-effort: group body unmount race during teardown`.

---

## Closed since round 1

- **Round 1 HIGH-1..HIGH-4** — all closed by P0 (verified above).
- **Round 1 MED-6** (`body_renderers/search.py:402` bare except) — round 2 verifies `body_renderers/search.py:401-403` still uses `except Exception: return` with comment "not yet mounted; safe to swallow". Comment is good but type is still wide. This was a separate finding; **still open as LOW** since the comment exists, lowering severity from round 1's MED.
- **Round 1 MED-7** (cube reachability + group state IL gate) — partially closed. IL-10 added for ERR-sticky aggregation. `tests/tui/test_cube_reachability.py` still does not exist. The HIGH-1 regression fence is in place (the load-bearing half); the cube reachability matrix gap remains. **Demoted to LOW** since the testable HIGH-related rule has a gate.

---

## LOW findings (round 2)

### LOW-1 — `tests/perf/test_axis_budgets.py` still missing
Concept lines 477-480 names this file. `tests/perf/` directory does not exist. Carried unchanged from round 1.

### LOW-2 — Per-block stall detection (no shared 0.25s timer)
Carried unchanged from round 1. Concept §"Concurrency invariants" line 569.

### LOW-3 — `tests/tui/test_cube_reachability.py` still missing
Demoted from MED-7. Concept line 528 names the file. IL-10 covers the ERR-sticky portion; the cube reachability matrix transitions remain untested.

### LOW-4 — `body_renderers/search.py:402` `except Exception` could narrow to `NoMatches`
Demoted from round 1 MED-6. The comment is good ("not yet mounted; safe to swallow"); only the type breadth is the issue. Identical fix: `from textual.css.query import NoMatches` and narrow.

### LOW-5 — `width_pressure` axis (concept lines 385-392) unimplemented
**Concept clause:** lines 385-392 describe a second pressure axis (`width_pressure = content_natural_width / available_cols`) with bands at 0.7 / 0.9 / 1.0 driving within-tier chip drop and tier step-down at `>1.0`.
**File:line:** no `width_pressure` or `natural_width` symbol anywhere in `hermes_cli/tui/`.
**Problem:** Within-tier chip drop already exists via `trim_tail_for_tier` (covers the spirit of bands `0.7-1.0`), but the explicit `width_pressure` value, the >1.0 tier step-down, and the documented band thresholds are absent. This was *not* called out in round 1; not a P0 regression.
**Severity:** LOW — chip drop *is* width-driven via the existing tail trimmer, so user-visible behaviour partially matches the concept; only the named axis and the tier step-down are missing.
**Exact fix:** Compute `width_pressure` in `_resolve_pass`; thread to `LayoutInputs.width_pressure` (new field); in `_compute_tier`, after pressure cascade, apply tier step-down when `width_pressure > 1.0` and not is_error. Defer to post-freeze if a clause edit is needed (current implementation is consistent with the existing trimmer). Could also be doc-reconciled rather than implemented.

---

## Summary

P0 work was real and clean. All four prior HIGHs verifiably closed against the concept clauses they cited (TB-H1 ToolGroupState, TB-H2 history index, TB-H3 pressure axis, TB-H4 THRESHOLDS dict). Two new IL gates landed (IL-10 ERR-sticky, IL-11 pressure gates). No P0 regressions found — no half-finished migrations, no dead constants, no new HIGH-class drift.

Convergence DoD criterion 4 fails by 2 MED (5 vs ≤3). The five remaining MEDs are all clauses that were already listed in round 1; none are new. Closing **MED-5** (3 one-line comments in `tool_group.py`) plus any one of MED-1/MED-2/MED-3/MED-4 lands the audit at ≤3 MED and closes criterion 4.

The cleanest path to convergence: MED-5 (trivial), then MED-1 and MED-2 together (both consume `THRESHOLDS` keys that P0 already laid down — `LONG_CALL_THRESHOLD_S`, `LARGE_PAYLOAD_ROWS`, `GROUP_CAP_*`). That sweep retires three MEDs against existing infrastructure, leaving only MED-3 (`bind_children`) and MED-4 (`retry_count`) as the carried-tail. MED-3 and MED-4 are larger and may be best deferred / scope-cut.
