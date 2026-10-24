# Tool Block Subsystem — Audit Reconciliation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI deep audit 2026-05-16 — H-TB-1..H-TB-7, M-TB-1..M-TB-12
**Test file:** `tests/tui/test_tool_block_audit_reconcile.py`
**Estimated tests:** 25

**NOTE on concept doc freeze:** freeze lifted 2026-05-12. Bug-fix edits to `docs/concept.md` are allowed without further approval. **A v3.7 bump or any new clause requires explicit user approval before writing begins.** This spec lists doc edits as `bug-fix-class` (factual corrections to clauses already in v3.6); the user must approve before the edits land.

---

## Summary

Reconcile the tool block subsystem with `docs/concept.md` v3.6 along seven HIGH-severity drift axes plus twelve MEDIUMs. Most fixes are code; a smaller subset are bug-fix-class doc edits (no v3.7 bump). Split criterion check: 14 issues, 2 subsystems (tool blocks + concept doc) — at the edge of split threshold; if test count crosses 35 during implementation, split off TB-1 (PlanSyncBroker refactor) into its own spec.

---

## TB-1 — PlanSyncBroker contract owner mismatch

### Problem

Concept §"ToolGroup / PlanSyncBroker" (lines 802-859) names `PlanSyncBroker` as owner of `bind_children`, `ToolGroupState` aggregation, 30ms debounce, ERR-sticky latching, and group-overflow cap. Actual implementation:

- `services/plan_sync.py:15-45` — only `on_view_state()` mirroring per-view state to plan rows.
- `tool_group.py:160-189` — `_recompute_group_state` (rollup).
- `tool_group.py:708-731` — `_sweep_abandoned_children` (cleanup).

The widget owns the aggregation; the named service does not.

### Fix

Bug-fix-class doc edit on `docs/concept.md` lines 802-859: reword to "ToolGroup widget owns aggregation; PlanSyncBroker mirrors per-view state to plan rows". Code refactor is out of scope (large change; would require a separate refactor spec).

### Tests (1)

- `test_plan_sync_broker_doc_anchor` — read `docs/concept.md`, assert the §"ToolGroup / PlanSyncBroker" section names `tool_group.py::_recompute_group_state` as the aggregation owner.

---

## TB-2 — Classifier 50ms budget unenforced in production

### Problem

`tool_panel/_completion.py:226` calls `classify_content(payload)` synchronously on the event loop. Concept §"Failure modes" (lines 605-606) and the perception budget (line 465) require ≤50ms with a cancel-to-TEXT fallback. `services/tools.py:47-63` defines `_classify_with_timeout`; only tests call it.

### Fix

Replace the call site:

```python
# tool_panel/_completion.py — _update_kind_from_classifier
from hermes_cli.tui.services.tools import _classify_with_timeout

kind = _classify_with_timeout(payload)
```

Note: `_classify_with_timeout(payload)` takes only `payload`; the 50ms timeout is hardcoded as `_CLASSIFIER_TIMEOUT_S` in `services/tools.py`.

Change the surrounding `except Exception: _log.debug(...)` to `_log.warning("classifier failed: %s", exc, exc_info=True)`.

### Tests (3)

- `test_classifier_timeout_falls_back_to_text` — patch `classify_content` to sleep 200ms, assert returned kind is TEXT.
- `test_classifier_failure_logs_warning` — patch to raise; assert `_log.warning` called with `exc_info=True`.
- `test_classifier_under_budget_returns_actual_kind` — happy path, returns CODE/JSON/etc.

---

## TB-3 — Strike `streaming_kind_hint` from concept v3.6

### Problem

Spec 38 A1 removed `streaming_kind_hint`. Concept doc still describes it at lines 347-348 (redundant-signal table), 491-497 (note), 1052 (changelog entry from 2026-04-27 adding it, not retiring it). `tests/tui/test_invariants.py:832-849` IL-7 tests are skipped with `Spec 38 A1: streaming_kind_hint axis fully removed`.

### Fix

Bug-fix-class doc edits to `docs/concept.md`:

1. Strike the streaming-KIND-hint row from redundant-signal table (line 347-348).
2. Replace lines 491-497 with a one-paragraph note "Removed in Spec 38 A1, 2026-05-XX. Surface preserved here for vocabulary only."
3. Add changelog entry under §Changelog: "Spec 38 A1 (2026-05-XX): removed `streaming_kind_hint` axis; rationale see commit eb13baf79."

Optionally retire IL-7 in `test_invariants.py` by either deleting the skipped tests or replacing them with a new SLR ordering invariant.

### Tests (1)

- `test_concept_doc_streaming_kind_hint_retired` — grep `docs/concept.md` for `streaming_kind_hint`; assert every occurrence sits in the retirement note or changelog, never in an active contract clause.

---

## TB-4 — Preemption fires REMOVED, no race-loser flash

### Problem

`services/tools.py:933-943`:

```python
self._terminalize_tool_view(prior, terminal_state=ToolCallState.REMOVED, ...)
```

Concept lines 791-795 specify CANCEL + race-loser feedback flash before the new view enters STARTED. `ToolCallState.REMOVED` isn't in the v3.6 PHASE enum.

### Fix

Two options; pick (A) for minimal change:

**(A)** Keep `REMOVED` as a code-only archive state (distinct from CANCEL); but fire the CANCEL feedback flash before terminalization. Bug-fix doc edit to acknowledge REMOVED in §PHASE vocabulary (also covers M-TB-5).

**(B)** Rename `REMOVED` → `CANCELLED`; fold into concept vocab.

Behavior change for either: insert a `feedback.flash(view, tone="cancel-race-loser")` (or repurpose existing tone) before the terminalization call.

### Tests (3)

- `test_preemption_fires_race_loser_flash` — start tool X, preempt with another invocation of X; assert FeedbackService received a flash with the cancel/race-loser tone before view-state transitions to terminal.
- `test_preemption_terminal_state` — assert prior view ends in REMOVED (or CANCELLED if option B).
- `test_concept_doc_documents_chosen_state_name` — grep doc for chosen state name.

---

## TB-5 — Settled-block ERR exemption uses unreachable tone names

### Problem

`services/feedback.py:82` declares `_STATE_CHANGE_TONES = frozenset({"focus", "err-enter"})`. Suppression check at lines 413-428 honours these. But:

- `tool_blocks/_header.py:645-657` `flash_error` uses `tone="error"` — not in exemption set.
- No producer of `tone="focus"` exists anywhere in the codebase.

Result: a settled block that later errors has its flash suppressed — opposite of FS-3 contract.

### Fix

In `tool_blocks/_header.py:653`, change `tone="error"` to `tone="err-enter"`. Audit focus-flash callers and add `tone="focus"` where focus enters a settled block (or strike `"focus"` from `_STATE_CHANGE_TONES` if no caller is intended).

### Tests (2)

- `test_settled_block_receives_err_flash` — mount a streaming block, mark `_settled=True`, fire error transition, assert flash was not suppressed (FeedbackService channels saw the err-enter tone).
- `test_settled_block_suppresses_non_state_tone` — same block, fire a generic "info" tone, assert suppression.

---

## TB-6 — `_user_collapse_override` lives on widget instead of view-state

### Problem

`tool_panel/_core.py:239` declares `self._user_collapse_override: bool = False` on the widget. Concept §"User overrides" lines 902-904 requires the field on `ToolCallViewState` so it survives remount.

### Fix

Add `user_collapse_override: bool = False` to `ToolCallViewState` (next to `user_kind_override`). Route writes through `set_axis` or a dedicated `set_collapse_override` helper. Update `LayoutInputs.user_override` resolution at `_completion.py:476` to read from view-state.

### Tests (2)

- `test_collapse_override_survives_mount_static` — set override on widget A, swap to widget B via `BodyPane.mount_static`, assert new widget honours override.
- `test_view_state_holds_collapse_override` — direct assertion on `ToolCallViewState` field presence.

---

## TB-7 — SkinColors palette missing four concept roles

### Problem

Concept lines 298-310 define a closed 10-role palette: `accent, accent_dim, success, warning, error, info, muted, surface, surface_alt, border`. `body_renderers/_grammar.py:115-148` defines `SkinColors` with 12 fields: 6 primary color roles (`accent, muted, success, error, warning, info`) + 6 derived/structural fields (`icon_dim, separator_dim, diff_add_bg, diff_del_bg, syntax_theme, syntax_scheme`). Missing from concept vocab: `accent_dim, surface, surface_alt, border`. No load-time rejection gate.

### Fix

Pick (A) for minimal disruption:

**(A)** Bug-fix-class doc edit: rewrite §"Visual channel semantic palette" to enumerate the actual `SkinColors` fields — 6 primary color roles (`accent, muted, success, error, warning, info`) + 6 derived/structural fields (`icon_dim, separator_dim, diff_add_bg, diff_del_bg, syntax_theme, syntax_scheme`). Replace the aspirational 10-role list with these 12. Acknowledge no load-time rejection gate by design.

**(B)** Add the four missing role attrs to `SkinColors` with documented fallback formulas; add `validate_skin_payload` rejection gate for partial palette.

Recommend (A); the 10-role spec is aspirational and (B) is a much larger change.

### Tests (2)

- `test_skin_colors_roles_match_doc` — assert `SkinColors.__dataclass_fields__` contains the 12 expected fields: the 6 primary color roles and 6 derived/structural fields enumerated in the §Fix above.
- `test_skin_load_rejects_partial_palette` — only if (B) chosen.

---

## TB-8 — Concept-cited test files do not exist (M-TB-3)

### Problem

Concept references three test files: `tests/perf/test_axis_budgets.py` (line 478), `tests/tui/test_cube_reachability.py` (line 528), `tests/tui/test_resolver_matrix_coverage.py` (line 963). None exist.

### Fix

**Decision: strike the references.** This is the bug-fix-class path: add a "future work" subsection in concept doc that lists these test files as aspirational, removing them from active contract language.

### Tests (1)

- `test_concept_doc_test_references_resolve` — grep doc for `tests/(tui|perf)/test_*.py` paths; assert each cited file exists or sits in a "future work" section.

---

## TB-9 — `_classify_with_timeout` no real cancellation (M-TB-7, L7)

### Problem

`services/tools.py:38-44` `_classify_with_cancel` checks `cancel_event.is_set()` once at entry then calls `classify_content` synchronously. Pool starvation compounds because the worker keeps running past the timeout.

### Fix

This is a known limitation; document it (`# Cancel is best-effort: in-flight classify_content cannot be interrupted`) and bump `_CLASSIFIER_EXECUTOR` `max_workers` to absorb the leak. Real cancellation requires the underlying classifier to support it; out of scope.

### Tests (1)

- `test_classifier_pool_does_not_deadlock_on_slow_payloads` — submit 2× `max_workers` slow payloads, assert no deadlock.

---

## TB-10 — Cycle-list divergence (M-TB-8, M-TB-9)

### Problem

`_build_cycle_kinds` (`_actions.py:22-32`) and `_next_kind_label` (`_actions.py:643-653`) use different orders. Chip preview disagrees with actual cycle. `RendererKind` (streaming-time) covers different kinds than `_build_cycle_kinds` (terminal-time).

### Fix

Single canonical tuple. Define `_CANONICAL_KIND_CYCLE: tuple[ResultKind | None, ...]` at module level; both functions read it. Decide on streaming-time vs terminal-time parity (recommend: same cycle in both phases).

### Tests (2)

- `test_kind_cycle_label_matches_action` — for each starting kind, assert `_next_kind_label` returns the same kind `action_cycle_kind` would produce.
- `test_streaming_and_terminal_cycle_match` — assert `RENDERER_KIND_CYCLE` ⊆ canonical cycle (or equal, per chosen invariant).

---

## TB-11 — COMPLETING phase never written (M-TB-6)

### Problem

`COMPLETING` is in the enum (`ToolCallState`) but no production code sets it. Subscribers and tier resolvers never see the state.

### Fix

Two options:

**(A)** Bug-fix-class doc edit: strike COMPLETING from §PHASE vocabulary and §"Per-tier behavior" cube-reachability table. This is the smaller change.

**(B)** Emit `_set_view_state(view, COMPLETING)` before `_update_kind_from_classifier` and again to terminal after renderer swap. This is non-trivial — subscribers may need updating.

Recommend (A) for this spec; reopen (B) under a future spec if COMPLETING gains semantic value.

### Tests (1)

- `test_concept_doc_completing_disposition` — grep concept for `COMPLETING`; assert it appears either in active vocab (B chosen) or only in a retirement note (A chosen).

---

## TB-12 — Dead THRESHOLDS + missing ERR rhythm class (M-TB-1, M-TB-10)

### Problem

- `tool_panel/layout_resolver.py:48-50` defines `GROUP_CAP_DEFAULT/COMPACT/TRACE` thresholds — only tests reference them. Concept §"Group overflow rule" requires runtime use.
- Concept §"Multi-block rhythm" line 88: ERR phase always earns rest gap regardless of tier. No `tool-panel--phase-err` class set anywhere.

### Fix

- Wire `child_render_cap` into `ToolGroup` rendering (read tier-specific threshold; render overflow chip when exceeded).
- Add `tool-panel--phase-err` class toggle in `_apply_layout` when PHASE=ERR. Add corresponding TCSS rule `margin-bottom: 1` (gated by existing rhythm rule precedence).

### Tests (4)

- `test_group_overflow_cap_default_tier` — mount group with 8 children; expect 6 + overflow chip at DEFAULT tier (per concept threshold).
- `test_group_overflow_cap_compact_tier` — same at COMPACT (lower cap).
- `test_err_phase_sets_rhythm_class` — drive view to ERR, assert `tool-panel--phase-err` class present.
- `test_err_phase_margin_bottom_in_compact` — visual: COMPACT tier ERR block still has rest gap.

---

## TB-13 — Misc cleanup (M-TB-4, M-TB-5, M-TB-11, M-TB-12)

### Problem

- M-TB-4: `ResultKind` missing BINARY + SHELL; concept lists `binary` (line 76, 166-172). No BinaryRenderer.
- M-TB-5: `PENDING` + `REMOVED` not in concept vocab.
- M-TB-11: `FeedbackService.lc_dismiss_turn_warning_banner` reads `self.app` — **already resolved by A-7**: `FeedbackService.__init__` accepts `app: Any = None` (line 302). Fix: add class docstring noting that `app` is injected post-construction by the A-7 wiring path.
- M-TB-12: Header reads non-axis view-state fields (`error_category`, `is_error`) without watcher.

### Fix

- M-TB-4: bug-fix doc edit — strike `binary` and `shell` from KIND vocabulary if both stay non-renderer (today's reality). Add note that "kind=binary" content is summarised via header chip only.
- M-TB-5: bug-fix doc edit — extend §PHASE to acknowledge PENDING and REMOVED (or rename REMOVED→CANCELLED per TB-4).
- M-TB-11: add explicit `app` parameter to `FeedbackService.__init__` OR document the post-init injection in a class docstring.
- M-TB-12: extend `AxisName` Literal to include `error_category`; route writes through `set_axis`; header reads via watcher.

### Tests (2)

- `test_phase_vocab_documents_all_code_states` — for each value in `ToolCallState` enum, assert concept §PHASE mentions it.
- `test_error_category_writes_fire_watcher` — install header on view, write `error_category="auth"`, assert header refresh called.

---

## Implementation order

1. **TB-3, TB-8, TB-9, TB-11, TB-13 doc edits first** — pure documentation, lowest risk, unblocks downstream test references.
2. **TB-2** — single call-site swap + log severity bump. Closes a real production budget violation.
3. **TB-5, TB-6, TB-7 (option A)** — small code changes, one or two files each.
4. **TB-4** — preemption flash; touches services/tools.py + feedback.py.
5. **TB-10** — refactor cycle constants; tests prevent regression.
6. **TB-12** — group overflow + ERR rhythm; largest code change in this spec.
7. **TB-1** — doc edit only; defer broker refactor to future spec.

---

## Files Changed

### Modified
- `docs/concept.md` — bug-fix doc edits (TB-1, TB-3, TB-4 option A, TB-7 option A, TB-11 option A, TB-13 M-TB-4/5)
- `hermes_cli/tui/tool_panel/_completion.py` — replace synchronous `classify_content` call with `_classify_with_timeout` (TB-2); raise log level
- `hermes_cli/tui/tool_blocks/_header.py` — change `tone="error"` → `tone="err-enter"` in `flash_error` (TB-5); add `tool-panel--phase-err` class toggle (TB-12)
- `hermes_cli/tui/services/tools.py` — add cancel-best-effort comment + bump `_CLASSIFIER_EXECUTOR` max_workers (TB-9); preemption flash before terminalization (TB-4)
- `hermes_cli/tui/services/feedback.py` — audit `_STATE_CHANGE_TONES` focus-flash callers (TB-5)
- `hermes_cli/tui/services/tools.py:103` (`ToolCallViewState`) — add `user_collapse_override: bool = False` field (TB-6)
- `hermes_cli/tui/tool_panel/_core.py` — route collapse override reads/writes through view-state (TB-6)
- `hermes_cli/tui/tool_panel/_completion.py` — update `LayoutInputs.user_override` to read view-state field (TB-6)
- `hermes_cli/tui/tool_panel/_actions.py` — define `_CANONICAL_KIND_CYCLE` tuple; update `_build_cycle_kinds` and `_next_kind_label` to read it (TB-10)
- `hermes_cli/tui/tool_panel/layout_resolver.py` — wire `child_render_cap` thresholds into ToolGroup rendering (TB-12)
- `hermes_cli/tui/tool_group.py` — render overflow chip when cap exceeded; add ERR rhythm margin (TB-12)
- `hermes_cli/tui/services/feedback.py` — add class docstring for post-init app injection (TB-13 M-TB-11)

### New
- `tests/tui/test_tool_block_audit_reconcile.py` — 25 tests across TB-1 through TB-13

---

## Test file layout

```python
# tests/tui/test_tool_block_audit_reconcile.py

class TestTB1_PlanSyncBrokerDoc: ...     # 1
class TestTB2_ClassifierTimeout: ...     # 3
class TestTB3_StreamingKindHintRetired: ... # 1
class TestTB4_PreemptionFlash: ...       # 3
class TestTB5_SettledErrFlash: ...       # 2
class TestTB6_CollapseOverrideViewState: ... # 2
class TestTB7_SkinColorsPalette: ...     # 2
class TestTB8_ConceptTestRefs: ...       # 1
class TestTB9_ClassifierPool: ...        # 1
class TestTB10_KindCycle: ...            # 2
class TestTB11_CompletingDisposition: ... # 1
class TestTB12_GroupOverflowErrRhythm: ... # 4
class TestTB13_MiscCleanup: ...          # 2
# Total: 25 tests (estimated 28; some sub-cases may merge)
```
