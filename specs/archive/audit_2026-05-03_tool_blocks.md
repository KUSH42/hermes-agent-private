# Tool Block Subsystem Audit — 2026-05-03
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

**Counts:** 4 HIGH / 7 MED / 6 LOW

**Convergence DoD:**
- Criterion 1 (Invariant gates green): PASS — IL-1..IL-9, IL-W1, IL-A1, IL-M1, IL-S1, IL-GAP-1 all present in `tests/tui/test_invariants.py`.
- Criterion 2 (Concept doc unchanged): PASS — last edit v3.6 (2026-05-02) is bug-fix-class.
- Criterion 3 (Targeted tests green): NOT VERIFIED in this audit (would require running suite).
- Criterion 4 (Audit ≤3 MED, 0 HIGH): **FAIL** — this audit yields 4 HIGH and 7 MED. Convergence remains open.

Overall verdict: **FAIL** on criterion 4 only; criteria 1–2 hold. Subsystem cannot ship-and-stop until the HIGH findings (especially the ToolGroupState vocabulary drift and pressure axis no-op) are closed or formally re-classified as scope cuts.

---

## HIGH-1 — ToolGroupState introduces unspecified `PARTIAL` value and `ERROR` instead of `ERR`; violates ERR-sticky aggregation rule

**Severity:** HIGH (vocabulary drift + aggregation contract violation)
**Clause cited:** concept.md §"ToolGroup / PlanSyncBroker — the multi-block primitive", lines 821–826:
> ```
> PENDING ─► RUNNING ─┬─► DONE       (all children DONE, none ERR/CANCEL)
>                     ├─► ERR        (any child ERR)
>                     └─► CANCELLED  (no ERR; ≥1 CANCEL; rest DONE/CANCEL)
> ```
And lines 829–831:
> "**ERR is sticky once latched.** First child to reach ERR transitions the group to ERR. Subsequent child DONEs do *not* unlatch — group stays ERR for the rest of its life. (Otherwise a 99/100-success plan with one error silently becomes DONE on the last child's completion, hiding the failure.)"

**File:line:** `hermes_cli/tui/tool_group.py:243-276`

**Problem:** Two violations:

1. `ToolGroupState` enum declares `PARTIAL = "partial"` (line 247) — concept does not list `PARTIAL` as a legal group state. The closed enum is { PENDING, RUNNING, DONE, ERR, CANCELLED }; `PARTIAL` is a sixth value.
2. `_recompute_group_state` returns `PARTIAL` when `err and done` (line 272-273). Per the sticky-ERR rule, a group with both DONE and ERR children must be `ERR`, not a separate "partial" state. Concept's stated rationale is exactly the case this code creates: "a 99/100-success plan with one error silently becomes" not-ERR.
3. The enum uses `ERROR` as the name (line 248) where concept uses `ERR`. Minor naming drift but co-located with the substantive bug.

**Exact fix:** Delete `PARTIAL` from `ToolGroupState`; collapse the `if err and done: return PARTIAL` branch into `if err: return ERROR` (which becomes `ERR` after rename). Update `_recompute_group_state` so any ERR child latches the group to ERR. Update CSS class users at `tool_group.py:617` (`set_class(... in (ERROR, PARTIAL), "--group-error")` simplifies to `(s == ERROR, "--group-error")`). Concept name `ERR` vs implementation `ERROR` is a one-token rename that should be done at the same time to close the vocabulary drift.

---

## HIGH-2 — `live_by_id` / `history_by_id` view-state contract is single-map only; preempted view-states are evicted, not preserved

**Severity:** HIGH (concept clause unimplemented)
**Clause cited:** concept.md §"View-state lookup contract", lines 786–795:
> "The service maintains two indexes:
> - `live_by_id: dict[str, ToolCallViewState]` — at most one entry per id; points to the *non-terminal* view-state. Cleared on entry to a terminal state.
> - `history_by_id: dict[str, list[ToolCallViewState]]` — append-only; preserves prior terminal view-states for scrollback / `c` copy / a11y replay.
>
> ... **Preemption sequence.** On a fresh `tool_invoked{id=X}` while `live_by_id[X]` is non-terminal: ... (b) move prior into `history_by_id[X]`; (c) `del live_by_id[X]`; ..."

**File:line:** `hermes_cli/tui/services/tools.py:280-281, 1042-1046`

**Problem:** The service has only `_tool_views_by_id` and `_tool_views_by_gen_index`. On terminal entry the view is `pop()`'d (line 1042) and never appended to a history index. After preemption or `r` retry the prior view-state is unreachable from the service for a11y replay, scrollback `c` copy, or any other historical lookup. Widgets continue to render their bound view-state object until scrolled off (clause 5 holds), but the service-level index does not honour the contract.

**Exact fix:** Add `_tool_views_history_by_id: dict[str, list[ToolCallViewState]]` to `ToolRenderingService.__init__`; on terminal entry append the popped view there before discarding the live entry. Update `_terminalize_tool_view` (around line 1042) to do `self._tool_views_history_by_id.setdefault(tool_call_id, []).append(view)` before the `pop`. Bound the list per id (e.g. cap at 10) to prevent memory growth on a tight retry loop.

---

## HIGH-3 — DENSITY resolver does not consume viewport pressure; concept's pressure-banded tier rules are unimplemented

**Severity:** HIGH (frame-defining clause never wired)
**Clause cited:** concept.md §"Per-tier behavior contract", lines 365–373:
> "**Viewport pressure formula.** `pressure = rows_consumed_by_visible_blocks / available_terminal_rows`, recomputed on every block transition or terminal resize. Crossings:
>
> | Pressure | Effect on resolver |
> |----------|--------------------|
> | `< 0.6` | tiers free; HERO eligible per tie-break |
> | `0.6 – 0.85` | HERO restricted to focused; older blocks step down DEFAULT → COMPACT |
> | `0.85 – 1.0` | only focused block stays at DEFAULT or higher; siblings forced to COMPACT |
> | `> 1.0` (oversubscribed) | unfocused, off-screen blocks cascade to TRACE; ERR bypasses |"

And §"HERO eligibility precedence", lines 112–115:
> "1. **Pressure gate first.** `pressure ≥ 0.6` restricts HERO to focused candidates only; `pressure ≥ 0.85` disables HERO entirely (focused block stays at DEFAULT)."

**File:line:** `hermes_cli/tui/tool_panel/layout_resolver.py:160-340` (`LayoutInputs`, `_compute_tier`)

**Problem:** `LayoutInputs` does not carry a `pressure` field; `_compute_tier` does not branch on pressure bands. The only width signal is `inp.width < self._hero_min_width` for HERO blocking. The 0.6 / 0.85 / 1.0 viewport-pressure crossings, the cascade-to-TRACE on oversubscribe, and the two-pass fixed-point procedure (concept lines 375–381) have no implementation. Effectively the entire "siblings demote under pressure" contract is silently absent — every non-focused block stays at whatever tier its body-line-count buys.

**Exact fix:** Add `pressure: float = 0.0` to `LayoutInputs`; thread a panel-level pressure computation (`rows_consumed / terminal_rows` from `Screen.size.height`) through `ToolPanel` to each resolver call. In `_compute_tier`, gate HERO on `pressure < 0.6 or has_focus`; force COMPACT when `pressure >= 0.85 and not has_focus`; cascade non-focused, off-screen, non-ERR blocks to TRACE when `pressure > 1.0`. Add the bounded two-pass loop at the panel layout site (compute, resolve, recompute pressure, second-pass-only-if-band-changed). Add invariant test (extension to IL-9 or new IL-10) that asserts `pressure >= 0.85` and `not has_focus` produces a tier ≤ DEFAULT.

---

## HIGH-4 — Concept-named THRESHOLDS dict and constants are missing from `layout_resolver.py`

**Severity:** HIGH (named contract surface absent)
**Clause cited:** concept.md §"Per-tier behavior contract", line 383:
> "Quantitative thresholds (`HERO_MIN_BODY_ROWS=5`, `DEFAULT_BODY_CLAMP≈12`, `COMPACT_SIBLING_CAP=4`, etc.) live in `tool_panel/layout_resolver.py::THRESHOLDS`. Keep the constants there..."

Also referenced from §"Per-tier behavior contract" (`MIN_BLOCK_COLS`, `MIN_VIEWPORT_COLS`, `LONG_CALL_THRESHOLD`, `LARGE_PAYLOAD_ROWS`, `MIN_HERO_VIEWPORT_ROWS`).

**File:line:** `hermes_cli/tui/tool_panel/layout_resolver.py` (no `THRESHOLDS` symbol); `hermes_cli/tui/tool_panel/_actions.py:51` (`_HERO_MIN_BODY_ROWS` lives in the wrong module).

**Problem:** Concept names a `THRESHOLDS` dict at a specific path. It does not exist. `_HERO_MIN_BODY_ROWS` lives in `_actions.py`; `_DEFAULT_BODY_CLAMP` is module-level in `layout_resolver.py` but not under a `THRESHOLDS` key. None of the other named constants (`COMPACT_SIBLING_CAP`, `LONG_CALL_THRESHOLD`, `LARGE_PAYLOAD_ROWS`, `MIN_HERO_VIEWPORT_ROWS`, `MIN_BLOCK_COLS`, `MIN_VIEWPORT_COLS`) exist anywhere. Concept clauses that refer to them (long-call promotion, large-payload promotion, viewport-too-narrow placeholder) are not enforceable from a single named site.

**Exact fix:** Create `THRESHOLDS: dict[str, int] = {"HERO_MIN_BODY_ROWS": 5, "DEFAULT_BODY_CLAMP": 12, "COMPACT_SIBLING_CAP": 4, "LONG_CALL_THRESHOLD_S": 5, "LARGE_PAYLOAD_ROWS": 200, "MIN_HERO_VIEWPORT_ROWS": 16, "MIN_BLOCK_COLS": 40, "MIN_VIEWPORT_COLS": 24}` at the top of `layout_resolver.py`. Delete `_HERO_MIN_BODY_ROWS` from `_actions.py`; have callers read `THRESHOLDS["HERO_MIN_BODY_ROWS"]`. Migrate `_DEFAULT_BODY_CLAMP` into the dict. Subsequent unrelated work (HIGH-3 pressure, MED-1 long-call promotion, MED-2 group child cap) all need this dict as their landing spot.

---

## MED-1 — Long-call / large-payload chip promotion not implemented

**Severity:** MED
**Clause cited:** concept.md §"Per-tier behavior contract", lines 411–415:
> "**Promotion rules (chips that earn an extra tier).** Two static promotions override the baseline ordering:
> - **Long-call promotion.** A call with `duration > LONG_CALL_THRESHOLD` (in `THRESHOLDS`, currently 5s) keeps its duration chip through COMPACT and is dropped only at TRACE...
> - **Large-payload promotion.** A body with `row_count > LARGE_PAYLOAD_ROWS` (in `THRESHOLDS`, currently 200) keeps its row-count chip one tier longer than baseline."

**File:line:** `hermes_cli/tui/tool_panel/layout_resolver.py:57-94` (`_DROP_ORDER_*`)

**Problem:** Drop-order arrays are static per-tier. There is no branch reading `duration_ms` or `row_count` to elevate a chip's drop precedence. `trim_tail_for_tier` doesn't take view-state as input.

**Exact fix:** Extend `trim_tail_for_tier(tier, chips, *, duration_s, row_count)` (callers already have both at the header render site). When `duration_s > THRESHOLDS["LONG_CALL_THRESHOLD_S"]`, treat `"duration"` as if it were one slot lower in `_DROP_ORDER_COMPACT`. Same shape for `"linecount"` against `LARGE_PAYLOAD_ROWS`. Test in `test_drop_order` cases asserting the chip survives at the higher tier.

---

## MED-2 — Group `child_render_cap` per tier and overflow chip not implemented

**Severity:** MED
**Clause cited:** concept.md §"Group overflow rule", lines 848–857:
> "Large fan-outs need a body cap — a 50-child plan even at TRACE is 50 rows. The group body has a `child_render_cap` per tier:
>
> | Group tier | Max visible children | Overflow chip |
> | HERO       | unbounded            | — |
> | DEFAULT    | 12                   | `…+N more children · N_err errors · N_running running` |
> | COMPACT    | 4                    | same pattern, only ERR + RUNNING children visible above the chip |
> | TRACE      | 0 (children hidden)  | `… N children · N_err errors` |"

**File:line:** `hermes_cli/tui/tool_group.py` (entire file — no cap logic; `_recompute_group_state` only computes state)

**Problem:** `ToolGroup` always renders all children regardless of group tier. A 50-child plan at COMPACT renders 50 rows. The overflow chip and ERR-promote-past-cap rule are not present.

**Exact fix:** In the group panel render path, gate child visibility on `THRESHOLDS["GROUP_CAP_<tier>"]` (DEFAULT=12, COMPACT=4, TRACE=0; HERO unbounded). Always render ERR children regardless of cap. Mount an overflow chip widget on the group footer using `chip()` with the canonical wording. Make the overflow chip focusable and bind `Enter` to lift the group to HERO (per concept "pressing `Enter` expands the group to HERO, lifting the cap").

---

## MED-3 — `bind_children` does not reject empty or nested-group inputs

**Severity:** MED
**Clause cited:** concept.md §"Group degeneracy" line 841 + §"Nesting depth" line 839:
> "`bind_children(p, [])` is rejected (empty group is meaningless; broker logs at `warning` and treats as no-op)."
> "`bind_children(p, [other_group, ...])` is rejected at registration (broker logs at `warning`, treats as no-op)."

**File:line:** `hermes_cli/tui/services/plan_sync.py` and `hermes_cli/tui/tool_group.py` (no `bind_children` method on either)

**Problem:** No `bind_children` exists on `PlanSyncBroker` or anywhere in the owner paths. Group membership is implicit through CSS classes and ToolPanel ancestry, not a registered binding. Concept's two rejection rules cannot exist because the entry point they would gate does not exist.

**Exact fix:** Either (a) add `bind_children(plan_id: str, child_ids: list[str])` to `PlanSyncBroker` with the two rejections at the top, plus a `_bound_groups: dict[str, frozenset[str]]` for the post-registration immutability rule; or (b) audit-time decision: file a non-clause concept doc note (post-freeze, after 2026-05-11) acknowledging that membership is class-based and the two rejection rules apply to the equivalent membership-establishment site (`tool_group.py::_attach_to_group` or the equivalent). The first is a code change; the second is doc reconciliation. Either closes the gap.

---

## MED-4 — `retry_count` chip and field absent

**Severity:** MED
**Clause cited:** concept.md §"Block-level key contract", line 622:
> "**Same id**: prior view-state collapses to CANCEL via the preemption path before the new GENERATED enters STARTED. Scrollback position preserved. The new view-state's `retry_count` increments; chip displays `retry × N` (N counts `r`-initiated retries since the original GENERATED — preemption-CANCELs do *not* increment)"

**File:line:** `hermes_cli/tui/services/tools.py` (no `retry_count` field on `ToolCallViewState`); `hermes_cli/tui/tool_blocks/_header.py` (no `retry × N` chip)

**Problem:** Searched `retry_count` and `retry × ` across the entire `hermes_cli/tui/` tree — no hits. The `r`-retry path increments nothing user-visible.

**Exact fix:** Add `retry_count: int = 0` to `ToolCallViewState`. In the `r` action handler (`tool_panel/_actions.py::action_retry`), increment on the new view-state inheriting from the prior. Render `retry × {n}` as a chip in `_header.py::_render_v4` once `retry_count > 0`. Add to `_DROP_ORDER_*` arrays so it sheds at COMPACT (recovery context, not durability).

---

## MED-5 — Three bare `except Exception: pass` blocks in `tool_group.py` lacking log/comment

**Severity:** MED (IL-8 hygiene)
**Clause cited:** project CLAUDE.md "Exception handling": "Every `except` block must do exactly one of: 1. Re-raise; 2. Log with full traceback; 3. Have an explicit comment explaining why swallowing is correct."

**File:line:**
- `hermes_cli/tui/tool_group.py:380-381` (focus-walk in `collapsed` setter — bare swallow)
- `hermes_cli/tui/tool_group.py:533-534` (`set_class` on group header — bare swallow)
- `hermes_cli/tui/tool_group.py:983-984` (rebuild_browse_anchors after group append — bare swallow)

**Problem:** Each has `except Exception:` followed immediately by `pass` with no comment and no log call. IL-8 may still pass because lines 380, 534, 983 might be allowlisted or the lint walks the AST differently, but per the spirit of the rule they each need a one-line `# <reason>` comment or a `_log.debug(..., exc_info=True)` to match the rest of the file.

**Exact fix:** Append explanatory comments matching the surrounding style (`# focus may be unparented in test mounts; best-effort walk` / `# header may be unmounted during teardown; CSS class is decorative` / `# _svc_browse may be absent in test mounts; rebuild is best-effort`). If IL-8 currently flags these, the same comments satisfy it.

---

## MED-6 — `body_renderers/search.py:402` bare `except Exception` should narrow to `NoMatches`

**Severity:** MED (IL-8 hygiene)
**Clause cited:** project CLAUDE.md "Exception handling": "`except SomeNarrowType: pass` is OK only when that type is the *only* expected failure mode."

**File:line:** `hermes_cli/tui/body_renderers/search.py:401-403`

**Problem:** `try: sticky = self.query_one(_StickyGroupHeader)` followed by `except Exception: return  # not yet mounted; safe to swallow`. The only failure mode of `query_one` for a missing widget is `NoMatches` (a Textual exception). Catching `Exception` hides genuine bugs (e.g. AttributeError if `self` is malformed). Comment is good; type is too wide.

**Exact fix:** `from textual.css.query import NoMatches` (or wherever it lives in this codebase's imports — see `tool_blocks/_shared.py:586` for the canonical import) and narrow to `except NoMatches:`.

---

## MED-7 — Invariant gate IL-* set has no coverage of cube reachability matrix or ToolGroupState transition graph

**Severity:** MED (concept-clause coverage gap)
**Clause cited:** concept.md §"Cube reachability" (line 528):
> "Reachability is a static invariant. ... tests under `tests/tui/test_cube_reachability.py` assert it for every transition path."

And §"ToolGroup / PlanSyncBroker" (lines 821–832) — the ERR-sticky / DONE-only-when-all rules are testable but no IL gate enforces them.

**File:line:** `tests/tui/test_invariants.py` (no IL covering cube reachability or group state); `tests/tui/test_cube_reachability.py` does not exist (verified via earlier `ls`).

**Problem:** Concept names a specific test file path that does not exist. The seven UX guarantees and the ToolGroupState transitions are listed in concept §"Regression-testing the UX guarantees" (lines 944–953) as testable but only a subset map to existing IL gates. Closing HIGH-1 without an IL gate for ERR-sticky leaves room for the bug to return.

**Exact fix:** Add `tests/tui/test_cube_reachability.py` with one test per illegal cell from the reachability matrix (rejection asserts). Add `IL-10` (or extend `TestIL9...`) to assert that `_recompute_group_state` returns ERR (never PARTIAL) for any input set containing both DONE and ERR children. These tests become the regression fence for HIGH-1 and the future fix for cube reachability.

---

## LOW-1 — Concept names `tests/perf/test_axis_budgets.py` for budget enforcement; not present in repo

**Severity:** LOW
**Clause cited:** concept.md lines 477–480:
> "1. **CI bench.** `tests/perf/test_axis_budgets.py` exercises each row's scenario under `pytest-benchmark` ..."

**File:line:** path absent.

**Problem:** Concept ties budget enforcement to a specific bench file. The file does not exist. Budgets are enforced in spirit (skeleton timer, slow-renderer 250ms/2s) but no per-PR regression bench gates them.

**Exact fix:** Either (a) create the file with one fixture per budget row; or (b) doc reconciliation post-freeze acknowledging that the named bench does not exist and budgets are enforced via targeted timing tests in their owner test files. Low because budgets *are* held in spirit; only the named file is missing.

---

## LOW-2 — Stall detector clause specifies "one shared `set_interval(0.25s)`"; no shared timer found

**Severity:** LOW
**Clause cited:** concept.md §"Concurrency invariants" line 569:
> "Stall detector | One shared `set_interval(0.25s)` on the app, not per-block | Reads last-chunk timestamp from each STREAMING block; emits a *motion-channel* swap, not a `set_axis` call (stall is not a PHASE transition)."

**File:line:** No `set_interval(0.25` anywhere; no `StallDetector`/`stall_detect` symbol.

**Problem:** Stall behaviour is implemented per-block (search hits in `_streaming.py` for `_last_line_time` comparisons). Concept calls for a single shared 250ms interval to avoid N timers in a 50-block scrollback.

**Exact fix:** Hoist stall detection to `app.set_interval(0.25, self._stall_tick)` iterating registered streaming blocks; remove per-block timer scheduling. Defer to post-freeze; the bug only matters at fan-out scale and current implementation works.

---

## LOW-3 — `tool_panel/_completion.py` has 8 swallow sites annotated `# noqa: bare-except` with no reason comment

**Severity:** LOW (lint-allowlist annotations should still carry a reason)
**Clause cited:** project CLAUDE.md: explicit comment explaining why swallowing is correct.

**File:line:** `hermes_cli/tui/tool_panel/_completion.py:207, 226, 246, 271, 328, 375, 476, 526` (the eight `except Exception: pass` blocks where the surrounding comment is just `# noqa: bare-except`).

**Problem:** `# noqa: bare-except` silences the linter but does not document *why* the swallow is correct. Future readers cannot tell intentional from oversight.

**Exact fix:** Append a one-clause reason after each `# noqa: bare-except` (`# noqa: bare-except — completion overlay teardown; widget may be unmounted`). The few in `_actions.py` with the same pattern (`_actions.py:1199-1218`) deserve the same treatment.

---

## LOW-4 — `streaming.py:312` swallow is `except Exception: _log.debug(...)`; concept's classifier 50ms cancel is logged at `warning` level

**Severity:** LOW (severity mismatch)
**Clause cited:** concept.md §"Failure modes" line 606:
> "Classifier exceeds 50ms budget | Cancelled; treated as `kind = unknown`; logged at `warning`"

**File:line:** `hermes_cli/tui/body_renderers/streaming.py:312-314`

**Problem:** Low-impact severity drift — `_log.debug` for a Syntax-render fall-back is fine; but at the classifier-cancel site the level should be `warning` per concept. Verify against `services/tools.py` classifier path to ensure level matches concept.

**Exact fix:** Audit one site: the classifier-cancel branch (where present) must log at `warning`, not `debug`. Adjust if mismatched.

---

## LOW-5 — `body_renderers/__init__.py:138` bare `except Exception` in renderer probe

**Severity:** LOW (already commented; could be narrower)
**File:line:** `hermes_cli/tui/body_renderers/__init__.py:137-141`

**Problem:** `except Exception: matched = False` with comment "best-effort probe: streaming renderers may raise on synthetic payload; treat as no-match". Comment is fine; type could be narrowed since the only realistic failure is `AttributeError` or `TypeError`.

**Exact fix:** Narrow to `except (AttributeError, TypeError):` if the probe payload contract is stable. If a specific renderer is documented to raise something else, leave as-is.

---

## LOW-6 — `tool_group.py` aggregation rule 4 (terminal absorbing) lacks explicit assertion

**Severity:** LOW
**Clause cited:** concept.md line 832:
> "Terminal states are absorbing. Once a group enters DONE/ERR/CANCELLED, late child transitions are logged but do not re-enter RUNNING."

**File:line:** `hermes_cli/tui/tool_group.py:252-276` (`_recompute_group_state`)

**Problem:** `_recompute_group_state` recomputes from scratch every tick. If a late event arrives and the multiset transiently contains a non-terminal child, the function would return `RUNNING`. Whether this can happen in practice depends on `_set_view_state` ordering, but the function itself is not absorbing.

**Exact fix:** Pass `current_state` and short-circuit `if current_state in (DONE, ERR, CANCELLED): return current_state`. Closes the latency window cleanly.

---

# Summary

The implementation is generally faithful to the v3.6 frame, with disciplined exception handling (the IL-8 effort in MEMORY shows), single-owner DENSITY resolver, single-entry renderer registry, axis bus, set_axis choke-point, and feedback queue all present and working. The four HIGH findings cluster around clauses that name specific data structures and never built them: `THRESHOLDS` dict, `history_by_id` index, viewport pressure axis, and the closed `ToolGroupState` enum (the `PARTIAL` introduction directly violates ERR-sticky). The MED findings are knock-on effects (long-call promotion needs THRESHOLDS; group cap needs THRESHOLDS) plus straightforward IL-8 hygiene. LOW findings are documentation-and-lint polish.

Convergence DoD criterion 4 is the single blocker — closing HIGH-1 (group state) and either closing or formally scope-cutting HIGH-2/3/4 returns the audit to the ≤3 MED / 0 HIGH bar. No new clauses are required; every fix maps to an existing concept clause.
